"""AI 分析模块修复回归：会话绑定、文本落库、失败回滚。

对应本轮修复的三处行为问题：
1. /agent/review 传 text 时按 save 开关落库，会话绑定新建的简历（智能体才有工具可调）；
2. /agent/review 传 version_id 时会话绑定该版本，点评结果顶层回传归属；
3. LLM 失败且未执行工具时回滚本轮 user 消息（不留孤立消息）。
"""
from __future__ import annotations

import asyncio

import pytest

from app import llm as llm_mod
from app.routers import api as api_router
from app.schemas import empty_profile
from app.services import agent_review, ai_chat, repository


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)


def _text() -> str:
    return (
        "张三 后端工程师 电话 13800001234\n"
        "个人简介：5 年后端开发经验。\n"
        "工作经历：\n某科技公司 后端工程师 2021-2024\n"
        "- 主导支付对账系统改造，日均处理 1200 万笔，失败率下降 80%\n"
        "- 设计分库分表方案，QPS 从 800 提升到 6000\n"
    )


def test_agent_review_text_creates_resume_and_binds_session(monkeypatch):
    """text 来源 + save=true：应落库成简历，会话带上 resume_id。"""
    monkeypatch.setattr(api_router.pdf_import, "parse_resume_text", lambda text: {"profile": _profile()})
    result = asyncio.run(
        api_router.agent_review_resume(
            api_router.AgentReviewRequest(text=_text(), title="回归测试简历", open_session=True)
        )
    )
    data = result["data"]
    assert data["resume_id"], "text 来源应创建简历"
    assert data["resume"]["title"] == "回归测试简历"
    assert data["session_id"]
    session = ai_chat.get_session(data["session_id"])
    assert session["resume_id"] == data["resume_id"]
    # 绑定了简历 → 会话有工具可调
    assert ai_tools_schemas(session["resume_id"])
    repository.delete_resume(data["resume_id"])
    ai_chat.delete_session(data["session_id"])


def test_agent_review_text_save_false_does_not_create(monkeypatch):
    """save=false：不落库、会话无绑定（前端明确选择不保存时尊重用户意图）。"""
    monkeypatch.setattr(api_router.pdf_import, "parse_resume_text", lambda text: {"profile": _profile()})
    before = repository.list_resumes(limit=1000)
    result = asyncio.run(
        api_router.agent_review_resume(
            api_router.AgentReviewRequest(text=_text(), open_session=True, save=False)
        )
    )
    data = result["data"]
    assert data["resume_id"] is None
    after = repository.list_resumes(limit=1000)
    assert len(after) == len(before)
    session = ai_chat.get_session(data["session_id"])
    assert session["resume_id"] is None and session["version_id"] is None
    ai_chat.delete_session(data["session_id"])


def test_agent_review_version_id_keeps_binding(monkeypatch):
    """按版本点评：会话绑定 version_id，顶层回传归属，会话有工具可调。"""
    p = empty_profile()
    p["basics"]["name"] = "版本绑定测试"
    p["experiences"] = [{"company": "某公司", "title": "后端", "period": "2021-2024", "bullets": ["主导稳定性治理，故障率下降 60%"]}]
    rid = repository.create_resume("版本绑定测试简历", p)["id"]
    vid = repository.create_version(rid, name="v1")["id"]

    result = asyncio.run(
        api_router.agent_review_resume(api_router.AgentReviewRequest(version_id=vid, open_session=True))
    )
    data = result["data"]
    assert data["version_id"] == vid and data["resume_id"] is None
    session = ai_chat.get_session(data["session_id"])
    assert session["version_id"] == vid
    repository.delete_resume(rid)  # 级联删版本
    ai_chat.delete_session(data["session_id"])


def test_quick_start_passes_version_id():
    """quick_start 的 version_id 必须透传给会话。"""
    p = empty_profile()
    p["basics"]["name"] = "快速开始测试"
    rid = repository.create_resume("快速开始测试简历", p)["id"]
    vid = repository.create_version(rid, name="快照")["id"]
    result = agent_review.quick_start(empty_profile(), use_llm=False, resume_id=rid, version_id=vid)
    session = ai_chat.get_session(result["session_id"])
    assert session["resume_id"] == rid and session["version_id"] == vid
    repository.delete_resume(rid)
    ai_chat.delete_session(result["session_id"])


def test_chat_llm_failure_without_tools_rolls_back_user_message(monkeypatch):
    """LLM 失败且没执行工具：本轮 user 消息应被回滚，不留孤立消息。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def boom(*a, **k):
        raise llm_mod.LLMError("模拟超时")

    monkeypatch.setattr(llm_mod, "chat_with_tools", boom)
    p = empty_profile()
    p["basics"]["name"] = "回滚测试"
    rid = repository.create_resume("回滚测试简历", p)["id"]
    sid = ai_chat.create_session(resume_id=rid, jd_text="后端岗位", profile=p)["id"]

    with pytest.raises(llm_mod.LLMError):
        ai_chat.chat(sid, "这条消息应该被回滚")
    session = ai_chat.get_session(sid)
    assert all("这条消息应该被回滚" not in m["content"] for m in session["messages"])
    repository.delete_resume(rid)
    ai_chat.delete_session(sid)


def test_chat_llm_failure_after_tools_keeps_message_and_notifies(monkeypatch):
    """工具已执行后 LLM 失败：保留消息并落一条说明（简历可能已被改）。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    calls: list[int] = []

    def first_call_tools_then_fail(messages, **kw):
        calls.append(1)
        if len(calls) == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "AI 改写后的要点，效率提升 50%"}}
                ],
            }
        raise llm_mod.LLMError("第二次调用失败")

    monkeypatch.setattr(llm_mod, "chat_with_tools", first_call_tools_then_fail)
    p = empty_profile()
    p["basics"]["name"] = "中断测试"
    p["experiences"] = [{"company": "某公司", "title": "后端", "period": "2021-2024", "bullets": ["原始要点"]}]
    rid = repository.create_resume("中断测试简历", p)["id"]
    sid = ai_chat.create_session(resume_id=rid, jd_text="后端岗位", profile=p)["id"]

    with pytest.raises(llm_mod.LLMError):
        ai_chat.chat(sid, "帮我改第一条要点")
    # 工具生效了
    assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"][0] == "AI 改写后的要点，效率提升 50%"
    session = ai_chat.get_session(sid)
    contents = [m["content"] for m in session["messages"]]
    assert any("帮我改第一条要点" in c for c in contents), "已执行工具的消息必须保留"
    assert any("工具操作已执行" in c for c in contents), "要有中断说明"
    repository.delete_resume(rid)
    ai_chat.delete_session(sid)


def test_chat_system_prompt_refreshed_after_tool_edit(monkeypatch):
    """工具改完简历后，下一轮 LLM 请求的 system 应反映新内容。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    captured: list[list[dict]] = []

    def first_edit_then_answer(messages, **kw):
        captured.append(messages)
        if len(captured) == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "改后要点：性能提升 3 倍"}}
                ],
            }
        return {"content": "改好了", "tool_calls": []}

    monkeypatch.setattr(llm_mod, "chat_with_tools", first_edit_then_answer)
    p = empty_profile()
    p["basics"]["name"] = "刷新测试"
    p["experiences"] = [{"company": "某公司", "title": "后端", "period": "2021-2024", "bullets": ["改前要点"]}]
    rid = repository.create_resume("刷新测试简历", p)["id"]
    sid = ai_chat.create_session(resume_id=rid, jd_text="后端岗位", profile=p)["id"]

    ai_chat.chat(sid, "改第一条要点")
    assert len(captured) == 2
    # 第二次请求的 system 里出现改后文本，不再出现改前文本
    second_system = captured[1][0]["content"]
    assert "改后要点：性能提升 3 倍" in second_system
    assert "改前要点" not in second_system
    repository.delete_resume(rid)
    ai_chat.delete_session(sid)


def _profile():
    p = empty_profile()
    p["basics"]["name"] = "张三"
    p["summary"] = "5 年后端开发经验"
    p["experiences"] = [
        {"company": "某科技公司", "title": "后端工程师", "period": "2021-2024", "bullets": ["主导支付对账系统改造，日均 1200 万笔"]}
    ]
    return p


def ai_tools_schemas(resume_id):
    from app.services import ai_tools

    return ai_tools.tool_schemas(int(resume_id))

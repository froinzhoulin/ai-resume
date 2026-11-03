"""AI 对话智能体（app/services/ai_chat.py）测试。

不依赖真实 LLM：用 monkeypatch 替换 llm.chat，验证会话持久化、
多轮上下文携带、历史窗口、错误路径。
"""
from __future__ import annotations

from app import db
from app import llm as llm_mod
from app.schemas import empty_profile
from app.services import ai_chat


def _profile():
    p = empty_profile()
    p["basics"]["name"] = "对话测试"
    p["experiences"] = [
        {"company": "某公司", "title": "后端", "period": "2022-2024", "bullets": ["主导分库分表改造，QPS 提升 5 倍"]}
    ]
    return p


# 测试库必须在 conftest 里初始化过（session 级），这里直接用
def _new_session(**kw):
    return ai_chat.create_session(jd_text="精通 Java、MySQL，有高并发经验", job_title="后端工程师", **kw)


def test_session_crud():
    s = _new_session(profile=_profile())
    assert s["id"]
    assert s["job_title"] == "后端工程师"

    got = ai_chat.get_session(s["id"])
    assert got["id"] == s["id"]
    # 内部快照 role=context 不返回给前端
    assert all(m["role"] != "context" for m in got["messages"])

    listed = ai_chat.list_sessions(limit=10)
    assert any(x["id"] == s["id"] for x in listed)

    assert ai_chat.delete_session(s["id"]) is True
    assert ai_chat.delete_session(s["id"]) is False


def test_chat_requires_llm(monkeypatch):
    s = _new_session(profile=_profile())
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)
    try:
        ai_chat.chat(s["id"], "帮我看看简历")
        raise AssertionError("未配置 LLM 时应抛 LLMError")
    except llm_mod.LLMError:
        pass


def test_chat_multi_turn_keeps_context(monkeypatch):
    """多轮对话：第二轮请求里应带上第一轮的历史。"""
    s = _new_session(profile=_profile())
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    seen: list[list[dict]] = []

    def fake_chat(messages, **kwargs):
        seen.append(messages)
        return {"content": f"回复第 {len(seen)} 轮", "tool_calls": []}

    monkeypatch.setattr(llm_mod, "chat_with_tools", fake_chat)

    r1 = ai_chat.chat(s["id"], "第一问：帮我改简历")
    assert r1["reply"] == "回复第 1 轮"

    r2 = ai_chat.chat(s["id"], "第二问：面试准备")
    assert r2["reply"] == "回复第 2 轮"

    # 第二次请求的 messages 应包含第一轮 user 与 assistant
    second = seen[1]
    roles = [m["role"] for m in second]
    assert roles[0] == "system"
    assert any(m["content"] == "第一问：帮我改简历" for m in second)
    assert any(m["content"] == "回复第 1 轮" for m in second)
    # system 里注入了简历与 JD
    assert "后端工程师" in second[0]["content"]
    assert "高并发" in second[0]["content"]

    # 消息落库
    full = ai_chat.get_session(s["id"])
    assert len(full["messages"]) == 4  # 2 user + 2 assistant


def test_history_window_limits_messages(monkeypatch):
    """历史窗口只带最近 HISTORY_WINDOW 条，避免 token 无限增长。"""
    s = _new_session(profile=_profile())
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    captured: list[list[dict]] = []

    def fake_chat(messages, **kwargs):
        captured.append(messages)
        return {"content": "ok", "tool_calls": []}

    monkeypatch.setattr(llm_mod, "chat_with_tools", fake_chat)
    total_rounds = 15  # 30 条消息 > HISTORY_WINDOW(20)
    for i in range(total_rounds):
        ai_chat.chat(s["id"], f"问题 {i}")

    last = captured[-1]
    # system + 最多 HISTORY_WINDOW 条历史
    assert len(last) <= 1 + ai_chat.HISTORY_WINDOW
    assert last[0]["role"] == "system"


def test_chat_empty_message_rejected(monkeypatch):
    s = _new_session(profile=_profile())
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    try:
        ai_chat.chat(s["id"], "   ")
        raise AssertionError("空消息应抛 ChatError")
    except ai_chat.ChatError:
        pass


def test_missing_session_raises():
    try:
        ai_chat.get_session("no-such-session")
        raise AssertionError("应抛 ChatError")
    except ai_chat.ChatError:
        pass


def test_system_prompt_baseline_uses_real_profile(monkeypatch):
    """基线必须用真实简历结构计算。

    回归：早先用 {"summary": resume_text} 这个假 profile 算基线，
    所有要点都不存在 → 量化率恒为 0 → AI 误判「简历没有量化结果」，
    会给用户提完全错误的优化建议。
    """
    from app.services import repository

    p = empty_profile()
    p["basics"]["name"] = "基线测试"
    p["experiences"] = [
        {
            "company": "X",
            "title": "后端",
            "period": "2022-2024",
            "bullets": ["主导分库分表改造，QPS 从 800 提升到 6000"],
        }
    ]
    rid = repository.create_resume("基线测试简历", p, lang="zh")["id"]
    s = ai_chat.create_session(
        resume_id=rid,
        jd_text="熟悉 Java 高并发",
        job_title="后端",
        profile=repository.get_resume(rid)["profile"],
    )
    prompt = ai_chat._system_prompt(ai_chat.get_session(s["id"]))

    assert "规则基线" in prompt
    # 量化率必须是真实的 100，而不是假 profile 算出的 0.0
    import re

    m = re.search(r"'quantification': ([\d.]+)", prompt)
    assert m, f"基线里没有 quantification 字段：{prompt[-300:]}"
    assert float(m.group(1)) == 100.0, "量化率算错了（用了假 profile）"
    repository.delete_resume(rid)


def test_session_profile_prefers_version():
    """绑定版本时用版本快照算基线。"""
    from app.services import repository

    p = empty_profile()
    p["basics"]["name"] = "版本优先"
    rid = repository.create_resume("版本优先简历", p, lang="zh")["id"]
    v = repository.create_version(rid, name="快照版", profile=p)
    sess = {"id": "x", "resume_id": rid, "version_id": v["id"]}
    prof = ai_chat._session_profile(sess)
    assert prof is not None
    assert prof["basics"]["name"] == "版本优先"
    repository.delete_resume(rid)


def test_session_profile_missing_returns_none():
    """简历被删了要安全返回 None，不能抛异常。"""
    assert ai_chat._session_profile({"id": "x", "resume_id": 999999, "version_id": None}) is None


def test_tables_exist():
    """两个新表都应建好。"""
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "ai_sessions" in names
    assert "ai_messages" in names


def test_tool_call_loop_executes_and_replies(monkeypatch):
    """模型请求调用工具 → 智能体执行 → 结果回传 → 模型给出最终回复。"""
    from app.services import repository

    p = empty_profile()
    p["basics"]["name"] = "工具循环"
    p["experiences"] = [{"company": "X", "title": "后端", "bullets": ["负责旧系统"]}]
    rid = repository.create_resume("工具循环简历", p, lang="zh")["id"]

    s = ai_chat.create_session(
        resume_id=rid,
        jd_text="熟悉 Java 与高并发",
        job_title="后端工程师",
        profile=repository.get_resume(rid)["profile"],
    )
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    calls: list[dict] = []

    def fake_chat_with_tools(messages, **kwargs):
        calls.append({"messages": messages, "kwargs": kwargs})
        if len(calls) == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "update_bullet",
                        "arguments": {"path": "experiences.0.bullets.0", "text": "主导核心链路重构，QPS 提升 5 倍"},
                    }
                ],
            }
        return {"content": "已把第一条要点改得更量化了。", "tool_calls": []}

    monkeypatch.setattr(llm_mod, "chat_with_tools", fake_chat_with_tools)

    res = ai_chat.chat(s["id"], "帮我把第一条要点改得更量化")
    assert res["reply"] == "已把第一条要点改得更量化了。"
    assert len(res["tools"]) == 1
    assert res["tools"][0]["name"] == "update_bullet"
    assert res["tools"][0]["ok"] is True
    # 简历真的被改了
    assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"][0] == "主导核心链路重构，QPS 提升 5 倍"
    # 第二次请求带上了 tool 结果
    second = calls[1]["messages"]
    assert any(m.get("role") == "tool" for m in second)
    # 工具 schema 传给了模型
    assert calls[0]["kwargs"].get("tools")


def test_tool_loop_stops_at_max_rounds(monkeypatch):
    """模型一直要求调工具时，必须在上限处停下，不无限循环。"""
    s = _new_session(profile=_profile())
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    counter = {"n": 0}

    def always_tool(messages, **kwargs):
        counter["n"] += 1
        return {
            "content": "",
            "tool_calls": [{"id": f"c{counter['n']}", "name": "get_resume_snapshot", "arguments": {}}],
        }

    monkeypatch.setattr(llm_mod, "chat_with_tools", always_tool)
    res = ai_chat.chat(s["id"], "一直调工具")
    # 循环有界：调用次数不超过上限 + 1
    assert counter["n"] <= ai_chat.MAX_TOOL_ROUNDS + 1
    assert res["reply"]

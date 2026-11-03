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
        return f"回复第 {len(seen)} 轮"

    monkeypatch.setattr(llm_mod, "chat", fake_chat)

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
        return "ok"

    monkeypatch.setattr(llm_mod, "chat", fake_chat)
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


def test_tables_exist():
    """两个新表都应建好。"""
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "ai_sessions" in names
    assert "ai_messages" in names

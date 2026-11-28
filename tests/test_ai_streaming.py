"""AI 流式输出（SSE Streaming）测试。

涵盖：
1. llm.stream_chat 底层解析与 chunk 产生
2. ai_chat.stream_chat 会话流式推进、消息落库与锁保护
3. ai_session_chat_stream 路由端点与 SSE 事件输出
"""
from __future__ import annotations

import asyncio
import io

import pytest

from app import llm as llm_mod
from app.routers import api as api_router
from app.schemas import empty_profile
from app.services import ai_chat, repository


def _profile():
    p = empty_profile()
    p["basics"]["name"] = "流式测试"
    p["experiences"] = [
        {"company": "某云原生公司", "title": "平台工程师", "period": "2023-2024", "bullets": ["构建 Kubernetes 集群调度系统"]}
    ]
    return p


class _FakeStreamResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def test_llm_stream_chat_parsing(monkeypatch):
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm_mod,
        "llm_settings",
        lambda: {"base_url": "https://api.openai.com/v1", "model": "gpt-4", "temperature": 0.3},
    )

    sse_data = (
        b'data: {"choices":[{"delta":{"content":"\xe4\xbd\xa0\xe5\xa5\xbd"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"\xef\xbc\x8c"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"\xe6\x88\x91\xe6\x98\xafAI\xe6\x95\x99\xe7\xbb\x83"}}]}\n\n'
        b'data: [DONE]\n\n'
    )

    def _mock_urlopen(req, timeout=60):
        return _FakeStreamResponse(sse_data)

    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", _mock_urlopen)

    chunks = list(llm_mod.stream_chat([{"role": "user", "content": "你好"}]))
    assert chunks == ["你好", "，", "我是AI教练"]


def test_llm_stream_chat_requires_config(monkeypatch):
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)
    with pytest.raises(llm_mod.LLMError, match="未配置 LLM"):
        list(llm_mod.stream_chat([{"role": "user", "content": "hi"}]))


def test_ai_chat_stream_session(monkeypatch):
    s = ai_chat.create_session(
        jd_text="招聘平台工程师，熟练掌握 Kubernetes 调度",
        job_title="平台工程师",
        profile=_profile(),
    )
    sid = s["id"]

    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def _fake_stream(convo, **kwargs):
        yield "建议在要点中"
        yield "强调高可用架构设计"

    monkeypatch.setattr(llm_mod, "stream_chat", _fake_stream)

    events = list(ai_chat.stream_chat(sid, "怎么优化我的第一条经历？"))
    event_names = [e["event"] for e in events]
    assert "start" in event_names
    assert "chunk" in event_names
    assert "done" in event_names

    done_evt = next(e for e in events if e["event"] == "done")
    assert "建议在要点中强调高可用架构设计" in done_evt["reply"]

    session = ai_chat.get_session(sid)
    last_msg = session["messages"][-1]
    assert last_msg["role"] == "assistant"
    assert "建议在要点中强调高可用架构设计" in last_msg["content"]


def test_ai_chat_stream_empty_error(monkeypatch):
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    s = ai_chat.create_session(jd_text="JD", job_title="Title")
    with pytest.raises(ai_chat.ChatError, match="不能为空"):
        list(ai_chat.stream_chat(s["id"], "   "))


def test_api_chat_stream_endpoint(monkeypatch):
    s = ai_chat.create_session(
        jd_text="招聘后端架构师",
        job_title="架构师",
        profile=_profile(),
    )
    sid = s["id"]

    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def _fake_stream(convo, **kwargs):
        yield "架构师岗位"
        yield "非常重视全链路可用性"

    monkeypatch.setattr(llm_mod, "stream_chat", _fake_stream)

    resp = asyncio.run(
        api_router.ai_session_chat_stream(
            sid,
            api_router.AiChatMessageRequest(content="岗位重点是什么？"),
        )
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    async def _read_stream():
        chunks = []
        async for chunk in resp.body_iterator:
            chunks.append(chunk)
        return "".join(chunks)

    body = asyncio.run(_read_stream())
    assert "event: start" in body
    assert "event: chunk" in body
    assert "event: done" in body
    assert "架构师岗位" in body


def test_ai_chat_stream_with_tools_and_persistence(monkeypatch):
    """回归：绑定简历时工具调用不因缺少 tool_label 崩溃，带 ok 字段且写入历史，且不重复调 LLM。"""
    resume = repository.create_resume("流式工具测试简历", _profile())
    s = ai_chat.create_session(
        resume_id=resume["id"],
        jd_text="招聘平台工程师",
        job_title="平台工程师",
        profile=_profile(),
    )
    sid = s["id"]
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    tool_calls_count = 0

    def _fake_chat_with_tools(convo, **kwargs):
        nonlocal tool_calls_count
        tool_calls_count += 1
        if tool_calls_count == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "update_bullet",
                        "arguments": {
                            "path": "experiences.0.bullets.0",
                            "text": "构建 Kubernetes 集群调度系统，资源利用率提升 35%",
                        },
                    }
                ],
            }
        return {"content": "已经为你补上了 35% 的资源利用率量化结果。", "tool_calls": []}

    stream_calls = 0

    def _unexpected_stream(*args, **kwargs):
        nonlocal stream_calls
        stream_calls += 1
        yield "should-not-be-called"

    monkeypatch.setattr(llm_mod, "chat_with_tools", _fake_chat_with_tools)
    monkeypatch.setattr(llm_mod, "stream_chat", _unexpected_stream)

    events = list(ai_chat.stream_chat(sid, "帮我把第一条要点加上量化指标"))
    tool_events = [e for e in events if e["event"] == "tool"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"]["ok"] is True
    assert tool_events[0]["tool"]["label"] == "改写要点"
    assert stream_calls == 0

    done_evt = next(e for e in events if e["event"] == "done")
    assert "35%" in done_evt["reply"]
    assert done_evt["snapshot_version_id"] is not None

    reloaded = ai_chat.get_session(sid)
    assert any(m["role"] == "tool" for m in reloaded["messages"])
    updated_resume = repository.get_resume(resume["id"])
    assert "35%" in updated_resume["profile"]["experiences"][0]["bullets"][0]


def test_ai_chat_stream_error_emitted_once_and_rolls_back(monkeypatch):
    """回归：流式读取中途报错转为 LLMError、只输出一条 error SSE 且回滚用户消息。"""
    s = ai_chat.create_session(jd_text="JD", job_title="工程师", profile=_profile())
    sid = s["id"]
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def _failing_stream(convo, **kwargs):
        raise llm_mod.LLMError("模拟流式中断")
        yield ""  # pragma: no cover

    monkeypatch.setattr(llm_mod, "stream_chat", _failing_stream)

    resp = asyncio.run(
        api_router.ai_session_chat_stream(
            sid,
            api_router.AiChatMessageRequest(content="你好"),
        )
    )

    async def _read_stream():
        chunks = []
        async for chunk in resp.body_iterator:
            chunks.append(chunk)
        return "".join(chunks)

    body = asyncio.run(_read_stream())
    assert body.count("event: error") == 1
    assert "模拟流式中断" in body
    assert ai_chat.get_session(sid)["messages"] == []

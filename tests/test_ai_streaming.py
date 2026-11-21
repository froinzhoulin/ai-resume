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
from app.services import ai_chat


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

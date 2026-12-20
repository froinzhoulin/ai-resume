"""Regression coverage for revision checks and confirmed AI edits."""
from __future__ import annotations

import pytest

from app import llm
from app.routers import resumes_router
from app.services import ai_changes, ai_chat, repository
from app.services.resume_text import fit_resume_text, profile_for_model, redact_legacy_model_text, redact_model_text


def _make_resume():
    return repository.create_resume(
        "修订测试",
        {"basics": {"name": "Alice Sample", "email": "alice@example.com"}, "summary": "原简历正文"},
    )


def _proposal(monkeypatch, resume):
    session = ai_chat.create_session(resume_id=resume["id"], jd_text="岗位描述，联系人 alice@example.com")
    calls = []

    def _answer(messages, **kwargs):
        calls.append([dict(message) for message in messages])
        if len(calls) == 1:
            return {
                "tool_calls": [
                    {"id": "read", "name": "get_resume_snapshot", "arguments": {}},
                    {"id": "write", "name": "update_summary", "arguments": {"text": "建议的新正文"}},
                ]
            }
        return {"content": "请确认建议", "tool_calls": []}

    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(llm, "chat_with_tools", _answer)
    response = ai_chat.chat(session["id"], "Alice Sample（alice@example.com）请求改写", stage_writes=True)
    assert all("alice@example.com" not in message["content"] for call in calls for message in call)
    assert all("Alice Sample" not in message["content"] for call in calls for message in call)
    return session["id"], response["proposal"]


def test_stale_editor_save_keeps_latest_profile():
    resume = _make_resume()
    resume_id = resume["id"]
    newer = repository.update_resume(resume_id, {"profile": {"summary": "另一处改动"}})
    response = resumes_router.update_resume(
        resume_id,
        resumes_router.UpdateResumeRequest(profile={"summary": "过期草稿"}, expected_revision=resume["revision"]),
    )

    assert response.status_code == 409
    assert repository.get_resume(resume_id)["profile"]["summary"] == "另一处改动"
    assert newer["revision"] == resume["revision"] + 1


def test_staged_ai_edit_requires_confirmation_and_undo_preserves_later_changes(monkeypatch):
    resume = _make_resume()
    resume_id = resume["id"]
    session_id, proposal = _proposal(monkeypatch, resume)

    assert proposal["status"] == "pending"
    assert any("建议的新正文" in line for line in proposal["diff"])
    assert ai_chat.get_session(session_id)["proposals"] == [proposal]
    assert repository.get_resume(resume_id)["revision"] == resume["revision"]
    assert len(repository.list_versions(resume_id)) == 1
    assert ai_chat.get_session(session_id)["messages"][0]["content"].startswith("Alice Sample")
    with pytest.raises(KeyError):
        ai_changes.apply("another-session", proposal["id"])

    applied = ai_changes.apply(session_id, proposal["id"])
    repeated = ai_changes.apply(session_id, proposal["id"])
    assert repeated["snapshot_version_id"] == applied["snapshot_version_id"]
    assert repository.get_resume(resume_id)["profile"]["summary"] == "建议的新正文"
    assert repository.get_version(applied["snapshot_version_id"])["profile"]["summary"] == "原简历正文"
    assert ai_chat.get_session(session_id)["proposals"] == []
    assert len(repository.list_versions(resume_id)) == 2

    repository.update_resume(resume_id, {"profile": {"summary": "后来人工保存的正文"}})
    with pytest.raises(repository.ResumeRevisionConflict):
        ai_changes.undo(resume_id, applied["snapshot_version_id"])
    assert repository.get_resume(resume_id)["profile"]["summary"] == "后来人工保存的正文"


def test_stale_and_discarded_ai_proposals_cannot_write(monkeypatch):
    resume = _make_resume()
    session_id, proposal = _proposal(monkeypatch, resume)
    repository.update_resume(resume["id"], {"profile": {"summary": "用户先保存了"}})

    with pytest.raises(repository.ResumeRevisionConflict):
        ai_changes.apply(session_id, proposal["id"])
    ai_changes.discard(session_id, proposal["id"])
    assert ai_changes.discard(session_id, proposal["id"])["status"] == "discarded"
    with pytest.raises(repository.ResumeRevisionConflict):
        ai_changes.apply(session_id, proposal["id"])
    assert repository.get_resume(resume["id"])["profile"]["summary"] == "用户先保存了"
    assert len(repository.list_versions(resume["id"])) == 1


def test_failed_ai_audit_write_rolls_back_profile_snapshot_and_proposal(monkeypatch):
    resume = _make_resume()
    resume_id = resume["id"]
    session_id, proposal = _proposal(monkeypatch, resume)
    log_event = repository.log_event

    def _fail_ai_event(**kwargs):
        if kwargs["kind"] == "ai_edit":
            raise RuntimeError("audit write error")
        return log_event(**kwargs)

    monkeypatch.setattr(repository, "log_event", _fail_ai_event)
    with pytest.raises(RuntimeError, match="audit write error"):
        ai_changes.apply(session_id, proposal["id"])
    assert repository.get_resume(resume_id)["revision"] == resume["revision"]
    assert repository.get_resume(resume_id)["profile"]["summary"] == "原简历正文"
    assert len(repository.list_versions(resume_id)) == 1
    assert ai_chat.get_session(session_id)["proposals"] == [proposal]


def test_model_boundary_removes_personal_fields_and_known_identifiers():
    profile = {
        "basics": {
            "name": "Alice Sample",
            "headline": "Backend Engineer",
            "email": "alice@example.com",
            "phone": "+86 138 0000 1234",
            "city": "Shanghai",
            "photo": "data:image/png;base64,private",
            "links": [{"label": "GitHub", "url": "https://github.com/alice-private"}],
            "extra": ["WeChat: alice_private"],
        },
        "summary": "Alice Sample built a service; contact alice@example.com or alice_private.",
        "projects": [
            {
                "company": "Example",
                "role": "Engineer",
                "link": "https://example.com/alice-private",
                "bullets": ["Refer to https://github.com/alice-private for details."],
            }
        ],
    }

    outbound = profile_for_model(profile)
    serialized = str(outbound)
    for value in (
        "Alice Sample",
        "alice@example.com",
        "+86 138 0000 1234",
        "data:image/png;base64,private",
        "https://github.com/alice-private",
        "https://example.com/alice-private",
        "WeChat: alice_private",
    ):
        assert value not in serialized
    assert outbound["basics"]["headline"] == "Backend Engineer"
    assert outbound["basics"]["city"] == "Shanghai"
    assert "WeChat: alice_private" not in fit_resume_text(profile)
    assert redact_model_text("联系alice@example.com获取，电话+8613800001234", profile) == (
        "联系[个人信息已省略]获取，电话[个人信息已省略]"
    )
    assert "alice_private" not in redact_model_text("微信 alice_private", profile)


def test_session_undo_snapshot_survives_later_version_only_proposal():
    resume = _make_resume()
    session = ai_chat.create_session(resume_id=resume["id"])
    edited = ai_changes.Draft(repository.get_resume(resume["id"]))
    edited.profile["summary"] = "AI 修改后的正文"
    applied = ai_changes.finish(edited, session_id=session["id"], stage=False)

    version_only = ai_changes.Draft(repository.get_resume(resume["id"]))
    version_only.versions.append({"name": "保存当前内容", "note": "", "profile": version_only.profile})
    ai_changes.finish(version_only, session_id=session["id"], stage=True)
    proposal = ai_chat.get_session(session["id"])["proposals"][0]
    ai_changes.apply(session["id"], proposal["id"])

    assert ai_chat.get_session(session["id"])["snapshot_version_id"] == applied["snapshot_version_id"]


def test_stream_staged_turn_emits_proposal_without_mutating(monkeypatch):
    resume = _make_resume()
    session = ai_chat.create_session(resume_id=resume["id"])
    calls = []

    def _answer(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            return {
                "tool_calls": [
                    {"id": "write", "name": "update_summary", "arguments": {"text": "流式建议正文"}}
                ]
            }
        return {"content": "请确认后再应用。", "tool_calls": []}

    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(llm, "chat_with_tools", _answer)
    events = list(ai_chat.stream_chat(session["id"], "改写总结", stage_writes=True))

    tool_event = next(event for event in events if event["event"] == "tool")
    done = next(event for event in events if event["event"] == "done")
    assert tool_event["tool"]["result"]["staged"] is True
    assert done["proposal"]["status"] == "pending"
    assert done["snapshot_version_id"] is None
    assert repository.get_resume(resume["id"])["profile"]["summary"] == "原简历正文"


def test_legacy_profile_only_session_context_is_redacted(monkeypatch):
    profile = {
        "basics": {
            "name": "Legacy Candidate",
            "headline": "Senior Backend Engineer",
            "email": "legacy@example.com",
            "phone": "13800001234",
        },
        "summary": "Built reliable services.",
    }
    session = ai_chat.create_session(profile=profile)
    prompt = ai_chat._system_prompt(ai_chat.get_session(session["id"], include_changes=False))
    assert "Legacy Candidate" not in prompt
    assert "legacy@example.com" not in prompt
    assert "13800001234" not in prompt

    stored = "Legacy Candidate\nSenior Backend Engineer\nlegacy@example.com\nBuilt reliable services."
    legacy = ai_chat.create_session()
    ai_chat.append_message(legacy["id"], "context", stored)
    legacy_prompt = ai_chat._system_prompt(ai_chat.get_session(legacy["id"], include_changes=False))
    assert "Legacy Candidate" not in legacy_prompt
    assert "Legacy Candidate" not in redact_legacy_model_text(stored)

    ai_chat.append_message(legacy["id"], "user", "Legacy Candidate 想优化简历")
    captured = []

    def _answer(messages, **kwargs):
        captured.append(messages)
        return {"content": "好的", "tool_calls": []}

    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(llm, "chat_with_tools", _answer)
    list(ai_chat.stream_chat(legacy["id"], "继续", stream_reply=False))
    assert all("Legacy Candidate" not in message["content"] for call in captured for message in call)

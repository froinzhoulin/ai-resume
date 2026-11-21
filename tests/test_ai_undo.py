"""AI 编辑安全网回归：自动快照、一键撤销、改动 diff。

对应行为：
1. 一轮对话里首次写操作成功后自动存「AI 修改前快照」，整轮共用一个；
2. 只读回合（get_resume_snapshot）不产生快照；
3. undo-ai-edit 恢复快照内容、落 ai_undo 事件，拒绝别的简历的快照；
4. ai-edit-diff 展示快照与当前内容的差异，撤销后差异为空。
"""
from __future__ import annotations

import asyncio

from app import llm as llm_mod
from app.routers import api as api_router
from app.schemas import empty_profile
from app.services import ai_chat, repository


def _profile() -> dict:
    p = empty_profile()
    p["basics"]["name"] = "快照测试"
    p["experiences"] = [
        {"company": "某公司", "title": "后端", "period": "2021-2024", "bullets": ["原始要点"]}
    ]
    return p


def _setup(monkeypatch, responses: list[dict]) -> tuple[int, str]:
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    seq = iter(responses)
    monkeypatch.setattr(llm_mod, "chat_with_tools", lambda messages, **kw: next(seq))
    rid = repository.create_resume("快照测试简历", _profile())["id"]
    sid = ai_chat.create_session(resume_id=rid, jd_text="后端岗位", profile=_profile())["id"]
    return rid, sid


def _cleanup(rid: int, sid: str) -> None:
    repository.delete_resume(rid)  # 级联删版本
    ai_chat.delete_session(sid)


def _snapshots(rid: int) -> list[dict]:
    return [v for v in repository.list_versions(rid) if v["name"].startswith("AI 修改前快照")]


def test_write_turn_creates_one_snapshot(monkeypatch):
    """两次写操作 → 一个快照，内容是改之前的；简历本体是改之后的。"""
    rid, sid = _setup(monkeypatch, [
        {"content": "", "tool_calls": [
            {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "改动一"}},
            {"id": "t2", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "改动二"}},
        ]},
        {"content": "改好了", "tool_calls": []},
    ])
    result = ai_chat.chat(sid, "帮我改要点")
    vid = result["snapshot_version_id"]
    assert vid, "有写操作的回合应产生快照"
    snap = repository.get_version(vid)
    assert snap["profile"]["experiences"][0]["bullets"][0] == "原始要点"
    assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"][0] == "改动二"
    assert len(_snapshots(rid)) == 1, "整轮共用一个快照，不是每次写都存"
    _cleanup(rid, sid)


def test_readonly_turn_no_snapshot(monkeypatch):
    """只读工具不触发快照。"""
    rid, sid = _setup(monkeypatch, [
        {"content": "", "tool_calls": [{"id": "t1", "name": "get_resume_snapshot", "arguments": {}}]},
        {"content": "看过了", "tool_calls": []},
    ])
    result = ai_chat.chat(sid, "看看我的简历")
    assert result["snapshot_version_id"] is None
    assert not _snapshots(rid)
    _cleanup(rid, sid)


def test_failed_write_no_snapshot(monkeypatch):
    """写操作失败（路径不存在）→ 不产生快照。"""
    rid, sid = _setup(monkeypatch, [
        {"content": "", "tool_calls": [
            {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.9.bullets.9", "text": "改不到"}},
        ]},
        {"content": "没改成", "tool_calls": []},
    ])
    result = ai_chat.chat(sid, "改一条不存在的要点")
    assert result["snapshot_version_id"] is None
    assert not _snapshots(rid)
    _cleanup(rid, sid)


def test_undo_restores_and_logs(monkeypatch):
    """撤销：内容回到快照、时间线有 ai_undo、撤销后 diff 为空。"""
    rid, sid = _setup(monkeypatch, [
        {"content": "", "tool_calls": [
            {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "AI 改后"}},
        ]},
        {"content": "完成", "tool_calls": []},
    ])
    vid = ai_chat.chat(sid, "改")["snapshot_version_id"]
    res = asyncio.run(api_router.undo_ai_edit(rid, api_router.UndoAiEditRequest(version_id=vid)))
    assert res["ok"]
    assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"][0] == "原始要点"
    assert any(e["kind"] == "ai_undo" for e in repository.timeline(resume_id=rid))
    diff = api_router.ai_edit_diff(rid, version_id=vid)
    assert diff["ok"] and diff["data"]["changed"] is False
    _cleanup(rid, sid)


def test_diff_shows_changes(monkeypatch):
    """撤销前：diff 非空且包含改后文本。"""
    rid, sid = _setup(monkeypatch, [
        {"content": "", "tool_calls": [
            {"id": "t1", "name": "update_bullet", "arguments": {"path": "experiences.0.bullets.0", "text": "AI 改后的要点"}},
        ]},
        {"content": "完成", "tool_calls": []},
    ])
    vid = ai_chat.chat(sid, "改")["snapshot_version_id"]
    diff = api_router.ai_edit_diff(rid, version_id=vid)
    assert diff["ok"] and diff["data"]["changed"] is True
    assert any("AI 改后的要点" in line for line in diff["data"]["diff"])
    _cleanup(rid, sid)


def test_undo_rejects_foreign_version():
    """别的简历的快照不能用来撤销这份简历。"""
    rid = repository.create_resume("甲简历", _profile())["id"]
    other = repository.create_resume("乙简历", empty_profile())["id"]
    foreign_vid = repository.create_version(other, name="乙的版本")["id"]
    res = asyncio.run(api_router.undo_ai_edit(rid, api_router.UndoAiEditRequest(version_id=foreign_vid)))
    assert res.status_code == 400
    missing = asyncio.run(api_router.undo_ai_edit(rid, api_router.UndoAiEditRequest(version_id=999999)))
    assert missing.status_code == 404
    repository.delete_resume(rid)
    repository.delete_resume(other)
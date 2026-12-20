"""Stage AI edits and apply or undo them against a specific resume revision."""
from __future__ import annotations

import difflib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from .. import db, tasks
from ..utils import jdumps, jloads, now_iso
from . import repository


@dataclass
class Draft:
    resume: dict[str, Any]
    profile: dict[str, Any] = field(init=False)
    versions: list[dict[str, Any]] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.profile = self.resume["profile"]

    @property
    def changed(self) -> bool:
        return self.profile != self.resume["profile"] or bool(self.versions)


def _diff(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    def lines(profile: dict[str, Any]) -> list[str]:
        return json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2).splitlines()

    return list(difflib.unified_diff(lines(before), lines(after), "当前简历", "建议修改", n=1, lineterm=""))


def _row(change_id: str, session_id: str | None = None):
    if session_id is None:
        row = db.query_one("SELECT * FROM ai_resume_changes WHERE id = ?", (change_id,))
    else:
        row = db.query_one(
            "SELECT * FROM ai_resume_changes WHERE id = ? AND session_id = ?", (change_id, session_id)
        )
    if row is None:
        raise KeyError("修改提案不存在")
    return row


def _public(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "resume_id": row["resume_id"],
        "base_revision": row["base_revision"],
        "status": row["state"],
        "diff": jloads(row["diff"], []),
        "versions": [v["name"] for v in jloads(row["version_requests"], [])],
        "snapshot_version_id": row["snapshot_version_id"],
    }


def session_changes(session_id: str) -> tuple[list[dict[str, Any]], int | None]:
    pending = db.query(
        "SELECT * FROM ai_resume_changes WHERE session_id = ? AND state = 'pending' ORDER BY created_at, rowid",
        (session_id,),
    )
    latest = db.query_one(
        "SELECT c.snapshot_version_id FROM ai_resume_changes c JOIN resumes r ON r.id = c.resume_id "
        "WHERE c.session_id = ? AND c.state = 'applied' AND c.applied_revision = r.revision "
        "AND c.snapshot_version_id IS NOT NULL ORDER BY c.rowid DESC LIMIT 1",
        (session_id,),
    )
    return [_public(row) for row in pending], latest["snapshot_version_id"] if latest else None


def finish(draft: Draft, *, session_id: str | None, stage: bool) -> dict[str, Any]:
    change_id = uuid.uuid4().hex
    with db.tx():
        db.execute(
            "INSERT INTO ai_resume_changes (id, session_id, resume_id, base_revision, proposed_profile,"
            " version_requests, diff, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                change_id,
                session_id,
                draft.resume["id"],
                draft.resume["revision"],
                jdumps(draft.profile),
                jdumps(draft.versions),
                jdumps(_diff(draft.resume["profile"], draft.profile)) if stage else "[]",
                now_iso(),
            ),
        )
        if stage:
            return _public(_row(change_id))
        result = _apply_row(_row(change_id), messages=draft.messages)
    if result["snapshot_version_id"]:
        _emit(result["resume_id"], "ai_edit")
    return result


def _apply_row(row, *, messages: list[str] | None = None) -> dict[str, Any]:
    if row["state"] == "applied":
        return _public(row)
    resume_id = int(row["resume_id"])
    current = repository.get_resume(resume_id)
    if row["state"] != "pending":
        raise repository.ResumeRevisionConflict(current["revision"], "这份提案已结束")
    if current["revision"] != row["base_revision"]:
        raise repository.ResumeRevisionConflict(current["revision"], "简历已更新，请基于最新版重新生成修改建议")

    previous_profile = current["profile"]
    candidate = jloads(row["proposed_profile"], {})
    snapshot_id = None
    if candidate != previous_profile:
        snapshot = repository.create_version(
            resume_id,
            name=f"AI 修改前快照 · {now_iso()[5:16].replace('T', ' ')}",
            profile=previous_profile,
            lang=current["lang"],
            note="智能体修改前自动保存，可用于一键撤销",
        )
        snapshot_id = snapshot["id"]
        current = repository.update_resume(
            resume_id, {"profile": candidate}, expected_revision=row["base_revision"]
        )
        repository.log_event(
            resume_id=resume_id,
            version_id=snapshot_id,
            kind="ai_edit",
            message="；".join(messages or [])[:200] or "确认应用 AI 修改提案",
            payload={"change_id": row["id"], "base_revision": row["base_revision"], "revision": current["revision"]},
        )

    version_ids = [
        repository.create_version(resume_id, lang=current["lang"], **version)["id"]
        for version in jloads(row["version_requests"], [])
    ]
    public = _public(row)
    db.execute(
        "UPDATE ai_resume_changes SET state = 'applied', snapshot_version_id = ?, applied_revision = ?,"
        " previous_profile = ?, proposed_profile = '', version_requests = '[]', diff = '[]' WHERE id = ?",
        (snapshot_id, current["revision"], jdumps(previous_profile) if snapshot_id else "", row["id"]),
    )
    return {**public, "status": "applied", "snapshot_version_id": snapshot_id, "version_ids": version_ids}


def apply(session_id: str, change_id: str) -> dict[str, Any]:
    with db.tx():
        row = _row(change_id, session_id)
        was_pending = row["state"] == "pending"
        result = _apply_row(row)
    if was_pending and result["snapshot_version_id"]:
        _emit(result["resume_id"], "ai_edit")
    return result


def discard(session_id: str, change_id: str) -> dict[str, Any]:
    with db.tx():
        row = _row(change_id, session_id)
        if row["state"] not in ("pending", "discarded"):
            current = repository.get_resume(row["resume_id"])
            raise repository.ResumeRevisionConflict(current["revision"], "这份提案已结束")
        db.execute(
            "UPDATE ai_resume_changes SET state = 'discarded', proposed_profile = '', version_requests = '[]',"
            " diff = '[]' WHERE id = ?",
            (change_id,),
        )
        return _public(_row(change_id))


def undo(resume_id: int, snapshot_id: int) -> dict[str, Any]:
    with db.tx():
        snapshot = repository.get_version(snapshot_id, with_profile=False)
        if snapshot["resume_id"] != resume_id:
            raise ValueError("该快照不属于这份简历")
        current = repository.get_resume(resume_id)
        row = db.query_one("SELECT * FROM ai_resume_changes WHERE snapshot_version_id = ?", (snapshot_id,))
        if row is None:
            raise repository.ResumeRevisionConflict(current["revision"], "此旧快照缺少修订记录，请从历史版本手动恢复")
        if row["state"] != "applied" or row["applied_revision"] != current["revision"]:
            raise repository.ResumeRevisionConflict(current["revision"], "此后简历已有改动，请核对差异并手动恢复所需内容")
        updated = repository.update_resume(
            resume_id, {"profile": jloads(row["previous_profile"], {})}, expected_revision=current["revision"]
        )
        repository.log_event(
            resume_id=resume_id, version_id=snapshot_id, kind="ai_undo",
            message=f"撤销 AI 修改，恢复到「{snapshot['name']}」", payload={"change_id": row["id"]},
        )
        db.execute("UPDATE ai_resume_changes SET state = 'undone', previous_profile = '' WHERE id = ?", (row["id"],))
    _emit(resume_id, "ai_undo")
    return updated


def _emit(resume_id: int, source: str) -> None:
    tasks.emit({"type": "resume_updated", "resume_id": resume_id, "source": source})

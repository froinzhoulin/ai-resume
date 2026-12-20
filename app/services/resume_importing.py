"""Commit a repeated resume import at most once, including after a restart."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .. import db
from ..utils import jdumps, norm_space
from . import repository


def fingerprint(source: str | Path, *, title: str, use_llm: bool) -> str:
    if isinstance(source, Path):
        with source.open("rb") as handle:
            content = hashlib.file_digest(handle, "sha256").hexdigest()
        kind = source.suffix.lower()
    else:
        content = hashlib.sha256(source.encode("utf-8")).hexdigest()
        kind = "pasted-text"
    payload = jdumps([kind, content, norm_space(title), use_llm])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def save(
    receipt: str, parsed: dict[str, Any], *, title: str, source: str
) -> tuple[dict[str, Any], bool]:
    with db.tx():
        row = db.query_one("SELECT resume_id FROM resume_import_receipts WHERE fingerprint = ?", (receipt,))
        if row:
            return repository.get_resume(row["resume_id"]), True
        profile = parsed["profile"]
        item = repository.create_resume(
            title or f"{profile['basics'].get('name') or '导入'}的简历", profile,
            lang="zh", tags=["导入"],
        )
        db.insert("resume_import_receipts", {"fingerprint": receipt, "resume_id": item["id"]})
        repository.log_event(
            resume_id=item["id"], kind="import", message=f"从 {source} 导入简历（置信度 {parsed['confidence']}%）"
        )
        return item, False

"""5.4 备份 ZIP 与全量 JSON 导出。"""
from __future__ import annotations

import json
import zipfile

from app import config
from app.seed import BACKEND_RESUME
from app.services import repository


def test_backup_zip_contains_db_and_meta():
    repository.create_resume("pytest-备份前建一份", BACKEND_RESUME)
    backup = repository.backup()
    assert backup["size"] > 1000
    path = config.BACKUP_DIR / backup["filename"]
    assert path.exists()
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        assert "app.db" in names and "meta.json" in names
        meta = json.loads(zf.read("meta.json").decode("utf-8"))
    assert meta["version"] == 1
    assert meta["counts"]["resumes"] >= 1


def test_backup_list_and_export_all():
    repository.backup()
    listed = repository.backup_list()
    assert listed and listed[0]["filename"].endswith(".zip")
    payload = repository.export_all()
    assert payload["size"] > 500
    data = json.loads((config.BACKUP_DIR / payload["filename"]).read_text(encoding="utf-8"))
    assert {"resumes", "jobs", "applications", "timeline"} <= set(data)
    assert any(r["title"].startswith("pytest-") for r in data["resumes"])

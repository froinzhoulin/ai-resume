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


def test_backup_removes_all_api_keys_from_config():
    original = config.load_config()
    try:
        config.update_config(
            {
                "access_token": "top-secret-access-token",
                "llm": {"api_key": "sk-llm-secret"},
                "embedding": {"api_key": "sk-embedding-secret"},
                "nested": {"api_key": "must-not-leak"},
            }
        )
        backup = repository.backup()
        path = config.BACKUP_DIR / backup["filename"]
        with zipfile.ZipFile(path) as zf:
            cfg = json.loads(zf.read("config.json").decode("utf-8"))
            serialized = zf.read("config.json").decode("utf-8")
        assert cfg["access_token"] == ""
        assert cfg["llm"]["api_key"] == ""
        assert cfg["embedding"]["api_key"] == ""
        assert cfg["nested"]["api_key"] == ""
        assert cfg["api_keys_omitted"]
        assert "top-secret-access-token" not in serialized
        assert "sk-llm-secret" not in serialized
        assert "sk-embedding-secret" not in serialized
        assert "must-not-leak" not in serialized
    finally:
        config.save_config(original)


def test_backup_list_and_export_all():
    repository.backup()
    listed = repository.backup_list()
    assert listed and listed[0]["filename"].endswith(".zip")
    payload = repository.export_all()
    assert payload["size"] > 500
    data = json.loads((config.BACKUP_DIR / payload["filename"]).read_text(encoding="utf-8"))
    assert {"resumes", "versions", "jobs", "applications", "timeline"} <= set(data)
    assert any(r["title"].startswith("pytest-") for r in data["resumes"])
    assert data["versions"] and data["versions"][0]["profile"]


def test_export_all_does_not_truncate_at_page_boundary(monkeypatch):
    resumes = [{"id": i} for i in range(1001)]
    applications = [{"id": i} for i in range(2001)]
    events = [{"id": i} for i in range(2001)]

    def page(items):
        return lambda *, limit, offset, **kwargs: items[offset : offset + limit]

    monkeypatch.setattr(repository, "list_resumes", page(resumes))
    monkeypatch.setattr(repository, "list_applications", page(applications))
    monkeypatch.setattr(repository, "timeline", page(events))
    monkeypatch.setattr(repository.db, "query", lambda *_args: [])

    result = repository.export_all()
    data = json.loads((config.BACKUP_DIR / result["filename"]).read_text(encoding="utf-8"))
    assert len(data["resumes"]) == 1001
    assert len(data["applications"]) == 2001
    assert len(data["timeline"]) == 2001


def test_export_all_reads_inside_one_snapshot(monkeypatch):
    original_query = repository.db.query
    observed = []

    def query(sql, params=()):
        observed.append(repository.db.get_conn().in_transaction)
        return original_query(sql, params)

    monkeypatch.setattr(repository.db, "query", query)
    repository.export_all()
    assert observed and all(observed)
    assert not repository.db.get_conn().in_transaction

"""5.4 备份 ZIP 与全量 JSON 导出。"""
from __future__ import annotations

import io
import json
import shutil
import sqlite3
import zipfile
from contextlib import closing
from uuid import uuid4

import pytest

from app import config, db
from app.seed import BACKEND_RESUME
from app.services import ai_changes, backup_service, matching, repository


@pytest.fixture
def isolated_backup_db(monkeypatch):
    workspace = config.DATA_DIR.parent / f"backup-test-{uuid4().hex}"
    workspace.mkdir()
    monkeypatch.setattr(config, "DB_PATH", workspace / "app.db")
    monkeypatch.setattr(config, "BACKUP_DIR", workspace)
    monkeypatch.setattr(config, "CONFIG_PATH", workspace / "config.json")
    try:
        with closing(db.connect()) as conn, db.using_connection(conn):
            db.init_db()
            yield workspace
    finally:
        shutil.rmtree(workspace)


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


def test_backup_recreates_missing_backup_directory(isolated_backup_db, monkeypatch):
    missing_dir = isolated_backup_db / "nested" / "backups"
    monkeypatch.setattr(config, "BACKUP_DIR", missing_dir)

    backup = repository.backup()

    assert (missing_dir / backup["filename"]).is_file()


def test_backup_removes_all_api_keys_from_config():
    original = config.load_config()
    try:
        config.update_config(
            {
                "access_token": "top-secret-access-token",
                "llm": {"api_key": "sk-llm-secret"},
                "embedding": {"api_key": "sk-embedding-secret"},
                "nested": {
                    "api_key": "must-not-leak",
                    "client_secret": "nested-secret-must-not-leak",
                    "password": "password-must-not-leak",
                },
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
        assert cfg["nested"]["client_secret"] == ""
        assert cfg["nested"]["password"] == ""
        assert cfg["api_keys_omitted"]
        assert "top-secret-access-token" not in serialized
        assert "sk-llm-secret" not in serialized
        assert "sk-embedding-secret" not in serialized
        assert "must-not-leak" not in serialized
        assert "nested-secret-must-not-leak" not in serialized
        assert "password-must-not-leak" not in serialized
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


def test_zip_rejects_merge_and_rolls_back_failed_copy(isolated_backup_db, monkeypatch):
    original = repository.create_resume("备份内简历", BACKEND_RESUME)
    db.insert("resume_import_receipts", {"fingerprint": "test-receipt", "resume_id": original["id"]})
    snapshot = repository.backup()["filename"]
    later = repository.create_resume("备份后简历", BACKEND_RESUME)
    with pytest.raises(ValueError, match="ZIP 只支持覆盖恢复"):
        repository.restore_backup(filename=snapshot, mode="merge")
    assert not list(isolated_backup_db.glob("pre-restore-*"))

    replace_database = backup_service._replace_database

    def fail_after_copy(live, revision_offset):
        replace_database(live, revision_offset)
        raise RuntimeError("injected failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(backup_service, "_replace_database", fail_after_copy)
        with pytest.raises(RuntimeError, match="before commit"):
            repository.restore_backup(filename=snapshot)
    assert repository.get_resume(later["id"])["title"] == "备份后简历"
    assert not list(isolated_backup_db.glob("pre-restore-*"))

    restored = repository.restore_backup(filename=snapshot)
    assert restored["counts"]["resumes"] == 1
    assert repository.get_resume(original["id"])["title"] == "备份内简历"
    assert db.query_one("SELECT resume_id FROM resume_import_receipts WHERE fingerprint = 'test-receipt'")[0] == original["id"]
    checkpoint = isolated_backup_db / restored["safety_backup"]
    with zipfile.ZipFile(checkpoint) as archive:
        assert json.loads(archive.read("meta.json"))["counts"]["resumes"] == 2


def test_zip_restore_invalidates_stale_edits_and_preserves_ai_revision_links(isolated_backup_db):
    resume = repository.create_resume("历史草稿", BACKEND_RESUME)
    resume_id = resume["id"]
    applied_draft = ai_changes.Draft(repository.get_resume(resume_id))
    applied_draft.profile = {**applied_draft.profile, "summary": "已确认的 AI 修改"}
    applied = ai_changes.finish(applied_draft, session_id=None, stage=False)
    archived = repository.get_resume(resume_id)
    pending_draft = ai_changes.Draft(archived)
    pending_draft.profile = {**pending_draft.profile, "summary": "待确认的 AI 修改"}
    pending = ai_changes.finish(pending_draft, session_id=None, stage=True)
    app_record = repository.create_application({"company": "示例", "role": "工程师", "resume_id": resume_id})
    evidence = {"material": {"resume_id": resume_id, "revision": archived["revision"]}}
    db.update("applications", app_record["id"], {"submission_snapshot": json.dumps(evidence)})
    snapshot = repository.backup()["filename"]

    previous = repository.update_resume(resume_id, {"profile": {"summary": "恢复前的编辑"}})
    another = repository.create_resume("修订号更高的独立简历", BACKEND_RESUME)
    db.update("resumes", another["id"], {"revision": 20})
    repository.restore_backup(filename=snapshot)

    restored = repository.get_resume(resume_id)
    assert restored["profile"]["summary"] == "已确认的 AI 修改"
    assert restored["revision"] > 20
    with pytest.raises(repository.ResumeRevisionConflict):
        repository.update_resume(resume_id, {"profile": {}}, expected_revision=previous["revision"])
    changes = {row["id"]: row for row in db.query("SELECT * FROM ai_resume_changes")}
    assert changes[applied["id"]]["applied_revision"] == restored["revision"]
    assert changes[applied["id"]]["base_revision"] == restored["revision"] - 1
    assert changes[pending["id"]]["base_revision"] == restored["revision"]
    assert changes[pending["id"]]["applied_revision"] is None
    assert repository.get_application(app_record["id"])["submission_snapshot"] == evidence
    undone = ai_changes.undo(resume_id, applied["snapshot_version_id"])
    assert undone["profile"] == applied_draft.resume["profile"]


def test_zip_rejects_revision_overflow_before_writing_a_checkpoint(isolated_backup_db):
    resume = repository.create_resume("修订上限", BACKEND_RESUME)
    db.update("resumes", resume["id"], {"revision": backup_service.MAX_SAFE_REVISION - 1})
    snapshot = repository.backup()["filename"]
    db.update("resumes", resume["id"], {"revision": 4})
    with pytest.raises(ValueError, match="修订号超出可用范围"):
        repository.restore_backup(filename=snapshot)
    assert repository.get_resume(resume["id"])["revision"] == 4
    assert not db.get_conn().in_transaction
    assert not list(isolated_backup_db.glob("pre-restore-*"))


def test_restore_transaction_rolls_back_if_deferred_constraints_fail(isolated_backup_db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"), db.tx() as conn:
        conn.execute("PRAGMA defer_foreign_keys=ON")
        db.insert("resume_import_receipts", {"fingerprint": "missing-resume", "resume_id": 123})
    assert not db.get_conn().in_transaction
    assert not db.query("SELECT * FROM resume_import_receipts")


def test_zip_publish_failure_does_not_leave_a_visible_backup(isolated_backup_db, monkeypatch):
    def fail_write(*_args, **_kwargs):
        raise OSError("injected ZIP write failure")

    monkeypatch.setattr(zipfile.ZipFile, "writestr", fail_write)
    with pytest.raises(OSError, match="ZIP write failure"):
        repository.backup()
    assert not list(isolated_backup_db.glob("*.zip"))
    assert not list(isolated_backup_db.glob("*.part"))


def test_zip_config_failure_reports_committed_database_restore(isolated_backup_db, monkeypatch):
    config.update_config({"render": {"page_size": "Letter"}})
    repository.create_resume("备份内简历", BACKEND_RESUME)
    snapshot = repository.backup()["filename"]
    repository.create_resume("备份后简历", BACKEND_RESUME)

    def fail_config(*_args):
        raise OSError("injected configuration write failure")

    monkeypatch.setattr(config, "save_config", fail_config)
    outcome = repository.restore_backup(filename=snapshot)
    assert outcome["counts"]["resumes"] == 1
    assert outcome["warnings"] == ["数据库已恢复，本机配置未能写入"]
    assert config.load_config()["render"]["page_size"] == "Letter"


def test_zip_preserves_endpoint_bound_credentials(isolated_backup_db):
    config.update_config({"llm": {"base_url": "https://archived.example.invalid/v1"}})
    snapshot = repository.backup()["filename"]
    config.update_config({"llm": {"base_url": "https://current.example.invalid/v1", "api_key": "current-test-key"}})

    outcome = repository.restore_backup(filename=snapshot)
    live_config = config.load_config()
    assert outcome["warnings"]
    assert live_config["llm"]["base_url"] == "https://current.example.invalid/v1"
    assert live_config["llm"]["api_key"] == "current-test-key"


def test_json_roundtrip_restores_submitted_material_and_timeline(isolated_backup_db):
    resume = repository.create_resume("业务恢复简历", BACKEND_RESUME)
    version = repository.list_versions(resume["id"])[0]
    job = matching.upsert_job({"company": "例子公司", "title": "工程师", "raw_text": "Python"})
    application = repository.create_application({
        "company": "例子公司",
        "role": "工程师",
        "resume_id": resume["id"],
        "version_id": version["id"],
        "jd_id": job["id"],
        "status": "applied",
    })
    snapshot = {"material": {"resume_id": resume["id"], "version_id": version["id"]}, "jd_snapshot": "历史 JD"}
    db.update("applications", application["id"], {
        "created_at": "2020-01-02T03:04:05", "updated_at": "2021-02-03T04:05:06",
        "auto_match": 1, "submission_snapshot": json.dumps(snapshot),
    })
    note_id = repository.log_event(
        application_id=application["id"], resume_id=resume["id"], version_id=version["id"],
        kind="note", message="已跟进", payload={"via": "邮件"},
    )
    db.update("timeline_events", note_id, {"created_at": "2022-05-06T07:08:09"})
    first = repository.export_all()["filename"]
    second = repository.export_all()["filename"]

    restored = repository.restore_backup(filename=first)
    assert restored["counts"] == {"resumes": 1, "versions": 1, "jobs": 1, "applications": 1}
    new_application = repository.list_applications()[0]
    assert new_application["id"] != application["id"]
    assert new_application["created_at"] == "2020-01-02T03:04:05"
    assert new_application["updated_at"] == "2021-02-03T04:05:06"
    assert new_application["submission_snapshot"] == snapshot
    assert new_application["auto_match"] is True
    assert matching.get_job(new_application["jd_id"])["created_at"] == job["created_at"]
    events = repository.timeline(application_id=new_application["id"])
    note, create = events
    assert create["kind"] == "create"
    assert note["message"] == "已跟进"
    assert note["payload"] == {"via": "邮件"}
    assert note["created_at"] == "2022-05-06T07:08:09"
    assert note["resume_id"] == new_application["resume_id"] != resume["id"]
    assert note["version_id"] == new_application["version_id"] != version["id"]
    assert not db.query("PRAGMA foreign_key_check")

    replayed = repository.restore_backup(filename=second, mode="merge")
    assert replayed["already_imported"] is True
    assert replayed["counts"] == restored["counts"]
    assert "safety_backup" not in replayed
    assert not list(isolated_backup_db.glob("*.part"))


def test_json_merge_remaps_embedded_evidence_references(isolated_backup_db):
    resume = repository.create_resume("证据映射来源", BACKEND_RESUME)
    version = repository.create_version(resume["id"], name="证据版本", profile=BACKEND_RESUME)
    job = matching.upsert_job({"company": "证据映射公司", "title": "后端工程师", "raw_text": "Python FastAPI"})
    application = repository.create_application({
        "company": "证据映射公司",
        "role": "后端工程师",
        "resume_id": resume["id"],
        "version_id": version["id"],
        "jd_id": job["id"],
        "auto_match": True,
    })
    application = repository.update_application(application["id"], {"status": "applied"})
    assert application["match_detail"]["source"]["resume_id"] == resume["id"]
    exported = repository.export_all()["filename"]

    # 删除岗位后，新导入岗位会得到新编号；简历和版本仍保留旧编号作冲突诱饵。
    matching.delete_job(job["id"])
    merged = repository.restore_backup(filename=exported, mode="merge")
    assert not merged["already_imported"]
    restored = next(row for row in repository.list_applications() if row["id"] != application["id"])

    assert restored["resume_id"] != resume["id"]
    assert restored["version_id"] != version["id"]
    assert restored["jd_id"] is not None and restored["jd_id"] != job["id"]
    snapshot = restored["submission_snapshot"]
    assert snapshot["resume"]["resume_id"] == restored["resume_id"]
    assert snapshot["resume"]["version_id"] == restored["version_id"]
    assert snapshot["jd_id"] == restored["jd_id"]
    assert snapshot["match"]["source"]["resume_id"] == restored["resume_id"]
    assert snapshot["match"]["source"]["version_id"] == restored["version_id"]
    assert restored["match_detail"]["source"]["resume_id"] == restored["resume_id"]
    assert restored["match_detail"]["source"]["version_id"] == restored["version_id"]

    old = repository.get_application(application["id"])
    assert old["submission_snapshot"]["resume"]["resume_id"] == resume["id"]
    assert old["submission_snapshot"]["resume"]["version_id"] == version["id"]


def test_json_restore_null_maps_deleted_historical_evidence(isolated_backup_db):
    resume = repository.create_resume("已删除历史简历", BACKEND_RESUME)
    version = repository.create_version(resume["id"], name="历史版本", profile=BACKEND_RESUME)
    job = matching.upsert_job({"company": "历史公司", "title": "历史岗位", "raw_text": "历史 JD 内容"})
    application = repository.create_application({
        "company": "历史公司",
        "role": "历史岗位",
        "resume_id": resume["id"],
        "version_id": version["id"],
        "jd_id": job["id"],
        "auto_match": True,
    })
    application = repository.update_application(application["id"], {"status": "applied"})
    original_profile = application["submission_snapshot"]["resume"]["profile"]
    original_jd = application["submission_snapshot"]["jd_text"]

    repository.delete_resume(resume["id"])
    matching.delete_job(job["id"])
    exported = repository.export_all()["filename"]
    restored = repository.restore_backup(filename=exported, mode="merge")
    assert not restored["already_imported"]
    imported = next(row for row in repository.list_applications() if row["id"] != application["id"])

    snapshot = imported["submission_snapshot"]
    assert snapshot["resume"]["profile"] == original_profile
    assert snapshot["jd_text"] == original_jd
    assert snapshot["resume"]["resume_id"] is None
    assert snapshot["resume"]["version_id"] is None
    assert snapshot["jd_id"] is None
    assert snapshot["match"]["source"]["resume_id"] is None
    assert snapshot["match"]["source"]["version_id"] is None
    assert imported["match_detail"]["source"]["resume_id"] is None
    assert imported["match_detail"]["source"]["version_id"] is None


def test_json_restore_failure_rolls_back_and_removes_checkpoint(isolated_backup_db, monkeypatch):
    repository.create_resume("JSON 失败回滚", BACKEND_RESUME)
    repository.create_application({"company": "JSON 失败公司", "role": "工程师"})
    exported = repository.export_all()["filename"]
    before = backup_service._counts_summary()

    def fail_import(*_args, **_kwargs):
        raise RuntimeError("injected JSON import failure")

    monkeypatch.setattr(backup_service, "_import_application", fail_import)
    with pytest.raises(RuntimeError, match="injected JSON import failure"):
        repository.restore_backup(filename=exported, mode="merge")
    assert backup_service._counts_summary() == before
    assert not db.query("SELECT * FROM backup_json_imports")
    assert not list(isolated_backup_db.glob("pre-restore-*"))


def test_zip_restore_rejects_traversal_and_oversized_metadata(isolated_backup_db):
    repository.create_resume("ZIP 安全边界", BACKEND_RESUME)
    snapshot = isolated_backup_db / repository.backup()["filename"]
    with zipfile.ZipFile(snapshot) as archive:
        db_bytes = archive.read("app.db")

    traversal = io.BytesIO()
    with zipfile.ZipFile(traversal, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("app.db", db_bytes)
        archive.writestr("../outside.txt", "blocked")
    with pytest.raises(ValueError, match="非法路径"):
        repository.restore_backup(raw_bytes=traversal.getvalue(), source_name="traversal.zip")
    assert not list(isolated_backup_db.glob(".restore-*"))

    oversized = io.BytesIO()
    with zipfile.ZipFile(oversized, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("app.db", db_bytes)
        archive.writestr("config.json", json.dumps({"extra": "x" * (backup_service.MAX_ZIP_METADATA_BYTES + 1)}))
    with pytest.raises(ValueError, match="超过大小上限"):
        repository.restore_backup(raw_bytes=oversized.getvalue(), source_name="oversized.zip")
    assert not list(isolated_backup_db.glob(".restore-*"))

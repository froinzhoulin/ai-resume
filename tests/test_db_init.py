"""5.1 数据库初始化与 FTS5 可用性。"""
from __future__ import annotations

from app import config, db

CORE_TABLES = {
    "resumes",
    "versions",
    "job_descriptions",
    "applications",
    "timeline_events",
    "tasks",
    "llm_calls",
}


def test_db_file_created_under_data_dir():
    db.init_db()
    assert config.DB_PATH.exists()
    assert config.DB_PATH.parent == config.DATA_DIR


def test_fts5_virtual_table_available():
    db.init_db()
    assert db.has_fts() is True


def test_core_tables_exist():
    db.init_db()
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert CORE_TABLES <= names


def test_init_db_is_idempotent():
    db.init_db()
    db.init_db()  # 重复初始化不应抛异常
    row = db.query_one("SELECT COUNT(*) AS c FROM resumes")
    assert row is not None and row["c"] >= 0

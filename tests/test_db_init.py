"""5.1 数据库初始化与 FTS5 可用性。"""
from __future__ import annotations

import sqlite3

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


def test_init_db_migrates_legacy_timeline_foreign_keys_and_revision():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE resumes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT '未命名简历',
            owner_name TEXT,
            lang TEXT NOT NULL DEFAULT 'zh',
            profile TEXT NOT NULL DEFAULT '{}',
            tags TEXT NOT NULL DEFAULT '[]',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resume_id INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            template TEXT NOT NULL DEFAULT 'cn_pro',
            lang TEXT NOT NULL DEFAULT 'zh',
            profile TEXT NOT NULL DEFAULT '{}',
            note TEXT NOT NULL DEFAULT '',
            jd_id INTEGER,
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            channel TEXT NOT NULL DEFAULT 'manual',
            status TEXT NOT NULL DEFAULT 'todo',
            city TEXT NOT NULL DEFAULT '',
            salary TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            resume_id INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
            version_id INTEGER REFERENCES versions(id) ON DELETE SET NULL,
            jd_id INTEGER,
            match_score REAL,
            jd_snapshot TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            applied_at TEXT,
            next_action TEXT NOT NULL DEFAULT '',
            next_action_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE timeline_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER REFERENCES applications(id) ON DELETE CASCADE,
            resume_id INTEGER REFERENCES resumes(id) ON DELETE CASCADE,
            version_id INTEGER REFERENCES versions(id) ON DELETE CASCADE,
            kind TEXT NOT NULL DEFAULT 'note',
            from_status TEXT,
            to_status TEXT,
            message TEXT NOT NULL DEFAULT '',
            payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_timeline_app ON timeline_events(application_id, created_at DESC);
        CREATE INDEX idx_timeline_resume ON timeline_events(resume_id, id DESC);
        CREATE INDEX idx_timeline_created ON timeline_events(created_at DESC);
        CREATE INDEX idx_timeline_kind ON timeline_events(kind);
        INSERT INTO resumes (title, created_at, updated_at) VALUES ('旧简历', '2025-01-01', '2025-01-01');
        INSERT INTO versions (resume_id, name, created_at, updated_at) VALUES (1, '旧版本', '2025-01-01', '2025-01-01');
        INSERT INTO applications (company, role, resume_id, version_id, created_at, updated_at)
            VALUES ('旧公司', '旧岗位', 1, 1, '2025-01-01', '2025-01-01');
        INSERT INTO timeline_events (application_id, resume_id, version_id, created_at)
            VALUES (1, 1, 1, '2025-01-01');
    """)
    try:
        with db.using_connection(conn):
            db.init_db()
            assert db.query_one("SELECT revision FROM resumes WHERE id = 1")["revision"] == 1
            foreign_keys = {row["from"]: row["on_delete"] for row in db.query("PRAGMA foreign_key_list(timeline_events)")}
            assert foreign_keys["resume_id"] == "SET NULL"
            assert foreign_keys["version_id"] == "SET NULL"
            indexes = {row["name"] for row in db.query("PRAGMA index_list(timeline_events)")}
            assert {
                "idx_timeline_app",
                "idx_timeline_resume",
                "idx_timeline_created",
                "idx_timeline_kind",
            } <= indexes
            db.execute("DELETE FROM resumes WHERE id = 1")
            event = db.query_one("SELECT resume_id, version_id FROM timeline_events WHERE id = 1")
            assert event["resume_id"] is None
            assert event["version_id"] is None
            db.init_db()
    finally:
        conn.close()

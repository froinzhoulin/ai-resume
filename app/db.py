"""SQLite 连接管理与建表（5.1 本地数据库 / 3.5 FTS5 全文检索）。"""
from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from . import config

_local = threading.local()

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- 1.1 结构化简历主表（profile 存 JSON，本地不上云）
CREATE TABLE IF NOT EXISTS resumes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL DEFAULT '未命名简历',
    owner_name  TEXT,
    lang        TEXT    NOT NULL DEFAULT 'zh',
    profile     TEXT    NOT NULL DEFAULT '{}',
    tags        TEXT    NOT NULL DEFAULT '[]',
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);

-- 3.1 多版本存储与命名；3.2 版本与投递记录关联
CREATE TABLE IF NOT EXISTS versions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resume_id   INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    name        TEXT    NOT NULL,
    template    TEXT    NOT NULL DEFAULT 'cn_pro',
    lang        TEXT    NOT NULL DEFAULT 'zh',
    profile     TEXT    NOT NULL DEFAULT '{}',
    note        TEXT    NOT NULL DEFAULT '',
    jd_id       INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
    is_default  INTEGER NOT NULL DEFAULT 0,
    source_hash TEXT    NOT NULL DEFAULT '',
    custom_style TEXT   NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_versions_resume ON versions(resume_id, created_at DESC);

-- 4.2 岗位去重与归一化（fingerprint 唯一）
CREATE TABLE IF NOT EXISTS job_descriptions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    company      TEXT    NOT NULL DEFAULT '',
    title        TEXT    NOT NULL DEFAULT '',
    city         TEXT    NOT NULL DEFAULT '',
    salary       TEXT    NOT NULL DEFAULT '',
    source       TEXT    NOT NULL DEFAULT 'manual',
    url          TEXT    NOT NULL DEFAULT '',
    raw_text     TEXT    NOT NULL DEFAULT '',
    keywords     TEXT    NOT NULL DEFAULT '[]',
    fingerprint  TEXT    NOT NULL UNIQUE,
    created_at   TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL
);

-- 3.3 投递状态看板：todo/applied/read/interview/offer/rejected
CREATE TABLE IF NOT EXISTS applications (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    company       TEXT    NOT NULL DEFAULT '',
    role          TEXT    NOT NULL DEFAULT '',
    channel       TEXT    NOT NULL DEFAULT 'manual',
    status        TEXT    NOT NULL DEFAULT 'todo',
    city          TEXT    NOT NULL DEFAULT '',
    salary        TEXT    NOT NULL DEFAULT '',
    url           TEXT    NOT NULL DEFAULT '',
    resume_id     INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
    version_id    INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    jd_id         INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
    match_score   REAL,
    match_detail  TEXT    NOT NULL DEFAULT '{}',
    jd_snapshot   TEXT    NOT NULL DEFAULT '',
    contact       TEXT    NOT NULL DEFAULT '',
    note          TEXT    NOT NULL DEFAULT '',
    applied_at    TEXT,
    next_action   TEXT    NOT NULL DEFAULT '',
    next_action_at TEXT,
    sort_order    REAL    NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status, sort_order);

-- 3.4 时间线 / 操作日志
CREATE TABLE IF NOT EXISTS timeline_events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER REFERENCES applications(id) ON DELETE CASCADE,
    resume_id      INTEGER REFERENCES resumes(id) ON DELETE CASCADE,
    version_id     INTEGER REFERENCES versions(id) ON DELETE CASCADE,
    kind           TEXT    NOT NULL DEFAULT 'note',
    from_status    TEXT,
    to_status      TEXT,
    message        TEXT    NOT NULL DEFAULT '',
    payload        TEXT    NOT NULL DEFAULT '{}',
    created_at     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_timeline_app ON timeline_events(application_id, created_at DESC);

-- 5.2 任务队列（持久化进度；实时推送走 WebSocket）
CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    kind        TEXT    NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'queued',
    progress    REAL    NOT NULL DEFAULT 0,
    message     TEXT    NOT NULL DEFAULT '',
    result      TEXT    NOT NULL DEFAULT '{}',
    error       TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC);

-- 2.4 Embedding 持久缓存：密钥只以不可逆摘要参与隔离，不写入数据库。
CREATE TABLE IF NOT EXISTS embedding_cache (
    cache_key   TEXT PRIMARY KEY,
    provider    TEXT    NOT NULL,
    model       TEXT    NOT NULL,
    text_hash   TEXT    NOT NULL,
    vector      TEXT    NOT NULL,
    created_at  TEXT    NOT NULL,
    accessed_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_embedding_cache_accessed ON embedding_cache(accessed_at);

-- LLM 调用审计（便于排查"规则 vs LLM"来源）
CREATE TABLE IF NOT EXISTS llm_calls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scene       TEXT    NOT NULL,
    model       TEXT    NOT NULL DEFAULT '',
    ok          INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    error       TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);

-- AI 对话智能体：会话（一次分析 + 多轮追问）与消息（保留上下文）
CREATE TABLE IF NOT EXISTS ai_sessions (
    id         TEXT    PRIMARY KEY,
    resume_id  INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
    version_id INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    job_id     INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
    job_title  TEXT    NOT NULL DEFAULT '',
    jd_text    TEXT    NOT NULL DEFAULT '',
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_sessions_updated ON ai_sessions(updated_at DESC);

CREATE TABLE IF NOT EXISTS ai_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT    NOT NULL REFERENCES ai_sessions(id) ON DELETE CASCADE,
    role       TEXT    NOT NULL,
    content    TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_messages_session ON ai_messages(session_id, id);
"""

# 3.5 全文检索：覆盖简历正文 + 版本快照，unindexed 列用于定位。
# 中文用 trigram 分词器：unicode61 会把中文拆成单字，导致「分库分表」查不到；
# trigram 支持任意子串匹配（中文需 >= 3 字，更短的查询走 LIKE 兜底，见 repository.search）。
FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
    entity   UNINDEXED,
    ref_id   UNINDEXED,
    title,
    body,
    tokenize = 'trigram'
);
"""

FTS_LEGACY_SCHEMA = "CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(entity UNINDEXED, ref_id UNINDEXED, title, body, tokenize='unicode61')"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def get_conn() -> sqlite3.Connection:
    """每线程一个连接（FastAPI 线程池 + asyncio.to_thread 复用）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = connect()
        _local.conn = conn
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """显式事务：多语句写入要么全成、要么全不成。

    可重入——嵌套调用只有最外层真正 BEGIN/COMMIT，否则
    `create_resume` → `create_version` 这类调用链会因重复 BEGIN 抛
    "cannot start a transaction within a transaction"。内层异常冒泡到外层时，
    整个事务一并回滚，不会留下"半更新"状态。
    """
    conn = get_conn()
    depth = getattr(_local, "tx_depth", 0)
    if depth == 0:
        conn.execute("BEGIN IMMEDIATE")
    _local.tx_depth = depth + 1
    try:
        yield conn
    except Exception:
        _local.tx_depth = depth
        if depth == 0:
            conn.execute("ROLLBACK")
        raise
    else:
        _local.tx_depth = depth
        if depth == 0:
            conn.execute("COMMIT")


@contextmanager
def read_snapshot() -> Iterator[sqlite3.Connection]:
    """Keep related reads on one SQLite snapshot without locking out writers in WAL mode."""
    conn = get_conn()
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN")
    try:
        yield conn
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def query(sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
    return list(get_conn().execute(sql, tuple(params)).fetchall())


def query_one(sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
    return get_conn().execute(sql, tuple(params)).fetchone()


def execute(sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
    return get_conn().execute(sql, tuple(params))


def executemany(sql: str, seq: Iterable[Iterable[Any]]) -> None:
    get_conn().executemany(sql, [tuple(s) for s in seq])


_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _check_ident(name: str, kind: str) -> str:
    """表名 / 列名是拼进 SQL 的标识符，必须过白名单正则，杜绝调用方注入。"""
    if not isinstance(name, str) or not _IDENT_RE.match(name):
        raise ValueError(f"非法{kind}名: {name!r}")
    return name


def insert(table: str, data: dict[str, Any]) -> int:
    _check_ident(table, "表")
    cols = ", ".join(f'"{_check_ident(k, "列")}"' for k in data)
    marks = ", ".join("?" for _ in data)
    cur = get_conn().execute(
        f'INSERT INTO "{table}" ({cols}) VALUES ({marks})', tuple(data.values())
    )
    return int(cur.lastrowid)


def update(table: str, row_id: int, data: dict[str, Any]) -> None:
    if not data:
        return
    _check_ident(table, "表")
    sets = ", ".join(f'"{_check_ident(k, "列")}" = ?' for k in data)
    get_conn().execute(
        f'UPDATE "{table}" SET {sets} WHERE id = ?', (*data.values(), row_id)
    )


def esc_like(text: str) -> str:
    """转义 LIKE 通配符（\\ % _），配合 `LIKE ? ESCAPE '\\'` 使用。"""
    return str(text or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def init_db() -> None:
    global _fts_available
    conn = get_conn()
    conn.executescript(SCHEMA)
    fts_migrated = _migrate_fts_tokenizer(conn)
    _fts_available = None  # 迁移路径可能刚 DROP 过 search_index，先作废缓存
    try:
        conn.executescript(FTS_SCHEMA)
        _fts_available = True
    except sqlite3.OperationalError as exc:  # 极端情况下 sqlite 未编译 FTS5 / 无 trigram
        _fts_available = False
        print(f"[warn] FTS5(trigram) 不可用，全文检索将退化为 LIKE 查询: {exc}")
    # 轻量迁移：老库缺列时补齐
    _ensure_columns(
        "applications",
        {
            "contact": "TEXT NOT NULL DEFAULT ''",
            "sort_order": "REAL NOT NULL DEFAULT 0",
            "match_detail": "TEXT NOT NULL DEFAULT '{}'",
            # 投递时对 JD 原文做快照：岗位库里的 JD 若被删除或改写，详情页仍可复盘
            "jd_snapshot": "TEXT NOT NULL DEFAULT ''",
        },
    )
    _ensure_columns(
        "versions",
        {
            "source_hash": "TEXT NOT NULL DEFAULT ''",
            # custom 模板外观参数随版本保存，换浏览器/换机器导出也能复现
            "custom_style": "TEXT NOT NULL DEFAULT ''",
        },
    )
    if fts_migrated:
        _reindex_all()


def _migrate_fts_tokenizer(conn: sqlite3.Connection) -> bool:
    """把旧的 unicode61 索引升级为 trigram（旧索引搜不到中文词组）。"""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='search_index'"
    ).fetchone()
    if not row or not row["sql"]:
        return False
    ddl = str(row["sql"]).lower()
    if "trigram" in ddl:
        return False
    conn.execute("DROP TABLE IF EXISTS search_index")
    print("[migrate] FTS 索引分词器升级为 trigram，将重建全文索引")
    return True


def _reindex_all() -> None:
    from .schemas import profile_to_text
    from .utils import jloads

    for row in query("SELECT id, title, profile FROM resumes"):
        fts_upsert("resume", int(row["id"]), row["title"], profile_to_text(jloads(row["profile"], {})))
    for row in query("SELECT id, name, profile FROM versions"):
        fts_upsert("version", int(row["id"]), row["name"], profile_to_text(jloads(row["profile"], {})))


def _ensure_columns(table: str, columns: dict[str, str]) -> None:
    existing = {r["name"] for r in query(f"PRAGMA table_info({table})")}
    for name, ddl in columns.items():
        if name not in existing:
            execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}')


_fts_available: bool | None = None  # None = 尚未判定（init_db 前），惰性查一次 sqlite_master


def has_fts() -> bool:
    global _fts_available
    if _fts_available is None:
        _fts_available = (
            query_one("SELECT name FROM sqlite_master WHERE type='table' AND name='search_index'")
            is not None
        )
    return _fts_available


# ---------------------------------------------------------------- FTS helpers


def fts_upsert(entity: str, ref_id: int, title: str, body: str) -> None:
    if not has_fts():
        return
    # DELETE+INSERT 同生共死：只删不插会丢检索条目；外层已开事务时内层直接复用
    with tx():
        execute("DELETE FROM search_index WHERE entity = ? AND ref_id = ?", (entity, ref_id))
        execute(
            "INSERT INTO search_index (entity, ref_id, title, body) VALUES (?, ?, ?, ?)",
            (entity, ref_id, title, body),
        )


def fts_delete(entity: str, ref_id: int) -> None:
    if not has_fts():
        return
    execute("DELETE FROM search_index WHERE entity = ? AND ref_id = ?", (entity, ref_id))

"""SQLite 连接管理与建表（5.1 本地数据库 / 3.5 FTS5 全文检索）。"""
from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import config

_local = threading.local()

TIMELINE_SCHEMA = """
CREATE TABLE IF NOT EXISTS timeline_events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER REFERENCES applications(id) ON DELETE CASCADE,
    resume_id      INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
    version_id     INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    kind           TEXT    NOT NULL DEFAULT 'note',
    from_status    TEXT,
    to_status      TEXT,
    message        TEXT    NOT NULL DEFAULT '',
    payload        TEXT    NOT NULL DEFAULT '{}',
    created_at     TEXT    NOT NULL
)
"""
TIMELINE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_timeline_app ON timeline_events(application_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_timeline_resume ON timeline_events(resume_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_timeline_created ON timeline_events(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_timeline_kind ON timeline_events(kind)",
)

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
    revision    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_resumes_list ON resumes(is_archived, updated_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS resume_import_receipts (
    fingerprint TEXT PRIMARY KEY,
    resume_id INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE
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
CREATE INDEX IF NOT EXISTS idx_versions_resume ON versions(resume_id, is_default DESC, created_at DESC, id DESC);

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
CREATE INDEX IF NOT EXISTS idx_jobs_updated ON job_descriptions(updated_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_city ON job_descriptions(city);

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
    submission_snapshot TEXT NOT NULL DEFAULT '',
    auto_match    INTEGER NOT NULL DEFAULT 0,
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
CREATE INDEX IF NOT EXISTS idx_apps_updated ON applications(updated_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_apps_followup ON applications(next_action_at);
CREATE INDEX IF NOT EXISTS idx_apps_version ON applications(version_id);

-- 3.4 时间线 / 操作日志
""" + TIMELINE_SCHEMA + ";\n" + ";\n".join(TIMELINE_INDEXES) + ";\n" + """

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
CREATE INDEX IF NOT EXISTS idx_llm_calls_created ON llm_calls(created_at DESC);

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

CREATE TABLE IF NOT EXISTS ai_resume_changes (
    id                  TEXT PRIMARY KEY,
    session_id          TEXT REFERENCES ai_sessions(id) ON DELETE SET NULL,
    resume_id           INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    base_revision       INTEGER NOT NULL,
    proposed_profile    TEXT NOT NULL DEFAULT '',
    previous_profile    TEXT NOT NULL DEFAULT '',
    version_requests    TEXT NOT NULL DEFAULT '[]',
    diff                TEXT NOT NULL DEFAULT '[]',
    state               TEXT NOT NULL DEFAULT 'pending',
    snapshot_version_id INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    applied_revision    INTEGER,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_resume_changes_session ON ai_resume_changes(session_id, state, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_resume_changes_snapshot ON ai_resume_changes(snapshot_version_id);

-- AI 模拟面试官：独立存储面试场次、逐轮问答与 STAR 诊断报告
CREATE TABLE IF NOT EXISTS interview_sessions (
    id               TEXT    PRIMARY KEY,
    resume_id        INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
    version_id       INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    job_id           INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
    application_id   INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    company          TEXT    NOT NULL DEFAULT '',
    job_title        TEXT    NOT NULL DEFAULT '',
    jd_text          TEXT    NOT NULL DEFAULT '',
    style            TEXT    NOT NULL DEFAULT 'tech',
    status           TEXT    NOT NULL DEFAULT 'active',
    profile_snapshot TEXT    NOT NULL DEFAULT '{}',
    question_bank    TEXT    NOT NULL DEFAULT '[]',
    report_json      TEXT    NOT NULL DEFAULT '{}',
    archived_at      TEXT,
    created_at       TEXT    NOT NULL,
    updated_at       TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_interview_sessions_updated ON interview_sessions(updated_at DESC);

CREATE TABLE IF NOT EXISTS interview_turns (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    role            TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    evaluation_json TEXT    NOT NULL DEFAULT '{}',
    created_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_interview_turns_session ON interview_turns(session_id, id);

CREATE TABLE IF NOT EXISTS backup_json_imports (
    archive_digest TEXT PRIMARY KEY
);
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


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH if path is None else path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def get_conn() -> sqlite3.Connection:
    """每线程一个连接（FastAPI 线程池 + asyncio.to_thread 复用）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = connect()
        _local.conn = conn
    return conn


@contextmanager
def using_connection(conn: sqlite3.Connection) -> Iterator[None]:
    """Run database services against a staging database in the current thread."""
    previous = (
        getattr(_local, "conn", None),
        getattr(_local, "tx_depth", 0),
        getattr(_local, "fts_available", None),
    )
    _local.conn, _local.tx_depth, _local.fts_available = conn, 0, None
    try:
        yield
    finally:
        _local.conn, _local.tx_depth, _local.fts_available = previous


def close_conn() -> None:
    """关闭当前线程持有的 SQLite 连接（供应用停机或测试复位调用）。"""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except sqlite3.Error:
            pass
        _local.conn = None
        _local.tx_depth = 0
        _local.fts_available = None


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """显式事务：多语句写入要么全成、要么全不成。

    可重入——嵌套调用只有最外层真正 BEGIN/COMMIT，否则
    `create_resume` → `create_version` 这类调用链会因重复 BEGIN 抛
    "cannot start a transaction within a transaction"。内层异常（含 CancelledError）
    冒泡到外层时，整个事务一并回滚，不会留下"半更新"状态。
    """
    conn = get_conn()
    depth = getattr(_local, "tx_depth", 0)
    started = False
    if depth == 0 and not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
        started = True
    _local.tx_depth = depth + 1
    try:
        yield conn
    except BaseException:
        _local.tx_depth = depth
        if started and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    else:
        _local.tx_depth = depth
        if started and conn.in_transaction:
            try:
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise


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
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    else:
        if conn.in_transaction:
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
    conn = get_conn()
    # Legacy databases may predate columns used by indexes in SCHEMA. Add those
    # columns before executing the full schema so startup and ZIP restores stay safe.
    _ensure_columns("resumes", {"revision": "INTEGER NOT NULL DEFAULT 1"})
    _ensure_columns(
        "applications",
        {
            "contact": "TEXT NOT NULL DEFAULT ''",
            "sort_order": "REAL NOT NULL DEFAULT 0",
            "match_detail": "TEXT NOT NULL DEFAULT '{}'",
            # 投递时对 JD 原文做快照：岗位库里的 JD 若被删除或改写，详情页仍可复盘
            "jd_snapshot": "TEXT NOT NULL DEFAULT ''",
            "submission_snapshot": "TEXT NOT NULL DEFAULT ''",
            "auto_match": "INTEGER NOT NULL DEFAULT 0",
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
    conn.executescript(SCHEMA)
    fts_migrated = _migrate_fts_tokenizer(conn)
    _local.fts_available = None  # 迁移路径可能刚 DROP 过 search_index，先作废缓存
    try:
        conn.executescript(FTS_SCHEMA)
        _local.fts_available = True
    except sqlite3.OperationalError as exc:  # 极端情况下 sqlite 未编译 FTS5 / 无 trigram
        _local.fts_available = False
        print(f"[warn] FTS5(trigram) 不可用，全文检索将退化为 LIKE 查询: {exc}")
    _migrate_timeline_references()
    if fts_migrated:
        _reindex_all()
    elif has_fts():
        _ensure_extended_fts()


def _migrate_timeline_references() -> None:
    foreign_keys = query("PRAGMA foreign_key_list(timeline_events)")
    if not any(row["from"] in {"resume_id", "version_id"} and row["on_delete"] == "CASCADE" for row in foreign_keys):
        return
    with tx() as conn:
        conn.execute("ALTER TABLE timeline_events RENAME TO old_timeline_events")
        conn.execute(TIMELINE_SCHEMA)
        conn.execute("""
            INSERT INTO timeline_events
                (id, application_id, resume_id, version_id, kind, from_status, to_status, message, payload, created_at)
            SELECT id, application_id, resume_id, version_id, kind, from_status, to_status, message, payload, created_at
            FROM old_timeline_events
        """)
        conn.execute("DROP TABLE old_timeline_events")
        for statement in TIMELINE_INDEXES:
            conn.execute(statement)


def _ensure_extended_fts() -> None:
    """平滑升级：旧库仅索引了 resume/version，首次升级后自动补齐 job 与 application 索引。"""
    try:
        job_count = int((query_one("SELECT COUNT(*) AS c FROM job_descriptions") or {"c": 0})["c"])
        if job_count > 0:
            indexed_jobs = int((query_one("SELECT COUNT(*) AS c FROM search_index WHERE entity = 'job'") or {"c": 0})["c"])
            if indexed_jobs == 0:
                _reindex_jobs_and_apps(jobs_only=True)
        app_count = int((query_one("SELECT COUNT(*) AS c FROM applications") or {"c": 0})["c"])
        if app_count > 0:
            indexed_apps = int(
                (query_one("SELECT COUNT(*) AS c FROM search_index WHERE entity = 'application'") or {"c": 0})["c"]
            )
            if indexed_apps == 0:
                _reindex_jobs_and_apps(apps_only=True)
    except sqlite3.OperationalError:
        pass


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


def _reindex_jobs_and_apps(*, jobs_only: bool = False, apps_only: bool = False) -> tuple[int, int]:
    jobs_count = 0
    apps_count = 0
    with tx():
        if not apps_only:
            job_rows = query("SELECT id, company, title, city, salary, raw_text FROM job_descriptions")
            jobs_count = len(job_rows)
            for row in job_rows:
                title = " · ".join(x for x in (row["company"], row["title"]) if x) or f"岗位 #{row['id']}"
                body = " ".join(x for x in (row["company"], row["title"], row["city"], row["salary"], row["raw_text"]) if x)
                fts_upsert("job", int(row["id"]), title, body)
        if not jobs_only:
            ev_by_app: dict[int, list[str]] = {}
            for ev in query(
                "SELECT application_id, message FROM timeline_events WHERE application_id IS NOT NULL AND message != ''"
            ):
                ev_by_app.setdefault(int(ev["application_id"]), []).append(str(ev["message"]))
            app_rows = query(
                "SELECT id, company, role, city, salary, contact, note, next_action, jd_snapshot FROM applications"
            )
            apps_count = len(app_rows)
            for row in app_rows:
                app_id = int(row["id"])
                ev_msgs = " ".join(ev_by_app.get(app_id, ()))
                title = " · ".join(x for x in (row["company"], row["role"]) if x) or f"投递 #{app_id}"
                body = " ".join(
                    x
                    for x in (
                        row["company"],
                        row["role"],
                        row["city"],
                        row["salary"],
                        row["contact"],
                        row["note"],
                        row["next_action"],
                        row["jd_snapshot"],
                        ev_msgs,
                    )
                    if x
                )
                fts_upsert("application", app_id, title, body)
    return jobs_count, apps_count


def _reindex_all() -> dict[str, int]:
    from .schemas import profile_to_text
    from .utils import jloads

    with tx():
        resumes = query("SELECT id, title, profile FROM resumes")
        for row in resumes:
            fts_upsert("resume", int(row["id"]), row["title"], profile_to_text(jloads(row["profile"], {})))
        versions = query("SELECT id, name, profile FROM versions")
        for row in versions:
            fts_upsert("version", int(row["id"]), row["name"], profile_to_text(jloads(row["profile"], {})))
        jobs_count, apps_count = _reindex_jobs_and_apps()
    return {
        "resumes": len(resumes),
        "versions": len(versions),
        "jobs": jobs_count,
        "applications": apps_count,
    }


def _ensure_columns(table: str, columns: dict[str, str]) -> None:
    if not query_one(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ):
        return
    existing = {r["name"] for r in query(f"PRAGMA table_info({table})")}
    for name, ddl in columns.items():
        if name not in existing:
            execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}')


def has_fts() -> bool:
    available = getattr(_local, "fts_available", None)
    if available is None:
        available = (
            query_one("SELECT name FROM sqlite_master WHERE type='table' AND name='search_index'")
            is not None
        )
        _local.fts_available = available
    return available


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

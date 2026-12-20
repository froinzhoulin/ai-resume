"""备份快照（ZIP / JSON 导出）、在线恢复与导出目录清理。"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import math
import sqlite3
import zipfile
import zlib
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from .. import config, db
from ..lexicon import STATUS_ORDER
from ..schemas import normalize_profile, profile_to_text
from ..utils import jdumps, norm_space, now_iso, now_stamp, safe_filename, sha1, slug_fingerprint

MAX_RESTORE_BYTES = 64 * 1024 * 1024
MAX_ZIP_ENTRIES = 1000
MAX_ZIP_METADATA_BYTES = 4 * 1024 * 1024
REQUIRED_DB_TABLES = {"resumes", "versions", "job_descriptions", "applications"}
JSON_RECORDS = ("jobs", "resumes", "versions", "applications", "timeline")
# The browser sends revision tokens as JSON numbers. Staying within its exact integer
# range also keeps SQLite arithmetic from promoting overflowed values to REAL.
MAX_SAFE_REVISION = (1 << 53) - 1


def _is_secret_key(key: Any) -> bool:
    normalized = str(key).strip().lower().replace("-", "_")
    return normalized in {"authorization", "password", "passwd", "secret", "token"} or normalized.endswith(
        (
            "api_key",
            "apikey",
            "api_keys",
            "_token",
            "accesstoken",
            "_secret",
            "clientsecret",
            "secretkey",
            "_password",
            "_passwd",
            "_access_key",
            "accesskey",
            "_private_key",
            "privatekey",
        )
    )


def _discard_backup(result: dict[str, Any] | None) -> None:
    if not result:
        return
    try:
        Path(result["path"]).unlink(missing_ok=True)
    except (KeyError, OSError, TypeError):
        pass


def _backup_path(prefix: str, suffix: str) -> Path:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    clean_prefix = safe_filename(prefix).rstrip("._-") or "ai-resume-backup"
    return config.BACKUP_DIR / f"{clean_prefix}-{now_stamp()}-{uuid4().hex[:8]}{suffix}"


def backup(*, prefix: str = "ai-resume-backup") -> dict[str, Any]:
    target = _backup_path(prefix, ".zip")
    # 先用 sqlite 在线备份 API 产出一致性快照，再进 ZIP，避免并发写导致 WAL 撕裂备份。
    tmp_db = target.with_suffix(".tmp.db")
    partial = target.with_suffix(".zip.part")
    try:
        # Use a separate reader when called during restore while the writer lock is held.
        with closing(db.connect()) as source, closing(db.connect(tmp_db)) as snapshot:
            source.backup(snapshot)
            counts = _counts_summary(snapshot)
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, "app.db")
            if config.CONFIG_PATH.exists():
                try:
                    cfg = config._load_persisted_config()

                    def remove_secrets(value: Any) -> None:
                        """备份不包含任何配置分区里的密钥与访问口令，新增分区也自动生效。"""
                        if isinstance(value, dict):
                            for key in list(value):
                                if _is_secret_key(key):
                                    value[key] = ""
                                else:
                                    remove_secrets(value[key])
                        elif isinstance(value, list):
                            for item in value:
                                remove_secrets(item)

                    remove_secrets(cfg)
                    cfg["api_keys_omitted"] = "备份出于安全考虑剔除了 API Key，恢复后请重新填写"
                    zf.writestr("config.json", json.dumps(cfg, ensure_ascii=False, indent=2))
                except Exception:  # noqa: BLE001 - 读配置失败时宁可不带配置，也不带明文 key
                    pass
            meta = {
                "created_at": now_iso(),
                "version": 1,
                "counts": counts,
            }
            zf.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        partial.replace(target)
    finally:
        tmp_db.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
    return {"filename": target.name, "path": str(target), "size": target.stat().st_size}


def backup_list() -> list[dict[str, Any]]:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[float, dict[str, Any]]] = []
    for path in config.BACKUP_DIR.iterdir():
        if not path.is_file() or path.suffix.lower() not in (".zip", ".json"):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        entries.append(
            (
                st.st_mtime,
                {
                    "filename": path.name,
                    "kind": path.suffix.lstrip(".").lower(),
                    "size": st.st_size,
                    "created_at": _mtime_iso(st.st_mtime),
                },
            )
        )
    entries.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in entries]


def _mtime_iso(timestamp: float) -> str:
    return datetime.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%dT%H:%M:%S")


def export_all() -> dict[str, Any]:
    """导出全部业务数据为单个 JSON（便于迁移，不含二进制导出文件）。

    通过 repository 模块动态读取 list_resumes / list_applications / timeline / db，
    保持与测试套件 monkeypatch.setattr(repository, ...) 的 100% 兼容。
    """
    from . import repository

    def every_page(fetch, *, batch_size: int = 500) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        while True:
            page = fetch(limit=batch_size, offset=len(records))
            records.extend(page)
            if len(page) < batch_size:
                return records

    with repository.db.read_snapshot():
        payload = {
            "format_version": 2,
            "exported_at": now_iso(),
            "resumes": every_page(lambda **page: repository.list_resumes(include_archived=True, **page)),
            "versions": [repository._version_row(row) for row in repository.db.query("SELECT * FROM versions ORDER BY id")],
            "jobs": [
                {
                    "id": r["id"],
                    "company": r["company"],
                    "title": r["title"],
                    "city": r["city"],
                    "salary": r["salary"],
                    "url": r["url"],
                    "raw_text": r["raw_text"],
                    "source": r["source"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in repository.db.query("SELECT * FROM job_descriptions ORDER BY id")
            ],
            "applications": every_page(repository.list_applications),
            "timeline": every_page(repository.timeline),
        }
    target = _backup_path("ai-resume-data", ".json")
    partial = target.with_suffix(".json.part")
    try:
        partial.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return {"filename": target.name, "path": str(target), "size": target.stat().st_size}


def _preserve_existing_secrets(existing: Any, incoming: Any) -> Any:
    """Restore preferences while keeping protected keys local to this installation."""
    if isinstance(incoming, dict):
        current = existing if isinstance(existing, dict) else {}
        merged = {
            key: current.get(key, "") if _is_secret_key(key)
            else _preserve_existing_secrets(current.get(key), value)
            for key, value in incoming.items()
            if key != "api_keys_omitted"
        }
        return {**{key: value for key, value in current.items() if _is_secret_key(key)}, **merged}
    if isinstance(incoming, list):
        return [_preserve_existing_secrets(None, value) for value in incoming]
    return incoming


def _counts_summary(conn: sqlite3.Connection | None = None) -> dict[str, int]:
    conn = conn or db.get_conn()
    tables = {"resumes": "resumes", "versions": "versions", "jobs": "job_descriptions", "applications": "applications"}
    return {key: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) for key, table in tables.items()}


def restore_backup(
    *,
    filename: str = "",
    raw_bytes: bytes | None = None,
    source_name: str = "",
    mode: str = "replace",
    restore_config: bool = True,
) -> dict[str, Any]:
    """从备份包（.zip / .json）恢复数据；覆盖前自动生成 pre-restore 安全快照。"""
    if mode not in ("replace", "merge"):
        raise ValueError("mode 仅支持 replace 或 merge")
    if db.get_conn().in_transaction:
        raise ValueError("恢复备份必须在独立事务中执行")

    if raw_bytes is not None:
        if len(raw_bytes) == 0:
            raise ValueError("上传的备份文件为空")
        if len(raw_bytes) > MAX_RESTORE_BYTES:
            raise ValueError(f"备份文件超过大小上限（{MAX_RESTORE_BYTES // 1024 // 1024}MB）")
        ext = Path(source_name or "backup.zip").suffix.lower()
        data_bytes = raw_bytes
        label = source_name or f"upload{ext}"
    else:
        clean_name = (filename or "").strip()
        if not clean_name or "/" in clean_name or "\\" in clean_name or ".." in clean_name:
            raise ValueError("非法的备份文件名")
        backup_root = config.BACKUP_DIR.resolve()
        candidate = (config.BACKUP_DIR / clean_name).resolve()
        try:
            candidate.relative_to(backup_root)
        except ValueError as exc:
            raise ValueError("非法的备份文件路径") from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"备份文件不存在：{clean_name}")
        if candidate.stat().st_size > MAX_RESTORE_BYTES:
            raise ValueError("备份文件超过大小上限")
        ext = candidate.suffix.lower()
        data_bytes = candidate.read_bytes()
        label = candidate.name


    if ext == ".zip":
        if mode != "replace":
            raise ValueError("ZIP 只支持覆盖恢复。增量合并请使用 JSON 业务备份")
        return _restore_zip(data_bytes, label, restore_config=restore_config)
    if ext == ".json":
        return _restore_json(data_bytes, label, mode=mode)
    raise ValueError("仅支持 .zip 或 .json 格式的备份文件")


def _read_zip_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    if info.file_size > limit:
        raise ValueError(f"ZIP 成员 {info.filename} 超过大小上限")
    chunks: list[bytes] = []
    total = 0
    with archive.open(info) as member:
        while chunk := member.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise ValueError(f"ZIP 成员 {info.filename} 超过大小上限")
            chunks.append(chunk)
    return b"".join(chunks)


def _copy_zip_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path, limit: int) -> None:
    if info.file_size > limit:
        raise ValueError("ZIP 中的数据库文件超过解压大小上限")
    total = 0
    with archive.open(info) as member, target.open("wb") as destination:
        while chunk := member.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise ValueError("ZIP 中的数据库文件超过解压大小上限")
            destination.write(chunk)


def _extract_zip(data: bytes, stage_path: Path, *, restore_config: bool) -> dict[str, Any] | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError("ZIP 备份包含过多文件")
            entries: dict[str, zipfile.ZipInfo] = {}
            total_uncompressed = 0
            for info in infos:
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    raise ValueError(f"备份包包含非法路径：{info.filename}")
                if info.file_size < 0:
                    raise ValueError(f"备份包文件大小无效：{info.filename}")
                if name in entries:
                    raise ValueError(f"备份包含重复文件：{name}")
                entries[name] = info
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_RESTORE_BYTES * 2:
                    raise ValueError("备份包解压体积超过安全上限")
            if "app.db" not in entries:
                raise ValueError("ZIP 备份包内缺少 app.db")
            if "meta.json" in entries:
                metadata = json.loads(
                    _read_zip_member(archive, entries["meta.json"], MAX_ZIP_METADATA_BYTES).decode("utf-8")
                )
                if (
                    not isinstance(metadata, dict)
                    or type(metadata.get("version")) is not int
                    or metadata.get("version") != 1
                ):
                    raise ValueError("ZIP 备份版本不受支持")
            _copy_zip_member(archive, entries["app.db"], stage_path, MAX_RESTORE_BYTES * 2)
            if restore_config and "config.json" in entries:
                incoming = json.loads(
                    _read_zip_member(archive, entries["config.json"], MAX_ZIP_METADATA_BYTES).decode("utf-8")
                )
                if not isinstance(incoming, dict):
                    raise ValueError("备份配置必须是 JSON 对象")
                _check_preferences(incoming)
                return incoming
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
        raise ValueError("无效的 ZIP 备份压缩包") from exc
    return None


def _quote_sqlite_name(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _ordinary_tables(conn: sqlite3.Connection, schema: str = "main") -> set[str]:
    return {
        row["name"]
        for row in conn.execute(f"PRAGMA {schema}.table_list")
        if row["type"] == "table" and not row["name"].startswith("sqlite_")
    }


def _prepare_staged_database(stage: sqlite3.Connection) -> None:
    stage.execute("PRAGMA trusted_schema=OFF")
    if [row[0] for row in stage.execute("PRAGMA quick_check")] != ["ok"]:
        raise ValueError("备份数据库完整性校验未通过")
    missing = REQUIRED_DB_TABLES - _ordinary_tables(stage)
    if missing:
        raise ValueError(f"备份数据库缺少核心业务表：{', '.join(sorted(missing))}")
    if stage.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger', 'view') LIMIT 1").fetchone():
        raise ValueError("备份数据库包含当前应用不支持的触发器或视图")
    virtual_tables = {row["name"] for row in stage.execute("PRAGMA table_list") if row["type"] == "virtual"}
    if virtual_tables - {"search_index"}:
        raise ValueError("备份数据库包含当前应用不支持的虚拟表")
    with db.using_connection(stage):
        # The index is derived from business records and may use an older tokenizer.
        stage.execute("DROP TABLE IF EXISTS search_index")
        db.init_db()
        if db.has_fts():
            db._reindex_all()
    if stage.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("备份数据库的记录关联校验未通过")
    for table in ("applications", "timeline_events"):
        mismatch = stage.execute(
            f"SELECT target.id FROM {table} target JOIN versions v ON v.id = target.version_id"
            " WHERE target.resume_id IS NOT NULL AND target.resume_id != v.resume_id LIMIT 1"
        ).fetchone()
        if mismatch:
            raise ValueError("备份数据库中的简历与版本关联不一致")
    stage.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _revision_ceiling(conn: sqlite3.Connection, schema: str) -> int:
    greatest, invalid = conn.execute(f"""
        SELECT COALESCE(MAX(revision), 0), COUNT(CASE WHEN typeof(revision) != 'integer' OR revision < 1 THEN 1 END)
        FROM (
            SELECT revision FROM {schema}.resumes
            UNION ALL SELECT base_revision FROM {schema}.ai_resume_changes
            UNION ALL SELECT applied_revision FROM {schema}.ai_resume_changes WHERE applied_revision IS NOT NULL
        )
    """).fetchone()
    if invalid:
        raise ValueError("数据库包含无效的简历修订号")
    return int(greatest)


def _replace_database(live: sqlite3.Connection, revision_offset: int) -> None:
    tables = _ordinary_tables(live)
    if tables != _ordinary_tables(live, "restored"):
        raise ValueError("备份数据库包含不兼容的业务表")
    historical_sequences = dict(live.execute("SELECT name, seq FROM main.sqlite_sequence"))
    # All domain tables are replaced in one transaction. References may be temporarily
    # unresolved during the copy and are checked against the complete state at commit.
    live.execute("PRAGMA defer_foreign_keys=ON")
    for table in sorted(tables):
        live.execute(f"DELETE FROM main.{_quote_sqlite_name(table)}")
    for table in sorted(tables):
        name = _quote_sqlite_name(table)
        columns = [r["name"] for r in live.execute(f"PRAGMA main.table_info({name})")]
        archived_columns = {r["name"] for r in live.execute(f"PRAGMA restored.table_xinfo({name})")}
        if set(columns) != archived_columns:
            raise ValueError(f"备份数据库的表结构不兼容：{table}")
        selected = ", ".join(map(_quote_sqlite_name, columns))
        live.execute(f"INSERT INTO main.{name} ({selected}) SELECT {selected} FROM restored.{name}")
    # Old tabs must observe a conflict after restore, while archived AI proposals and
    # undo records still point to the same relative revisions. Captured evidence stays unchanged.
    live.execute("UPDATE main.resumes SET revision = revision + ?", (revision_offset,))
    live.execute(
        "UPDATE main.ai_resume_changes SET base_revision = base_revision + ?, applied_revision = applied_revision + ?",
        (revision_offset, revision_offset),
    )
    if db.has_fts():
        live.execute("DELETE FROM main.search_index")
        live.execute(
            "INSERT INTO main.search_index (entity, ref_id, title, body)"
            " SELECT entity, ref_id, title, body FROM restored.search_index"
        )
    for name, seq in live.execute("SELECT name, seq FROM restored.sqlite_sequence"):
        historical_sequences[name] = max(historical_sequences.get(name, 0), seq)
    live.execute("DELETE FROM main.sqlite_sequence")
    live.executemany(
        "INSERT INTO main.sqlite_sequence (name, seq) VALUES (?, ?)",
        historical_sequences.items(),
    )
    if live.execute("PRAGMA main.foreign_key_check").fetchone():
        raise ValueError("恢复后的记录关联校验未通过")


def _restore_zip(data: bytes, label: str, *, restore_config: bool) -> dict[str, Any]:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stage_path = config.BACKUP_DIR / f".restore-{uuid4().hex}.db"
    safety: dict[str, Any] | None = None
    committed = False
    try:
        incoming = _extract_zip(data, stage_path, restore_config=restore_config)
        try:
            with closing(db.connect(stage_path)) as stage:
                _prepare_staged_database(stage)
        except sqlite3.Error as exc:
            raise ValueError("备份数据库文件无效或版本不兼容") from exc
        live = db.get_conn()
        live.execute("ATTACH DATABASE ? AS restored", (str(stage_path),))
        try:
            with db.tx():
                revision_offset = max(1, _revision_ceiling(live, "main"))
                if _revision_ceiling(live, "restored") + revision_offset >= MAX_SAFE_REVISION:
                    raise ValueError("恢复后的简历修订号超出可用范围")
                safety = backup(prefix="pre-restore")
                _replace_database(live, revision_offset)
                counts = _counts_summary(live)
            committed = True
        finally:
            live.execute("DETACH DATABASE restored")
        warnings: list[str] = []
        if incoming is not None:
            try:
                warnings.extend(_restore_preferences(incoming))
            except (OSError, ValueError, config.ConfigError):
                warnings.append("数据库已恢复，本机配置未能写入")
        return {
            "kind": "zip",
            "mode": "replace",
            "source": label,
            "safety_backup": safety["filename"],
            "counts": counts,
            "warnings": warnings,
        }
    finally:
        if not committed:
            _discard_backup(safety)
        stage_path.unlink(missing_ok=True)
        stage_path.with_name(stage_path.name + "-wal").unlink(missing_ok=True)
        stage_path.with_name(stage_path.name + "-shm").unlink(missing_ok=True)


def _check_preferences(preferences: dict[str, Any]) -> None:
    if any(not isinstance(preferences[key], dict) for key in config.DEFAULT_CONFIG.keys() & preferences.keys()):
        raise ValueError("配置分区格式无效")


def _restore_preferences(incoming: dict[str, Any]) -> list[str]:
    def origin(url: Any) -> tuple[str, str | None, int | None]:
        parsed = urlsplit(str(url or ""))
        return parsed.scheme, parsed.hostname, parsed.port or {"https": 443, "http": 80}.get(parsed.scheme)

    with config._lock:
        current = config._load_persisted_config()
        _check_preferences(current)
        merged = config._deep_merge(config.DEFAULT_CONFIG, _preserve_existing_secrets(current, incoming))
        current_effective = config._apply_env_fallbacks(current)
        restored_effective = config._apply_env_fallbacks(merged)

        for section in ("llm", "embedding"):
            before = current_effective[section]
            after = restored_effective[section]
            before_llm, after_llm = current_effective["llm"], restored_effective["llm"]
            old_origin = origin(before.get("base_url") or before_llm.get("base_url"))
            new_origin = origin(after.get("base_url") or after_llm.get("base_url"))
            if (before.get("api_key") or before_llm.get("api_key")) and old_origin != new_origin:
                # Keep the original endpoints with their local credentials (including environment keys).
                merged.update({"llm": current["llm"], "embedding": current["embedding"]})
                config.save_config(merged)
                return ["数据库已恢复，模型服务地址与备份不同，已保留本机模型配置"]
        config.save_config(merged)
    return []


def _source_id(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value)
    if not text.isascii() or not text.isdecimal() or int(text) < 1:
        raise ValueError("备份中的记录编号无效")
    return int(text)


def _mapped_ref(mapping: dict[int, int], value: Any, field: str) -> int | None:
    source_id = _source_id(value)
    if source_id is None:
        return None
    if source_id not in mapping:
        raise ValueError(f"备份缺少关联记录：{field} #{source_id}")
    return mapping[source_id]


def _loose_mapped_ref(mapping: dict[int, int], value: Any) -> int | None:
    """Map evidence references when possible without rejecting deleted history."""
    if value is None or value == "":
        return None
    try:
        source_id = _source_id(value)
    except ValueError:
        return None
    return mapping.get(source_id)


def _remap_source_refs(
    source: dict[str, Any],
    *,
    job_map: dict[int, int],
    resume_map: dict[int, int],
    version_map: dict[int, int],
) -> dict[str, Any]:
    mapped = dict(source)
    for field, mapping in (("resume_id", resume_map), ("version_id", version_map), ("jd_id", job_map)):
        if field in mapped:
            mapped[field] = _loose_mapped_ref(mapping, mapped[field])
    return mapped


def _remap_match_detail(
    value: Any,
    *,
    job_map: dict[int, int],
    resume_map: dict[int, int],
    version_map: dict[int, int],
) -> dict[str, Any]:
    detail = dict(value) if isinstance(value, dict) else {}
    if "source" in detail:
        source = detail.get("source")
        detail["source"] = (
            _remap_source_refs(source, job_map=job_map, resume_map=resume_map, version_map=version_map)
            if isinstance(source, dict)
            else {}
        )
    return detail


def _remap_submission_snapshot(
    value: Any,
    *,
    job_map: dict[int, int],
    resume_map: dict[int, int],
    version_map: dict[int, int],
) -> dict[str, Any] | str:
    if not isinstance(value, dict):
        return ""
    snapshot = dict(value)
    if "jd_id" in snapshot:
        snapshot["jd_id"] = _loose_mapped_ref(job_map, snapshot["jd_id"])
    if "resume" in snapshot:
        resume = snapshot.get("resume")
        snapshot["resume"] = (
            _remap_source_refs(resume, job_map=job_map, resume_map=resume_map, version_map=version_map)
            if isinstance(resume, dict)
            else None
        )
    if "match" in snapshot:
        match = snapshot.get("match")
        if isinstance(match, dict):
            mapped_match = dict(match)
            if "source" in mapped_match:
                source = mapped_match.get("source")
                mapped_match["source"] = (
                    _remap_source_refs(source, job_map=job_map, resume_map=resume_map, version_map=version_map)
                    if isinstance(source, dict)
                    else {}
                )
            snapshot["match"] = mapped_match
        else:
            snapshot["match"] = None
    return snapshot


def _validated_revision(value: Any) -> int:
    if value is None or value == "":
        return 1
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < MAX_SAFE_REVISION:
        raise ValueError("备份中的简历修订号无效")
    return value


def _finite_number(value: Any, field: str, *, default: float | None = None) -> float | None:
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"备份中的 {field} 必须是有效数字")  # noqa: TRY004 - invalid backup is a client error
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"备份中的 {field} 必须是有效数字") from exc
    if not math.isfinite(number):
        raise ValueError(f"备份中的 {field} 必须是有限数字")
    return number


def _imported_timestamps(record: dict[str, Any], fallback: str) -> dict[str, str]:
    created_at = str(record.get("created_at") or fallback)
    return {"created_at": created_at, "updated_at": str(record.get("updated_at") or created_at)}


def _validate_json_records(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    version = payload.get("format_version", 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError("JSON 备份版本不受支持")
    result: dict[str, list[dict[str, Any]]] = {}
    for name in JSON_RECORDS:
        items = payload.get(name, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError(f"备份中的 {name} 必须是对象数组")
        ids = [_source_id(item.get("id")) for item in items if item.get("id") is not None]
        if len(ids) != len(set(ids)):
            raise ValueError(f"备份中的 {name} 包含重复编号")
        result[name] = sorted(items, key=lambda item: _source_id(item.get("id")) or 0)
    return result


def _restore_json(data: bytes, label: str, *, mode: str) -> dict[str, Any]:
    from . import repository

    try:
        payload = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON 解析失败：{exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象")  # noqa: TRY004 - invalid backup is a client error
    if "resumes" not in payload:
        if not any(key in payload for key in ("profile", "basics", "experiences")):
            raise ValueError("无法识别的 JSON 备份结构")
        raw_profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
        profile = normalize_profile(raw_profile)
        title = str(payload.get("title") or profile["basics"].get("name") or "JSON 导入简历").strip()
        lang = payload["lang"] if payload.get("lang") in ("zh", "en") else "zh"
        tags = payload["tags"] if isinstance(payload.get("tags"), list) else ["JSON导入"]
        return {
            "kind": "single_resume_json",
            "mode": "merge",
            "source": label,
            "resume": repository.create_resume(title, profile, lang=lang, tags=tags),
            "counts": _counts_summary(),
        }

    records = _validate_json_records(payload)
    encoded = json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    result = {"kind": "json", "mode": mode, "source": label}
    safety: dict[str, Any] | None = None
    try:
        with db.tx():
            if mode == "merge" and db.query_one("SELECT 1 FROM backup_json_imports WHERE archive_digest = ?", (digest,)):
                return {**result, "already_imported": True, "counts": _counts_summary()}
            safety = backup(prefix="pre-restore")
            if mode == "replace":
                # Only entities declared in the business JSON format are replaced.
                for table in (
                    "timeline_events",
                    "applications",
                    "versions",
                    "resumes",
                    "job_descriptions",
                    "backup_json_imports",
                ):
                    db.execute(f"DELETE FROM {table}")
                if db.has_fts():
                    db.execute("DELETE FROM search_index")
            _import_json_records(records, fallback_timestamp=str(payload.get("exported_at") or now_iso()))
            db.execute("INSERT INTO backup_json_imports (archive_digest) VALUES (?)", (digest,))
            db._reindex_all()
            counts = _counts_summary()
    except BaseException:
        _discard_backup(safety)
        raise
    return {**result, "already_imported": False, "safety_backup": safety["filename"], "counts": counts}


def _import_json_records(
    records: dict[str, list[dict[str, Any]]],
    *,
    fallback_timestamp: str,
) -> None:
    from . import matching

    job_map: dict[int, int] = {}
    resume_map: dict[int, int] = {}
    version_map: dict[int, int] = {}
    application_map: dict[int, int] = {}

    def remember(mapping: dict[int, int], record: dict[str, Any], new_id: int) -> None:
        source_id = _source_id(record.get("id"))
        if source_id is not None:
            mapping[source_id] = new_id

    for job in records["jobs"]:
        fingerprint = slug_fingerprint(
            norm_space(str(job.get("company") or "")),
            norm_space(str(job.get("title") or "")),
            norm_space(str(job.get("city") or "")),
        )
        existing = db.query_one("SELECT id FROM job_descriptions WHERE fingerprint = ?", (fingerprint,))
        if existing:
            # Keep the local JD on fingerprint collision. Imported applications carry their own historical JD.
            job_id = int(existing["id"])
        else:
            saved = matching.upsert_job(job, adapter=str(job.get("source") or "json"))
            job_id = int(saved["id"])
            db.update("job_descriptions", job_id, _imported_timestamps(job, fallback_timestamp))
        remember(job_map, job, job_id)

    imported_resume_ids: list[int] = []
    for resume in records["resumes"]:
        profile = normalize_profile(resume.get("profile") or {})
        resume_id = db.insert("resumes", {
            "title": norm_space(str(resume.get("title") or "导入简历")) or "导入简历",
            "owner_name": norm_space(str(resume.get("owner_name") or profile["basics"].get("name") or "")),
            "lang": str(resume.get("lang") or "zh"),
            "profile": jdumps(profile),
            "tags": jdumps(resume["tags"] if isinstance(resume.get("tags"), list) else []),
            "is_archived": int(bool(resume.get("is_archived"))),
            "revision": _validated_revision(resume.get("revision")),
            **_imported_timestamps(resume, fallback_timestamp),
        })
        imported_resume_ids.append(resume_id)
        remember(resume_map, resume, resume_id)

    for version in records["versions"]:
        resume_id = _mapped_ref(resume_map, version.get("resume_id"), "resume_id")
        if resume_id is None:
            raise ValueError("简历版本缺少所属简历")
        profile = normalize_profile(version.get("profile") or {})
        version_id = db.insert("versions", {
            "resume_id": resume_id,
            "name": norm_space(str(version.get("name") or "版本")) or "版本",
            "template": str(version.get("template") or "cn_pro"),
            "lang": str(version.get("lang") or "zh"),
            "profile": jdumps(profile),
            "note": norm_space(str(version.get("note") or "")),
            "jd_id": _mapped_ref(job_map, version.get("jd_id"), "jd_id"),
            "is_default": int(bool(version.get("is_default"))),
            "source_hash": sha1(profile_to_text(profile)),
            "custom_style": jdumps(version["custom_style"]) if isinstance(version.get("custom_style"), dict) else "",
            **_imported_timestamps(version, fallback_timestamp),
        })
        remember(version_map, version, version_id)

    _restore_default_versions(imported_resume_ids)

    for application in records["applications"]:
        app_id = _import_application(application, job_map, resume_map, version_map, fallback_timestamp)
        remember(application_map, application, app_id)

    for event in records["timeline"]:
        resume_id = _mapped_ref(resume_map, event.get("resume_id"), "resume_id")
        version_id = _mapped_ref(version_map, event.get("version_id"), "version_id")
        if version_id is not None:
            owner = db.query_one("SELECT resume_id FROM versions WHERE id = ?", (version_id,))
            owner_id = int(owner["resume_id"]) if owner else None
            if resume_id is None:
                resume_id = owner_id
            elif owner_id is not None and resume_id != owner_id:
                raise ValueError("备份中的时间线简历与版本不匹配")
        db.insert("timeline_events", {
            "application_id": _mapped_ref(application_map, event.get("application_id"), "application_id"),
            "resume_id": resume_id,
            "version_id": version_id,
            "kind": str(event.get("kind") or "note"),
            "from_status": event.get("from_status"),
            "to_status": event.get("to_status"),
            "message": str(event.get("message") or ""),
            "payload": jdumps(event.get("payload") if isinstance(event.get("payload"), dict) else {}),
            "created_at": str(event.get("created_at") or fallback_timestamp),
        })


def _restore_default_versions(resume_ids: list[int]) -> None:
    for resume_id in resume_ids:
        versions = db.query(
            "SELECT id, is_default FROM versions WHERE resume_id = ? ORDER BY is_default DESC, id",
            (resume_id,),
        )
        if versions:
            db.execute(
                "UPDATE versions SET is_default = (id = ?) WHERE resume_id = ?",
                (versions[0]["id"], resume_id),
            )
            continue
        resume = db.query_one("SELECT profile, lang, created_at, updated_at FROM resumes WHERE id = ?", (resume_id,))
        if resume:
            db.insert("versions", {
                "resume_id": resume_id,
                "name": "默认版本",
                "lang": resume["lang"],
                "profile": resume["profile"],
                "is_default": 1,
                "created_at": resume["created_at"],
                "updated_at": resume["updated_at"],
            })


def _import_application(
    application: dict[str, Any],
    job_map: dict[int, int],
    resume_map: dict[int, int],
    version_map: dict[int, int],
    fallback_timestamp: str,
) -> int:
    text_fields = ("company", "role", "city", "salary", "url", "contact", "note", "next_action", "jd_snapshot")
    fields = {key: str(application.get(key) or "") for key in text_fields}
    if not fields["company"] and not fields["role"]:
        raise ValueError("备份中的投递记录缺少公司与岗位")
    status = application.get("status") or "todo"
    if status not in STATUS_ORDER:
        raise ValueError("备份中的投递状态无效")
    resume_id = _mapped_ref(resume_map, application.get("resume_id"), "resume_id")
    version_id = _mapped_ref(version_map, application.get("version_id"), "version_id")
    if version_id is not None:
        owner = db.query_one("SELECT resume_id FROM versions WHERE id = ?", (version_id,))
        owner_id = int(owner["resume_id"]) if owner else None
        if resume_id is None:
            resume_id = owner_id
        elif owner_id is not None and resume_id != owner_id:
            raise ValueError("备份中的投递简历与版本不匹配")
    match_detail = _remap_match_detail(
        application.get("match_detail"),
        job_map=job_map,
        resume_map=resume_map,
        version_map=version_map,
    )
    snapshot = _remap_submission_snapshot(
        application.get("submission_snapshot"),
        job_map=job_map,
        resume_map=resume_map,
        version_map=version_map,
    )
    return db.insert("applications", {
        **fields,
        "channel": str(application.get("channel") or "manual"),
        "status": status,
        "resume_id": resume_id,
        "version_id": version_id,
        "jd_id": _mapped_ref(job_map, application.get("jd_id"), "jd_id"),
        "match_score": _finite_number(application.get("match_score"), "match_score"),
        "match_detail": jdumps(match_detail),
        "submission_snapshot": jdumps(snapshot) if isinstance(snapshot, dict) else "",
        "auto_match": int(bool(application.get("auto_match"))),
        "applied_at": application.get("applied_at"),
        "next_action_at": application.get("next_action_at"),
        "sort_order": _finite_number(application.get("sort_order"), "sort_order", default=0.0),
        **_imported_timestamps(application, fallback_timestamp),
    })


def cleanup_exports(keep: int = 200) -> int:
    """只保留最近 keep 个正式导出，并顺带清理 .part 半成品残留。"""
    from .exporting import PART_SUFFIX, cleanup_partials

    cleanup_partials()
    keep = max(0, int(keep))
    dated: list[tuple[float, Path]] = []
    for path in config.EXPORT_DIR.glob("*"):
        if path.name.endswith(PART_SUFFIX) or not path.is_file():
            continue
        try:
            dated.append((path.stat().st_mtime, path))
        except OSError:
            continue
    dated.sort(key=lambda pair: pair[0], reverse=True)
    removed = 0
    for _, path in dated[keep:]:
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed

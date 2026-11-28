"""备份快照（ZIP / JSON 导出）、在线恢复与导出目录清理。"""
from __future__ import annotations

import datetime
import io
import json
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from .. import config, db
from ..schemas import normalize_profile, profile_to_text
from ..utils import jdumps, norm_space, now_iso, now_stamp, safe_filename, sha1

MAX_RESTORE_BYTES = 64 * 1024 * 1024
REQUIRED_DB_TABLES = {"resumes", "versions", "job_descriptions", "applications"}


def backup(*, prefix: str = "ai-resume-backup") -> dict[str, Any]:
    ts = now_stamp()
    clean_prefix = safe_filename(prefix).rstrip("._-") or "ai-resume-backup"
    name = safe_filename(f"{clean_prefix}-{ts}.zip")
    target = config.BACKUP_DIR / name
    # 先用 sqlite 在线备份 API 产出一致性快照，再进 ZIP，避免并发写导致 WAL 撕裂备份。
    tmp_db = target.with_suffix(".tmp.db")
    try:
        dst = sqlite3.connect(tmp_db)
        try:
            db.get_conn().backup(dst)
        finally:
            dst.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, "app.db")
            if config.CONFIG_PATH.exists():
                try:
                    cfg = config.load_config()

                    def remove_secrets(value: Any) -> None:
                        """备份不包含任何配置分区里的密钥与访问口令，新增分区也自动生效。"""
                        if isinstance(value, dict):
                            for key in list(value):
                                if key.endswith(("api_key", "_token")):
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
                "counts": _counts_summary(),
            }
            zf.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
    finally:
        tmp_db.unlink(missing_ok=True)
    return {"filename": name, "path": str(target), "size": target.stat().st_size}


def backup_list() -> list[dict[str, Any]]:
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
                    "created_at": _mtime_iso(path),
                },
            )
        )
    entries.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in entries]


def _mtime_iso(path: Path) -> str:
    return datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%dT%H:%M:%S")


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
                }
                for r in repository.db.query("SELECT * FROM job_descriptions")
            ],
            "applications": every_page(repository.list_applications),
            "timeline": every_page(repository.timeline),
        }
    name = f"ai-resume-data-{now_iso().replace(':', '').replace('-', '')}.json"
    target = config.BACKUP_DIR / name
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"filename": name, "path": str(target), "size": target.stat().st_size}


def _preserve_existing_secrets(existing: Any, incoming: Any) -> Any:
    """用备份配置覆盖普通偏好，但若备份剔除了 api_key / *_token，自动保留本机原密钥。"""
    if isinstance(incoming, dict) and isinstance(existing, dict):
        merged: dict[str, Any] = {}
        for k, v in incoming.items():
            if k == "api_keys_omitted":
                continue
            if k.endswith(("api_key", "_token")) and not str(v or "").strip() and str(existing.get(k) or "").strip():
                merged[k] = existing[k]
            else:
                merged[k] = _preserve_existing_secrets(existing.get(k), v)
        for k, v in existing.items():
            if k.endswith(("api_key", "_token")) and k not in merged and str(v or "").strip():
                merged[k] = v
        return merged
    return incoming


def _counts_summary() -> dict[str, int]:
    return {
        "resumes": int((db.query_one("SELECT COUNT(*) c FROM resumes") or {"c": 0})["c"]),
        "versions": int((db.query_one("SELECT COUNT(*) c FROM versions") or {"c": 0})["c"]),
        "jobs": int((db.query_one("SELECT COUNT(*) c FROM job_descriptions") or {"c": 0})["c"]),
        "applications": int((db.query_one("SELECT COUNT(*) c FROM applications") or {"c": 0})["c"]),
    }


def restore_backup(
    *,
    filename: str = "",
    raw_bytes: bytes | None = None,
    source_name: str = "",
    mode: str = "replace",
    restore_config: bool = True,
) -> dict[str, Any]:
    """从备份包（.zip / .json）恢复数据；覆盖前自动生成 pre-restore 安全快照。"""
    from . import matching, repository

    if mode not in ("replace", "merge"):
        raise ValueError("mode 仅支持 replace 或 merge")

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
        tmp_probe = config.BACKUP_DIR / f".restore-probe-{now_stamp()}.db"
        restored_cfg: dict[str, Any] | None = None
        try:
            try:
                zf = zipfile.ZipFile(io.BytesIO(data_bytes))
            except zipfile.BadZipFile as exc:
                raise ValueError("无效的 ZIP 备份压缩包") from exc
            with zf:
                total_uncompressed = 0
                names = set()
                for info in zf.infolist():
                    norm_member = info.filename.replace("\\", "/")
                    if norm_member.startswith("/") or ".." in norm_member.split("/"):
                        raise ValueError(f"备份包包含非法路径：{info.filename}")
                    total_uncompressed += int(info.file_size or 0)
                    if total_uncompressed > MAX_RESTORE_BYTES * 2:
                        raise ValueError("备份包解压体积超过安全上限")
                    names.add(norm_member)
                if "app.db" not in names:
                    raise ValueError("ZIP 备份包内缺少 app.db")
                tmp_probe.write_bytes(zf.read("app.db"))
                if restore_config and "config.json" in names:
                    try:
                        parsed_cfg = json.loads(zf.read("config.json").decode("utf-8"))
                        if isinstance(parsed_cfg, dict):
                            restored_cfg = parsed_cfg
                    except Exception:  # noqa: BLE001
                        restored_cfg = None

            probe_conn = sqlite3.connect(tmp_probe)
            try:
                chk = probe_conn.execute("PRAGMA quick_check").fetchone()
                if not chk or str(chk[0]).lower() != "ok":
                    raise ValueError("备份数据库完整性校验未通过")
                tables = {
                    str(r[0])
                    for r in probe_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                if not (REQUIRED_DB_TABLES <= tables):
                    missing = sorted(REQUIRED_DB_TABLES - tables)
                    raise ValueError(f"备份数据库缺少核心业务表：{', '.join(missing)}")

                safety = backup(prefix="pre-restore")
                live_conn = db.get_conn()
                if live_conn.in_transaction:
                    live_conn.commit()
                probe_conn.backup(live_conn)
            finally:
                probe_conn.close()

            live_conn = db.get_conn()
            live_conn.execute("PRAGMA foreign_keys=ON")
            db.init_db()
            db._reindex_all()

            if restore_config and restored_cfg is not None:
                cur_cfg = config.load_config()
                merged_cfg = _preserve_existing_secrets(cur_cfg, restored_cfg)
                config.save_config(merged_cfg)

            return {
                "kind": "zip",
                "mode": "replace",
                "source": label,
                "safety_backup": safety["filename"],
                "counts": _counts_summary(),
            }
        finally:
            tmp_probe.unlink(missing_ok=True)

    if ext == ".json":
        try:
            payload = json.loads(data_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"JSON 解析失败：{exc}") from exc
        if not isinstance(payload, dict):
            raise ValueError("JSON 顶层必须是对象")

        if "resumes" not in payload and ("profile" in payload or "basics" in payload or "experiences" in payload):
            raw_prof = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
            prof = normalize_profile(raw_prof)
            title = str(payload.get("title") or prof["basics"].get("name") or "JSON 导入简历").strip()
            lang = str(payload.get("lang") or "zh") if payload.get("lang") in ("zh", "en") else "zh"
            tags = payload.get("tags") if isinstance(payload.get("tags"), list) else ["JSON导入"]
            created = repository.create_resume(title, prof, lang=lang, tags=tags)
            return {
                "kind": "single_resume_json",
                "mode": "merge",
                "source": label,
                "resume": created,
                "counts": _counts_summary(),
            }

        if "resumes" not in payload:
            raise ValueError("无法识别的 JSON 备份结构（需包含 resumes 或单份简历 profile/basics）")

        safety = backup(prefix="pre-restore")
        resume_map: dict[int, int] = {}
        version_map: dict[int, int] = {}
        job_map: dict[int, int] = {}

        with db.tx():
            if mode == "replace":
                db.execute("DELETE FROM timeline_events")
                db.execute("DELETE FROM applications")
                db.execute("DELETE FROM versions")
                db.execute("DELETE FROM resumes")
                db.execute("DELETE FROM job_descriptions")
                if db.has_fts():
                    db.execute("DELETE FROM search_index")

            for j in payload.get("jobs") or []:
                if not isinstance(j, dict) or not (j.get("company") or j.get("title")):
                    continue
                saved_job = matching.upsert_job(j, adapter=str(j.get("source") or "json"))
                if j.get("id") is not None:
                    job_map[int(j["id"])] = int(saved_job["id"])

            for r in payload.get("resumes") or []:
                if not isinstance(r, dict):
                    continue
                prof = normalize_profile(r.get("profile") or {})
                ts = now_iso()
                new_rid = db.insert(
                    "resumes",
                    {
                        "title": norm_space(str(r.get("title") or "导入简历")) or "导入简历",
                        "owner_name": norm_space(str(r.get("owner_name") or prof["basics"].get("name") or "")),
                        "lang": str(r.get("lang") or "zh"),
                        "profile": jdumps(prof),
                        "tags": jdumps(r.get("tags") if isinstance(r.get("tags"), list) else []),
                        "is_archived": 1 if r.get("is_archived") else 0,
                        "created_at": str(r.get("created_at") or ts),
                        "updated_at": str(r.get("updated_at") or ts),
                    },
                )
                if r.get("id") is not None:
                    resume_map[int(r["id"])] = new_rid

            for v in payload.get("versions") or []:
                if not isinstance(v, dict):
                    continue
                old_rid = v.get("resume_id")
                target_rid = resume_map.get(int(old_rid)) if old_rid is not None else None
                if not target_rid:
                    continue
                v_prof = normalize_profile(v.get("profile") or {})
                old_jid = v.get("jd_id")
                mapped_jid = job_map.get(int(old_jid)) if old_jid is not None else None
                ts = now_iso()
                c_style = v.get("custom_style")
                new_vid = db.insert(
                    "versions",
                    {
                        "resume_id": target_rid,
                        "name": norm_space(str(v.get("name") or "版本")) or "版本",
                        "template": str(v.get("template") or "cn_pro"),
                        "lang": str(v.get("lang") or "zh"),
                        "profile": jdumps(v_prof),
                        "note": norm_space(str(v.get("note") or "")),
                        "jd_id": mapped_jid,
                        "is_default": 1 if v.get("is_default") else 0,
                        "source_hash": sha1(profile_to_text(v_prof)),
                        "custom_style": jdumps(c_style) if isinstance(c_style, dict) else str(c_style or ""),
                        "created_at": str(v.get("created_at") or ts),
                        "updated_at": str(v.get("updated_at") or ts),
                    },
                )
                if v.get("id") is not None:
                    version_map[int(v["id"])] = new_vid

            for new_rid in resume_map.values():
                has_ver = db.query_one("SELECT id FROM versions WHERE resume_id = ? LIMIT 1", (new_rid,))
                if not has_ver:
                    r_item = repository.get_resume(new_rid)
                    repository.create_version(
                        new_rid,
                        name="默认版本",
                        template="cn_pro",
                        lang=r_item["lang"],
                        profile=r_item["profile"],
                        is_default=True,
                    )
                elif not db.query_one("SELECT id FROM versions WHERE resume_id = ? AND is_default = 1 LIMIT 1", (new_rid,)):
                    first_v = db.query_one("SELECT id FROM versions WHERE resume_id = ? ORDER BY id LIMIT 1", (new_rid,))
                    if first_v:
                        db.update("versions", int(first_v["id"]), {"is_default": 1})

            for a in payload.get("applications") or []:
                if not isinstance(a, dict) or not (a.get("company") or a.get("role")):
                    continue
                old_rid = a.get("resume_id")
                old_vid = a.get("version_id")
                old_jid = a.get("jd_id")
                repository.create_application(
                    {
                        **a,
                        "resume_id": resume_map.get(int(old_rid)) if old_rid is not None else None,
                        "version_id": version_map.get(int(old_vid)) if old_vid is not None else None,
                        "jd_id": job_map.get(int(old_jid)) if old_jid is not None else None,
                    }
                )

            db._reindex_all()

        return {
            "kind": "json",
            "mode": mode,
            "source": label,
            "safety_backup": safety["filename"],
            "counts": _counts_summary(),
        }

    raise ValueError("仅支持 .zip 或 .json 格式的备份文件")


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

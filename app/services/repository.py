"""数据仓储核心层：简历 / 版本 / 投递 / 时间线 CRUD，并统一聚合检索、对比与备份子模块。"""
from __future__ import annotations

import sqlite3
from typing import Any

from .. import config, db
from ..schemas import normalize_profile, profile_stats, profile_to_text
from ..utils import jdumps, jloads, norm_space, now_iso, sha1
from .backup_service import (
    MAX_RESTORE_BYTES,
    REQUIRED_DB_TABLES,
    backup,
    backup_list,
    cleanup_exports,
    export_all,
    restore_backup,
)
from .search_service import (
    _snippet,
    reindex_application,
    reindex_job,
    reindex_resume,
    reindex_version,
    search,
)
from .version_diff import DIFF_SECTIONS, diff_profiles

# ------------------------------------------------------------------ 简历


def _resume_versions_stats(ids: list[int]) -> tuple[dict[int, int], dict[int, dict[str, Any]]]:
    """批量取版本数与默认版本：列表页每行 2 次查询收敛为整页 2 次。"""
    counts: dict[int, int] = {}
    defaults: dict[int, dict[str, Any]] = {}
    ids = [int(i) for i in ids if i]
    if not ids:
        return counts, defaults
    marks = ", ".join("?" for _ in ids)
    for r in db.query(
        f"SELECT resume_id, COUNT(*) AS c FROM versions WHERE resume_id IN ({marks}) GROUP BY resume_id", ids
    ):
        counts[int(r["resume_id"])] = int(r["c"])
    for r in db.query(
        f"SELECT id, name, resume_id FROM versions WHERE resume_id IN ({marks}) AND is_default = 1", ids
    ):
        defaults[int(r["resume_id"])] = {"id": r["id"], "name": r["name"]}
    return counts, defaults


def _resume_row(
    row: sqlite3.Row,
    *,
    with_stats: bool = False,
    with_versions: bool = False,
    version_counts: dict[int, int] | None = None,
    default_versions: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    profile = normalize_profile(jloads(row["profile"], {}))
    item = {
        "id": row["id"],
        "title": row["title"],
        "owner_name": row["owner_name"] or profile["basics"].get("name") or "",
        "lang": row["lang"],
        "profile": profile,
        "tags": jloads(row["tags"], []),
        "is_archived": bool(row["is_archived"]),
        "revision": int(row["revision"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if with_stats:
        item["stats"] = profile_stats(profile)
        if version_counts is None or default_versions is None:
            version_counts, default_versions = _resume_versions_stats([int(row["id"])])
        resume_id = int(row["id"])
        item["version_count"] = version_counts.get(resume_id, 0)
        default = default_versions.get(resume_id)
        item["default_version"] = {"id": default["id"], "name": default["name"]} if default else None
    if with_versions:
        item["versions"] = list_versions(int(row["id"]))
    return item


def list_resumes(*, include_archived: bool = False, query: str = "", limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    sql = "SELECT * FROM resumes WHERE 1=1"
    params: list[Any] = []
    if not include_archived:
        sql += " AND is_archived = 0"
    if query.strip():
        sql += " AND (title LIKE ? ESCAPE '\\' OR owner_name LIKE ? ESCAPE '\\' OR profile LIKE ? ESCAPE '\\')"
        like = f"%{db.esc_like(query.strip())}%"
        params += [like, like, like]
    sql += " ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    rows = db.query(sql, params)
    counts, defaults = _resume_versions_stats([int(r["id"]) for r in rows])
    return [_resume_row(r, with_stats=True, version_counts=counts, default_versions=defaults) for r in rows]


def get_resume(resume_id: int, *, with_versions: bool = False) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM resumes WHERE id = ?", (resume_id,))
    if not row:
        raise KeyError(f"简历 {resume_id} 不存在")
    return _resume_row(row, with_stats=True, with_versions=with_versions)


def create_resume(
    title: str,
    profile: dict[str, Any] | None = None,
    *,
    lang: str = "zh",
    tags: list[str] | None = None,
    owner_name: str = "",
) -> dict[str, Any]:
    prof = normalize_profile(profile or {})
    ts = now_iso()
    with db.tx():
        resume_id = db.insert(
            "resumes",
            {
                "title": norm_space(title) or "未命名简历",
                "owner_name": norm_space(owner_name) or prof["basics"].get("name") or "",
                "lang": lang,
                "profile": jdumps(prof),
                "tags": jdumps(tags or []),
                "is_archived": 0,
                "created_at": ts,
                "updated_at": ts,
            },
        )
        item = get_resume(resume_id)
        reindex_resume(resume_id)
        log_event(resume_id=resume_id, kind="create", message=f"创建简历「{item['title']}」")
        if not db.query_one("SELECT id FROM versions WHERE resume_id = ? LIMIT 1", (resume_id,)):
            create_version(
                resume_id, name="默认版本", template="cn_pro", lang=lang, profile=prof, is_default=True
            )
    return item


class ResumeRevisionConflict(RuntimeError):
    def __init__(self, current_revision: int, message: str = "简历已被其他操作更新，请核对最新内容后再保存"):
        super().__init__(message)
        self.current_revision = current_revision


def update_resume(
    resume_id: int, patch: dict[str, Any], *, expected_revision: int | None = None
) -> dict[str, Any]:
    with db.tx():
        current = get_resume(resume_id)
        revision = current["revision"]
        if expected_revision is not None and revision != expected_revision:
            raise ResumeRevisionConflict(revision)
        data: dict[str, Any] = {"updated_at": now_iso(), "revision": revision + 1}
        if "title" in patch and patch["title"] is not None:
            data["title"] = norm_space(str(patch["title"])) or current["title"]
        if patch.get("lang"):
            data["lang"] = str(patch["lang"])
        if "tags" in patch and patch["tags"] is not None:
            data["tags"] = jdumps(patch["tags"] if isinstance(patch["tags"], list) else [])
        if "is_archived" in patch and patch["is_archived"] is not None:
            data["is_archived"] = 1 if patch["is_archived"] else 0
        if "profile" in patch and patch["profile"] is not None:
            prof = normalize_profile(patch["profile"])
            data["profile"] = jdumps(prof)
            data["owner_name"] = prof["basics"].get("name") or current["owner_name"]
        db.update("resumes", resume_id, data)
        item = get_resume(resume_id)
        reindex_resume(resume_id)
    return item


def delete_resume(resume_id: int) -> None:
    with db.tx():
        db.fts_delete("resume", resume_id)
        for row in db.query("SELECT id FROM versions WHERE resume_id = ?", (resume_id,)):
            db.fts_delete("version", int(row["id"]))
        db.execute("DELETE FROM resumes WHERE id = ?", (resume_id,))
        log_event(resume_id=None, kind="delete", message=f"删除简历 #{resume_id}")


# ------------------------------------------------------------------ 版本（3.1 / 3.2）


def _version_row(row: sqlite3.Row, *, with_profile: bool = True) -> dict[str, Any]:
    item = {
        "id": row["id"],
        "resume_id": row["resume_id"],
        "name": row["name"],
        "template": row["template"],
        "lang": row["lang"],
        "note": row["note"],
        "jd_id": row["jd_id"],
        "is_default": bool(row["is_default"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "source_hash": row["source_hash"] if "source_hash" in row.keys() else "",  # noqa: SIM118
        "custom_style": jloads(row["custom_style"], None) if "custom_style" in row.keys() and row["custom_style"] else None,  # noqa: SIM118
    }
    if with_profile:
        profile = normalize_profile(jloads(row["profile"], {}))
        item["profile"] = profile
        item["stats"] = profile_stats(profile)
    return item


def list_versions(resume_id: int) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT * FROM versions WHERE resume_id = ? ORDER BY is_default DESC, created_at DESC, id DESC",
        (resume_id,),
    )
    return [_version_row(r, with_profile=False) for r in rows]


def get_version(version_id: int, *, with_profile: bool = True) -> dict[str, Any]:
    row = db.query_one(
        "SELECT v.*, (SELECT COUNT(*) FROM applications a WHERE a.version_id = v.id) AS used_count FROM versions v WHERE v.id = ?",
        (version_id,),
    )
    if not row:
        raise KeyError(f"版本 {version_id} 不存在")
    item = _version_row(row, with_profile=with_profile)
    item["used_count"] = row["used_count"]
    applications = db.query(
        "SELECT id, company, role, status, applied_at FROM applications WHERE version_id = ? ORDER BY id DESC",
        (version_id,),
    )
    item["applications"] = [dict(a) for a in applications]
    return item


def create_version(
    resume_id: int,
    *,
    name: str,
    template: str = "cn_pro",
    lang: str = "zh",
    profile: dict[str, Any] | None = None,
    note: str = "",
    jd_id: int | None = None,
    is_default: bool = False,
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base = get_resume(resume_id)
    prof = normalize_profile(profile if profile is not None else base["profile"])
    text = profile_to_text(prof)
    source_hash = sha1(text)
    ts = now_iso()

    existing = db.query_one(
        "SELECT * FROM versions WHERE resume_id = ? AND name = ?", (resume_id, norm_space(name))
    )
    payload = {
        "resume_id": resume_id,
        "name": norm_space(name) or f"版本 {ts}",
        "template": template,
        "lang": lang,
        "profile": jdumps(prof),
        "note": norm_space(note),
        "jd_id": jd_id,
        "is_default": 1 if is_default else 0,
        "source_hash": source_hash,
        "custom_style": jdumps(custom_style) if custom_style else "",
        "updated_at": ts,
    }
    with db.tx():
        if is_default:
            db.execute("UPDATE versions SET is_default = 0 WHERE resume_id = ?", (resume_id,))
        if existing:
            base_name = payload["name"]
            n = 2
            while db.query_one(
                "SELECT id FROM versions WHERE resume_id = ? AND name = ?", (resume_id, f"{base_name} ({n})")
            ):
                n += 1
            payload["name"] = f"{base_name} ({n})"
            version_id = db.insert("versions", {**payload, "created_at": ts})
        else:
            version_id = db.insert("versions", {**payload, "created_at": ts})
        if not db.query_one("SELECT id FROM versions WHERE resume_id = ? AND is_default = 1", (resume_id,)):
            db.execute("UPDATE versions SET is_default = 1 WHERE id = ?", (version_id,))
        version = get_version(version_id)
        reindex_version(version_id)
        log_event(
            resume_id=resume_id,
            version_id=version_id,
            kind="version",
            message=f"保存版本「{version['name']}」（{template} / {lang}）",
        )
    return version


def update_version(version_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {"updated_at": now_iso()}
    if patch.get("name"):
        data["name"] = norm_space(str(patch["name"]))
    if patch.get("template"):
        data["template"] = str(patch["template"])
    if patch.get("lang"):
        data["lang"] = str(patch["lang"])
    if "note" in patch and patch["note"] is not None:
        data["note"] = norm_space(str(patch["note"]))
    if "jd_id" in patch:
        data["jd_id"] = patch["jd_id"]
    if "custom_style" in patch:
        data["custom_style"] = jdumps(patch["custom_style"]) if patch["custom_style"] else ""
    if patch.get("profile") is not None:
        prof = normalize_profile(patch["profile"])
        data["profile"] = jdumps(prof)
        data["source_hash"] = sha1(profile_to_text(prof))
    with db.tx():
        if patch.get("is_default"):
            row = db.query_one("SELECT resume_id FROM versions WHERE id = ?", (version_id,))
            if row:
                db.execute("UPDATE versions SET is_default = 0 WHERE resume_id = ?", (row["resume_id"],))
            data["is_default"] = 1
        db.update("versions", version_id, data)
        version = get_version(version_id)
        reindex_version(version_id)
    return version


def delete_version(version_id: int) -> None:
    with db.tx():
        db.fts_delete("version", version_id)
        db.execute("DELETE FROM versions WHERE id = ?", (version_id,))


def latest_version(resume_id: int) -> dict[str, Any] | None:
    row = db.query_one(
        "SELECT * FROM versions WHERE resume_id = ? ORDER BY is_default DESC, created_at DESC, id DESC LIMIT 1",
        (resume_id,),
    )
    return _version_row(row) if row else None


def get_default_profile(resume_id: int | None = None) -> dict[str, Any]:
    """匹配打分的默认简历：指定简历 -> 其默认版本；否则全局最新版本。"""
    if resume_id:
        version = latest_version(resume_id)
        if version:
            return version["profile"]
        return get_resume(resume_id)["profile"]
    row = db.query_one("SELECT profile FROM versions ORDER BY id DESC LIMIT 1")
    if row:
        return normalize_profile(jloads(row["profile"], {}))
    row = db.query_one("SELECT profile FROM resumes ORDER BY id DESC LIMIT 1")
    return normalize_profile(jloads(row["profile"], {})) if row else normalize_profile({})


def resolve_resume_material(
    resume_id: int | None = None, version_id: int | None = None
) -> dict[str, Any] | None:
    """Resolve the content, render options and identifiers from one source."""
    version = get_version(int(version_id)) if version_id else None
    if version:
        if resume_id and int(resume_id) != version["resume_id"]:
            raise ValueError("所选版本不属于这份简历")
        resume_id = version["resume_id"]
    if not resume_id:
        return None
    resume = get_resume(int(resume_id))
    source = version or resume
    render = config.load_config()["render"]
    return {
        "resume_id": resume["id"],
        "version_id": version["id"] if version else None,
        "title": resume["title"],
        "name": version["name"] if version else "主简历",
        "profile": source["profile"],
        "template": version["template"] if version else render["default_template"],
        "lang": source["lang"],
        "custom_style": version.get("custom_style") if version else None,
        "page_size": render["page_size"],
        "revision": source.get("revision", source["updated_at"]),
        "profile_hash": sha1(jdumps(source["profile"])),
    }


def match_application_material(
    material: dict[str, Any], jd: str, result: dict[str, Any] | None = None
) -> dict[str, Any]:
    if result is None:
        from ..analysis import match_resume_to_jd
        from .semantic import SemanticSession

        result = match_resume_to_jd(material["profile"], jd, semantic_session=SemanticSession())
    semantic = result.get("semantic_details") or {}
    return {
        **result,
        "source": {
            "resume_id": material["resume_id"],
            "version_id": material["version_id"],
            "revision": material["revision"],
            "profile_hash": material["profile_hash"],
            "jd_hash": sha1(jd),
            "algorithm": "resume_match_v1",
            "semantic_mode": semantic.get("semantic_mode", "tfidf"),
            "model": semantic.get("embedding_model") or None,
        },
    }


# ------------------------------------------------------------------ 投递看板（3.3 / 3.2）


def _application_refs(rows: list[sqlite3.Row]) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    """批量取投递关联的版本/简历：每行 2 次查询收敛为整页 2 次（按 id 建映射）。"""
    version_ids = sorted({int(r["version_id"]) for r in rows if r["version_id"]})
    resume_ids = sorted({int(r["resume_id"]) for r in rows if r["resume_id"]})
    versions: dict[int, dict[str, Any]] = {}
    resumes: dict[int, dict[str, Any]] = {}
    if version_ids:
        marks = ", ".join("?" for _ in version_ids)
        for v in db.query(
            f"SELECT id, name, template, lang FROM versions WHERE id IN ({marks})", version_ids
        ):
            versions[int(v["id"])] = dict(v)
    if resume_ids:
        marks = ", ".join("?" for _ in resume_ids)
        for r in db.query(
            f"SELECT id, title FROM resumes WHERE id IN ({marks})", resume_ids
        ):
            resumes[int(r["id"])] = dict(r)
    return versions, resumes


def _application_row(
    row: sqlite3.Row,
    *,
    versions: dict[int, dict[str, Any]] | None = None,
    resumes: dict[int, dict[str, Any]] | None = None,
    include_submission: bool = True,
) -> dict[str, Any]:
    if versions is None or resumes is None:
        versions, resumes = _application_refs([row])
    version = versions.get(int(row["version_id"])) if row["version_id"] else None
    resume = resumes.get(int(row["resume_id"])) if row["resume_id"] else None
    return {
        "id": row["id"],
        "company": row["company"],
        "role": row["role"],
        "channel": row["channel"],
        "status": row["status"],
        "city": row["city"],
        "salary": row["salary"],
        "url": row["url"],
        "resume_id": row["resume_id"],
        "version_id": row["version_id"],
        "jd_id": row["jd_id"],
        "match_score": row["match_score"],
        "match_detail": jloads(row["match_detail"], {}),
        "jd_snapshot": row["jd_snapshot"] if "jd_snapshot" in row.keys() else "",  # noqa: SIM118
        "submission_snapshot": jloads(row["submission_snapshot"], None) if include_submission else None,
        "auto_match": bool(row["auto_match"]),
        "contact": row["contact"],
        "note": row["note"],
        "applied_at": row["applied_at"],
        "next_action": row["next_action"],
        "next_action_at": row["next_action_at"],
        "sort_order": row["sort_order"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "version": version,
        "resume": resume,
    }


def _application_filter(status: str, query: str, resume_id: int | None) -> tuple[str, list[Any]]:
    sql = " WHERE 1=1"
    params: list[Any] = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if resume_id is not None:
        sql += " AND resume_id = ?"
        params.append(resume_id)
    if query.strip():
        sql += " AND (company LIKE ? ESCAPE '\\' OR role LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\')"
        like = f"%{db.esc_like(query.strip())}%"
        params += [like, like, like]
    return sql, params


def list_applications(
    *, status: str = "", query: str = "", resume_id: int | None = None, limit: int = 200, offset: int = 0,
    include_submission: bool = True,
) -> list[dict[str, Any]]:
    where, params = _application_filter(status, query, resume_id)
    rows = db.query(
        "SELECT * FROM applications" + where + " ORDER BY sort_order ASC, id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    versions, resumes = _application_refs(rows)
    return [_application_row(r, versions=versions, resumes=resumes, include_submission=include_submission) for r in rows]


def board(*, query: str = "", resume_id: int | None = None, limit: int = 40) -> dict[str, Any]:
    """3.3 看板视图：按状态分组。"""
    from ..lexicon import STATUS_LABELS, STATUS_ORDER

    where, params = _application_filter("", query, resume_id)
    with db.read_snapshot():
        counts = {
            row["status"]: row["count"]
            for row in db.query("SELECT status, COUNT(*) AS count FROM applications" + where + " GROUP BY status", params)
        }
        columns = []
        for status in STATUS_ORDER:
            items = list_applications(status=status, query=query, resume_id=resume_id, limit=limit, include_submission=False)
            columns.append({
                "status": status,
                "label": STATUS_LABELS[status],
                "count": counts.get(status, 0),
                "records": items,
                "items": items,
            })
    total = sum(counts.values())
    interview = counts.get("interview", 0)
    offers = counts.get("offer", 0)
    return {
        "columns": columns,
        "total": total,
        "stats": {
            "interview_rate": round((interview + offers) / max(1, total) * 100, 1),
            "interview_count": interview,
            "offer_count": offers,
        },
    }


def get_application(app_id: int) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM applications WHERE id = ?", (app_id,))
    if not row:
        raise KeyError(f"投递记录 {app_id} 不存在")
    return _application_row(row)


def get_job_snapshot(job_id: int) -> str:
    """取岗位库里的 JD 原文，用于投递时做快照。"""
    row = db.query_one("SELECT raw_text FROM job_descriptions WHERE id = ?", (job_id,))
    return (row["raw_text"] or "") if row else ""


def _set_application_match(
    draft: dict[str, Any], material: dict[str, Any] | None, *, refresh: bool
) -> None:
    jd = draft["jd_snapshot"]
    detail = draft.get("match_detail") or {}
    provenance = detail.get("source") or {}
    matches = bool(material and provenance) and (
        provenance.get("resume_id") == material["resume_id"]
        and provenance.get("version_id") == material["version_id"]
        and provenance.get("profile_hash") == material["profile_hash"]
        and provenance.get("revision") == material["revision"]
        and provenance.get("jd_hash") == sha1(jd)
    )
    if draft["auto_match"] and refresh and material and jd and not matches:
        detail = match_application_material(material, jd)
        draft.update(match_score=detail["score"], match_detail=detail)
    elif provenance and not matches:
        draft.update(match_score=None, match_detail={})


def _submission_snapshot(draft: dict[str, Any], material: dict[str, Any] | None, now: str) -> str:
    match_detail = draft.get("match_detail") or {}
    return jdumps({
        "captured_at": now,
        "applied_at": draft["applied_at"],
        "company": draft["company"],
        "role": draft["role"],
        "url": draft["url"],
        "jd_id": draft["jd_id"],
        "jd_text": draft["jd_snapshot"],
        "resume": material,
        "match": {
            "score": draft["match_score"],
            "breakdown": match_detail.get("breakdown"),
            "source": match_detail.get("source"),
        },
    })


def create_application(data: dict[str, Any], *, record_submission: bool = True) -> dict[str, Any]:
    from ..lexicon import STATUS_ORDER

    status = str(data.get("status") or "todo")
    if status not in STATUS_ORDER:
        status = "todo"
    ts = now_iso()
    payload = {
        "company": norm_space(str(data.get("company") or "")),
        "role": norm_space(str(data.get("role") or "")),
        "channel": norm_space(str(data.get("channel") or "manual")) or "manual",
        "status": status,
        "city": norm_space(str(data.get("city") or "")),
        "salary": norm_space(str(data.get("salary") or "")),
        "url": norm_space(str(data.get("url") or "")),
        "resume_id": data.get("resume_id"),
        "version_id": data.get("version_id"),
        "jd_id": data.get("jd_id"),
        "match_score": data.get("match_score"),
        "match_detail": data.get("match_detail") or {},
        "jd_snapshot": str(data.get("jd_snapshot") or "").strip(),
        "auto_match": int(bool(data.get("auto_match"))),
        "contact": norm_space(str(data.get("contact") or "")),
        "note": norm_space(str(data.get("note") or "")),
        "applied_at": data.get("applied_at") or (ts[:10] if status != "todo" else None),
        "next_action": norm_space(str(data.get("next_action") or "")),
        "next_action_at": data.get("next_action_at"),
        "sort_order": float(data.get("sort_order") or 0),
        "created_at": ts,
        "updated_at": ts,
    }
    if not payload["company"] and not payload["role"]:
        raise ValueError("公司与岗位至少填写一个")
    with db.tx():
        material = resolve_resume_material(payload["resume_id"], payload["version_id"])
        if material:
            payload["resume_id"] = material["resume_id"]
        if not payload["jd_snapshot"] and payload["jd_id"]:
            payload["jd_snapshot"] = get_job_snapshot(int(payload["jd_id"]))
        if record_submission:
            _set_application_match(payload, material, refresh=True)
            if payload["applied_at"]:
                payload["submission_snapshot"] = _submission_snapshot(payload, material, ts)
        payload["match_detail"] = jdumps(payload["match_detail"])
        app_id = db.insert("applications", payload)
        item = get_application(app_id)
        log_event(
            application_id=app_id,
            resume_id=item["resume_id"],
            version_id=item["version_id"],
            kind="create",
            to_status=item["status"],
            message=f"新建投递：{item['company']} · {item['role']}",
        )
        reindex_application(app_id)
    return item


def update_application(app_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with db.tx():
        return _update_application(app_id, patch)


def move_application(app_id: int, status: str, before_id: int | None = None) -> dict[str, Any]:
    from ..lexicon import STATUS_ORDER

    if status not in STATUS_ORDER:
        raise ValueError("投递状态不合法")
    with db.tx():
        current = get_application(app_id)
        if before_id == app_id and current["status"] == status:
            return current
        peers = db.query(
            "SELECT id, sort_order FROM applications WHERE status = ? AND id != ? ORDER BY sort_order, id DESC",
            (status, app_id),
        )
        ids = [row["id"] for row in peers]
        if before_id is not None and before_id not in ids:
            raise ValueError("目标卡片已不在该列，请刷新看板")
        index = ids.index(before_id) if before_id is not None else len(ids)
        left = peers[index - 1]["sort_order"] if index else None
        right = peers[index]["sort_order"] if index < len(peers) else None
        if left is None:
            order = (right or 0) - 10
        elif right is None:
            order = left + 10
        else:
            order = left / 2 + right / 2
            if not left < order < right:
                ids.insert(index, app_id)
                db.executemany(
                    "UPDATE applications SET sort_order = ? WHERE id = ?",
                    ((position * 10, row_id) for position, row_id in enumerate(ids) if row_id != app_id),
                )
                order = index * 10
        return _update_application(app_id, {"status": status, "sort_order": order})


def _update_application(app_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    from ..lexicon import STATUS_LABELS, STATUS_ORDER

    current = get_application(app_id)
    now = now_iso()
    data: dict[str, Any] = {"updated_at": now}
    for field in ("company", "role", "channel", "city", "salary", "url", "contact", "note", "next_action"):
        if field in patch and patch[field] is not None:
            data[field] = norm_space(str(patch[field]))
    for field in ("resume_id", "version_id", "jd_id", "match_score", "next_action_at", "applied_at"):
        if field in patch:
            data[field] = patch[field]
    if "jd_snapshot" in patch and patch["jd_snapshot"] is not None:
        data["jd_snapshot"] = str(patch["jd_snapshot"]).strip()
    elif "jd_id" in data and data["jd_id"] != current["jd_id"]:
        data["jd_snapshot"] = get_job_snapshot(data["jd_id"]) if data["jd_id"] else ""
    if "match_detail" in patch and patch["match_detail"] is not None:
        data["match_detail"] = patch["match_detail"]
    elif "match_score" in data:
        data["match_detail"] = {}
    if "auto_match" in patch and patch["auto_match"] is not None:
        data["auto_match"] = int(bool(patch["auto_match"]))
    if "sort_order" in patch and patch["sort_order"] is not None:
        data["sort_order"] = float(patch["sort_order"])
    if patch.get("status") in STATUS_ORDER:
        data["status"] = patch["status"]
    status_changed = data.get("status", current["status"]) != current["status"]
    if status_changed and data["status"] != "todo" and not (data.get("applied_at") or current["applied_at"]):
        data["applied_at"] = now[:10]
    entering_submission = not (current["submission_snapshot"] or current["applied_at"]) and bool(data.get("applied_at"))
    relevant = ("resume_id", "version_id", "jd_id", "jd_snapshot", "auto_match", "match_detail")
    if entering_submission or any(key in data and data[key] != current[key] for key in relevant):
        draft = {**current, **data}
        material = resolve_resume_material(draft["resume_id"], draft["version_id"])
        if material and not draft["resume_id"]:
            draft["resume_id"] = data["resume_id"] = material["resume_id"]
        _set_application_match(draft, material, refresh=True)
        data.update(match_score=draft["match_score"], match_detail=draft["match_detail"])
        if entering_submission:
            data["submission_snapshot"] = _submission_snapshot(draft, material, now)
    if "match_detail" in data:
        data["match_detail"] = jdumps(data["match_detail"])
    db.update("applications", app_id, data)
    item = get_application(app_id)
    if status_changed:
        log_event(
            application_id=app_id,
            resume_id=item["resume_id"],
            version_id=item["version_id"],
            kind="status",
            from_status=current["status"],
            to_status=item["status"],
            message=f"状态：{STATUS_LABELS.get(current['status'], current['status'])} → {STATUS_LABELS.get(item['status'], item['status'])}",
        )
    reindex_application(app_id)
    return item


def delete_application(app_id: int) -> None:
    with db.tx():
        db.fts_delete("application", app_id)
        db.execute("DELETE FROM applications WHERE id = ?", (app_id,))


# ------------------------------------------------------------------ 时间线（3.4）


def log_event(
    *,
    kind: str,
    message: str,
    application_id: int | None = None,
    resume_id: int | None = None,
    version_id: int | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    with db.tx():
        event_id = db.insert(
            "timeline_events",
            {
                "application_id": application_id,
                "resume_id": resume_id,
                "version_id": version_id,
                "kind": kind,
                "from_status": from_status,
                "to_status": to_status,
                "message": message,
                "payload": jdumps(payload or {}),
                "created_at": now_iso(),
            },
        )
        if application_id and db.query_one("SELECT id FROM applications WHERE id = ?", (application_id,)):
            reindex_application(int(application_id))
    return event_id


def timeline(
    *, application_id: int | None = None, resume_id: int | None = None, limit: int = 200, offset: int = 0
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM timeline_events WHERE 1=1"
    params: list[Any] = []
    if application_id:
        sql += " AND application_id = ?"
        params.append(application_id)
    if resume_id:
        sql += " AND resume_id = ?"
        params.append(resume_id)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend((limit, offset))
    rows = db.query(sql, params)
    out = []
    for row in rows:
        item = dict(row)
        item["payload"] = jloads(row["payload"], {})
        out.append(item)
    return out


__all__ = [
    "DIFF_SECTIONS",
    "MAX_RESTORE_BYTES",
    "REQUIRED_DB_TABLES",
    "_snippet",
    "backup",
    "backup_list",
    "board",
    "cleanup_exports",
    "config",
    "create_application",
    "create_resume",
    "create_version",
    "db",
    "delete_application",
    "delete_resume",
    "delete_version",
    "diff_profiles",
    "export_all",
    "get_application",
    "get_default_profile",
    "get_job_snapshot",
    "get_resume",
    "get_version",
    "latest_version",
    "list_applications",
    "list_resumes",
    "list_versions",
    "log_event",
    "reindex_application",
    "reindex_job",
    "reindex_resume",
    "reindex_version",
    "restore_backup",
    "search",
    "timeline",
    "update_application",
    "update_resume",
    "update_version",
]

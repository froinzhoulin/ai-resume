"""全文检索与索引维护（FTS5 trigram + LIKE 双引擎兜底，覆盖简历/版本/岗位/投递）。"""
from __future__ import annotations

import re
import sqlite3
from html import escape
from typing import Any
from urllib.parse import quote

from .. import db
from ..lexicon import STATUS_LABELS
from ..schemas import normalize_profile, profile_to_text
from ..utils import dedupe, jloads, norm_space


def reindex_resume(resume_id: int) -> None:
    from . import repository

    resume = repository.get_resume(resume_id)
    db.fts_upsert("resume", resume_id, resume["title"], profile_to_text(resume["profile"]))


def reindex_version(version_id: int) -> None:
    from . import repository

    version = repository.get_version(version_id)
    title = f"{version['name']}"
    db.fts_upsert("version", version_id, title, profile_to_text(version["profile"]))


def reindex_job(job_id: int) -> None:
    row = db.query_one("SELECT id, company, title, city, salary, raw_text FROM job_descriptions WHERE id = ?", (job_id,))
    if not row:
        db.fts_delete("job", job_id)
        return
    title = " · ".join(x for x in (row["company"], row["title"]) if x) or f"岗位 #{job_id}"
    body = " ".join(x for x in (row["company"], row["title"], row["city"], row["salary"], row["raw_text"]) if x)
    db.fts_upsert("job", job_id, title, body)


def reindex_application(app_id: int) -> None:
    row = db.query_one(
        "SELECT id, company, role, city, salary, contact, note, next_action, jd_snapshot FROM applications WHERE id = ?",
        (app_id,),
    )
    if not row:
        db.fts_delete("application", app_id)
        return
    ev_msgs = " ".join(
        r["message"] for r in db.query("SELECT message FROM timeline_events WHERE application_id = ?", (app_id,)) if r["message"]
    )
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
    db.fts_upsert("application", app_id, title, body)


def _fts_phrase(term: str) -> str:
    """把查询串安全包裹成 FTS5 短语字面量，防止内嵌双引号触发语法错误。"""
    return '"' + term.replace('"', '""') + '"'


def _enrich_search_links(items: list[dict[str, Any]]) -> None:
    """按实体分组批量补齐 link 与 subtitle，避免每条命中单独发 1 次 SQL（N+1）。"""
    if not items:
        return
    by_entity: dict[str, list[int]] = {}
    for item in items:
        by_entity.setdefault(str(item["entity"]), []).append(int(item["ref_id"]))

    resume_rows: dict[int, sqlite3.Row] = {}
    if by_entity.get("resume"):
        ids = sorted(set(by_entity["resume"]))
        marks = ", ".join("?" for _ in ids)
        for r in db.query(f"SELECT id, title, updated_at FROM resumes WHERE id IN ({marks})", ids):
            resume_rows[int(r["id"])] = r

    version_rows: dict[int, sqlite3.Row] = {}
    if by_entity.get("version"):
        ids = sorted(set(by_entity["version"]))
        marks = ", ".join("?" for _ in ids)
        for r in db.query(
            f"SELECT v.id, v.name, v.resume_id, r.title AS resume_title FROM versions v"
            f" LEFT JOIN resumes r ON r.id = v.resume_id WHERE v.id IN ({marks})",
            ids,
        ):
            version_rows[int(r["id"])] = r

    job_rows: dict[int, sqlite3.Row] = {}
    if by_entity.get("job"):
        ids = sorted(set(by_entity["job"]))
        marks = ", ".join("?" for _ in ids)
        for r in db.query(f"SELECT id, company, title, city, salary FROM job_descriptions WHERE id IN ({marks})", ids):
            job_rows[int(r["id"])] = r

    app_rows: dict[int, sqlite3.Row] = {}
    if by_entity.get("application"):
        ids = sorted(set(by_entity["application"]))
        marks = ", ".join("?" for _ in ids)
        for r in db.query(f"SELECT id, status, city, updated_at FROM applications WHERE id IN ({marks})", ids):
            app_rows[int(r["id"])] = r

    for item in items:
        ref_id = int(item["ref_id"])
        ent = item["entity"]
        if ent == "resume" and ref_id in resume_rows:
            row = resume_rows[ref_id]
            item["link"] = f"/resumes/{row['id']}"
            item["subtitle"] = row["updated_at"]
        elif ent == "version" and ref_id in version_rows:
            row = version_rows[ref_id]
            item["link"] = f"/resumes/{row['resume_id']}?version={row['id']}"
            item["subtitle"] = f"版本 · {row['resume_title'] or ''}"
        elif ent == "job" and ref_id in job_rows:
            row = job_rows[ref_id]
            kw = quote(str(row["title"] or row["company"] or ""), safe="")
            item["link"] = f"/jobs?q={kw}&job_id={row['id']}"
            item["subtitle"] = " · ".join(x for x in ("岗位库", row["city"], row["salary"]) if x)
        elif ent == "application" and ref_id in app_rows:
            row = app_rows[ref_id]
            st_label = STATUS_LABELS.get(row["status"], row["status"])
            item["link"] = f"/applications/{row['id']}"
            item["subtitle"] = " · ".join(x for x in ("投递", st_label, row["city"]) if x)


def search(query: str, *, limit: int = 40, entity: str = "") -> dict[str, Any]:
    """3.5 全文检索。

    FTS5 使用 trigram 分词器：中文/英文都按 3 字符子串建索引，因此
    「分库分表」这类词组可以直接命中。trigram 要求查询词 >= 3 字符，
    更短的查询或含短词的多词查询自动退回 LIKE（同时覆盖简历/版本/岗位/投递，并尊重 entity 过滤）。
    """
    q = norm_space(query)
    if not q:
        return {"query": q, "total": 0, "items": [], "engine": "fts5" if db.has_fts() else "like"}
    engine = "fts5" if db.has_fts() else "like"
    items: list[dict[str, Any]] = []
    rows: list[Any] = []
    raw_terms = dedupe([t for t in re.split(r"[\s,，;；/、]+", q) if t])[:10]
    highlights: list[str] = raw_terms or [q]

    if engine == "fts5" and len(q) >= 3:
        base_sql = (
            "SELECT entity, ref_id, title, body, bm25(search_index) AS rank"
            " FROM search_index WHERE search_index MATCH ?"
        )
        variants: list[tuple[str, list[str]]] = [(_fts_phrase(q), [q])]
        if len(raw_terms) > 1 and all(len(t) >= 3 for t in raw_terms):
            variants.append((" AND ".join(_fts_phrase(t) for t in raw_terms), raw_terms))
            variants.append((" OR ".join(_fts_phrase(t) for t in raw_terms), raw_terms))
        elif len(raw_terms) == 1:
            from ..analysis import tokenize

            long_tokens = dedupe([t for t in tokenize(q) if len(t) >= 3])[:10]
            if len(long_tokens) > 1:
                variants.append((" AND ".join(_fts_phrase(t) for t in long_tokens), long_tokens))
                variants.append((" OR ".join(_fts_phrase(t) for t in long_tokens), long_tokens))
        for expr, expr_highlights in variants:
            params: list[Any] = [expr]
            sql = base_sql
            if entity:
                sql += " AND entity = ?"
                params.append(entity)
            sql += " ORDER BY rank LIMIT ?"
            params.append(limit)
            try:
                rows = db.query(sql, params)
            except sqlite3.OperationalError:
                engine = "like"
                rows = []
                break
            if rows:
                highlights = expr_highlights
                break
    elif engine == "fts5":
        engine = "like"

    for row in rows:
        items.append(
            {
                "entity": row["entity"],
                "ref_id": row["ref_id"],
                "title": row["title"],
                "snippet": _snippet(row["body"] or "", highlights),
                "rank": round(float(row["rank"] or 0), 3),
            }
        )

    if not items:
        terms = raw_terms or [q]
        if engine == "fts5":
            engine = "fts5+like"
        if entity in ("", "resume"):
            where_resume = " AND ".join("(title LIKE ? ESCAPE '\\' OR profile LIKE ? ESCAPE '\\')" for _ in terms)
            r_params: list[Any] = []
            for t in terms:
                like = f"%{db.esc_like(t)}%"
                r_params.extend([like, like])
            r_params.append(limit)
            for row in db.query(
                f"SELECT id, title, profile FROM resumes WHERE {where_resume} ORDER BY updated_at DESC LIMIT ?",
                r_params,
            ):
                items.append(
                    {
                        "entity": "resume",
                        "ref_id": row["id"],
                        "title": row["title"],
                        "snippet": _snippet(_profile_text(row["profile"]), terms),
                        "rank": 0.0,
                    }
                )
        remaining = limit - len(items)
        if remaining > 0 and entity in ("", "version"):
            where_ver = " AND ".join(
                "(name LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\' OR profile LIKE ? ESCAPE '\\')" for _ in terms
            )
            v_params: list[Any] = []
            for t in terms:
                like = f"%{db.esc_like(t)}%"
                v_params.extend([like, like, like])
            v_params.append(remaining)
            for row in db.query(
                f"SELECT id, name, profile FROM versions WHERE {where_ver} ORDER BY created_at DESC LIMIT ?",
                v_params,
            ):
                items.append(
                    {
                        "entity": "version",
                        "ref_id": row["id"],
                        "title": row["name"],
                        "snippet": _snippet(_profile_text(row["profile"]), terms),
                        "rank": 0.0,
                    }
                )
        remaining = limit - len(items)
        if remaining > 0 and entity in ("", "job"):
            where_job = " AND ".join(
                "(company LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' OR city LIKE ? ESCAPE '\\' OR raw_text LIKE ? ESCAPE '\\')"
                for _ in terms
            )
            j_params: list[Any] = []
            for t in terms:
                like = f"%{db.esc_like(t)}%"
                j_params.extend([like, like, like, like])
            j_params.append(remaining)
            for row in db.query(
                f"SELECT id, company, title, city, salary, raw_text FROM job_descriptions WHERE {where_job} ORDER BY id DESC LIMIT ?",
                j_params,
            ):
                j_title = " · ".join(x for x in (row["company"], row["title"]) if x) or f"岗位 #{row['id']}"
                j_body = " ".join(x for x in (row["company"], row["title"], row["city"], row["salary"], row["raw_text"]) if x)
                items.append(
                    {
                        "entity": "job",
                        "ref_id": row["id"],
                        "title": j_title,
                        "snippet": _snippet(j_body, terms),
                        "rank": 0.0,
                    }
                )
        remaining = limit - len(items)
        if remaining > 0 and entity in ("", "application"):
            where_app = " AND ".join(
                "(a.company LIKE ? ESCAPE '\\' OR a.role LIKE ? ESCAPE '\\' OR a.city LIKE ? ESCAPE '\\'"
                " OR a.note LIKE ? ESCAPE '\\' OR a.next_action LIKE ? ESCAPE '\\' OR a.jd_snapshot LIKE ? ESCAPE '\\'"
                " OR EXISTS (SELECT 1 FROM timeline_events e WHERE e.application_id = a.id AND e.message LIKE ? ESCAPE '\\'))"
                for _ in terms
            )
            a_params: list[Any] = []
            for t in terms:
                like = f"%{db.esc_like(t)}%"
                a_params.extend([like] * 7)
            a_params.append(remaining)
            app_hits = db.query(
                f"SELECT a.id, a.company, a.role, a.city, a.salary, a.note, a.next_action, a.jd_snapshot"
                f" FROM applications a WHERE {where_app} ORDER BY a.updated_at DESC, a.id DESC LIMIT ?",
                a_params,
            )
            app_hit_ids = [int(r["id"]) for r in app_hits]
            ev_map: dict[int, list[str]] = {}
            if app_hit_ids:
                marks = ", ".join("?" for _ in app_hit_ids)
                for ev in db.query(
                    f"SELECT application_id, message FROM timeline_events WHERE application_id IN ({marks})",
                    app_hit_ids,
                ):
                    if ev["message"]:
                        ev_map.setdefault(int(ev["application_id"]), []).append(str(ev["message"]))
            for row in app_hits:
                app_id = int(row["id"])
                ev_msgs = " ".join(ev_map.get(app_id, []))
                a_title = " · ".join(x for x in (row["company"], row["role"]) if x) or f"投递 #{app_id}"
                a_body = " ".join(
                    x
                    for x in (
                        row["company"],
                        row["role"],
                        row["city"],
                        row["salary"],
                        row["note"],
                        row["next_action"],
                        row["jd_snapshot"],
                        ev_msgs,
                    )
                    if x
                )
                items.append(
                    {
                        "entity": "application",
                        "ref_id": app_id,
                        "title": a_title,
                        "snippet": _snippet(a_body, terms),
                        "rank": 0.0,
                    }
                )

    _enrich_search_links(items)
    return {"query": q, "total": len(items), "items": items, "records": items, "engine": engine}


def _profile_text(profile_json: Any) -> str:
    return profile_to_text(normalize_profile(jloads(profile_json, {})))


def _snippet(body: str, highlights: list[str], width: int = 100) -> str:
    """自定义摘要：定位首个命中串并高亮，避免依赖 FTS5 snippet 函数。

    安全约定：本函数返回的是**可安全直接插入 HTML 的字符串**。
    通过在原始文本上单次联合正则定位所有命中区间、再分别对命中与非命中片段做 HTML 转义，
    同时杜绝：1) 简历正文 `<script>`/`<img onerror>` 的存储型 XSS；
    2) 多词依次替换时误伤前一次插入的 `<mark>` 标签或 `&amp;`/`&lt;` HTML 实体。
    """
    text = norm_space(body).replace("\n", " ")
    if not text:
        return ""
    low = text.lower()
    pos, matched = -1, ""
    for token in highlights:
        if not token:
            continue
        pos = low.find(token.lower())
        if pos >= 0:
            matched = token
            break
    if pos < 0:
        plain = text[:width] + "…" if len(text) > width else text
        return escape(plain)
    start = max(0, pos - width // 3)
    raw_chunk = text[start : start + width]
    tokens = [t for t in sorted({*highlights, matched}, key=len, reverse=True) if t and len(t) >= 2]
    if not tokens and matched:
        tokens = [matched]
    if not tokens:
        chunk = escape(raw_chunk)
    else:
        pattern = re.compile("|".join(re.escape(t) for t in tokens), flags=re.IGNORECASE)
        parts: list[str] = []
        last = 0
        for m in pattern.finditer(raw_chunk):
            if m.start() > last:
                parts.append(escape(raw_chunk[last : m.start()]))
            parts.append(f"<mark>{escape(m.group(0))}</mark>")
            last = m.end()
        if last < len(raw_chunk):
            parts.append(escape(raw_chunk[last:]))
        chunk = "".join(parts)
    return ("…" if start > 0 else "") + chunk + ("…" if start + width < len(text) else "")

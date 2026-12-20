"""模块 4.2 / 4.3：岗位归一化去重 + 匹配打分排序（MVP 不做自动投递）。

4.4 站点适配器架构：这里给出可插拔接口 + 手动/JSON 导入适配器；
各招聘平台的抓取适配器按需求文档属于「待做」（反爬持续升级），
但接入点已预留：实现 JobAdapter.fetch() 并在 ADAPTERS 注册即可。
"""
from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from .. import db
from ..analysis import extract_keywords, match_resume_to_jd
from ..schemas import normalize_profile
from ..utils import jdumps, jloads, norm_space, now_iso, slug_fingerprint


def _safe_http_url(value: Any) -> str:
    """仅保留 http(s) 链接，防止 javascript:/data: 协议写入岗位表并在前端 href 触发 XSS。"""
    cleaned = norm_space(str(value or ""))
    if not cleaned:
        return ""
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    return cleaned


class JobAdapter:
    """4.4 站点适配器基类：把任意来源的岗位归一化为统一结构。"""

    name = "base"
    label = "基础适配器"

    def fetch(self, query: dict[str, Any]) -> list[dict[str, Any]]:  # pragma: no cover - 预留
        raise NotImplementedError

    def normalize(self, raw: dict[str, Any]) -> dict[str, Any]:
        company = norm_space(str(raw.get("company") or ""))
        title = norm_space(str(raw.get("title") or raw.get("role") or ""))
        city = norm_space(str(raw.get("city") or raw.get("location") or ""))
        return {
            "company": company,
            "title": title,
            "city": city,
            "salary": norm_space(str(raw.get("salary") or "")),
            "source": self.name,
            "url": _safe_http_url(raw.get("url")),
            "raw_text": norm_space(str(raw.get("raw_text") or raw.get("description") or raw.get("jd") or "")),
            "fingerprint": slug_fingerprint(company, title, city),
        }


class ManualAdapter(JobAdapter):
    name = "manual"
    label = "手动粘贴 JD"


class JsonAdapter(JobAdapter):
    name = "json"
    label = "JSON / 批量导入"


class BookmarkletAdapter(JobAdapter):
    name = "bookmarklet"
    label = "浏览器书签一键抓取"


class ExtensionAdapter(JobAdapter):
    name = "extension"
    label = "浏览器扩展助手 (MV3)"


ADAPTERS: dict[str, JobAdapter] = {
    a.name: a for a in (ManualAdapter(), JsonAdapter(), BookmarkletAdapter(), ExtensionAdapter())
}
ADAPTER_INFO = [{"name": a.name, "label": a.label} for a in ADAPTERS.values()]


def upsert_job(raw: dict[str, Any], adapter: str = "manual") -> dict[str, Any]:
    """4.2 去重：同公司+岗位+城市 视为同一岗位，命中则更新正文与关键词。

    写入走 INSERT ... ON CONFLICT(fingerprint) DO UPDATE（SQLite 3.24+）：
    并发导入同指纹岗位时不再因 check-then-insert 竞态抛 IntegrityError。
    前置 SELECT 只用于设置 deduped 标志（元数据，竞态下允许略偏）。
    """
    norm = ADAPTERS.get(adapter, ManualAdapter()).normalize(raw)
    if not norm["company"] and not norm["title"]:
        raise ValueError("公司或岗位名称至少填写一个")
    keywords = extract_keywords(norm["raw_text"], limit=40) if norm["raw_text"] else []
    norm["keywords"] = jdumps(keywords)
    ts = now_iso()
    existing = db.query_one("SELECT * FROM job_descriptions WHERE fingerprint = ?", (norm["fingerprint"],))
    # 新值非空才覆盖（与原 UPDATE 分支的 `norm[x] or existing[x]` 语义一致）。
    # keywords 的空值有两种形态：'' 与 '[]'（jdumps([]) 是 truthy 字符串），
    # 只改城市/薪水、不带 JD 正文的去重更新必须保留已有关键词。
    cur = db.get_conn().execute(
        """
        INSERT INTO job_descriptions
            (company, title, city, salary, source, url, raw_text, keywords, fingerprint, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(fingerprint) DO UPDATE SET
            company    = CASE WHEN excluded.company  != '' THEN excluded.company  ELSE job_descriptions.company  END,
            title      = CASE WHEN excluded.title    != '' THEN excluded.title    ELSE job_descriptions.title    END,
            city       = CASE WHEN excluded.city     != '' THEN excluded.city     ELSE job_descriptions.city     END,
            salary     = CASE WHEN excluded.salary   != '' THEN excluded.salary   ELSE job_descriptions.salary   END,
            url        = CASE WHEN excluded.url      != '' THEN excluded.url      ELSE job_descriptions.url      END,
            raw_text   = CASE WHEN excluded.raw_text != '' THEN excluded.raw_text ELSE job_descriptions.raw_text END,
            keywords   = CASE WHEN excluded.keywords NOT IN ('', '[]') THEN excluded.keywords ELSE job_descriptions.keywords END,
            updated_at = excluded.updated_at
        """,
        (
            norm["company"],
            norm["title"],
            norm["city"],
            norm["salary"],
            norm["source"],
            norm["url"],
            norm["raw_text"],
            norm["keywords"] if norm["keywords"] not in ("", "[]") else (existing["keywords"] if existing else ""),
            norm["fingerprint"],
            ts,
            ts,
        ),
    )
    row = db.query_one("SELECT id FROM job_descriptions WHERE fingerprint = ?", (norm["fingerprint"],))
    job_id = int(row["id"]) if row else int(cur.lastrowid)
    job = get_job(job_id)
    job["deduped"] = existing is not None
    title_fts = " · ".join(x for x in (job["company"], job["title"]) if x) or f"岗位 #{job_id}"
    body_fts = " ".join(x for x in (job["company"], job["title"], job["city"], job["salary"], job["raw_text"]) if x)
    db.fts_upsert("job", job_id, title_fts, body_fts)
    return job


def get_job(job_id: int) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM job_descriptions WHERE id = ?", (job_id,))
    if not row:
        raise KeyError(f"岗位 {job_id} 不存在")
    return _job_row(row)


def _job_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "company": row["company"],
        "title": row["title"],
        "city": row["city"],
        "salary": row["salary"],
        "source": row["source"],
        "url": row["url"],
        "raw_text": row["raw_text"],
        "keywords": jloads(row["keywords"], []),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "excerpt": norm_space(row["raw_text"])[:160],
    }


def _job_filter(query: str, city: str) -> tuple[str, list[Any]]:
    conditions = []
    params: list[Any] = []
    if query.strip():
        like = f"%{db.esc_like(query.strip())}%"
        conditions.append(
            "(company LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' OR city LIKE ? ESCAPE '\\' OR raw_text LIKE ? ESCAPE '\\')"
        )
        params.extend([like] * 4)
    if city.strip():
        conditions.append("city LIKE ? ESCAPE '\\'")
        params.append(f"%{db.esc_like(city.strip())}%")
    return (" WHERE " + " AND ".join(conditions) if conditions else ""), params


def list_jobs(limit: int = 100, offset: int = 0, query: str = "", city: str = "") -> list[dict[str, Any]]:
    where, params = _job_filter(query, city)
    rows = db.query("SELECT * FROM job_descriptions" + where + " ORDER BY id DESC LIMIT ? OFFSET ?", [*params, limit, offset])
    return [_job_row(r) for r in rows]


def delete_job(job_id: int) -> None:
    with db.tx():
        db.fts_delete("job", job_id)
        db.execute("DELETE FROM job_descriptions WHERE id = ?", (job_id,))


def match_job(job_id: int, profile: dict[str, Any] | None = None, resume_id: int | None = None) -> dict[str, Any]:
    """4.3 岗位-简历匹配打分。profile 为空时使用简历默认版本快照。"""
    job = get_job(job_id)
    prof = normalize_profile(profile) if profile else _default_profile(resume_id)
    result = match_resume_to_jd(prof, job["raw_text"])
    result["job"] = {k: job[k] for k in ("id", "company", "title", "city", "salary", "source", "url")}
    result["resume_id"] = resume_id
    return result


def _default_profile(resume_id: int | None) -> dict[str, Any]:
    from .repository import get_default_profile

    return get_default_profile(resume_id)


def rank_jobs_for_resume(
    profile: dict[str, Any],
    *,
    jd_text: str = "",
    limit: int = 20,
    keyword: str = "",
    city: str = "",
    min_score: float = 0.0,
    progress: Any = None,
) -> dict[str, Any]:
    """4.3 岗位排序：对一批岗位逐条打分并排序。"""
    resume_text_probe = profile
    max_candidates = 500
    jobs = list_jobs(limit=max_candidates + 1, query=keyword, city=city)
    truncated = len(jobs) > max_candidates
    jobs = jobs[:max_candidates]

    from .semantic import SemanticSession

    semantic_session = SemanticSession()
    ranked: list[dict[str, Any]] = []
    job_by_id: dict[int, dict[str, Any]] = {}
    started = time.perf_counter()
    report_every = max(1, len(jobs) // 50)
    used_embedding_before_failure = False

    def _pack_rank_item(job: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        return {
            "job_id": job["id"],
            "company": job["company"],
            "title": job["title"],
            "city": job["city"],
            "salary": job["salary"],
            "url": job["url"],
            "source": job["source"],
            "score": result["score"],
            "verdict": result["verdict"],
            "breakdown": result["breakdown"],
            "semantic_details": result["semantic_details"],
            "missing_top": [k["term"] for k in (result["coverage"]["missing"] or [])[:5]],
            "advice": result["advice"][:2],
        }

    for index, job in enumerate(jobs):
        job_by_id[job["id"]] = job
        text = job["raw_text"] or jd_text
        result = match_resume_to_jd(resume_text_probe, text, semantic_session=semantic_session)
        if result["semantic_details"].get("semantic_mode") == "embedding":
            used_embedding_before_failure = True
        if progress and ((index + 1) % report_every == 0 or index + 1 == len(jobs)):
            progress((index + 1) / max(len(jobs), 1) * 100, f"已分析 {index + 1}/{len(jobs)} 个岗位")
        ranked.append(_pack_rank_item(job, result))

    # 若中途远端 Embedding 失败并回退到 TF-IDF，把此前按 Embedding 打分的条目
    # 用同一 TF-IDF 标尺重算一次（纯本地、零网络开销），保证整批排序口径一致。
    if semantic_session.remote_failed and used_embedding_before_failure:
        for i, item in enumerate(ranked):
            if item["semantic_details"].get("semantic_mode") == "embedding":
                job = job_by_id[item["job_id"]]
                text = job["raw_text"] or jd_text
                rescored = match_resume_to_jd(resume_text_probe, text, semantic_session=semantic_session)
                ranked[i] = _pack_rank_item(job, rescored)

    ranked.sort(key=lambda x: -x["score"])
    ranked = [r for r in ranked if r["score"] >= min_score]
    return {
        "total": len(ranked),
        "items": ranked[:limit],
        "candidate_count": len(jobs),
        "truncated": truncated,
        "adapters": ADAPTER_INFO,
        "semantic_mode": "embedding" if semantic_session.remote_enabled and not semantic_session.remote_failed else "tfidf",
        "fallback_reason": semantic_session.fallback_reason,
        "remote_calls": semantic_session.remote_calls,
        "duration_ms": round((time.perf_counter() - started) * 1000),
    }


def bulk_import(raw_jobs: Iterable[dict[str, Any]], adapter: str = "json") -> dict[str, Any]:
    created, updated, errors = 0, 0, []
    for idx, raw in enumerate(raw_jobs):
        try:
            job = upsert_job(raw, adapter=adapter)
            if job.get("deduped"):
                updated += 1
            else:
                created += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"第 {idx + 1} 条：{exc}")
    return {"created": created, "updated": updated, "errors": errors[:20]}

"""模块 4.2 / 4.3：岗位归一化去重 + 匹配打分排序（MVP 不做自动投递）。

4.4 站点适配器架构：这里给出可插拔接口 + 手动/JSON 导入适配器；
各招聘平台的抓取适配器按需求文档属于「待做」（反爬持续升级），
但接入点已预留：实现 JobAdapter.fetch() 并在 ADAPTERS 注册即可。
"""
from __future__ import annotations

from typing import Any, Iterable

from .. import db
from ..analysis import extract_keywords, match_resume_to_jd
from ..schemas import normalize_profile
from ..utils import jloads, jdumps, norm_space, now_iso, slug_fingerprint


class JobAdapter:
    """4.4 站点适配器基类：把任意来源的岗位归一化为统一结构。"""

    name = "base"
    label = "基础适配器"

    def fetch(self, query: dict[str, Any]) -> list[dict[str, Any]]:  # pragma: no cover - 预留
        raise NotImplementedError

    def normalize(self, raw: dict[str, Any]) -> dict[str, Any]:
        company = norm_space(str(raw.get("company") or ""))
        title = norm_space(str(raw.get("title") or raw.get("role") or ""))
        return {
            "company": company,
            "title": title,
            "city": norm_space(str(raw.get("city") or raw.get("location") or "")),
            "salary": norm_space(str(raw.get("salary") or "")),
            "source": self.name,
            "url": norm_space(str(raw.get("url") or "")),
            "raw_text": norm_space(str(raw.get("raw_text") or raw.get("description") or raw.get("jd") or "")),
            "fingerprint": slug_fingerprint(company, title, norm_space(str(raw.get("city") or ""))),
        }


class ManualAdapter(JobAdapter):
    name = "manual"
    label = "手动粘贴 JD"


class JsonAdapter(JobAdapter):
    name = "json"
    label = "JSON / 批量导入"


ADAPTERS: dict[str, JobAdapter] = {a.name: a for a in (ManualAdapter(), JsonAdapter())}
ADAPTER_INFO = [{"name": a.name, "label": a.label} for a in ADAPTERS.values()]


def upsert_job(raw: dict[str, Any], adapter: str = "manual") -> dict[str, Any]:
    """4.2 去重：同公司+岗位+城市 视为同一岗位，命中则更新正文与关键词。"""
    norm = ADAPTERS.get(adapter, ManualAdapter()).normalize(raw)
    if not norm["company"] and not norm["title"]:
        raise ValueError("公司或岗位名称至少填写一个")
    keywords = extract_keywords(norm["raw_text"], limit=40) if norm["raw_text"] else []
    norm["keywords"] = jdumps(keywords)
    ts = now_iso()
    existing = db.query_one("SELECT * FROM job_descriptions WHERE fingerprint = ?", (norm["fingerprint"],))
    if existing:
        db.execute(
            "UPDATE job_descriptions SET company=?, title=?, city=?, salary=?, url=?, raw_text=?, keywords=?, updated_at=?"
            " WHERE id=?",
            (
                norm["company"] or existing["company"],
                norm["title"] or existing["title"],
                norm["city"] or existing["city"],
                norm["salary"] or existing["salary"],
                norm["url"] or existing["url"],
                norm["raw_text"] or existing["raw_text"],
                norm["keywords"],
                ts,
                existing["id"],
            ),
        )
        job = get_job(int(existing["id"]))
        job["deduped"] = True
        return job
    job_id = db.insert(
        "job_descriptions",
        {
            "company": norm["company"],
            "title": norm["title"],
            "city": norm["city"],
            "salary": norm["salary"],
            "source": norm["source"],
            "url": norm["url"],
            "raw_text": norm["raw_text"],
            "keywords": norm["keywords"],
            "fingerprint": norm["fingerprint"],
            "created_at": ts,
            "updated_at": ts,
        },
    )
    job = get_job(job_id)
    job["deduped"] = False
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


def list_jobs(limit: int = 100, offset: int = 0, query: str = "") -> list[dict[str, Any]]:
    if query.strip():
        like = f"%{query.strip()}%"
        rows = db.query(
            "SELECT * FROM job_descriptions WHERE company LIKE ? OR title LIKE ? OR city LIKE ? OR raw_text LIKE ?"
            " ORDER BY id DESC LIMIT ? OFFSET ?",
            (like, like, like, like, limit, offset),
        )
    else:
        rows = db.query("SELECT * FROM job_descriptions ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))
    return [_job_row(r) for r in rows]


def delete_job(job_id: int) -> None:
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
) -> dict[str, Any]:
    """4.3 岗位排序：对一批岗位逐条打分并排序。"""
    prof = normalize_profile(profile)
    resume_text_probe = profile
    jobs = list_jobs(limit=500)
    if keyword.strip():
        low = keyword.strip().lower()
        jobs = [j for j in jobs if low in (j["company"] + j["title"] + j["raw_text"]).lower()]
    if city.strip():
        jobs = [j for j in jobs if city.strip() in (j["city"] or "")]

    ranked: list[dict[str, Any]] = []
    for job in jobs:
        text = job["raw_text"] or jd_text
        result = match_resume_to_jd(resume_text_probe, text)
        ranked.append(
            {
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
                "missing_top": [k["term"] for k in (result["coverage"]["missing"] or [])[:5]],
                "advice": result["advice"][:2],
            }
        )
    ranked.sort(key=lambda x: -x["score"])
    ranked = [r for r in ranked if r["score"] >= min_score]
    return {"total": len(ranked), "items": ranked[:limit], "adapters": ADAPTER_INFO}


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

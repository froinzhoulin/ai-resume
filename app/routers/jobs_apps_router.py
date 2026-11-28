"""岗位库、浏览器扩展联动、投递看板、时间线与全局全文检索路由。"""
from __future__ import annotations

import asyncio
import io
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from .. import db, tasks
from ..analysis import match_resume_to_jd
from ..schemas import normalize_profile
from ..services import matching, repository
from ..utils import slug_fingerprint
from .common import LooseModel, OriginGuardRoute, cors_json, cors_preflight, fail, ok, profile_for

router = APIRouter(route_class=OriginGuardRoute)


class CreateJobRequest(LooseModel):
    company: str | None = None
    title: str | None = None
    city: str | None = None
    salary: str | None = None
    url: str | None = None
    raw_text: str | None = None
    adapter: str | None = None


class ImportJobsRequest(LooseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
    adapter: str = "json"


class RankJobsRequest(LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    jd_text: str = ""
    limit: int = Field(default=20, ge=1, le=100)
    keyword: str = ""
    city: str = ""
    min_score: float = Field(default=0, ge=0, le=100)


class ExtensionMatchRequest(LooseModel):
    company: str = ""
    title: str = ""
    city: str = ""
    salary: str = ""
    url: str = ""
    raw_text: str = ""
    resume_id: int | None = None
    version_id: int | None = None
    save_job: bool = False
    create_todo: bool = False


class CreateApplicationRequest(LooseModel):
    company: str | None = None
    role: str | None = None
    channel: str | None = None
    status: str | None = None
    city: str | None = None
    salary: str | None = None
    url: str | None = None
    contact: str | None = None
    note: str | None = None
    jd_text: str | None = None
    jd_snapshot: str | None = None
    job_id: int | None = None
    jd_id: int | None = None
    resume_id: int | None = None
    version_id: int | None = None
    match_score: float | None = None
    match_detail: dict[str, Any] | None = None
    applied_at: str | None = None
    next_action: str | None = None
    next_action_at: str | None = None
    sort_order: float | None = None
    auto_match: bool = False


class UpdateApplicationRequest(LooseModel):
    company: str | None = None
    role: str | None = None
    channel: str | None = None
    status: str | None = None
    city: str | None = None
    salary: str | None = None
    url: str | None = None
    contact: str | None = None
    note: str | None = None
    jd_snapshot: str | None = None
    jd_id: int | None = None
    resume_id: int | None = None
    version_id: int | None = None
    match_score: float | None = None
    match_detail: dict[str, Any] | None = None
    applied_at: str | None = None
    next_action: str | None = None
    next_action_at: str | None = None
    sort_order: float | None = None


class AddApplicationEventRequest(LooseModel):
    message: str = ""
    kind: str = "note"
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/jobs")
def list_jobs(q: str = "", limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> dict[str, Any]:
    return ok(matching.list_jobs(limit=limit, offset=offset, query=q))


@router.post("/jobs")
def create_job(req: CreateJobRequest) -> Any:
    data = req.data()
    try:
        job = matching.upsert_job(data, adapter=str(data.get("adapter") or "manual"))
    except ValueError as exc:
        return fail(str(exc))
    return ok(job)


@router.options("/jobs/clip")
def options_clip_job() -> Response:
    return cors_preflight("POST, OPTIONS")


@router.post("/jobs/clip")
def clip_job(req: CreateJobRequest) -> Response:
    data = req.data()
    adapter = str(data.get("adapter") or "bookmarklet")
    try:
        job = matching.upsert_job(data, adapter=adapter)
    except ValueError as exc:
        res: Any = fail(str(exc), status=400)
    else:
        try:
            default_profile = repository.get_default_profile()
            match_info = matching.match_resume_to_jd(default_profile, job.get("raw_text") or "")
            cov = match_info.get("coverage") or {}
            job["match_score"] = match_info.get("score")
            job["matched_skills"] = list(cov.get("hit") or match_info.get("matched_skills") or [])[:5]
            job["missing_skills"] = list(cov.get("missing") or match_info.get("missing_skills") or [])[:5]
        except Exception:  # noqa: BLE001
            pass
        res = ok(job)
    return cors_json(res, methods="POST, OPTIONS")


@router.options("/extension/match-preview")
def options_extension_match_preview() -> Response:
    return cors_preflight("POST, OPTIONS")


@router.post("/extension/match-preview")
async def extension_match_preview(req: ExtensionMatchRequest) -> Response:
    data = req.data()
    raw_text = str(data.get("raw_text") or "").strip()
    company = str(data.get("company") or "").strip()
    title = str(data.get("title") or "").strip()
    city = str(data.get("city") or "").strip()
    if not raw_text and not title:
        return cors_json(fail("未能提取到当前页面的职位描述（JD）或标题", status=400), methods="POST, OPTIONS")

    resume_title = "默认简历"
    used_resume_id: int | None = data.get("resume_id")
    try:
        if data.get("version_id"):
            ver = repository.get_version(int(data["version_id"]))
            prof = normalize_profile(ver["profile"])
            used_resume_id = int(ver["resume_id"])
            resume_title = f"{ver['name']}"
        elif data.get("resume_id"):
            r_obj = repository.get_resume(int(data["resume_id"]))
            prof = normalize_profile(r_obj["profile"])
            used_resume_id = int(r_obj["id"])
            resume_title = r_obj["title"]
        else:
            resumes = repository.list_resumes(limit=1)
            if resumes:
                used_resume_id = int(resumes[0]["id"])
                resume_title = resumes[0]["title"]
            prof = repository.get_default_profile()
    except (KeyError, TypeError, ValueError) as exc:
        return cors_json(fail(f"读取简历失败：{exc}", status=404), methods="POST, OPTIONS")

    match_info = await asyncio.to_thread(match_resume_to_jd, prof, raw_text or f"{company} {title}")
    cov = match_info.get("coverage") or {}

    fp = slug_fingerprint(company, title, city) if (company or title) else ""
    existing_job = db.query_one("SELECT id FROM job_descriptions WHERE fingerprint = ?", (fp,)) if fp else None
    existing_app = (
        db.query_one(
            "SELECT id, status FROM applications WHERE company = ? AND role = ? ORDER BY id DESC LIMIT 1",
            (company, title),
        )
        if (company and title)
        else None
    )

    saved_job = None
    saved_app = None
    if bool(data.get("save_job")) and (company or title):
        saved_job = matching.upsert_job(
            {
                "company": company,
                "title": title,
                "city": city,
                "salary": data.get("salary") or "",
                "url": data.get("url") or "",
                "raw_text": raw_text,
            },
            adapter="extension",
        )
    if bool(data.get("create_todo")) and (company or title):
        if saved_job is None:
            saved_job = matching.upsert_job(
                {
                    "company": company,
                    "title": title,
                    "city": city,
                    "salary": data.get("salary") or "",
                    "url": data.get("url") or "",
                    "raw_text": raw_text,
                },
                adapter="extension",
            )
        saved_app = repository.create_application(
            {
                "company": company or "未知公司",
                "role": title or "未命名岗位",
                "city": city,
                "salary": str(data.get("salary") or ""),
                "url": str(data.get("url") or ""),
                "channel": "extension",
                "status": "todo",
                "resume_id": used_resume_id,
                "jd_id": saved_job["id"],
                "jd_snapshot": raw_text,
                "match_score": match_info.get("score"),
                "match_detail": match_info,
            }
        )

    out = {
        "score": match_info.get("score"),
        "verdict": match_info.get("verdict"),
        "breakdown": match_info.get("breakdown") or {},
        "hit_keywords": [x["term"] for x in (cov.get("hit") or []) if x.get("term")][:10],
        "missing_keywords": [x["term"] for x in (cov.get("missing") or []) if x.get("term")][:8],
        "advice": (match_info.get("advice") or [])[:3],
        "resume_id": used_resume_id,
        "resume_title": resume_title,
        "existing_job_id": int(existing_job["id"]) if existing_job else (saved_job["id"] if saved_job else None),
        "existing_app_id": int(existing_app["id"]) if existing_app else (saved_app["id"] if saved_app else None),
        "job": saved_job,
        "application": saved_app,
    }
    return cors_json(ok(out), methods="POST, OPTIONS")


def _build_autofill_fields(prof: dict[str, Any]) -> dict[str, str]:
    basics = prof.get("basics") or {}
    name = str(basics.get("name") or "").strip()
    links = basics.get("links") or []
    github, linkedin, website = "", "", ""
    for l in links:
        u = str(l.get("url") or "").strip()
        lbl = str(l.get("label") or "").lower()
        if not u:
            continue
        if "github.com" in u.lower() or "github" in lbl:
            github = github or u
        elif "linkedin.com" in u.lower() or "linkedin" in lbl:
            linkedin = linkedin or u
        else:
            website = website or u

    edu = (prof.get("education") or [{}])[0] if prof.get("education") else {}
    exp = (prof.get("experiences") or [{}])[0] if prof.get("experiences") else {}
    proj = (prof.get("projects") or [{}])[0] if prof.get("projects") else {}
    all_skills = []
    for g in prof.get("skills") or []:
        all_skills.extend(g.get("items") or [])

    exp_desc = "\n".join(f"• {b}" for b in (exp.get("bullets") or []))
    if exp.get("summary"):
        exp_desc = f"{exp['summary']}\n{exp_desc}".strip()
    proj_desc = "\n".join(f"• {b}" for b in (proj.get("bullets") or []))
    if proj.get("summary"):
        proj_desc = f"{proj['summary']}\n{proj_desc}".strip()

    return {
        "name": name,
        "headline": str(basics.get("headline") or ""),
        "phone": str(basics.get("phone") or ""),
        "email": str(basics.get("email") or ""),
        "city": str(basics.get("city") or ""),
        "github": github,
        "linkedin": linkedin,
        "website": website or github or linkedin,
        "school": str(edu.get("company") or ""),
        "major": str(edu.get("title") or ""),
        "degree": str(edu.get("degree") or ""),
        "gpa": str(edu.get("gpa") or ""),
        "edu_period": str(edu.get("period") or ""),
        "company": str(exp.get("company") or ""),
        "job_title": str(exp.get("title") or ""),
        "work_period": str(exp.get("period") or ""),
        "work_description": exp_desc,
        "project_name": str(proj.get("company") or ""),
        "project_role": str(proj.get("role") or proj.get("title") or ""),
        "project_period": str(proj.get("period") or ""),
        "project_description": proj_desc,
        "skills_text": "、".join(all_skills),
        "summary": str(prof.get("summary") or ""),
    }


@router.options("/extension/autofill-profile")
def options_extension_autofill() -> Response:
    return cors_preflight("GET, OPTIONS")


@router.get("/extension/autofill-profile")
def extension_autofill_profile(resume_id: int | None = None, version_id: int | None = None) -> Response:
    resumes_list = [
        {"id": r["id"], "title": r["title"], "owner_name": r["owner_name"], "lang": r["lang"]}
        for r in repository.list_resumes(limit=50)
    ]
    used_id = resume_id
    used_title = ""
    try:
        if version_id:
            ver = repository.get_version(int(version_id))
            prof = normalize_profile(ver["profile"])
            used_id = int(ver["resume_id"])
            used_title = ver["name"]
        elif resume_id:
            r_obj = repository.get_resume(int(resume_id))
            prof = normalize_profile(r_obj["profile"])
            used_id = int(r_obj["id"])
            used_title = r_obj["title"]
        else:
            if resumes_list:
                used_id = int(resumes_list[0]["id"])
                used_title = resumes_list[0]["title"]
            prof = repository.get_default_profile()
    except KeyError as exc:
        return cors_json(fail(str(exc), status=404), methods="GET, OPTIONS")

    slim_prof = dict(prof)
    slim_prof["basics"] = {k: v for k, v in (prof.get("basics") or {}).items() if k != "photo"}
    return cors_json(
        ok(
            {
                "resume_id": used_id,
                "resume_title": used_title,
                "resumes": resumes_list,
                "fields": _build_autofill_fields(prof),
                "profile": slim_prof,
            }
        ),
        methods="GET, OPTIONS",
    )


@router.get("/extension/package.zip")
def download_extension_zip() -> Response:
    ext_dir = Path(__file__).resolve().parents[2] / "extension"
    if not ext_dir.is_dir():
        return JSONResponse(fail("扩展目录不存在", status=404), status_code=404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ext_dir.rglob("*")):
            if file_path.is_file():
                rel = file_path.relative_to(ext_dir).as_posix()
                zf.writestr(f"ai-resume-extension/{rel}", file_path.read_bytes())
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="ai-resume-extension-mv3.zip"'},
    )


@router.post("/jobs/import")
def import_jobs(req: ImportJobsRequest) -> Any:
    data = req.model_dump()
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return fail("请提供 items 数组")
    return ok(matching.bulk_import(items, adapter=str(data.get("adapter") or "json")))


@router.post("/jobs/rank")
async def rank_jobs(req: RankJobsRequest) -> Any:
    data = req.model_dump()
    try:
        profile = (
            profile_for(data)
            if (data.get("profile") or data.get("version_id") or data.get("resume_id"))
            else repository.get_default_profile()
        )
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    result = await asyncio.to_thread(
        matching.rank_jobs_for_resume,
        profile,
        jd_text=str(data.get("jd_text") or ""),
        limit=data["limit"],
        keyword=str(data.get("keyword") or ""),
        city=str(data.get("city") or ""),
        min_score=data["min_score"],
    )
    return ok(result)


@router.post("/jobs/rank/async")
async def rank_jobs_async(req: RankJobsRequest) -> Any:
    data = req.model_dump()
    try:
        profile = (
            profile_for(data)
            if (data.get("profile") or data.get("version_id") or data.get("resume_id"))
            else repository.get_default_profile()
        )
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    params = {
        "jd_text": str(data.get("jd_text") or ""),
        "limit": data["limit"],
        "keyword": str(data.get("keyword") or ""),
        "city": str(data.get("city") or ""),
        "min_score": data["min_score"],
    }
    task_id = await tasks.run_task(
        "batch_match",
        lambda progress: matching.rank_jobs_for_resume(profile, progress=progress, **params),
        message="岗位排序排队中",
    )
    return ok({"task_id": task_id})


@router.get("/jobs/adapters")
def job_adapters() -> dict[str, Any]:
    return ok(
        {
            "adapters": matching.ADAPTER_INFO,
            "pending": [
                {"name": "boss", "label": "Boss 直聘", "status": "待做", "reason": "反爬持续升级，需长期维护"},
                {"name": "zhaopin", "label": "智联招聘", "status": "待做", "reason": "已知投递问题未解决"},
                {"name": "liepin", "label": "猎聘", "status": "待做", "reason": "需单独适配"},
                {"name": "lagou", "label": "拉勾 / 前程无忧", "status": "待做", "reason": "优先级 P3"},
            ],
        }
    )


# 路径参数路由声明在所有 /jobs/* 静态路由之后
@router.get("/jobs/{job_id}")
def get_job(job_id: int) -> Any:
    try:
        return ok(matching.get_job(job_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@router.delete("/jobs/{job_id}")
def delete_job(job_id: int) -> Any:
    matching.delete_job(job_id)
    return ok({"deleted": job_id})


@router.get("/applications")
def list_applications(
    status: str = "", q: str = "", limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)
) -> dict[str, Any]:
    return ok(repository.list_applications(status=status, query=q, limit=limit, offset=offset))


@router.get("/applications/board")
def applications_board() -> dict[str, Any]:
    return ok(repository.board())


@router.post("/applications")
def create_application(req: CreateApplicationRequest) -> Any:
    data = req.data()
    if data.get("job_id") and not data.get("jd_id"):
        data["jd_id"] = data["job_id"]
    if data.get("jd_id") and not data.get("url"):
        try:
            job = matching.get_job(data["jd_id"])
            data.setdefault("company", job["company"])
            data.setdefault("role", job["title"])
            data["url"] = data.get("url") or job["url"]
            data["city"] = data.get("city") or job["city"]
            data["salary"] = data.get("salary") or job["salary"]
            data.setdefault("jd_snapshot", job["raw_text"])
        except KeyError:
            pass
    if not data.get("jd_snapshot") and data.get("jd_text"):
        data["jd_snapshot"] = str(data["jd_text"])
    try:
        item = repository.create_application(data)
    except ValueError as exc:
        return fail(str(exc))
    except sqlite3.IntegrityError:
        return fail("关联的简历、版本或岗位不存在", status=400)
    if data.get("auto_match") and item["resume_id"]:
        jd_text = ""
        if item["jd_id"]:
            try:
                jd_text = matching.get_job(int(item["jd_id"]))["raw_text"]
            except KeyError:
                jd_text = ""
        jd_text = jd_text or str(data.get("jd_text") or "")
        if jd_text:
            prof = repository.get_default_profile(item["resume_id"])
            result = match_resume_to_jd(prof, jd_text)
            item = repository.update_application(
                item["id"], {"match_score": result["score"], "match_detail": result}
            )
    return ok(item)


@router.get("/applications/{app_id}")
def get_application(app_id: int) -> Any:
    try:
        return ok(repository.get_application(app_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@router.put("/applications/{app_id}")
def update_application(app_id: int, req: UpdateApplicationRequest) -> Any:
    try:
        return ok(repository.update_application(app_id, req.data()))
    except KeyError as exc:
        return fail(str(exc), status=404)
    except sqlite3.IntegrityError:
        return fail("关联的简历、版本或岗位不存在", status=400)


@router.delete("/applications/{app_id}")
def delete_application(app_id: int) -> Any:
    repository.delete_application(app_id)
    return ok({"deleted": app_id})


@router.get("/applications/{app_id}/timeline")
def application_timeline(app_id: int, limit: int = Query(200, ge=1, le=1000)) -> dict[str, Any]:
    try:
        app_row = repository.get_application(app_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    return ok({"application": app_row, "events": repository.timeline(application_id=app_id, limit=limit)})


@router.post("/applications/{app_id}/events")
def add_application_event(app_id: int, req: AddApplicationEventRequest) -> Any:
    data = req.model_dump()
    message = str(data.get("message") or "").strip()
    if not message:
        return fail("请填写记录内容")
    try:
        repository.get_application(app_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    try:
        event_id = repository.log_event(
            application_id=app_id,
            kind=str(data.get("kind") or "note"),
            message=message,
            payload=data.get("payload") or {},
        )
    except sqlite3.IntegrityError:
        return fail(f"投递记录 {app_id} 不存在", status=404)
    return ok({"id": event_id})


@router.get("/timeline")
def timeline(resume_id: int | None = None, limit: int = Query(100, ge=1, le=1000)) -> dict[str, Any]:
    return ok(repository.timeline(resume_id=resume_id, limit=limit))


@router.get("/search")
def search(
    q: str = Query("", description="全文检索关键词"), limit: int = Query(40, ge=1, le=200), entity: str = ""
) -> dict[str, Any]:
    return ok(repository.search(q, limit=limit, entity=entity))


@router.post("/search/reindex")
def reindex() -> dict[str, Any]:
    return ok(db._reindex_all())

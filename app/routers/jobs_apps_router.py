"""岗位库、浏览器扩展联动、投递看板、时间线与全局全文检索路由。"""
from __future__ import annotations

import asyncio
import io
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from .. import db, tasks
from ..analysis import match_resume_to_jd
from ..schemas import normalize_profile
from ..services import integration_access, matching, repository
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


class IntegrationCredentialRequest(LooseModel):
    client: str
    scopes: list[str]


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
    auto_match: bool | None = None


class MoveApplicationRequest(LooseModel):
    status: str
    before_id: int | None = None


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
def clip_job(req: CreateJobRequest, request: Request) -> Response:
    token = request.headers.get(integration_access.TOKEN_HEADER, "")
    if "clip" not in integration_access.granted_scopes("bookmarklet", token):
        return cors_json(fail("请在工作台重新生成已授权的岗位剪藏书签", status=401), methods="POST, OPTIONS")
    data = req.data()
    try:
        job = matching.upsert_job(data, adapter="bookmarklet")
    except ValueError as exc:
        return cors_json(fail(str(exc), status=400), methods="POST, OPTIONS")
    return cors_json(ok({key: job[key] for key in ("id", "company", "title", "url", "deduped")}), methods="POST, OPTIONS")


@router.post("/extension/credentials")
def issue_integration_credential(req: IntegrationCredentialRequest) -> Response:
    try:
        token = integration_access.issue(req.client, req.scopes)
    except ValueError as exc:
        return fail(str(exc))
    return JSONResponse(ok({"token": token}), headers={"Cache-Control": "no-store"})


@router.delete("/extension/credentials/{client}")
def revoke_integration_credential(client: str) -> Any:
    try:
        integration_access.revoke(client)
    except ValueError as exc:
        return fail(str(exc))
    return ok()


def _extension_scopes(request: Request) -> frozenset[str]:
    return integration_access.granted_scopes("extension", request.headers.get(integration_access.TOKEN_HEADER, ""))


def _extension_access_error(scopes: frozenset[str]) -> Response:
    if not scopes:
        return fail("请在工作台为浏览器扩展生成授权，并填入扩展设置", status=401)
    return fail("当前扩展授权未包含该操作", status=403)


def _extension_material(resume_id: int | None, version_id: int | None) -> dict[str, Any] | None:
    if resume_id is None and version_id is None:
        resumes = repository.list_resumes(limit=1)
        if resumes:
            resume_id = int(resumes[0]["id"])
    return repository.resolve_resume_material(resume_id=resume_id, version_id=version_id)


@router.post("/extension/match-preview")
async def extension_match_preview(req: ExtensionMatchRequest, request: Request) -> Any:
    data = req.data()
    scopes = _extension_scopes(request)
    save_job = bool(data.get("save_job"))
    create_todo = bool(data.get("create_todo"))
    if ("clip" if save_job or create_todo else "match") not in scopes:
        return _extension_access_error(scopes)
    raw_text = str(data.get("raw_text") or "").strip()
    company = str(data.get("company") or "").strip()
    title = str(data.get("title") or "").strip()
    city = str(data.get("city") or "").strip()
    if not raw_text and not title:
        return fail("未能提取到当前页面的职位描述（JD）或标题")

    resume_title = "默认简历"
    material = None
    match_info: dict[str, Any] = {}
    jd_for_match = raw_text or f"{company} {title}"
    can_match = "match" in scopes
    if can_match:
        try:
            material = _extension_material(data.get("resume_id"), data.get("version_id"))
        except KeyError as exc:
            return fail(f"读取简历失败：{exc}", status=404)
        except ValueError as exc:
            return fail(str(exc))
        if material:
            resume_title = material["name"] if material["version_id"] else material["title"]
        prof = material["profile"] if material else normalize_profile({})
        match_info = await asyncio.to_thread(match_resume_to_jd, prof, jd_for_match)
    cov = match_info.get("coverage") or {}

    fp = slug_fingerprint(company, title, city) if (company or title) else ""
    existing_job = db.query_one("SELECT id FROM job_descriptions WHERE fingerprint = ?", (fp,)) if fp else None
    existing_app = (
        db.query_one(
            "SELECT id, status FROM applications WHERE company = ? AND role = ? ORDER BY id DESC LIMIT 1",
            (company, title),
        )
        if can_match and company and title
        else None
    )

    saved_job = None
    saved_app = None
    if save_job and (company or title):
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
    if create_todo and (company or title):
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
                "resume_id": material["resume_id"] if material else None,
                "version_id": material["version_id"] if material else None,
                "jd_id": saved_job["id"],
                "jd_snapshot": raw_text,
                "match_score": match_info.get("score") if material else None,
                "match_detail": repository.match_application_material(material, jd_for_match, result=match_info)
                if material else {},
            }
        )

    out = {
        "score": match_info.get("score"),
        "verdict": match_info.get("verdict"),
        "breakdown": match_info.get("breakdown") or {},
        "hit_keywords": [x["term"] for x in (cov.get("hit") or []) if x.get("term")][:10],
        "missing_keywords": [x["term"] for x in (cov.get("missing") or []) if x.get("term")][:8],
        "advice": (match_info.get("advice") or [])[:3],
        "resume_id": material["resume_id"] if material else None,
        "resume_title": resume_title if can_match else None,
        "existing_job_id": int(existing_job["id"]) if existing_job else (saved_job["id"] if saved_job else None),
        "existing_app_id": int(existing_app["id"]) if existing_app else (saved_app["id"] if saved_app else None),
    }
    return JSONResponse(ok(out), headers={"Cache-Control": "no-store"})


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


@router.get("/extension/resumes")
def extension_resumes(request: Request) -> Response:
    scopes = _extension_scopes(request)
    if not scopes:
        return _extension_access_error(scopes)
    resumes = [
        {"id": r["id"], "title": r["title"]}
        for r in repository.list_resumes(limit=50)
    ] if scopes.intersection({"match", "autofill"}) else []
    return JSONResponse(ok({"resumes": resumes, "scopes": sorted(scopes)}), headers={"Cache-Control": "no-store"})


@router.get("/extension/autofill-profile")
def extension_autofill_profile(
    request: Request, fields: str = Query(default="", max_length=512),
    resume_id: int | None = None, version_id: int | None = None,
) -> Response:
    scopes = _extension_scopes(request)
    if "autofill" not in scopes:
        return _extension_access_error(scopes)
    requested = {field.strip() for field in fields.split(",") if field.strip()}
    if not requested:
        return fail("请指定当前表单需要的字段")
    try:
        material = _extension_material(resume_id, version_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc))
    if material is None:
        return fail("工作台没有可填充的简历", status=404)
    available = _build_autofill_fields(material["profile"])
    selected = {key: value for key, value in available.items() if key in requested and value}
    return JSONResponse(ok({"fields": selected}), headers={"Cache-Control": "no-store"})


@router.get("/extension/package.zip")
def download_extension_zip() -> Response:
    ext_dir = Path(__file__).resolve().parents[2] / "extension"
    if not ext_dir.is_dir():
        return fail("扩展目录不存在", status=404)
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
    status: str = "", q: str = "", resume_id: int | None = None,
    limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return ok(repository.list_applications(status=status, query=q, resume_id=resume_id, limit=limit, offset=offset,
                                           include_submission=False))


@router.get("/applications/board")
def applications_board(q: str = "", resume_id: int | None = None, limit: int = Query(40, ge=1, le=100)) -> dict[str, Any]:
    return ok(repository.board(query=q, resume_id=resume_id, limit=limit))


@router.post("/applications")
def create_application(req: CreateApplicationRequest) -> Any:
    data = req.data()
    if data.get("job_id") and not data.get("jd_id"):
        data["jd_id"] = data["job_id"]
    try:
        if data.get("jd_id"):
            job = matching.get_job(data["jd_id"])
            for field, source in (("company", "company"), ("role", "title"), ("url", "url"), ("city", "city"), ("salary", "salary")):
                data[field] = data.get(field) or job[source]
        if not data.get("jd_snapshot") and data.get("jd_text"):
            data["jd_snapshot"] = str(data["jd_text"])
        item = repository.create_application(data)
    except ValueError as exc:
        return fail(str(exc))
    except (KeyError, sqlite3.IntegrityError):
        return fail("关联的简历、版本或岗位不存在", status=400)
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
    except ValueError as exc:
        return fail(str(exc), status=400)
    except sqlite3.IntegrityError:
        return fail("关联的简历、版本或岗位不存在", status=400)


@router.post("/applications/{app_id}/move")
def move_application(app_id: int, req: MoveApplicationRequest) -> Any:
    try:
        return ok(repository.move_application(app_id, req.status, req.before_id))
    except KeyError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc), status=400)


@router.get("/applications/{app_id}/submission/export")
def export_application_submission(app_id: int, fmt: str = "pdf") -> Response:
    from fastapi.responses import RedirectResponse

    from ..services import exporting

    try:
        submitted = (repository.get_application(app_id)["submission_snapshot"] or {}).get("resume")
    except KeyError as exc:
        return fail(str(exc), status=404)
    if not submitted:
        return fail("这条投递没有保存简历快照", status=404)
    render = {key: submitted[key] for key in ("template", "lang", "page_size", "title", "custom_style") if key in submitted}
    if fmt == "pdf":
        result = exporting.export_pdf(submitted["profile"], **render)
    elif fmt == "docx":
        result = exporting.export_docx(submitted["profile"], **render)
    else:
        return fail("仅支持 PDF 或 Word 导出")
    return RedirectResponse(result["url"], status_code=303)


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

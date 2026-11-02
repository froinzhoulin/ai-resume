"""HTTP API 路由（FastAPI）。

覆盖需求文档模块 1/2/3 + 模块 4 的匹配打分 + 模块 5 的基础设施。
长耗时操作（导出、解析、分析）走任务队列并返回 task_id，进度由 /ws 推送。
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .. import config, db, llm, tasks
from ..analysis import (
    analyze_all,
    ats_check_pdf,
    extract_keywords,
    keyword_coverage,
    match_resume_to_jd,
    semantic_similarity,
    tailor_profile,
)
from ..render import fonts, pdf as pdf_render
from ..schemas import LANG_CHOICES, TEMPLATES, normalize_profile, profile_stats, profile_to_text
from ..services import exporting, matching, pdf_import, repository, rewrite
from ..utils import now_iso, safe_filename

api = APIRouter(prefix="/api")

# 上传体积闸门：简历 PDF 原件有上限，避免一次请求把整个内存吃满。
# 12MB 足以容纳带图 PDF；超出直接拒绝，不落盘。
MAX_UPLOAD_BYTES = 12 * 1024 * 1024


def ok(data: Any = None, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True}
    if data is not None:
        payload["data"] = data
    payload.update(extra)
    return payload


def fail(message: str, *, status: int = 400, **extra: Any) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, **extra}, status_code=status)


def body(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    return payload


async def _save_upload(file: UploadFile, suffix: str) -> Path:
    """把上传文件落到 data/uploads/<日期>/ 下，超过体积上限直接拒绝。

    三处上传端点共用：先按 Content-Length 粗筛（若可得），再流式读取并计数，
    超限立即中止，绝不把整个文件读进内存。
    """
    upload_dir = config.UPLOAD_DIR / now_iso()[:10]
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / f"{uuid.uuid4().hex[:10]}{suffix}"

    declared = getattr(file, "size", None)
    if declared is not None and declared > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大（{declared // 1024 // 1024}MB，上限 {MAX_UPLOAD_BYTES // 1024 // 1024}MB）",
        )

    total = 0
    with target.open("wb") as fh:
        while chunk := await file.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                fh.close()
                target.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"文件过大（上限 {MAX_UPLOAD_BYTES // 1024 // 1024}MB）",
                )
            fh.write(chunk)
    return target


# ---------------------------------------------------------------- meta


@api.get("/health")
def health() -> dict[str, Any]:
    return ok(
        {
            "time": now_iso(),
            "db": str(config.DB_PATH),
            "fts5": db.has_fts(),
            "fonts": fonts.font_info(),
            "llm": llm.status()["configured"],
            "templates": list(TEMPLATES),
            "langs": list(LANG_CHOICES),
        }
    )


@api.get("/stats")
def stats() -> dict[str, Any]:
    counts = {
        "resumes": db.query_one("SELECT COUNT(*) c FROM resumes WHERE is_archived = 0")["c"],
        "versions": db.query_one("SELECT COUNT(*) c FROM versions")["c"],
        "applications": db.query_one("SELECT COUNT(*) c FROM applications")["c"],
        "jobs": db.query_one("SELECT COUNT(*) c FROM job_descriptions")["c"],
        "timeline": db.query_one("SELECT COUNT(*) c FROM timeline_events")["c"],
        "exports": len(exporting.list_exports(limit=1000)),
    }
    board_stats = repository.board()["stats"]
    recent = repository.timeline(limit=8)
    return ok({"counts": counts, "board": board_stats, "recent": recent})


# ---------------------------------------------------------------- 1.1 简历 CRUD


@api.get("/resumes")
def list_resumes(
    q: str = "", include_archived: bool = False, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    return ok(repository.list_resumes(include_archived=include_archived, query=q, limit=limit, offset=offset))


@api.post("/resumes")
def create_resume(payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    if not (data.get("title") or (data.get("profile") or {}).get("basics", {}).get("name")):
        return fail("请至少填写简历名称或姓名")
    item = repository.create_resume(
        str(data.get("title") or "未命名简历"),
        data.get("profile") or {},
        lang=str(data.get("lang") or "zh"),
        tags=data.get("tags") or [],
    )
    return ok(item)


@api.get("/resumes/{resume_id}")
def get_resume(resume_id: int) -> Any:
    try:
        return ok(repository.get_resume(resume_id, with_versions=True))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.put("/resumes/{resume_id}")
def update_resume(resume_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    try:
        return ok(repository.update_resume(resume_id, body(payload)))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/resumes/{resume_id}")
def delete_resume(resume_id: int) -> Any:
    repository.delete_resume(resume_id)
    return ok({"deleted": resume_id})


@api.post("/resumes/{resume_id}/duplicate")
def duplicate_resume(resume_id: int) -> Any:
    src = repository.get_resume(resume_id)
    item = repository.create_resume(f"{src['title']} 副本", src["profile"], lang=src["lang"], tags=src["tags"])
    return ok(item)


# ---------------------------------------------------------------- 1.2/1.4/1.5 导出


@api.get("/templates")
def templates() -> dict[str, Any]:
    return ok(
        {
            "templates": [
                {"id": tid, "label": pdf_render.TEMPLATE_LABELS.get(tid, tid), "langs": list(LANG_CHOICES)}
                for tid in TEMPLATES
            ],
            "fonts": fonts.font_info(),
        }
    )


def _profile_for(payload: dict[str, Any]) -> dict[str, Any]:
    """优先用请求里带的 profile，其次用版本快照，最后用简历当前内容。"""
    if payload.get("profile"):
        return normalize_profile(payload["profile"])
    if payload.get("version_id"):
        return repository.get_version(int(payload["version_id"]))["profile"]
    if payload.get("resume_id"):
        return repository.get_resume(int(payload["resume_id"]))["profile"]
    raise HTTPException(status_code=400, detail="需要 profile / version_id / resume_id 之一")


def _do_export(payload: dict[str, Any], kind: str) -> dict[str, Any]:
    profile = _profile_for(payload)
    template = str(payload.get("template") or "cn_pro")
    lang = payload.get("lang")
    if kind == "both":
        return exporting.export_both(profile, template=template, lang=lang)
    if kind == "docx":
        return exporting.export_docx(profile, template=template, lang=lang, filename=payload.get("filename"))
    return exporting.export_pdf(
        profile,
        template=template,
        lang=lang,
        page_size=payload.get("page_size"),
        footer=str(payload.get("footer") or ""),
        filename=payload.get("filename"),
    )


@api.post("/export/{kind}")
async def export_now(kind: str, payload: dict[str, Any] = Body(default={})) -> Any:
    if kind not in ("pdf", "docx", "both"):
        return fail("kind 只能是 pdf / docx / both")
    data = body(payload)
    try:
        result = await asyncio.to_thread(_do_export, data, kind)
    except HTTPException as exc:
        return fail(str(exc.detail))
    except Exception as exc:  # noqa: BLE001
        return fail(f"导出失败：{exc}", status=500)
    if data.get("save_version"):
        version = repository.create_version(
            int(data["resume_id"]),
            name=str(data.get("version_name") or exporting.suggest_version_name(_profile_for(data), str(data.get("template") or "cn_pro"))),
            template=str(data.get("template") or "cn_pro"),
            lang=str(data.get("lang") or "zh"),
            profile=_profile_for(data),
            note=f"导出 {kind}",
            jd_id=data.get("jd_id"),
        )
        result["version"] = version
    return ok(result)


@api.post("/export/{kind}/async")
async def export_async(kind: str, payload: dict[str, Any] = Body(default={})) -> Any:
    if kind not in ("pdf", "docx", "both"):
        return fail("kind 只能是 pdf / docx / both")
    data = body(payload)

    def work(progress):
        progress(15, "准备渲染数据")
        result = _do_export(data, kind)
        progress(90, "写入文件")
        return result

    task_id = await tasks.run_task(f"export_{kind}", work, message="导出排队中")
    return ok({"task_id": task_id})


@api.get("/exports")
def list_exports() -> dict[str, Any]:
    return ok(exporting.list_exports())


@api.delete("/exports/{filename}")
def delete_export(filename: str) -> Any:
    return ok({"deleted": exporting.delete_export(filename)})


@api.get("/versions/{version_id}/export")
async def export_version(
    version_id: int,
    fmt: str = Query("pdf", pattern="^(pdf|docx|both)$"),
    template: str = Query("", description="留空则用版本自身模板"),
    lang: str = Query(""),
):
    """按 README 约定的导出端点。"""
    try:
        version = repository.get_version(version_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    payload = {
        "profile": version["profile"],
        "template": template or version["template"],
        "lang": lang or version["lang"],
        "filename": None,
    }
    try:
        result = await asyncio.to_thread(_do_export, payload, fmt)
    except Exception as exc:  # noqa: BLE001
        return fail(f"导出失败：{exc}", status=500)
    repository.log_event(
        resume_id=version["resume_id"],
        version_id=version_id,
        kind="export",
        message=f"导出版本「{version['name']}」为 {fmt.upper()}",
    )
    first = result if fmt != "both" else result["pdf"]
    path = Path(first["path"])
    media = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[
        "pdf" if fmt == "both" else fmt
    ]
    return FileResponse(path, media_type=media, filename=first.get("display_name") or path.name)


# ---------------------------------------------------------------- 3.1 版本


@api.get("/resumes/{resume_id}/versions")
def list_versions(resume_id: int) -> dict[str, Any]:
    return ok(repository.list_versions(resume_id))


@api.post("/resumes/{resume_id}/versions")
def create_version(resume_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    try:
        version = repository.create_version(
            resume_id,
            name=str(data.get("name") or f"版本 {now_iso()}"),
            template=str(data.get("template") or "cn_pro"),
            lang=str(data.get("lang") or "zh"),
            profile=data.get("profile"),
            note=str(data.get("note") or ""),
            jd_id=data.get("jd_id"),
            is_default=bool(data.get("is_default")),
        )
    except KeyError as exc:
        return fail(str(exc), status=404)
    return ok(version)


@api.get("/versions/{version_id}")
def get_version(version_id: int) -> Any:
    try:
        return ok(repository.get_version(version_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.put("/versions/{version_id}")
def update_version(version_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    try:
        return ok(repository.update_version(version_id, body(payload)))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/versions/{version_id}")
def delete_version(version_id: int) -> Any:
    repository.delete_version(version_id)
    return ok({"deleted": version_id})


# ---------------------------------------------------------------- 1.6 导入解析


@api.post("/resumes/import")
async def import_resume(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
    create: str = Form(default="true"),
    title: str = Form(default=""),
) -> Any:
    """1.6 一键导入 PDF 简历反向解析为 JSON；也支持直接贴纯文本。"""
    raw_text = text or ""
    features: dict[str, Any] = {}
    source = "text"
    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        target = await _save_upload(file, suffix)
        if suffix != ".pdf":
            return fail("目前仅支持 PDF 文件；其他格式请复制文本后使用「粘贴文本解析」")
        try:
            extracted = await asyncio.to_thread(pdf_import.extract_pdf, target)
        except Exception as exc:  # noqa: BLE001
            return fail(f"PDF 解析失败：{exc}", status=500)
        raw_text = extracted["text"]
        features = extracted["features"]
        source = extracted["source"]
        if not raw_text.strip():
            return fail(
                "该 PDF 没有可提取的文本层（疑似扫描件）。"
                "可在「设置」中启用 OCR 兜底（需安装 tesseract），或改为粘贴文本解析。"
            )

    if not raw_text.strip():
        return fail("请上传 PDF 文件或粘贴简历文本")

    parsed = pdf_import.parse_resume_text(raw_text)
    profile = parsed["profile"]
    result: dict[str, Any] = {
        "profile": profile,
        "confidence": parsed["confidence"],
        "warnings": parsed["warnings"],
        "unmatched": parsed["unmatched"],
        "source": source,
        "features": features,
        "stats": profile_stats(profile),
        "raw_text": raw_text[:20000],
    }
    if features:
        result["ats"] = ats_check_pdf(features, raw_text)
    if create.lower() in ("1", "true", "yes", "on"):
        item = repository.create_resume(
            title or f"{profile['basics'].get('name') or '导入'}的简历",
            profile,
            lang="zh",
            tags=["导入"],
        )
        result["resume"] = item
        repository.log_event(
            resume_id=item["id"],
            kind="import",
            message=f"从 {source} 导入简历（置信度 {parsed['confidence']}%）",
        )
    return ok(result)


@api.post("/resumes/import/async")
async def import_resume_async(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    create: str = Form(default="true"),
) -> Any:
    suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
    target = await _save_upload(file, suffix)

    # 与同步端点 /api/resumes/import 保持一致的 create 开关语义
    should_create = create.lower() in ("1", "true", "yes", "on")

    def work(progress):
        progress(10, "提取 PDF 文本")
        extracted = pdf_import.extract_pdf(target)
        progress(55, "结构化解析")
        parsed = pdf_import.parse_resume_text(extracted["text"])
        item = None
        if parsed["profile"] and should_create:
            item = repository.create_resume(
                title or f"{parsed['profile']['basics'].get('name') or '导入'}的简历",
                parsed["profile"],
                tags=["导入"],
            )
        return {
            "confidence": parsed["confidence"],
            "warnings": parsed["warnings"],
            "profile": parsed["profile"],
            "resume": item,
            "source": extracted["source"],
            "features": extracted["features"],
        }

    task_id = await tasks.run_task("import_pdf", work, message="解析 PDF 排队中")
    return ok({"task_id": task_id})


# ---------------------------------------------------------------- 2.x 分析


@api.post("/analyze")
async def analyze(payload: dict[str, Any] = Body(default={})) -> Any:
    """2.3/2.4/2.5/2.6/2.8 综合分析（可带 JD）。"""
    data = body(payload)
    profile = _profile_for(data)
    jd_text = str(data.get("jd_text") or "")
    result = await asyncio.to_thread(analyze_all, profile, jd_text)
    return ok(result)


@api.post("/match")
async def match(payload: dict[str, Any] = Body(default={})) -> Any:
    """2.3 关键词覆盖率 + 2.4 语义相似度 + 4.3 匹配打分。"""
    data = body(payload)
    if data.get("job_id"):
        profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else None
        result = await asyncio.to_thread(matching.match_job, int(data["job_id"]), profile, data.get("resume_id"))
        return ok(result)

    jd_text = str(data.get("jd_text") or "")
    if not jd_text.strip() and data.get("jd_url_text"):
        jd_text = str(data["jd_url_text"])
    if not jd_text.strip():
        return fail("请提供 jd_text（岗位描述文本）或 job_id")
    profile = _profile_for(data)
    result = await asyncio.to_thread(match_resume_to_jd, profile, jd_text)
    if data.get("save_job"):
        job = matching.upsert_job(
            {
                "company": data.get("company") or "",
                "title": data.get("title") or "",
                "city": data.get("city") or "",
                "salary": data.get("salary") or "",
                "url": data.get("url") or "",
                "raw_text": jd_text,
            }
        )
        result["job"] = {k: job[k] for k in ("id", "company", "title", "city", "salary", "url")}
    return ok(result)


@api.post("/resumes/{resume_id}/tailor")
async def tailor(resume_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    """1.3 针对岗位动态裁剪内容（选 bullet points）。"""
    data = body(payload)
    jd_text = str(data.get("jd_text") or "")
    if data.get("job_id") and not jd_text:
        jd_text = matching.get_job(int(data["job_id"]))["raw_text"]
    if not jd_text.strip():
        return fail("请提供 jd_text 或 job_id")
    try:
        profile = normalize_profile(data.get("profile")) if data.get("profile") else repository.get_resume(resume_id)["profile"]
    except KeyError as exc:
        return fail(str(exc), status=404)
    result = await asyncio.to_thread(
        tailor_profile, profile, jd_text, float(data.get("keep_ratio") or 0.7), int(data.get("max_bullets") or 3)
    )
    result["before"] = profile_stats(profile)
    result["after"] = profile_stats(result["profile"])
    result["match_after"] = match_resume_to_jd(result["profile"], jd_text)["score"]
    result["match_before"] = match_resume_to_jd(profile, jd_text)["score"]
    if data.get("save_version"):
        version = repository.create_version(
            resume_id,
            name=str(data.get("version_name") or f"裁剪版 {now_iso()[:16]}"),
            template=str(data.get("template") or "cn_pro"),
            lang=str(data.get("lang") or "zh"),
            profile=result["profile"],
            note=f"按 JD 裁剪，匹配分 {result['match_before']} → {result['match_after']}",
            jd_id=data.get("job_id"),
        )
        result["version"] = version
    return ok(result)


@api.post("/rewrite")
async def rewrite_endpoint(payload: dict[str, Any] = Body(default={})) -> Any:
    """2.9 改写建议与一键替换 + 2.7 HR 追问。"""
    data = body(payload)
    mode = str(data.get("mode") or "bullets")
    use_llm = data.get("use_llm", True) is not False
    jd_text = str(data.get("jd_text") or "")
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else normalize_profile({})

    if mode == "summary":
        return ok(
            await asyncio.to_thread(rewrite.rewrite_summary, profile, jd_text, use_llm=use_llm)
        )
    if mode == "followups":
        return ok(
            await asyncio.to_thread(
                rewrite.hr_followups, profile, jd_text, use_llm=use_llm, limit=int(data.get("limit") or 12)
            )
        )
    result = await asyncio.to_thread(
        rewrite.rewrite_bullets,
        profile,
        jd_text,
        paths=data.get("paths") or None,
        lang=str(data.get("lang") or "zh"),
        use_llm=use_llm,
    )
    return ok(result)


@api.post("/resumes/{resume_id}/apply-rewrite")
def apply_rewrite(resume_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    """把改写结果一键写回简历（2.9 的"一键替换"）。"""
    data = body(payload)
    resume = repository.get_resume(resume_id)
    profile = normalize_profile(data.get("profile") or resume["profile"])
    path = str(data.get("path") or "")
    new_text = str(data.get("text") or "").strip()
    if not path or not new_text:
        return fail("需要 path 与 text")
    parts = path.split(".")
    if len(parts) != 4 or parts[0] not in ("experiences", "projects") or parts[2] != "bullets":
        return fail("path 格式应为 experiences.<i>.bullets.<j>")
    try:
        bucket = profile[parts[0]]
        bucket[int(parts[1])]["bullets"][int(parts[3])] = new_text
    except (IndexError, KeyError, ValueError):
        return fail("path 指向的要点不存在")
    updated = repository.update_resume(resume_id, {"profile": profile})
    repository.log_event(resume_id=resume_id, kind="rewrite", message=f"替换要点：{new_text[:40]}…")
    return ok(updated)


# ---------------------------------------------------------------- 4.x 岗位 + 匹配


@api.get("/jobs")
def list_jobs(q: str = "", limit: int = 100, offset: int = 0) -> dict[str, Any]:
    return ok(matching.list_jobs(limit=limit, offset=offset, query=q))


@api.post("/jobs")
def create_job(payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    try:
        job = matching.upsert_job(data, adapter=str(data.get("adapter") or "manual"))
    except ValueError as exc:
        return fail(str(exc))
    return ok(job)


@api.post("/jobs/import")
def import_jobs(payload: dict[str, Any] = Body(default={})) -> Any:
    """4.2 批量导入 + 去重归一化。"""
    data = body(payload)
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return fail("请提供 items 数组")
    return ok(matching.bulk_import(items, adapter=str(data.get("adapter") or "json")))


@api.post("/jobs/rank")
def rank_jobs(payload: dict[str, Any] = Body(default={})) -> Any:
    """4.3 岗位-简历匹配打分排序。"""
    data = body(payload)
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else repository.get_default_profile()
    result = matching.rank_jobs_for_resume(
        profile,
        jd_text=str(data.get("jd_text") or ""),
        limit=int(data.get("limit") or 20),
        keyword=str(data.get("keyword") or ""),
        city=str(data.get("city") or ""),
        min_score=float(data.get("min_score") or 0),
    )
    return ok(result)


@api.get("/jobs/adapters")
def job_adapters() -> dict[str, Any]:
    """4.4 站点适配器清单（可插拔；平台抓取适配器按需求文档属待做）。"""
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


# 注意：带路径参数的路由必须声明在静态路由（/jobs/import、/jobs/rank、/jobs/adapters）之后，
# 否则 /api/jobs/adapters 会被 /api/jobs/{job_id} 抢先匹配而返回 422。


@api.get("/jobs/{job_id}")
def get_job(job_id: int) -> Any:
    try:
        return ok(matching.get_job(job_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/jobs/{job_id}")
def delete_job(job_id: int) -> Any:
    matching.delete_job(job_id)
    return ok({"deleted": job_id})


# ---------------------------------------------------------------- 2.1 文本提取


@api.post("/extract")
async def extract_text(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
) -> Any:
    """2.1 只要文本与版面特征，不建简历。"""
    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        target = await _save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(pdf_import.extract_pdf, target)
        except Exception as exc:  # noqa: BLE001
            return fail(f"提取失败：{exc}", status=500)
        extracted["ats"] = ats_check_pdf(extracted["features"], extracted["text"])
        extracted["keywords"] = extract_keywords(extracted["text"], limit=30)
        return ok(extracted)
    if not text.strip():
        return fail("请上传 PDF 或提供 text")
    return ok(
        {
            "text": text,
            "source": "text",
            "features": {},
            "keywords": extract_keywords(text, limit=30),
        }
    )


# ---------------------------------------------------------------- 3.3 投递看板


@api.get("/applications")
def list_applications(status: str = "", q: str = "", limit: int = 200, offset: int = 0) -> dict[str, Any]:
    return ok(repository.list_applications(status=status, query=q, limit=limit, offset=offset))


@api.get("/applications/board")
def applications_board() -> dict[str, Any]:
    return ok(repository.board())


@api.post("/applications")
def create_application(payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    if data.get("job_id") and not data.get("jd_id"):
        data["jd_id"] = data["job_id"]
    if data.get("jd_id") and not data.get("url"):
        try:
            job = matching.get_job(int(data["jd_id"]))
            data.setdefault("company", job["company"])
            data.setdefault("role", job["title"])
            data["url"] = data.get("url") or job["url"]
            data["city"] = data.get("city") or job["city"]
            data["salary"] = data.get("salary") or job["salary"]
            # 岗位库的 JD 原文在此快照，之后岗位被删或改写都不影响复盘
            data.setdefault("jd_snapshot", job["raw_text"])
        except KeyError:
            pass
    if not data.get("jd_snapshot") and data.get("jd_text"):
        data["jd_snapshot"] = str(data["jd_text"])
    try:
        item = repository.create_application(data)
    except ValueError as exc:
        return fail(str(exc))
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


@api.get("/applications/{app_id}")
def get_application(app_id: int) -> Any:
    try:
        return ok(repository.get_application(app_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.put("/applications/{app_id}")
def update_application(app_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    try:
        return ok(repository.update_application(app_id, body(payload)))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/applications/{app_id}")
def delete_application(app_id: int) -> Any:
    repository.delete_application(app_id)
    return ok({"deleted": app_id})


@api.get("/applications/{app_id}/timeline")
def application_timeline(app_id: int, limit: int = 200) -> dict[str, Any]:
    try:
        app = repository.get_application(app_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    return ok({"application": app, "events": repository.timeline(application_id=app_id, limit=limit)})


@api.post("/applications/{app_id}/events")
def add_application_event(app_id: int, payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    message = str(data.get("message") or "").strip()
    if not message:
        return fail("请填写记录内容")
    event_id = repository.log_event(
        application_id=app_id,
        kind=str(data.get("kind") or "note"),
        message=message,
        payload=data.get("payload") or {},
    )
    return ok({"id": event_id})


# ---------------------------------------------------------------- 3.4 时间线 / 3.5 检索


@api.get("/timeline")
def timeline(resume_id: int | None = None, limit: int = 100) -> dict[str, Any]:
    return ok(repository.timeline(resume_id=resume_id, limit=limit))


@api.get("/search")
def search(q: str = Query("", description="全文检索关键词"), limit: int = 40, entity: str = "") -> dict[str, Any]:
    return ok(repository.search(q, limit=limit, entity=entity))


@api.post("/search/reindex")
def reindex() -> dict[str, Any]:
    resumes = db.query("SELECT id FROM resumes")
    for row in resumes:
        repository.reindex_resume(int(row["id"]))
    versions = db.query("SELECT id FROM versions")
    for row in versions:
        repository.reindex_version(int(row["id"]))
    return ok({"resumes": len(resumes), "versions": len(versions)})


# ---------------------------------------------------------------- 5.2 任务


@api.get("/tasks")
def list_tasks(limit: int = 30) -> dict[str, Any]:
    return ok(tasks.list_tasks(limit))


@api.get("/tasks/{task_id}")
def get_task(task_id: str) -> Any:
    task = tasks.get_task(task_id)
    if not task:
        return fail(f"任务 {task_id} 不存在", status=404)
    return ok(task)


# ---------------------------------------------------------------- 5.3 设置


@api.get("/config")
def get_config() -> dict[str, Any]:
    return ok(config.public_config())


@api.put("/config")
def put_config(payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    patch = dict(data)
    llm_patch = patch.get("llm")
    if isinstance(llm_patch, dict) and llm_patch.get("api_key", "").startswith("*"):
        # 前端回显的是脱敏值，原样保留旧 key
        llm_patch.pop("api_key", None)
    merged = config.update_config(patch)
    return ok(config.public_config(), saved_keys=sorted(merged.keys()))


@api.post("/config/test-llm")
async def test_llm() -> Any:
    if not llm.is_configured():
        return fail("请先填写 Base URL 与 Model")
    try:
        text = await asyncio.to_thread(
            llm.chat,
            [
                {"role": "system", "content": "你是面试官，回答要简短。"},
                {"role": "user", "content": "只回复两个字：可用"},
            ],
            scene="test",
            max_tokens=16,
        )
    except llm.LLMError as exc:
        return fail(str(exc))
    return ok({"reply": text.strip()[:200]})


# ---------------------------------------------------------------- 5.4 备份


@api.post("/backup")
async def create_backup() -> Any:
    result = await asyncio.to_thread(repository.backup)
    return ok(result)


@api.get("/backup")
def list_backups() -> dict[str, Any]:
    return ok(repository.backup_list())


@api.post("/backup/export-json")
async def export_json() -> Any:
    return ok(await asyncio.to_thread(repository.export_all))


@api.post("/maintenance/cleanup-exports")
def cleanup_exports(keep: int = 200) -> Any:
    return ok({"removed": repository.cleanup_exports(keep)})


# ---------------------------------------------------------------- 工具：结构体检


@api.post("/profile/validate")
def validate_profile(payload: dict[str, Any] = Body(default={})) -> Any:
    profile = normalize_profile(body(payload).get("profile") or {})
    return ok({"profile": profile, "stats": profile_stats(profile), "text": profile_to_text(profile)[:4000]})


@api.post("/coverage")
def coverage(payload: dict[str, Any] = Body(default={})) -> Any:
    data = body(payload)
    jd_text = str(data.get("jd_text") or "")
    if not jd_text.strip():
        return fail("请提供 jd_text")
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else repository.get_default_profile()
    text = profile_to_text(profile)
    return ok(
        {
            "coverage": keyword_coverage(text, jd_text),
            "similarity": semantic_similarity(text, jd_text),
        }
    )

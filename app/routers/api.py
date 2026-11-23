"""HTTP API 路由（FastAPI）。

覆盖需求文档模块 1/2/3 + 模块 4 的匹配打分 + 模块 5 的基础设施。
长耗时操作（导出、解析、分析）走任务队列并返回 task_id，进度由 /ws 推送。
"""
from __future__ import annotations

import asyncio
import difflib
import hmac
import json
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from .. import config, db, llm, security, tasks
from ..analysis import (
    analyze_all,
    ats_check_pdf,
    extract_keywords,
    keyword_coverage,
    match_resume_to_jd,
    semantic_similarity,
    tailor_profile,
)
from ..render import fonts
from ..render import pdf as pdf_render
from ..render.custom import normalize_custom_style
from ..schemas import LANG_CHOICES, TEMPLATES, normalize_profile, profile_stats, profile_to_text
from ..services import (
    agent_review,
    ai_analysis,
    ai_chat,
    exporting,
    matching,
    overview,
    pdf_import,
    repository,
    rewrite,
)
from ..utils import norm_space, now_iso


def _host_port(netloc: str, scheme: str = "") -> str:
    """把 Origin 的 netloc / Host 头统一成 host:port（补默认端口）用于同源比较。"""
    netloc = (netloc or "").strip().lower()
    if "@" in netloc:  # userinfo 不是同源判断的一部分
        netloc = netloc.rsplit("@", 1)[1]
    if netloc.startswith("["):  # IPv6：[::1]:8765
        host, _, rest = netloc.partition("]")
        host = host.lstrip("[")
        port = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port = netloc.partition(":")
    if not port:
        port = {"http": "80", "https": "443"}.get(scheme, "")
    return f"{host}:{port}" if port else host


class OriginGuardRoute(APIRoute):
    """CSRF 防护：带 Origin 头的写请求必须与请求的 host:port 同源。

    挂在路由层而不是 app 中间件，是因为本模块只持有 router（app 组装在别处）。
    不带 Origin 的 curl / 本地调用照常放行；浏览器同源 POST 的 Origin
    与 Host 头是同一个 host:port，也会放行。
    """

    def get_route_handler(self):
        original = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            if request.url.path == "/api/jobs/clip":
                return await original(request)
            if request.method in ("POST", "PUT", "DELETE"):
                origin = request.headers.get("origin")
                if origin:
                    parts = urlsplit(origin)
                    if _host_port(parts.netloc, parts.scheme) != _host_port(request.headers.get("host", "")):
                        return fail("Origin 与请求主机不一致，疑似跨站请求，已拒绝", status=403)
            return await original(request)

        return guarded


api = APIRouter(prefix="/api", route_class=OriginGuardRoute)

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


# ---------------------------------------------------------------- 请求模型
# 全部定义在本模块（schemas.py 不动）：类型/范围交给 Pydantic（非法输入 422），
# 业务校验（空值、存在性）仍留在端点里返回 fail()。


class _LooseModel(BaseModel):
    """允许并保留额外键：透传给 repository/matching 的 dict 不能丢字段。"""

    model_config = ConfigDict(extra="allow")

    def data(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class CreateResumeRequest(_LooseModel):
    title: str = ""
    profile: dict[str, Any] = Field(default_factory=dict)
    lang: str = "zh"
    tags: list[str] = Field(default_factory=list)


class UpdateResumeRequest(_LooseModel):
    title: str | None = None
    lang: str | None = None
    tags: list[str] | None = None
    is_archived: bool | None = None
    profile: dict[str, Any] | None = None


class ExportRequest(_LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    template: str | None = None
    custom_style: dict[str, Any] | None = None
    lang: str | None = None
    page_size: str | None = None
    footer: str | None = None
    filename: str | None = None
    title: str | None = None
    save_version: bool = False
    version_name: str | None = None


class AutoFitRequest(_LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    target_pages: int = Field(1, ge=1, le=5)
    custom_style: dict[str, Any] | None = None
    lang: str | None = None
    page_size: str | None = None
    jd_id: int | None = None


class CreateVersionRequest(_LooseModel):
    name: str = ""
    template: str = "cn_pro"
    lang: str = "zh"
    profile: dict[str, Any] | None = None
    note: str = ""
    jd_id: int | None = None
    is_default: bool = False
    custom_style: dict[str, Any] | None = None


class UpdateVersionRequest(_LooseModel):
    name: str | None = None
    template: str | None = None
    lang: str | None = None
    note: str | None = None
    jd_id: int | None = None
    profile: dict[str, Any] | None = None
    is_default: bool | None = None
    custom_style: dict[str, Any] | None = None


class AnalyzeRequest(_LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    jd_text: str = ""


class MatchRequest(_LooseModel):
    job_id: int | None = None
    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    jd_text: str = ""
    jd_url_text: str | None = None
    save_job: bool = False
    company: str | None = None
    title: str | None = None
    city: str | None = None
    salary: str | None = None
    url: str | None = None


class TailorRequest(_LooseModel):
    jd_text: str = ""
    job_id: int | None = None
    profile: dict[str, Any] | None = None
    keep_ratio: float = Field(default=0.7, ge=0, le=1)
    max_bullets: int = Field(default=3, ge=1, le=20)
    save_version: bool = False
    version_name: str | None = None
    template: str | None = None
    lang: str | None = None
    jd_id: int | None = None


class RewriteRequest(_LooseModel):
    mode: str = "bullets"
    use_llm: bool = True
    jd_text: str = ""
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    paths: list[str] | None = None
    lang: str | None = None
    limit: int = Field(default=12, ge=1, le=50)


class ApplyRewriteRequest(_LooseModel):
    profile: dict[str, Any] | None = None
    path: str = ""
    text: str = ""


class AiAnalyzeRequest(_LooseModel):
    """AI 简历分析：针对岗位的深度诊断（LLM 优先 + 规则兜底）。"""

    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    jd_text: str = ""
    job_id: int | None = None
    job_title: str = ""
    use_llm: bool = True


class AiSessionCreateRequest(_LooseModel):
    """创建 AI 对话会话（绑定一份简历 + 一份 JD）。"""

    resume_id: int | None = None
    version_id: int | None = None
    job_id: int | None = None
    job_title: str = ""
    jd_text: str = ""
    profile: dict[str, Any] | None = None


class AiChatMessageRequest(_LooseModel):
    content: str = ""
    use_llm: bool = True


class CreateJobRequest(_LooseModel):
    company: str | None = None
    title: str | None = None
    city: str | None = None
    salary: str | None = None
    url: str | None = None
    raw_text: str | None = None
    adapter: str | None = None


class ImportJobsRequest(_LooseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
    adapter: str = "json"


class RankJobsRequest(_LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    jd_text: str = ""
    limit: int = Field(default=20, ge=1, le=100)
    keyword: str = ""
    city: str = ""
    min_score: float = Field(default=0, ge=0, le=100)


class CreateApplicationRequest(_LooseModel):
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


class UpdateApplicationRequest(_LooseModel):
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


class AddApplicationEventRequest(_LooseModel):
    message: str = ""
    kind: str = "note"
    payload: dict[str, Any] = Field(default_factory=dict)


class ConfigUpdateRequest(_LooseModel):
    llm: dict[str, Any] | None = None
    embedding: dict[str, Any] | None = None
    ocr: dict[str, Any] | None = None
    render: dict[str, Any] | None = None
    delivery: dict[str, Any] | None = None
    ui: dict[str, Any] | None = None


class ValidateProfileRequest(_LooseModel):
    profile: dict[str, Any] = Field(default_factory=dict)


class CoverageRequest(_LooseModel):
    jd_text: str = ""
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None


async def _save_upload(file: UploadFile, suffix: str) -> Path:
    """把上传文件落到 data/uploads/<日期>/ 下，超过体积上限直接拒绝。

    三处上传端点共用：先按 Content-Length 粗筛（若可得），再流式读取并计数，
    超限立即中止，绝不把整个文件读进内存。

    注意：这里只负责落盘，**调用方解析完必须删除**（简历 PDF 是隐私内容，
    长期留在 data/uploads/ 无意义且会无限增长）。统一用 _cleanup_upload()。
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


def _cleanup_upload(path: Path | None) -> None:
    """删除临时上传文件（用后即删，失败不抛异常）。"""
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
        parent = Path(path).parent
        # 日期目录空了就一并删掉，避免留一堆空文件夹
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError:
        pass


def _parse_upload_sync(target: Path) -> dict[str, Any]:
    """解析上传的 PDF，解析完立刻删除原件（简历属隐私内容，不长期留存）。"""
    try:
        return pdf_import.extract_pdf(target)
    finally:
        _cleanup_upload(target)


# ---------------------------------------------------------------- meta


@api.get("/health")
def health() -> dict[str, Any]:
    return ok(
        {
            "time": now_iso(),
            # 安全：不回绝对路径（会泄漏用户名/目录结构，也给攻击者指路）
            "db": "ok",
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


@api.get("/overview")
def overview_data(
    days: int = Query(30, ge=1, le=180), log_limit: int = Query(30, ge=1, le=200)
) -> dict[str, Any]:
    """3.6 工作总览：简历池健康度 + 投递漏斗 + 活动趋势 + 工作日志 + 行动建议。

    所有指标都基于真实数据计算；没有数据时返回空结构，绝不填充假数据。
    """
    data = overview.overview()
    data["trend"] = overview.activity_trend(days)
    data["log"] = overview.work_log(limit=log_limit)
    return ok(data)


# ---------------------------------------------------------------- 1.1 简历 CRUD


# ---------------------------------------------------------------- AI 智能体分析


class AgentReviewRequest(_LooseModel):
    """智能体点评：可传已有简历，也可直接传结构/文本。"""

    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    text: str = ""
    title: str = ""
    use_llm: bool = True
    open_session: bool = True
    # text 来源且未绑定简历时，是否把解析结果存成一份简历（开会话才有工具可调）
    save: bool = True
    # 用户关注点提示词（可选）：有就按它倾斜，没有按通用标准
    focus: str = ""


@api.post("/agent/review")
async def agent_review_resume(req: AgentReviewRequest) -> Any:
    """AI 智能体分析：对一份简历做整体点评 + 可选开对话会话。"""
    data = req.data()
    profile: dict[str, Any] | None = data.get("profile")
    resume_id = data.get("resume_id")
    version_id = data.get("version_id")

    if not profile and resume_id:
        try:
            profile = repository.get_resume(int(resume_id))["profile"]
        except KeyError:
            return fail("简历不存在", status=404)
    if not profile and version_id:
        try:
            profile = repository.get_version(int(version_id))["profile"]
        except KeyError:
            return fail("版本不存在", status=404)
    parsed_text = False
    if not profile and str(data.get("text") or "").strip():
        parsed = await asyncio.to_thread(pdf_import.parse_resume_text, str(data["text"]))
        profile = parsed["profile"]
        parsed_text = True
    if not profile:
        return fail("请提供 resume_id / version_id / profile / text 之一")

    prof = normalize_profile(profile)
    focus = str(data.get("focus") or "")
    # 文本来源 + 未绑定简历 + open_session：把解析结果落库成简历，
    # 否则开会话拿不到 resume_id，智能体没有工具可调（只能空谈建议）。
    if parsed_text and not resume_id and not version_id and data.get("open_session", True) and data.get("save", True):
        title = str(data.get("title") or "").strip() or f"{prof['basics'].get('name') or '导入'}的简历"
        created = await asyncio.to_thread(repository.create_resume, title, prof)
        resume_id = created["id"]
    if not data.get("open_session", True):
        result = await asyncio.to_thread(
            agent_review.review, prof, use_llm=bool(data.get("use_llm", True)), focus=focus
        )
        result["resume_id"] = int(resume_id) if resume_id else None
        result["version_id"] = int(version_id) if version_id else None
        return ok(result)

    result = await asyncio.to_thread(
        agent_review.quick_start,
        prof,
        use_llm=bool(data.get("use_llm", True)),
        resume_id=int(resume_id) if resume_id else None,
        version_id=int(version_id) if version_id else None,
        title=str(data.get("title") or ""),
        focus=focus,
    )
    # 统一在顶层回传归属信息：前端「去编辑器」按钮靠它跳转，
    # 只放在 result["resume"] 里会多一层解析。
    result["resume_id"] = int(resume_id) if resume_id else None
    result["version_id"] = int(version_id) if version_id else None
    return ok(result)


@api.post("/agent/review/upload")
async def agent_review_upload(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
    title: str = Form(default=""),
    use_llm: str = Form(default="true"),
    save: str = Form(default="true"),
    focus: str = Form(default=""),
) -> Any:
    """上传即分析：PDF 或粘贴文本 → 解析 → AI 点评 →（可选）存成简历并开会话。"""
    raw_text = str(text or "")
    features: dict[str, Any] = {}
    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        if suffix != ".pdf":
            return fail("目前仅支持 PDF；其他格式请复制文本后粘贴")
        target = await _save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(_parse_upload_sync, target)
        except Exception as exc:  # noqa: BLE001
            return fail(f"PDF 解析失败：{exc}", status=500)
        raw_text = extracted["text"]
        features = extracted["features"]
    if not raw_text.strip():
        return fail("请上传 PDF 或粘贴简历文本")

    parsed = await asyncio.to_thread(pdf_import.parse_resume_text, raw_text)
    profile = parsed["profile"]
    if not profile:
        return fail("没能从内容里解析出简历结构，请检查文本")

    resume_id: int | None = None
    resume_title = title.strip() or f"{profile['basics'].get('name') or '导入'}的简历"
    if str(save).lower() in ("1", "true", "yes", "on"):
        created = await asyncio.to_thread(
            repository.create_resume, resume_title, profile, lang="zh"
        ) if _create_resume_accepts_lang() else await asyncio.to_thread(
            repository.create_resume, resume_title, profile
        )
        resume_id = created["id"]

    result = await asyncio.to_thread(
        agent_review.quick_start,
        profile,
        use_llm=str(use_llm).lower() in ("1", "true", "yes", "on"),
        resume_id=resume_id,
        title=resume_title,
        focus=focus,
    )
    result["resume_id"] = resume_id
    result["parsed"] = {
        "confidence": parsed.get("confidence"),
        "warnings": parsed.get("warnings"),
        "unmatched": parsed.get("unmatched"),
    }
    result["features"] = features
    return ok(result)


def _create_resume_accepts_lang() -> bool:
    """create_resume 是否支持 lang 参数（保持向后兼容）。"""
    import inspect

    return "lang" in inspect.signature(repository.create_resume).parameters

@api.get("/resumes")
def list_resumes(
    q: str = "", include_archived: bool = False, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)
) -> dict[str, Any]:
    return ok(repository.list_resumes(include_archived=include_archived, query=q, limit=limit, offset=offset))


@api.post("/resumes")
def create_resume(req: CreateResumeRequest) -> Any:
    data = req.model_dump()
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
def update_resume(resume_id: int, req: UpdateResumeRequest) -> Any:
    try:
        return ok(repository.update_resume(resume_id, req.data()))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/resumes/{resume_id}")
def delete_resume(resume_id: int) -> Any:
    repository.delete_resume(resume_id)
    return ok({"deleted": resume_id})


@api.post("/resumes/{resume_id}/duplicate")
def duplicate_resume(resume_id: int) -> Any:
    try:
        src = repository.get_resume(resume_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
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
        return repository.get_version(payload["version_id"])["profile"]
    if payload.get("resume_id"):
        return repository.get_resume(payload["resume_id"])["profile"]
    raise HTTPException(status_code=400, detail="需要 profile / version_id / resume_id 之一")


def _export_title(payload: dict[str, Any]) -> str:
    """导出文件名与文档元数据优先使用简历标题，而不是简历里的姓名。"""
    explicit = norm_space(str(payload.get("title") or ""))
    if explicit:
        return explicit
    try:
        resume_id = payload.get("resume_id")
        if not resume_id and payload.get("version_id"):
            version = repository.get_version(int(payload["version_id"]), with_profile=False)
            resume_id = version["resume_id"]
        if resume_id:
            return norm_space(str(repository.get_resume(int(resume_id)).get("title") or ""))
    except (KeyError, TypeError, ValueError):
        pass
    return ""


def _do_export(payload: dict[str, Any], kind: str) -> dict[str, Any]:
    profile = _profile_for(payload)
    title = _export_title(payload)
    template = str(payload.get("template") or "")
    lang = payload.get("lang")
    custom_style = payload.get("custom_style")
    # 按版本导出且未显式指定外观时，沿用版本保存时的模板/语言/自定义参数，
    # 保证「存成什么样，导出来就是什么样」（custom_style 随版本落库）。
    if payload.get("version_id") and (not template or lang is None or custom_style is None):
        try:
            version = repository.get_version(int(payload["version_id"]), with_profile=False)
        except (KeyError, TypeError, ValueError):
            version = None
        if version:
            template = template or version["template"]
            if lang is None:
                lang = version["lang"]
            if custom_style is None:
                custom_style = version.get("custom_style")
    template = template or "cn_pro"
    if kind == "both":
        return exporting.export_both(profile, template=template, lang=lang, title=title, custom_style=custom_style)
    if kind == "docx":
        return exporting.export_docx(
            profile,
            template=template,
            lang=lang,
            filename=payload.get("filename"),
            title=title,
            custom_style=custom_style,
        )
    return exporting.export_pdf(
        profile,
        template=template,
        lang=lang,
        page_size=payload.get("page_size"),
        footer=str(payload.get("footer") or ""),
        filename=payload.get("filename"),
        title=title,
        custom_style=custom_style,
    )


@api.post("/export/{kind}")
async def export_now(kind: str, req: ExportRequest) -> Any:
    if kind not in ("pdf", "docx", "both"):
        return fail("kind 只能是 pdf / docx / both")
    data = req.data()
    if data.get("save_version") and not data.get("resume_id"):
        return fail("save_version 需要同时提供 resume_id", status=400)
    try:
        result = await asyncio.to_thread(_do_export, data, kind)
    except HTTPException as exc:
        return fail(str(exc.detail))
    except (TypeError, ValueError) as exc:
        return fail(str(exc), status=400)
    except Exception as exc:  # noqa: BLE001
        return fail(f"导出失败：{exc}", status=500)
    if data.get("save_version"):
        version = repository.create_version(
            data["resume_id"],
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
async def export_async(kind: str, req: ExportRequest) -> Any:
    if kind not in ("pdf", "docx", "both"):
        return fail("kind 只能是 pdf / docx / both")
    data = req.data()

    def work(progress):
        progress(15, "准备渲染数据")
        result = _do_export(data, kind)
        progress(90, "写入文件")
        return result

    task_id = await tasks.run_task(f"export_{kind}", work, message="导出排队中")
    return ok({"task_id": task_id})


@api.post("/export/auto-fit")
async def auto_fit_export(req: AutoFitRequest) -> Any:
    """计算能将简历排入指定页数（默认 1 页）的最佳 custom_style 排版参数。"""
    data = req.data()
    try:
        profile = _profile_for(data)
    except (KeyError, ValueError) as exc:
        return fail(f"获取简历内容失败：{exc}", status=400)

    target_pages = int(data.get("target_pages") or 1)
    base_style = data.get("custom_style")
    page_size = str(data.get("page_size") or "A4")
    lang = data.get("lang")

    try:
        result = await asyncio.to_thread(
            exporting.auto_fit_custom_style,
            profile,
            target_pages=target_pages,
            base_style=base_style,
            lang=lang,
            page_size=page_size,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"自动排版计算失败：{exc}", status=500)
    return ok(result)


@api.get("/exports")
def list_exports() -> dict[str, Any]:
    return ok(exporting.list_exports())


@api.delete("/exports/{filename}")
def delete_export(filename: str) -> Any:
    return ok({"deleted": exporting.delete_export(filename)})


@api.get("/exports/{filename}/preview")
def preview_export(filename: str, page: int = Query(1, ge=1, le=100)) -> Any:
    """Render one page of an exported PDF as a browser-friendly PNG."""
    path = exporting.resolve_export(filename)
    if not path or path.suffix.lower() != ".pdf":
        return fail("PDF 文件不存在", status=404)
    import pymupdf

    try:
        with pymupdf.open(str(path)) as document:
            if page > document.page_count:
                return fail("页码超出范围", status=404)
            pixmap = document[page - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
            image = pixmap.tobytes("png")
    except (OSError, RuntimeError, ValueError) as exc:
        return fail(f"PDF 预览失败：{exc}", status=500)
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "private, no-store"})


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
        "resume_id": version["resume_id"],
        "version_id": version_id,
        "template": template or version["template"],
        "lang": lang or version["lang"],
        "custom_style": version.get("custom_style"),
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


# ---------------------------------------------------------------- AI 编辑安全网


class UndoAiEditRequest(_LooseModel):
    version_id: int | None = None


@api.post("/resumes/{resume_id}/undo-ai-edit")
async def undo_ai_edit(resume_id: int, req: UndoAiEditRequest) -> Any:
    """把简历恢复到指定快照版本——「撤销本轮 AI 修改」的落点。"""
    raw = req.data().get("version_id")
    if not raw:
        return fail("需要 version_id（AI 修改前快照）", status=400)
    try:
        version = await asyncio.to_thread(repository.get_version, int(raw))
    except KeyError:
        return fail("快照版本不存在", status=404)
    except (TypeError, ValueError):
        return fail("version_id 不合法", status=400)
    if int(version["resume_id"]) != resume_id:
        return fail("该快照不属于这份简历", status=400)

    def work() -> dict[str, Any]:
        updated = repository.update_resume(resume_id, {"profile": version["profile"]})
        repository.log_event(
            resume_id=resume_id,
            version_id=int(version["id"]),
            kind="ai_undo",
            message=f"撤销 AI 修改，恢复到「{version['name']}」",
        )
        # 与 ai_edit 同一广播通道：开着的编辑页要提示内容已变化
        tasks.emit(
            {
                "type": "resume_updated",
                "resume_id": resume_id,
                "source": "ai_undo",
                "message": f"已恢复到「{version['name']}」",
            }
        )
        return updated

    try:
        updated = await asyncio.to_thread(work)
    except KeyError:
        return fail("简历不存在", status=404)
    return ok(updated)


@api.get("/resumes/{resume_id}/ai-edit-diff")
def ai_edit_diff(resume_id: int, version_id: int = Query(..., ge=1)) -> Any:
    """快照版本与当前简历内容的文本 diff，供撤销确认框展示改了什么。"""
    try:
        version = repository.get_version(version_id)
        resume = repository.get_resume(resume_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    if int(version["resume_id"]) != resume_id:
        return fail("该快照不属于这份简历", status=400)
    before = profile_to_text(version["profile"]).splitlines()
    after = profile_to_text(resume["profile"]).splitlines()
    lines = list(
        difflib.unified_diff(
            before, after,
            fromfile=f"快照 · {version['name']}", tofile="当前内容",
            lineterm="", n=1,
        )
    )
    return ok({"changed": bool(lines), "diff": lines[:240], "truncated": len(lines) > 240})


# ---------------------------------------------------------------- 3.1 版本


@api.get("/resumes/{resume_id}/versions")
def list_versions(resume_id: int) -> dict[str, Any]:
    return ok(repository.list_versions(resume_id))


@api.post("/resumes/{resume_id}/versions")
def create_version(resume_id: int, req: CreateVersionRequest) -> Any:
    data = req.model_dump()
    try:
        style = normalize_custom_style(data["custom_style"]) if data.get("custom_style") is not None else None
        version = repository.create_version(
            resume_id,
            name=str(data.get("name") or f"版本 {now_iso()}"),
            template=str(data.get("template") or "cn_pro"),
            lang=str(data.get("lang") or "zh"),
            profile=data.get("profile"),
            note=str(data.get("note") or ""),
            jd_id=data.get("jd_id"),
            is_default=bool(data.get("is_default")),
            custom_style=style,
        )
    except KeyError as exc:
        return fail(str(exc), status=404)
    except (TypeError, ValueError) as exc:
        return fail(str(exc), status=400)
    return ok(version)


@api.get("/versions/{version_id}")
def get_version(version_id: int) -> Any:
    try:
        return ok(repository.get_version(version_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.put("/versions/{version_id}")
def update_version(version_id: int, req: UpdateVersionRequest) -> Any:
    data = req.data()
    try:
        if data.get("custom_style") is not None:
            data["custom_style"] = normalize_custom_style(data["custom_style"])
        return ok(repository.update_version(version_id, data))
    except KeyError as exc:
        return fail(str(exc), status=404)
    except (TypeError, ValueError) as exc:
        return fail(str(exc), status=400)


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
        if suffix != ".pdf":
            return fail("目前仅支持 PDF 文件；其他格式请复制文本后使用「粘贴文本解析」")
        target = await _save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(_parse_upload_sync, target)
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
    if suffix != ".pdf":
        return fail("目前仅支持 PDF 文件；其他格式请复制文本后使用「粘贴文本解析」")
    target = await _save_upload(file, suffix)

    # 与同步端点 /api/resumes/import 保持一致的 create 开关语义
    should_create = create.lower() in ("1", "true", "yes", "on")

    def work(progress):
        progress(10, "提取 PDF 文本")
        extracted = _parse_upload_sync(target)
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
async def analyze(req: AnalyzeRequest) -> Any:
    """2.3/2.4/2.5/2.6/2.8 综合分析（可带 JD）。"""
    data = req.model_dump()
    profile = _profile_for(data)
    jd_text = str(data.get("jd_text") or "")
    result = await asyncio.to_thread(analyze_all, profile, jd_text)
    return ok(result)


@api.post("/match")
async def match(req: MatchRequest) -> Any:
    """2.3 关键词覆盖率 + 2.4 语义相似度 + 4.3 匹配打分。"""
    data = req.model_dump()
    if data.get("job_id"):
        profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else None
        result = await asyncio.to_thread(matching.match_job, data["job_id"], profile, data.get("resume_id"))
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


@api.post("/ai/analyze")
async def ai_analyze(req: AiAnalyzeRequest) -> Any:
    """AI 简历分析（新增）：以招聘官视角针对岗位分析简历，LLM 优先、规则兜底。

    与 /analyze（纯规则诊断）、/match（确定性打分）互补：
    这里输出的是可读的「总评 / 优势 / 差距 / 优先行动 / 面试预判」报告。
    """
    data = req.data()
    jd_text = str(data.get("jd_text") or "")
    job_title = str(data.get("job_title") or "")
    if data.get("job_id"):
        try:
            job = matching.get_job(int(data["job_id"]))
        except (KeyError, ValueError):
            return fail("岗位不存在", status=404)
        jd_text = jd_text or str(job.get("raw_text") or "")
        if not job_title:
            job_title = str(job.get("title") or "")
    if not jd_text.strip():
        return fail("请提供 jd_text（岗位描述文本）或 job_id")
    try:
        profile = _profile_for(data)
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    result = await asyncio.to_thread(
        ai_analysis.analyze_for_job,
        profile,
        jd_text,
        use_llm=bool(data.get("use_llm", True)),
        job_title=job_title,
    )
    return ok(result)


@api.post("/ai/sessions")
async def create_ai_session(req: AiSessionCreateRequest) -> Any:
    """创建对话会话：AI 分析报告之后可继续追问，会话内保留上下文。"""
    data = req.data()
    jd_text = str(data.get("jd_text") or "")
    job_title = str(data.get("job_title") or "")
    profile = data.get("profile")
    resume_id = data.get("resume_id")
    version_id = data.get("version_id")
    job_id = data.get("job_id")
    if job_id:
        try:
            job = matching.get_job(int(job_id))
        except (KeyError, ValueError):
            return fail("岗位不存在", status=404)
        jd_text = jd_text or str(job.get("raw_text") or "")
        job_title = job_title or str(job.get("title") or "")
    if resume_id and not profile:
        try:
            profile = repository.get_resume(int(resume_id))["profile"]
        except KeyError:
            return fail("简历不存在", status=404)
    if version_id and not profile:
        try:
            profile = repository.get_version(int(version_id))["profile"]
        except KeyError:
            return fail("版本不存在", status=404)
    if not jd_text.strip():
        return fail("请提供 jd_text 或 job_id")
    if not profile:
        return fail("请提供 resume_id / version_id / profile 之一")
    session = await asyncio.to_thread(
        ai_chat.create_session,
        resume_id=resume_id,
        version_id=version_id,
        job_id=job_id,
        job_title=job_title,
        jd_text=jd_text,
        profile=profile,
    )
    return ok(session)


@api.get("/ai/sessions")
def list_ai_sessions(limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    return ok(ai_chat.list_sessions(limit=min(max(limit, 1), 100)))


@api.get("/ai/sessions/{session_id}")
def get_ai_session(session_id: str) -> Any:
    try:
        return ok(ai_chat.get_session(session_id))
    except ai_chat.ChatError as exc:
        return fail(str(exc), status=404)


@api.delete("/ai/sessions/{session_id}")
def delete_ai_session(session_id: str) -> Any:
    deleted = ai_chat.delete_session(session_id)
    if not deleted:
        return fail("会话不存在", status=404)
    return ok({"deleted": session_id})


@api.post("/ai/sessions/{session_id}/messages")
async def ai_session_chat(session_id: str, req: AiChatMessageRequest) -> Any:
    """发一条消息，AI 带着会话上下文回复（多轮追问）。"""
    data = req.data()
    try:
        result = await asyncio.to_thread(
            ai_chat.chat,
            session_id,
            str(data.get("content") or ""),
            use_llm=bool(data.get("use_llm", True)),
        )
    except ai_chat.ChatError as exc:
        return fail(str(exc), status=404 if "不存在" in str(exc) else 400)
    except llm.LLMError as exc:
        return fail(str(exc), status=400)
    return ok(result)


@api.post("/ai/sessions/{session_id}/messages/stream")
async def ai_session_chat_stream(session_id: str, req: AiChatMessageRequest) -> Any:
    """流式发送消息，通过 SSE (text/event-stream) 逐 chunk 返回实时打字机响应。"""
    data = req.data()
    content = str(data.get("content") or "")
    use_llm = bool(data.get("use_llm", True))

    async def event_generator():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        def producer() -> None:
            try:
                for item in ai_chat.stream_chat(session_id, content, use_llm=use_llm):
                    loop.call_soon_threadsafe(queue.put_nowait, item)
            except Exception as e:  # noqa: BLE001
                loop.call_soon_threadsafe(queue.put_nowait, {"event": "error", "error": str(e)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        task = asyncio.to_thread(producer)
        asyncio.create_task(task)

        while True:
            item = await queue.get()
            if item is None:
                break
            event_name = item.get("event") or "message"
            payload = json.dumps(item, ensure_ascii=False)
            yield f"event: {event_name}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@api.post("/resumes/{resume_id}/tailor")
async def tailor(resume_id: int, req: TailorRequest) -> Any:
    """1.3 针对岗位动态裁剪内容（选 bullet points）。"""
    data = req.model_dump()
    jd_text = str(data.get("jd_text") or "")
    if data.get("job_id") and not jd_text:
        try:
            jd_text = matching.get_job(data["job_id"])["raw_text"]
        except KeyError as exc:
            return fail(str(exc), status=404)
    if not jd_text.strip():
        return fail("请提供 jd_text 或 job_id")
    try:
        profile = normalize_profile(data.get("profile")) if data.get("profile") else repository.get_resume(resume_id)["profile"]
    except KeyError as exc:
        return fail(str(exc), status=404)
    result = await asyncio.to_thread(
        tailor_profile, profile, jd_text, data["keep_ratio"], data["max_bullets"]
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
async def rewrite_endpoint(req: RewriteRequest) -> Any:
    """2.9 改写建议与一键替换 + 2.7 HR 追问。"""
    data = req.model_dump()
    mode = str(data.get("mode") or "bullets")
    use_llm = data["use_llm"]
    jd_text = str(data.get("jd_text") or "")
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else normalize_profile({})

    if mode == "summary":
        return ok(
            await asyncio.to_thread(rewrite.rewrite_summary, profile, jd_text, use_llm=use_llm)
        )
    if mode == "followups":
        return ok(
            await asyncio.to_thread(
                rewrite.hr_followups, profile, jd_text, use_llm=use_llm, limit=data["limit"]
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
def apply_rewrite(resume_id: int, req: ApplyRewriteRequest) -> Any:
    """把改写结果一键写回简历（2.9 的"一键替换"）。"""
    data = req.model_dump()
    try:
        resume = repository.get_resume(resume_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    profile = normalize_profile(data.get("profile") or resume["profile"])
    path = str(data.get("path") or "")
    new_text = str(data.get("text") or "").strip()
    if not path or not new_text:
        return fail("需要 path 与 text")
    parts = path.split(".")
    if len(parts) != 4 or parts[0] not in ("experiences", "projects") or parts[2] != "bullets":
        return fail("path 格式应为 experiences.<i>.bullets.<j>")
    try:
        e_idx, b_idx = int(parts[1]), int(parts[3])
    except ValueError:
        return fail("path 里的序号必须是整数")
    # 负数会被 Python 解析成"从末尾数"，-1 能绕过越界检查改掉最后一条要点
    if e_idx < 0 or b_idx < 0:
        return fail("path 里的序号不能为负数")
    try:
        bucket = profile[parts[0]]
        bucket[e_idx]["bullets"][b_idx] = new_text
    except (IndexError, KeyError, ValueError):
        return fail("path 指向的要点不存在")
    updated = repository.update_resume(resume_id, {"profile": profile})
    repository.log_event(resume_id=resume_id, kind="rewrite", message=f"替换要点：{new_text[:40]}…")
    return ok(updated)


# ---------------------------------------------------------------- 4.x 岗位 + 匹配


@api.get("/jobs")
def list_jobs(q: str = "", limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> dict[str, Any]:
    return ok(matching.list_jobs(limit=limit, offset=offset, query=q))


@api.post("/jobs")
def create_job(req: CreateJobRequest) -> Any:
    data = req.data()
    try:
        job = matching.upsert_job(data, adapter=str(data.get("adapter") or "manual"))
    except ValueError as exc:
        return fail(str(exc))
    return ok(job)


@api.options("/jobs/clip")
def options_clip_job() -> Response:
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, X-Access-Token",
            "Access-Control-Max-Age": "86400",
        },
    )


@api.post("/jobs/clip")
def clip_job(req: CreateJobRequest) -> Response:
    """浏览器小书签 (Bookmarklet) / 插件一键抓取 JD 专用端点（支持跨域 CORS）。"""
    data = req.data()
    adapter = str(data.get("adapter") or "bookmarklet")
    try:
        job = matching.upsert_job(data, adapter=adapter)
    except ValueError as exc:
        res = fail(str(exc), status=400)
    else:
        try:
            default_profile = repository.get_default_profile()
            match_info = matching.match_resume_to_jd(default_profile, job.get("raw_text") or "")
            job["match_score"] = match_info.get("score")
            job["matched_skills"] = match_info.get("matched_skills", [])[:5]
            job["missing_skills"] = match_info.get("missing_skills", [])[:5]
        except Exception:  # noqa: BLE001
            pass
        res = ok(job)

    if isinstance(res, JSONResponse):
        resp = res
    else:
        resp = JSONResponse(content=res, status_code=200)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Access-Token"
    return resp


@api.post("/jobs/import")
def import_jobs(req: ImportJobsRequest) -> Any:
    """4.2 批量导入 + 去重归一化。"""
    data = req.model_dump()
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return fail("请提供 items 数组")
    return ok(matching.bulk_import(items, adapter=str(data.get("adapter") or "json")))


@api.post("/jobs/rank")
async def rank_jobs(req: RankJobsRequest) -> Any:
    """4.3 岗位-简历匹配排序；网络调用在工作线程，不阻塞事件循环。"""
    data = req.model_dump()
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else repository.get_default_profile()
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


@api.post("/jobs/rank/async")
async def rank_jobs_async(req: RankJobsRequest) -> Any:
    """大批量排序的持久任务：通过 /api/tasks/{task_id} 或 WebSocket 查看进度。"""
    data = req.model_dump()
    profile = _profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else repository.get_default_profile()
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
        if suffix != ".pdf":
            return fail("目前仅支持 PDF 文件")
        target = await _save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(_parse_upload_sync, target)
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
def list_applications(status: str = "", q: str = "", limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> dict[str, Any]:
    return ok(repository.list_applications(status=status, query=q, limit=limit, offset=offset))


@api.get("/applications/board")
def applications_board() -> dict[str, Any]:
    return ok(repository.board())


@api.post("/applications")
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
def update_application(app_id: int, req: UpdateApplicationRequest) -> Any:
    try:
        return ok(repository.update_application(app_id, req.data()))
    except KeyError as exc:
        return fail(str(exc), status=404)


@api.delete("/applications/{app_id}")
def delete_application(app_id: int) -> Any:
    repository.delete_application(app_id)
    return ok({"deleted": app_id})


@api.get("/applications/{app_id}/timeline")
def application_timeline(app_id: int, limit: int = Query(200, ge=1, le=1000)) -> dict[str, Any]:
    try:
        app = repository.get_application(app_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    return ok({"application": app, "events": repository.timeline(application_id=app_id, limit=limit)})


@api.post("/applications/{app_id}/events")
def add_application_event(app_id: int, req: AddApplicationEventRequest) -> Any:
    data = req.model_dump()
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
def timeline(resume_id: int | None = None, limit: int = Query(100, ge=1, le=1000)) -> dict[str, Any]:
    return ok(repository.timeline(resume_id=resume_id, limit=limit))


@api.get("/search")
def search(q: str = Query("", description="全文检索关键词"), limit: int = Query(40, ge=1, le=200), entity: str = "") -> dict[str, Any]:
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
def list_tasks(limit: int = Query(30, ge=1, le=200)) -> dict[str, Any]:
    return ok(tasks.list_tasks(limit))


@api.get("/tasks/{task_id}")
def get_task(task_id: str) -> Any:
    task = tasks.get_task(task_id)
    if not task:
        return fail(f"任务 {task_id} 不存在", status=404)
    return ok(task)


# ---------------------------------------------------------------- 5.3 设置


# LLM 接入预设：常见 OpenAI 兼容服务的「一键填入」模板。
# 只作为填表起点，用户可任意改（自建 vLLM / Ollama / 中转站都行）。
LLM_PRESETS = [
    {
        "id": "deepseek",
        "label": "DeepSeek（官方）",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "hint": "国内直连、价格低，适合日常简历分析",
        "key_url": "https://platform.deepseek.com/api_keys",
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "hint": "需要有效 Key 与外网访问",
        "key_url": "https://platform.openai.com/api-keys",
    },
    {
        "id": "qwen",
        "label": "通义千问（阿里云 DashScope）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "hint": "国内直连，使用 OpenAI 兼容模式",
        "key_url": "https://bailian.console.aliyun.com/",
    },
    {
        "id": "zhipu",
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "hint": "国内直连，glm-4-flash 有免费额度",
        "key_url": "https://open.bigmodel.cn/usercenter/apikeys",
    },
    {
        "id": "moonshot",
        "label": "Moonshot（Kimi）",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "hint": "国内直连",
        "key_url": "https://platform.moonshot.cn/console/api-keys",
    },
    {
        "id": "siliconflow",
        "label": "硅基流动（SiliconFlow）",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "Qwen/Qwen2.5-7B-Instruct",
        "hint": "聚合多家开源模型，按量计费",
        "key_url": "https://cloud.siliconflow.cn/account/ak",
    },
    {
        "id": "ollama",
        "label": "本地 Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "hint": "本机免费，需先执行 ollama pull 对应模型",
        "key_url": "",
    },
    {
        "id": "custom",
        "label": "自定义 / 其他兼容端点",
        "base_url": "",
        "model": "",
        "hint": "任意 OpenAI 兼容服务（自建 vLLM、中转站等），手动填写",
        "key_url": "",
    },
]


@api.get("/llm/presets")
def llm_presets() -> dict[str, Any]:
    """LLM 接入预设：前端用来一键填充 Base URL / 模型名，减少手工配置门槛。"""
    return ok(LLM_PRESETS)


class ListModelsRequest(_LooseModel):
    """拉取模型列表；base_url / api_key 留空则用已保存配置。"""

    base_url: str = ""
    api_key: str = ""


@api.post("/llm/models")
async def llm_models(req: ListModelsRequest) -> Any:
    """从服务端自动获取可用模型列表（OpenAI 兼容 GET /v1/models）。

    设置页填完 Base URL 与 Key 后点「获取模型」，即可从下拉里选，不用手敲模型名。
    """
    data = req.data()
    try:
        result = await asyncio.to_thread(
            llm.list_models,
            str(data.get("base_url") or ""),
            str(data.get("api_key") or ""),
        )
    except llm.LLMError as exc:
        return fail(str(exc), status=400)
    return ok(result)


# ---------------------------------------------------------------- 访问口令


class LoginRequest(_LooseModel):
    token: str = ""


@api.get("/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    """前端启动时查询：要不要弹登录框。"""
    try:
        expected = security.current_token()
    except security.AccessConfigError:
        return fail("访问控制配置无法读取", status=503)
    enabled = bool(expected)
    authed = True
    if enabled:
        provided = request.headers.get("x-access-token", "") or request.cookies.get("ai_resume_token", "")
        authed = bool(provided) and hmac.compare_digest(provided, expected)
    return ok({"enabled": enabled, "authed": authed})


@api.post("/auth/login")
def auth_login(req: LoginRequest) -> Any:
    """校验口令并写入 cookie（HttpOnly，仅本机有效场景够用）。"""
    try:
        expected = security.current_token()
    except security.AccessConfigError:
        return fail("访问控制配置无法读取", status=503)
    if not expected:
        return ok({"enabled": False, "authed": True})
    token = str(req.data().get("token") or "")
    if not token or not hmac.compare_digest(token, expected):
        return fail("口令不正确", status=403)
    response = JSONResponse(ok({"enabled": True, "authed": True}))
    response.set_cookie(
        "ai_resume_token",
        token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return response


@api.get("/llm/status")
def llm_status() -> dict[str, Any]:
    """LLM 配置状态与最近调用记录（旧版由 Jinja 注入，SPA 需要自己取）。"""
    return ok(llm.status())


@api.get("/config")
def get_config() -> dict[str, Any]:
    return ok(config.public_config())


# PUT /api/config 的键白名单：section -> 允许写入的子键（防止任意键写穿配置文件）
CONFIG_ALLOWED_KEYS: dict[str, tuple[str, ...]] = {
    "llm": ("base_url", "api_key", "model", "timeout", "temperature"),
    "embedding": ("mode", "model", "base_url", "api_key", "budget_seconds"),
    "ocr": ("enabled", "lang", "tesseract_cmd"),
    "render": ("default_template", "page_size", "font_regular", "font_bold"),
    "delivery": ("daily_limit", "min_delay_sec", "max_delay_sec"),
    "ui": ("page_size",),
}


@api.put("/config")
def put_config(req: ConfigUpdateRequest) -> Any:
    data = req.data()
    unknown_sections = sorted(set(data) - set(CONFIG_ALLOWED_KEYS))
    if unknown_sections:
        return fail(f"不支持的配置项：{'、'.join(unknown_sections)}", status=400)
    patch: dict[str, Any] = {}
    for section, allowed in CONFIG_ALLOWED_KEYS.items():
        if section not in data:
            continue
        value = data[section]
        if not isinstance(value, dict):
            return fail(f"配置项 {section} 必须是对象", status=400)
        unknown = sorted(set(value) - set(allowed))
        if unknown:
            return fail(f"配置项 {section} 不支持的键：{'、'.join(unknown)}", status=400)
        patch[section] = value
    llm_patch = patch.get("llm")
    if isinstance(llm_patch, dict) and "api_key" in llm_patch:
        api_key = llm_patch["api_key"]
        if not isinstance(api_key, str):
            return fail("llm.api_key 必须是字符串", status=400)
        if api_key.startswith("*"):
            # 前端回显的是脱敏值，原样保留旧 key
            llm_patch.pop("api_key", None)
    emb_patch = patch.get("embedding")
    if isinstance(emb_patch, dict) and "api_key" in emb_patch:
        emb_api_key = emb_patch["api_key"]
        if not isinstance(emb_api_key, str):
            return fail("embedding.api_key 必须是字符串", status=400)
        if emb_api_key.startswith("*"):
            emb_patch.pop("api_key", None)
    merged = config.update_config(patch)
    # 配置变化可能改变向量来源；旧内存缓存有键隔离，但清理可避免无用驻留。
    if "embedding" in patch or "llm" in patch:
        llm._EMBEDDING_CACHE.clear()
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


@api.post("/config/test-embedding")
async def test_embedding() -> Any:
    cfg = config.load_config()
    emb = cfg.get("embedding") or {}
    model = str(emb.get("model") or "text-embedding-3-small").strip()
    base_url = str(emb.get("base_url") or (cfg.get("llm") or {}).get("base_url") or "").strip()
    api_key = str(emb.get("api_key") or (cfg.get("llm") or {}).get("api_key") or "").strip()
    if not base_url:
        return fail("请先配置 Embedding Base URL 或 LLM Base URL")
    try:
        vec = await asyncio.to_thread(
            llm.get_embedding,
            "测试语义嵌入向量连通性",
            model=model,
            base_url=base_url,
            api_key=api_key,
        )
    except llm.LLMError as exc:
        return fail(str(exc))
    except Exception as exc:  # noqa: BLE001
        return fail(f"测试异常：{exc}")
    return ok({"dimensions": len(vec), "model": model, "preview": [round(x, 4) for x in vec[:5]]})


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
def validate_profile(req: ValidateProfileRequest) -> Any:
    profile = normalize_profile(req.model_dump().get("profile") or {})
    return ok({"profile": profile, "stats": profile_stats(profile), "text": profile_to_text(profile)[:4000]})


@api.post("/coverage")
def coverage(req: CoverageRequest) -> Any:
    data = req.model_dump()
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

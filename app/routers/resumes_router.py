"""简历、历史版本、多版本对比、双语互译、文档导入与 PDF/Word 导出路由。"""
from __future__ import annotations

import asyncio
import difflib
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import Field

from .. import tasks
from ..analysis import ats_check_pdf, extract_keywords
from ..render import fonts
from ..render import pdf as pdf_render
from ..render.custom import normalize_custom_style
from ..schemas import LANG_CHOICES, TEMPLATES, normalize_profile, profile_stats, profile_to_text
from ..services import ai_changes, exporting, pdf_import, repository, resume_importing, translate
from ..utils import now_iso
from .common import LooseModel, OriginGuardRoute, export_title, fail, ok, profile_for, save_upload

router = APIRouter(route_class=OriginGuardRoute)


class CreateResumeRequest(LooseModel):
    title: str = ""
    profile: dict[str, Any] = Field(default_factory=dict)
    lang: str = "zh"
    tags: list[str] = Field(default_factory=list)


class UpdateResumeRequest(LooseModel):
    title: str | None = None
    lang: str | None = None
    tags: list[str] | None = None
    is_archived: bool | None = None
    profile: dict[str, Any] | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class ExportRequest(LooseModel):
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


class AutoFitRequest(LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    target_pages: int = Field(1, ge=1, le=5)
    custom_style: dict[str, Any] | None = None
    lang: str | None = None
    page_size: str | None = None
    jd_id: int | None = None


class CreateVersionRequest(LooseModel):
    name: str = ""
    template: str = "cn_pro"
    lang: str = "zh"
    profile: dict[str, Any] | None = None
    note: str = ""
    jd_id: int | None = None
    is_default: bool = False
    custom_style: dict[str, Any] | None = None


class ConfirmImportRequest(LooseModel):
    receipt: str = ""
    profile: dict[str, Any] = Field(default_factory=dict)
    title: str = ""
    source: str = "text"
    confidence: float = 0


class UpdateVersionRequest(LooseModel):
    name: str | None = None
    template: str | None = None
    lang: str | None = None
    note: str | None = None
    jd_id: int | None = None
    profile: dict[str, Any] | None = None
    is_default: bool | None = None
    custom_style: dict[str, Any] | None = None


class UndoAiEditRequest(LooseModel):
    version_id: int | None = None


class VersionDiffRequest(LooseModel):
    left: str | int = "default"
    right: str | int = "current"
    left_profile: dict[str, Any] | None = None
    right_profile: dict[str, Any] | None = None


class TranslateResumeRequest(LooseModel):
    target_lang: str = "en"
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    save_version: bool = True
    version_name: str = ""
    use_llm: bool = True


def _run_upload_parse(target: Path) -> dict[str, Any]:
    """委托顶层 api._parse_upload_sync，确保单元测试对 api._cleanup_upload 的 monkeypatch 原样生效。"""
    from . import api as api_mod

    return api_mod._parse_upload_sync(target)


@router.get("/resumes")
def list_resumes(
    q: str = "", include_archived: bool = False, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)
) -> dict[str, Any]:
    return ok(repository.list_resumes(include_archived=include_archived, query=q, limit=limit, offset=offset))


@router.post("/resumes")
def create_resume(req: CreateResumeRequest) -> Any:
    data = req.model_dump()
    raw_profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    basics = raw_profile.get("basics") if isinstance(raw_profile.get("basics"), dict) else {}
    if not (data.get("title") or basics.get("name")):
        return fail("请至少填写简历名称或姓名")
    item = repository.create_resume(
        str(data.get("title") or "未命名简历"),
        raw_profile,
        lang=str(data.get("lang") or "zh"),
        tags=data.get("tags") or [],
    )
    return ok(item)


@router.get("/resumes/{resume_id}")
def get_resume(resume_id: int) -> Any:
    try:
        return ok(repository.get_resume(resume_id, with_versions=True))
    except KeyError as exc:
        return fail(str(exc), status=404)


@router.put("/resumes/{resume_id}")
def update_resume(resume_id: int, req: UpdateResumeRequest) -> Any:
    try:
        return ok(repository.update_resume(resume_id, req.data(), expected_revision=req.expected_revision))
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)
    except KeyError as exc:
        return fail(str(exc), status=404)


@router.delete("/resumes/{resume_id}")
def delete_resume(resume_id: int) -> Any:
    repository.delete_resume(resume_id)
    return ok({"deleted": resume_id})


@router.post("/resumes/{resume_id}/duplicate")
def duplicate_resume(resume_id: int) -> Any:
    try:
        src = repository.get_resume(resume_id)
    except KeyError as exc:
        return fail(str(exc), status=404)
    item = repository.create_resume(f"{src['title']} 副本", src["profile"], lang=src["lang"], tags=src["tags"])
    return ok(item)


@router.get("/templates")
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


def _do_export(payload: dict[str, Any], kind: str) -> dict[str, Any]:
    profile = profile_for(payload)
    title = export_title(payload)
    template = str(payload.get("template") or "")
    lang = payload.get("lang")
    custom_style = payload.get("custom_style")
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
        return exporting.export_both(
            profile,
            template=template,
            lang=lang,
            page_size=payload.get("page_size"),
            title=title,
            custom_style=custom_style,
        )
    if kind == "docx":
        return exporting.export_docx(
            profile,
            template=template,
            lang=lang,
            page_size=payload.get("page_size"),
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


# 静态路由 /export/auto-fit 必须在 /export/{kind} 之前注册
@router.post("/export/auto-fit")
async def auto_fit_export(req: AutoFitRequest) -> Any:
    data = req.data()
    try:
        profile = profile_for(data)
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    except (KeyError, ValueError) as exc:
        return fail(f"获取简历内容失败：{exc}", status=400)

    target_pages = int(data.get("target_pages") or 1)
    base_style = data.get("custom_style")
    page_size = str(data.get("page_size") or "").strip() or None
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


@router.post("/export/{kind}")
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
        style = normalize_custom_style(data["custom_style"]) if data.get("custom_style") is not None else None
        version = await asyncio.to_thread(
            repository.create_version,
            data["resume_id"],
            name=str(
                data.get("version_name")
                or exporting.suggest_version_name(profile_for(data), str(data.get("template") or "cn_pro"))
            ),
            template=str(data.get("template") or "cn_pro"),
            lang=str(data.get("lang") or "zh"),
            profile=profile_for(data),
            note=f"导出 {kind}",
            jd_id=data.get("jd_id"),
            custom_style=style,
        )
        result["version"] = version
    return ok(result)


@router.post("/export/{kind}/async")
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


@router.get("/exports")
def list_exports() -> dict[str, Any]:
    return ok(exporting.list_exports())


@router.delete("/exports/{filename}")
def delete_export(filename: str) -> Any:
    return ok({"deleted": exporting.delete_export(filename)})


@lru_cache(maxsize=32)
def _render_pdf_page_png(path_str: str, mtime_ns: int, page: int) -> bytes:
    import pymupdf

    del mtime_ns  # 参与缓存键以确保文件变更时自动失效
    with pymupdf.open(path_str) as document:
        if page > document.page_count:
            raise IndexError("页码超出范围")
        pixmap = document[page - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
        return pixmap.tobytes("png")


@router.get("/exports/{filename}/preview")
def preview_export(filename: str, page: int = Query(1, ge=1, le=100)) -> Any:
    path = exporting.resolve_export(filename)
    if not path or path.suffix.lower() != ".pdf":
        return fail("PDF 文件不存在", status=404)
    try:
        st = path.stat()
        image = _render_pdf_page_png(str(path), st.st_mtime_ns, page)
    except IndexError:
        return fail("页码超出范围", status=404)
    except (OSError, RuntimeError, ValueError) as exc:
        return fail(f"PDF 预览失败：{exc}", status=500)
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.get("/versions/{version_id}/export")
async def export_version(
    version_id: int,
    fmt: str = Query("pdf", pattern="^(pdf|docx|both)$"),
    template: str = Query("", description="留空则用版本自身模板"),
    lang: str = Query(""),
):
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
    media = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }["pdf" if fmt == "both" else fmt]
    return FileResponse(path, media_type=media, filename=first.get("display_name") or path.name)


@router.post("/resumes/{resume_id}/undo-ai-edit")
async def undo_ai_edit(resume_id: int, req: UndoAiEditRequest) -> Any:
    raw = req.data().get("version_id")
    if not raw:
        return fail("需要 version_id（AI 修改前快照）", status=400)
    try:
        updated = await asyncio.to_thread(ai_changes.undo, resume_id, int(raw))
    except KeyError:
        return fail("快照版本或简历不存在", status=404)
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)
    except (TypeError, ValueError) as exc:
        return fail(str(exc), status=400)
    return ok(updated)


@router.get("/resumes/{resume_id}/ai-edit-diff")
def ai_edit_diff(resume_id: int, version_id: int = Query(..., ge=1)) -> Any:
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
            before,
            after,
            fromfile=f"快照 · {version['name']}",
            tofile="当前内容",
            lineterm="",
            n=1,
        )
    )
    return ok({"changed": bool(lines), "diff": lines[:240], "truncated": len(lines) > 240})


def _resolve_diff_side(
    resume: dict[str, Any],
    spec: str | int | None,
    override_profile: dict[str, Any] | None,
    default_label: str,
) -> tuple[dict[str, Any], str]:
    if isinstance(override_profile, dict):
        return normalize_profile(override_profile), default_label
    token = str(spec if spec is not None else "current").strip().lower()
    if token in ("", "current", "main", "resume"):
        return normalize_profile(resume["profile"]), f"当前主简历（{resume['title']}）"
    if token == "default":
        vers = repository.list_versions(int(resume["id"]))
        hit = next((v for v in vers if v.get("is_default")), vers[0] if vers else None)
        if hit:
            ver = repository.get_version(int(hit["id"]))
            return normalize_profile(ver["profile"]), f"版本 · {ver['name']}"
        return normalize_profile(resume["profile"]), f"当前主简历（{resume['title']}）"
    try:
        vid = int(token)
    except ValueError as exc:
        raise ValueError(f"非法的版本标识：{spec}") from exc
    ver = repository.get_version(vid)
    if int(ver["resume_id"]) != int(resume["id"]):
        raise ValueError("所选版本不属于该简历")
    return normalize_profile(ver["profile"]), f"版本 · {ver['name']}"


@router.get("/resumes/{resume_id}/versions/diff")
def diff_resume_versions_get(
    resume_id: int,
    left: str = Query("default", description="左侧版本 ID 或 current/default"),
    right: str = Query("current", description="右侧版本 ID 或 current/default"),
) -> Any:
    try:
        resume = repository.get_resume(resume_id)
        l_prof, l_label = _resolve_diff_side(resume, left, None, "左侧")
        r_prof, r_label = _resolve_diff_side(resume, right, None, "右侧")
    except KeyError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc), status=400)
    return ok(repository.diff_profiles(l_prof, r_prof, left_label=l_label, right_label=r_label))


@router.post("/resumes/{resume_id}/versions/diff")
def diff_resume_versions_post(resume_id: int, req: VersionDiffRequest) -> Any:
    data = req.data()
    try:
        resume = repository.get_resume(resume_id)
        l_prof, l_label = _resolve_diff_side(
            resume,
            data.get("left", "default"),
            data.get("left_profile") if isinstance(data.get("left_profile"), dict) else None,
            str(data.get("left_label") or "编辑器当前草稿"),
        )
        r_prof, r_label = _resolve_diff_side(
            resume,
            data.get("right", "current"),
            data.get("right_profile") if isinstance(data.get("right_profile"), dict) else None,
            str(data.get("right_label") or "编辑器当前草稿"),
        )
    except KeyError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc), status=400)
    return ok(repository.diff_profiles(l_prof, r_prof, left_label=l_label, right_label=r_label))


@router.get("/resumes/{resume_id}/versions")
def list_versions(resume_id: int) -> dict[str, Any]:
    return ok(repository.list_versions(resume_id))


@router.post("/resumes/{resume_id}/versions")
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


@router.get("/versions/{version_id}")
def get_version(version_id: int) -> Any:
    try:
        return ok(repository.get_version(version_id))
    except KeyError as exc:
        return fail(str(exc), status=404)


@router.put("/versions/{version_id}")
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


@router.delete("/versions/{version_id}")
def delete_version(version_id: int) -> Any:
    repository.delete_version(version_id)
    return ok({"deleted": version_id})


@router.post("/resumes/import")
async def import_resume(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
    create: str = Form(default="true"),
    title: str = Form(default=""),
    use_llm: str = Form(default="false"),
) -> Any:
    raw_text = text or ""
    features: dict[str, Any] = {}
    source = "text"
    direct_profile: dict[str, Any] | None = None
    want_llm = str(use_llm).strip().lower() in ("1", "true", "yes", "on")
    should_create = create.lower() in ("1", "true", "yes", "on")
    receipt = ""

    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        if suffix not in pdf_import.SUPPORTED_IMPORT_SUFFIXES:
            return fail(
                f"暂不支持 {suffix} 格式；支持 {', '.join(pdf_import.SUPPORTED_IMPORT_SUFFIXES)} 或直接粘贴文本解析"
            )
        target = await save_upload(file, suffix)
        try:
            receipt = await asyncio.to_thread(resume_importing.fingerprint, target, title=title, use_llm=want_llm)
            extracted = await asyncio.to_thread(_run_upload_parse, target)
        except (TypeError, ValueError) as exc:
            return fail(f"文件解析失败：{exc}", status=400)
        except Exception as exc:  # noqa: BLE001
            return fail(f"文件解析失败：{exc}", status=500)
        raw_text = extracted.get("text") or ""
        features = extracted.get("features") or {}
        source = extracted.get("source") or suffix.lstrip(".")
        direct_profile = extracted.get("direct_profile") if isinstance(extracted.get("direct_profile"), dict) else None
        if not raw_text.strip() and direct_profile is None:
            return fail(
                "未能从上传文件中提取到有效文本（若为扫描件 PDF，可在「设置」中启用 OCR 兜底，或改为粘贴文本解析）。"
            )

    if not raw_text.strip() and direct_profile is None:
        return fail("请上传简历文件（PDF / Word / Markdown / JSON）或粘贴简历文本")
    receipt = receipt or resume_importing.fingerprint(raw_text, title=title, use_llm=want_llm)

    if want_llm or direct_profile is not None:
        parsed = await asyncio.to_thread(
            pdf_import.parse_resume_smart,
            raw_text,
            use_llm=want_llm,
            direct_profile=direct_profile,
        )
    else:
        parsed = await asyncio.to_thread(pdf_import.parse_resume_text, raw_text)

    profile = parsed["profile"]
    result: dict[str, Any] = {
        "profile": profile,
        "confidence": parsed["confidence"],
        "warnings": parsed["warnings"],
        "unmatched": parsed["unmatched"],
        "parser": parsed.get("parser") or "heuristic",
        "source": source,
        "features": features,
        "stats": profile_stats(profile),
        "raw_text": raw_text[:20000],
        "import_receipt": receipt,
    }
    if features:
        result["ats"] = ats_check_pdf(features, raw_text)
    if should_create:
        item, reused = await asyncio.to_thread(
            resume_importing.save, receipt, parsed, title=title, source=source,
        )
        result["resume"] = item
        result["reused"] = reused
    return ok(result)


@router.post("/resumes/import/confirm")
def confirm_import(req: ConfirmImportRequest) -> Any:
    data = req.data()
    receipt = str(data.get("receipt") or "").strip()
    if not receipt or len(receipt) > 128:
        return fail("缺少有效的导入回执")
    if not data.get("profile"):
        return fail("解析结果为空，无法创建简历")
    source = str(data.get("source") or "text").strip()[:40] or "text"
    parsed = {
        "profile": data["profile"],
        "confidence": max(0.0, min(100.0, float(data.get("confidence") or 0))),
    }
    try:
        item, reused = resume_importing.save(
            receipt, parsed, title=str(data.get("title") or ""), source=source,
        )
    except (TypeError, ValueError) as exc:
        return fail(f"创建简历失败：{exc}", status=400)
    return ok({"resume": item, "reused": reused})


@router.post("/resumes/import/async")
async def import_resume_async(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    create: str = Form(default="true"),
    use_llm: str = Form(default="false"),
) -> Any:
    from . import api as api_mod

    suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
    if suffix not in pdf_import.SUPPORTED_IMPORT_SUFFIXES:
        return fail(
            f"暂不支持 {suffix} 格式；支持 {', '.join(pdf_import.SUPPORTED_IMPORT_SUFFIXES)} 或直接粘贴文本解析"
        )
    target = await save_upload(file, suffix)

    should_create = create.lower() in ("1", "true", "yes", "on")
    want_llm = str(use_llm).strip().lower() in ("1", "true", "yes", "on")

    def work(progress):
        progress(10, "提取文档内容")
        receipt = resume_importing.fingerprint(target, title=title, use_llm=want_llm)
        extracted = _run_upload_parse(target)
        direct_profile = extracted.get("direct_profile") if isinstance(extracted.get("direct_profile"), dict) else None
        if not (extracted.get("text") or "").strip() and direct_profile is None:
            raise ValueError(
                "未能提取到有效文本（若为扫描件 PDF，可在「设置」中启用 OCR 兜底，或改为粘贴文本解析）。"
            )
        progress(55, "AI 智能结构化解析" if want_llm else "结构化解析")
        if want_llm or direct_profile is not None:
            parsed = pdf_import.parse_resume_smart(
                extracted.get("text") or "",
                use_llm=want_llm,
                direct_profile=direct_profile,
            )
        else:
            parsed = pdf_import.parse_resume_text(extracted["text"])
        item = None
        reused = False
        if parsed["profile"] and should_create:
            item, reused = resume_importing.save(
                receipt, parsed, title=title, source=extracted["source"],
            )
        return {
            "confidence": parsed["confidence"],
            "warnings": parsed["warnings"],
            "unmatched": parsed.get("unmatched") or [],
            "parser": parsed.get("parser") or "heuristic",
            "profile": parsed["profile"],
            "resume": item,
            "reused": reused,
            "import_receipt": receipt,
            "source": extracted["source"],
            "features": extracted["features"],
        }

    try:
        task_id = await tasks.run_task(
            "import_pdf", work, message="解析简历排队中", on_discard=lambda: api_mod._cleanup_upload(target),
        )
    except BaseException:
        api_mod._cleanup_upload(target)
        raise
    return ok({"task_id": task_id})


@router.post("/resumes/{resume_id}/translate")
async def translate_resume(resume_id: int, req: TranslateResumeRequest) -> Any:
    data = req.data()
    try:
        resume = repository.get_resume(resume_id)
    except KeyError as exc:
        return fail(str(exc), status=404)

    target_lang = str(data.get("target_lang") or "en").strip().lower()
    if target_lang not in ("en", "zh"):
        return fail("target_lang 仅支持 en 或 zh", status=400)

    if isinstance(data.get("profile"), dict):
        src_profile = normalize_profile(data["profile"])
    elif data.get("version_id"):
        try:
            ver = repository.get_version(int(data["version_id"]))
        except (KeyError, TypeError, ValueError) as exc:
            return fail(f"版本不存在：{exc}", status=404)
        src_profile = normalize_profile(ver["profile"])
    else:
        src_profile = normalize_profile(resume["profile"])

    res = await asyncio.to_thread(
        translate.translate_profile,
        src_profile,
        target_lang=target_lang,
        use_llm=bool(data.get("use_llm", True)),
    )

    saved_version = None
    if bool(data.get("save_version", True)):
        default_vname = "English Version" if target_lang == "en" else "中文版本"
        vname = str(data.get("version_name") or "").strip() or default_vname
        rec_tpl = res.get("recommended_template") or ("en_min" if target_lang == "en" else "cn_pro")
        saved_version = repository.create_version(
            resume_id,
            name=vname,
            template=rec_tpl,
            lang=target_lang,
            profile=res["profile"],
            note=f"{'AI 互译' if res['source'] == 'llm' else '术语转换'}（→ {target_lang.upper()}）",
        )
        repository.log_event(
            resume_id=resume_id,
            version_id=saved_version["id"],
            kind="translate",
            message=f"生成{'英文' if target_lang == 'en' else '中文'}译本版本「{saved_version['name']}」",
        )
    res["version"] = saved_version
    return ok(res)


@router.post("/extract")
async def extract_text(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
) -> Any:
    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        if suffix not in pdf_import.SUPPORTED_IMPORT_SUFFIXES:
            return fail(f"不支持的文件格式：{suffix}")
        target = await save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(_run_upload_parse, target)
        except Exception as exc:  # noqa: BLE001
            return fail(f"提取失败：{exc}", status=500)
        if extracted.get("features"):
            extracted["ats"] = ats_check_pdf(extracted["features"], extracted["text"])
        extracted["keywords"] = extract_keywords(extracted["text"], limit=30)
        return ok(extracted)
    if not text.strip():
        return fail("请上传简历文件或提供 text")
    return ok(
        {
            "text": text,
            "source": "text",
            "features": {},
            "keywords": extract_keywords(text, limit=30),
        }
    )

"""诊断分析、岗位匹配、AI 审阅、流式对话、打招呼话术、模拟面试与要点改写路由。"""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import Field

from .. import db, llm
from ..analysis import analyze_all, keyword_coverage, match_resume_to_jd, semantic_similarity, tailor_profile
from ..schemas import normalize_profile, profile_stats, profile_to_text
from ..services import (
    agent_review,
    ai_analysis,
    ai_changes,
    ai_chat,
    matching,
    mock_interview,
    pdf_import,
    pitch,
    repository,
    rewrite,
)
from ..utils import now_iso
from .common import LooseModel, OriginGuardRoute, create_resume_accepts_lang, fail, ok, profile_for, save_upload

router = APIRouter(route_class=OriginGuardRoute)


class AgentReviewRequest(LooseModel):
    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    text: str = ""
    title: str = ""
    use_llm: bool = True
    open_session: bool = True
    save: bool = True
    focus: str = ""


class AnalyzeRequest(LooseModel):
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    jd_text: str = ""


class MatchRequest(LooseModel):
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


class TailorRequest(LooseModel):
    jd_text: str = ""
    job_id: int | None = None
    version_id: int | None = Field(default=None, ge=1)
    profile: dict[str, Any] | None = None
    keep_ratio: float = Field(default=0.7, ge=0, le=1)
    max_bullets: int = Field(default=3, ge=1, le=20)
    save_version: bool = False
    version_name: str | None = None
    template: str | None = None
    lang: str | None = None
    jd_id: int | None = None


class RewriteRequest(LooseModel):
    mode: str = "bullets"
    use_llm: bool = True
    jd_text: str = ""
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None
    paths: list[str] | None = None
    lang: str | None = None
    limit: int = Field(default=12, ge=1, le=50)


class ApplyRewriteRequest(LooseModel):
    profile: dict[str, Any] | None = None
    path: str = ""
    text: str = ""
    expected_revision: int | None = Field(default=None, ge=1)
    expected_text: str | None = None


class AiAnalyzeRequest(LooseModel):
    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    jd_text: str = ""
    job_id: int | None = None
    job_title: str = ""
    use_llm: bool = True


class AiSessionCreateRequest(LooseModel):
    resume_id: int | None = None
    version_id: int | None = None
    job_id: int | None = None
    job_title: str = ""
    jd_text: str = ""
    profile: dict[str, Any] | None = None


class AiChatMessageRequest(LooseModel):
    content: str = ""
    use_llm: bool = True
    stage_writes: bool = True


class PitchRequest(LooseModel):
    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    job_id: int | None = None
    application_id: int | None = None
    jd_text: str = ""
    company: str = ""
    job_title: str = ""
    style: str = "greeting"
    lang: str = "zh"
    use_llm: bool = True


class StartInterviewRequest(LooseModel):
    resume_id: int | None = None
    version_id: int | None = None
    profile: dict[str, Any] | None = None
    job_id: int | None = None
    application_id: int | None = None
    company: str = ""
    job_title: str = ""
    jd_text: str = ""
    style: str = "tech"
    use_llm: bool = True


class InterviewAnswerRequest(LooseModel):
    content: str = ""
    use_llm: bool = True


class ArchiveInterviewRequest(LooseModel):
    application_id: int | None = None
    append_note: bool = True


class ValidateProfileRequest(LooseModel):
    profile: dict[str, Any] = Field(default_factory=dict)


class CoverageRequest(LooseModel):
    jd_text: str = ""
    profile: dict[str, Any] | None = None
    version_id: int | None = None
    resume_id: int | None = None


@router.post("/agent/review")
async def agent_review_resume(req: AgentReviewRequest) -> Any:
    data = req.data()
    profile: dict[str, Any] | None = data.get("profile")
    resume_id = data.get("resume_id")
    version_id = data.get("version_id")

    if not profile and version_id:
        try:
            ver = repository.get_version(int(version_id))
            profile = ver["profile"]
        except (KeyError, TypeError, ValueError):
            return fail("版本不存在", status=404)
    if not profile and resume_id:
        try:
            profile = repository.get_resume(int(resume_id))["profile"]
        except (KeyError, TypeError, ValueError):
            return fail("简历不存在", status=404)
    parsed_text = False
    if not profile and str(data.get("text") or "").strip():
        parsed = await asyncio.to_thread(pdf_import.parse_resume_text, str(data["text"]))
        profile = parsed["profile"]
        parsed_text = True
    if not profile:
        return fail("请提供 resume_id / version_id / profile / text 之一")

    prof = normalize_profile(profile)
    focus = str(data.get("focus") or "")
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
    result["resume_id"] = int(resume_id) if resume_id else None
    result["version_id"] = int(version_id) if version_id else None
    return ok(result)


@router.post("/agent/review/upload")
async def agent_review_upload(
    file: UploadFile | None = File(default=None),
    text: str = Form(default=""),
    title: str = Form(default=""),
    use_llm: str = Form(default="true"),
    save: str = Form(default="true"),
    focus: str = Form(default=""),
) -> Any:
    from . import api as api_mod

    raw_text = str(text or "")
    features: dict[str, Any] = {}
    direct_profile: dict[str, Any] | None = None
    if file is not None:
        suffix = Path(file.filename or "upload.pdf").suffix.lower() or ".pdf"
        if suffix not in pdf_import.SUPPORTED_IMPORT_SUFFIXES:
            return fail(f"不支持的文件格式：{suffix}（支持 {', '.join(pdf_import.SUPPORTED_IMPORT_SUFFIXES)}）")
        target = await save_upload(file, suffix)
        try:
            extracted = await asyncio.to_thread(api_mod._parse_upload_sync, target)
        except Exception as exc:  # noqa: BLE001
            return fail(f"文档解析失败：{exc}", status=500)
        raw_text = extracted["text"]
        features = extracted["features"]
        if isinstance(extracted.get("direct_profile"), dict):
            direct_profile = normalize_profile(extracted["direct_profile"])
    if direct_profile is None and not raw_text.strip():
        return fail("请上传简历文件或粘贴简历文本")

    if direct_profile is not None:
        parsed: dict[str, Any] = {"profile": direct_profile, "confidence": 1.0, "warnings": [], "unmatched": []}
        profile = direct_profile
    else:
        parsed = await asyncio.to_thread(pdf_import.parse_resume_text, raw_text)
        profile = parsed["profile"]
    if not profile:
        return fail("没能从内容里解析出简历结构，请检查文本")

    resume_id: int | None = None
    resume_title = title.strip() or f"{profile['basics'].get('name') or '导入'}的简历"
    if str(save).lower() in ("1", "true", "yes", "on"):
        created = (
            await asyncio.to_thread(repository.create_resume, resume_title, profile, lang="zh")
            if create_resume_accepts_lang()
            else await asyncio.to_thread(repository.create_resume, resume_title, profile)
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


@router.post("/analyze")
async def analyze(req: AnalyzeRequest) -> Any:
    data = req.model_dump()
    try:
        profile = profile_for(data)
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    jd_text = str(data.get("jd_text") or "")
    result = await asyncio.to_thread(analyze_all, profile, jd_text)
    return ok(result)


@router.post("/match")
async def match(req: MatchRequest) -> Any:
    data = req.model_dump()
    if data.get("job_id"):
        try:
            profile = (
                profile_for(data) if (data.get("profile") or data.get("version_id") or data.get("resume_id")) else None
            )
            result = await asyncio.to_thread(matching.match_job, data["job_id"], profile, data.get("resume_id"))
        except HTTPException as exc:
            return fail(str(exc.detail), status=exc.status_code)
        except KeyError as exc:
            return fail(str(exc), status=404)
        return ok(result)

    jd_text = str(data.get("jd_text") or "")
    if not jd_text.strip() and data.get("jd_url_text"):
        jd_text = str(data["jd_url_text"])
    if not jd_text.strip():
        return fail("请提供 jd_text（岗位描述文本）或 job_id")
    try:
        profile = profile_for(data)
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    result = await asyncio.to_thread(match_resume_to_jd, profile, jd_text)
    if data.get("save_job"):
        try:
            job = await asyncio.to_thread(
                matching.upsert_job,
                {
                    "company": data.get("company") or "",
                    "title": data.get("title") or "",
                    "city": data.get("city") or "",
                    "salary": data.get("salary") or "",
                    "url": data.get("url") or "",
                    "raw_text": jd_text,
                },
            )
            result["job"] = {k: job[k] for k in ("id", "company", "title", "city", "salary", "url")}
        except ValueError as exc:
            return fail(str(exc), status=400)
    return ok(result)


@router.post("/ai/analyze")
async def ai_analyze(req: AiAnalyzeRequest) -> Any:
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
        profile = profile_for(data)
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


@router.post("/ai/sessions")
async def create_ai_session(req: AiSessionCreateRequest) -> Any:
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
    if version_id and not profile:
        try:
            ver = repository.get_version(int(version_id))
            profile = ver["profile"]
            if not resume_id:
                resume_id = ver.get("resume_id")
        except (KeyError, TypeError, ValueError):
            return fail("版本不存在", status=404)
    if resume_id and not profile:
        try:
            profile = repository.get_resume(int(resume_id))["profile"]
        except (KeyError, TypeError, ValueError):
            return fail("简历不存在", status=404)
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


@router.get("/ai/sessions")
def list_ai_sessions(limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    return ok(ai_chat.list_sessions(limit=min(max(limit, 1), 100)))


@router.get("/ai/sessions/{session_id}")
def get_ai_session(session_id: str) -> Any:
    try:
        return ok(ai_chat.get_session(session_id))
    except ai_chat.ChatError as exc:
        return fail(str(exc), status=404)


@router.delete("/ai/sessions/{session_id}")
def delete_ai_session(session_id: str) -> Any:
    deleted = ai_chat.delete_session(session_id)
    if not deleted:
        return fail("会话不存在", status=404)
    return ok({"deleted": session_id})


@router.post("/ai/sessions/{session_id}/messages")
async def ai_session_chat(session_id: str, req: AiChatMessageRequest) -> Any:
    data = req.data()
    try:
        result = await asyncio.to_thread(
            ai_chat.chat,
            session_id,
            str(data.get("content") or ""),
            use_llm=bool(data.get("use_llm", True)),
            stage_writes=req.stage_writes,
        )
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)
    except ai_chat.ChatError as exc:
        return fail(str(exc), status=404 if "不存在" in str(exc) else 400)
    except llm.LLMError as exc:
        return fail(str(exc), status=400)
    return ok(result)


@router.post("/ai/sessions/{session_id}/proposals/{proposal_id}/apply")
def apply_ai_proposal(session_id: str, proposal_id: str) -> Any:
    try:
        return ok(ai_changes.apply(session_id, proposal_id))
    except KeyError as exc:
        return fail(str(exc.args[0]), status=404)
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)


@router.delete("/ai/sessions/{session_id}/proposals/{proposal_id}")
def discard_ai_proposal(session_id: str, proposal_id: str) -> Any:
    try:
        return ok(ai_changes.discard(session_id, proposal_id))
    except KeyError as exc:
        return fail(str(exc.args[0]), status=404)
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)


@router.post("/ai/sessions/{session_id}/messages/stream")
async def ai_session_chat_stream(session_id: str, req: AiChatMessageRequest) -> Any:
    data = req.data()
    content = str(data.get("content") or "")
    use_llm = bool(data.get("use_llm", True))

    async def event_generator():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        cancel_event = threading.Event()

        def _put(item: dict[str, Any] | None) -> None:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, item)
                except RuntimeError:
                    pass

        def producer() -> None:
            try:
                for item in ai_chat.stream_chat(
                    session_id,
                    content,
                    use_llm=use_llm,
                    stage_writes=req.stage_writes,
                    cancel_event=cancel_event,
                ):
                    if cancel_event.is_set():
                        break
                    _put(item)
            except Exception as e:  # noqa: BLE001
                err_evt: dict[str, Any] = {"event": "error", "error": str(e)}
                snap_id = getattr(e, "snapshot_version_id", None)
                if snap_id is not None:
                    err_evt["snapshot_version_id"] = snap_id
                _put(err_evt)
            finally:
                _put(None)

        producer_task = asyncio.create_task(asyncio.to_thread(producer))
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name = item.get("event") or "message"
                payload = json.dumps(item, ensure_ascii=False)
                yield f"event: {event_name}\ndata: {payload}\n\n"
        finally:
            cancel_event.set()
            if producer_task.done():
                await asyncio.shield(producer_task)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/ai/pitch")
async def create_pitch(req: PitchRequest) -> Any:
    data = req.data()
    company = str(data.get("company") or "").strip()
    job_title = str(data.get("job_title") or "").strip()
    jd_text = str(data.get("jd_text") or "").strip()

    if data.get("application_id"):
        try:
            app_row = repository.get_application(int(data["application_id"]))
        except (KeyError, TypeError, ValueError) as exc:
            return fail(f"投递记录不存在：{exc}", status=404)
        company = company or str(app_row.get("company") or "")
        job_title = job_title or str(app_row.get("role") or "")
        jd_text = jd_text or str(app_row.get("jd_snapshot") or "")
        if not data.get("version_id") and app_row.get("version_id"):
            data["version_id"] = app_row["version_id"]
        if not data.get("resume_id") and app_row.get("resume_id"):
            data["resume_id"] = app_row["resume_id"]
        if not jd_text and app_row.get("jd_id"):
            data["job_id"] = app_row["jd_id"]

    if data.get("job_id") and (not jd_text or not company or not job_title):
        try:
            job = matching.get_job(int(data["job_id"]))
            jd_text = jd_text or str(job.get("raw_text") or "")
            company = company or str(job.get("company") or "")
            job_title = job_title or str(job.get("title") or "")
        except (KeyError, TypeError, ValueError) as exc:
            return fail(f"岗位不存在：{exc}", status=404)

    try:
        if data.get("profile") or data.get("version_id") or data.get("resume_id"):
            prof = profile_for(data)
        else:
            prof = repository.get_default_profile()
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    except (KeyError, TypeError, ValueError) as exc:
        return fail(f"读取简历失败：{exc}", status=404)

    style = str(data.get("style") or "greeting").strip()
    if style not in pitch.PITCH_STYLES:
        return fail(f"style 仅支持 {', '.join(pitch.PITCH_STYLES)}", status=400)
    lang = str(data.get("lang") or "zh").strip().lower()
    if lang not in ("zh", "en"):
        return fail("lang 仅支持 zh 或 en", status=400)

    result = await asyncio.to_thread(
        pitch.generate_pitch,
        prof,
        jd_text,
        company=company,
        job_title=job_title,
        style=style,
        lang=lang,
        use_llm=bool(data.get("use_llm", True)),
    )
    return ok(result)


@router.get("/interviews")
def list_interviews(limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
    return ok(mock_interview.list_interviews(limit=limit))


@router.post("/interviews")
async def create_interview(req: StartInterviewRequest) -> Any:
    data = req.data()
    company = str(data.get("company") or "").strip()
    job_title = str(data.get("job_title") or "").strip()
    jd_text = str(data.get("jd_text") or "").strip()
    requested_company = company
    requested_job_title = job_title
    requested_jd_text = jd_text
    app_id = int(data["application_id"]) if data.get("application_id") else None
    job_id = int(data["job_id"]) if data.get("job_id") else None
    resume_id = int(data["resume_id"]) if data.get("resume_id") else None
    version_id = int(data["version_id"]) if data.get("version_id") else None
    requested_job_id = job_id
    requested_resume_id = resume_id
    requested_version_id = version_id
    submitted_profile = None
    snapshot_loaded = False

    if app_id:
        try:
            app_row = repository.get_application(app_id)
        except KeyError as exc:
            return fail(str(exc), status=404)
        submitted = app_row.get("submission_snapshot") or {}
        snapshot_loaded = bool(submitted)
        company = company or str(submitted.get("company") or app_row.get("company") or "")
        job_title = job_title or str(submitted.get("role") or app_row.get("role") or "")
        jd_text = jd_text or str(submitted.get("jd_text") or app_row.get("jd_snapshot") or "")
        material = submitted.get("resume") or {}
        snapshot_resume_id = material.get("resume_id")
        snapshot_version_id = material.get("version_id")
        use_snapshot_material = bool(
            not data.get("profile")
            and material.get("profile")
            and requested_resume_id in (None, snapshot_resume_id)
            and requested_version_id in (None, snapshot_version_id)
        )
        if use_snapshot_material:
            submitted_profile = material["profile"]
            resume_row = (
                db.query_one("SELECT id FROM resumes WHERE id = ?", (snapshot_resume_id,))
                if snapshot_resume_id
                else None
            )
            version_row = (
                db.query_one("SELECT id, resume_id FROM versions WHERE id = ?", (snapshot_version_id,))
                if snapshot_version_id
                else None
            )
            resume_id = requested_resume_id or (int(resume_row["id"]) if resume_row else None)
            version_id = requested_version_id or (
                int(version_row["id"])
                if version_row and resume_row and int(version_row["resume_id"]) == int(resume_row["id"])
                else None
            )
        else:
            if requested_version_id is not None:
                try:
                    requested_version = repository.get_version(requested_version_id, with_profile=False)
                except KeyError as exc:
                    return fail(f"版本不存在：{exc}", status=404)
                if requested_resume_id is not None and requested_resume_id != requested_version["resume_id"]:
                    return fail("所选版本不属于该简历", status=400)
                resume_id = requested_resume_id or int(requested_version["resume_id"])
                version_id = requested_version_id
            elif requested_resume_id is not None:
                resume_id = requested_resume_id
                version_id = app_row.get("version_id") if requested_resume_id == app_row.get("resume_id") else None
            else:
                resume_id = app_row.get("resume_id")
                version_id = app_row.get("version_id")

        if requested_job_id is None and submitted:
            snapshot_job_id = submitted.get("jd_id")
            job_id = (
                int(snapshot_job_id)
                if snapshot_job_id
                and db.query_one("SELECT id FROM job_descriptions WHERE id = ?", (snapshot_job_id,))
                else None
            )
        elif requested_job_id is None:
            job_id = app_row.get("jd_id")

    if requested_job_id is not None:
        try:
            requested_job = matching.get_job(requested_job_id)
        except KeyError as exc:
            return fail(str(exc), status=404)
        company = requested_company or str(requested_job.get("company") or "")
        job_title = requested_job_title or str(requested_job.get("title") or "")
        jd_text = requested_jd_text or str(requested_job.get("raw_text") or "")

    if not snapshot_loaded and job_id and (not jd_text or not company or not job_title):
        try:
            job = matching.get_job(job_id)
            jd_text = jd_text or str(job.get("raw_text") or "")
            company = company or str(job.get("company") or "")
            job_title = job_title or str(job.get("title") or "")
        except KeyError as exc:
            return fail(str(exc), status=404)

    probe_payload = {"profile": data.get("profile") or submitted_profile, "version_id": version_id, "resume_id": resume_id}
    try:
        if probe_payload["profile"] or probe_payload["version_id"] or probe_payload["resume_id"]:
            prof = profile_for(probe_payload)
        else:
            prof = repository.get_default_profile()
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    except (KeyError, TypeError, ValueError) as exc:
        return fail(f"获取简历失败：{exc}", status=404)

    style = str(data.get("style") or "tech").strip()
    if style not in mock_interview.INTERVIEW_STYLES:
        return fail(f"style 仅支持 {', '.join(mock_interview.INTERVIEW_STYLES)}", status=400)

    session = await asyncio.to_thread(
        mock_interview.start_interview,
        prof,
        resume_id=resume_id,
        version_id=version_id,
        job_id=job_id,
        application_id=app_id,
        company=company,
        job_title=job_title,
        jd_text=jd_text,
        style=style,
        use_llm=bool(data.get("use_llm", True)),
    )
    return ok(session)


@router.get("/interviews/{session_id}")
def get_interview(session_id: str) -> Any:
    try:
        return ok(mock_interview.get_interview(session_id))
    except mock_interview.InterviewError as exc:
        return fail(str(exc), status=404)


@router.delete("/interviews/{session_id}")
def delete_interview(session_id: str) -> Any:
    deleted = mock_interview.delete_interview(session_id)
    if not deleted:
        return fail(f"模拟面试会话 {session_id} 不存在", status=404)
    return ok({"deleted": session_id})


@router.post("/interviews/{session_id}/answer")
async def interview_answer(session_id: str, req: InterviewAnswerRequest) -> Any:
    data = req.data()
    try:
        result = await asyncio.to_thread(
            mock_interview.answer_turn,
            session_id,
            str(data.get("content") or ""),
            use_llm=bool(data.get("use_llm", True)),
        )
    except mock_interview.InterviewError as exc:
        return fail(str(exc), status=404 if "不存在" in str(exc) else 400)
    return ok(result)


@router.post("/interviews/{session_id}/answer/stream")
async def interview_answer_stream(session_id: str, req: InterviewAnswerRequest) -> Any:
    data = req.data()
    content = str(data.get("content") or "")
    use_llm = bool(data.get("use_llm", True))

    async def gen():
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        def _put(item: dict[str, Any] | None) -> None:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(q.put_nowait, item)
                except RuntimeError:
                    pass

        def producer() -> None:
            try:
                for evt in mock_interview.stream_answer_turn(session_id, content, use_llm=use_llm):
                    _put(evt)
            except Exception as exc:  # noqa: BLE001
                _put({"event": "error", "error": str(exc)})
            finally:
                _put(None)

        asyncio.create_task(asyncio.to_thread(producer))
        while True:
            item = await q.get()
            if item is None:
                break
            ev = item.get("event") or "message"
            yield f"event: {ev}\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/interviews/{session_id}/finish")
async def finish_interview(session_id: str, use_llm: bool = True) -> Any:
    try:
        result = await asyncio.to_thread(mock_interview.finish_interview, session_id, use_llm=use_llm)
    except mock_interview.InterviewError as exc:
        return fail(str(exc), status=404)
    return ok(result)


@router.post("/interviews/{session_id}/archive")
async def archive_interview(session_id: str, req: ArchiveInterviewRequest) -> Any:
    data = req.data()
    try:
        result = await asyncio.to_thread(
            mock_interview.archive_to_application,
            session_id,
            application_id=int(data["application_id"]) if data.get("application_id") else None,
            append_note=bool(data.get("append_note", True)),
        )
    except mock_interview.InterviewError as exc:
        return fail(str(exc), status=404 if "不存在" in str(exc) else 400)
    return ok(result)


@router.post("/resumes/{resume_id}/tailor")
async def tailor(resume_id: int, req: TailorRequest) -> Any:
    data = req.model_dump()
    jd_text = str(data.get("jd_text") or "")
    if data.get("job_id") and not jd_text:
        try:
            job_row = await asyncio.to_thread(matching.get_job, data["job_id"])
            jd_text = job_row["raw_text"]
        except KeyError as exc:
            return fail(str(exc), status=404)
    if not jd_text.strip():
        return fail("请提供 jd_text 或 job_id")
    source = None
    try:
        if req.version_id is not None:
            if resume_id <= 0:
                return fail("简历不存在", status=404)
            source = await asyncio.to_thread(repository.resolve_resume_material, resume_id, req.version_id)
        if req.profile:
            profile = normalize_profile(req.profile)
        elif source:
            profile = source["profile"]
        else:
            resume_row = await asyncio.to_thread(repository.get_resume, resume_id)
            profile = resume_row["profile"]
    except KeyError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc), status=400)

    def _compute_tailor() -> dict[str, Any]:
        out = tailor_profile(profile, jd_text, data["keep_ratio"], data["max_bullets"])
        out["before"] = profile_stats(profile)
        out["after"] = profile_stats(out["profile"])
        out["match_after"] = match_resume_to_jd(out["profile"], jd_text)["score"]
        out["match_before"] = match_resume_to_jd(profile, jd_text)["score"]
        if data.get("save_version"):
            out["version"] = repository.create_version(
                resume_id,
                name=str(data.get("version_name") or f"裁剪版 {now_iso()[:16]}"),
                template=req.template or (source["template"] if source else "cn_pro"),
                lang=req.lang or (source["lang"] if source else "zh"),
                custom_style=source["custom_style"] if source else None,
                profile=out["profile"],
                note=f"按 JD 裁剪，匹配分 {out['match_before']} → {out['match_after']}",
                jd_id=data.get("job_id"),
            )
        return out

    result = await asyncio.to_thread(_compute_tailor)
    return ok(result)


@router.post("/rewrite")
async def rewrite_endpoint(req: RewriteRequest) -> Any:
    data = req.model_dump()
    mode = str(data.get("mode") or "bullets")
    use_llm = data["use_llm"]
    jd_text = str(data.get("jd_text") or "")
    source_resume = None
    try:
        if data.get("resume_id") and not (data.get("profile") or data.get("version_id")):
            source_resume = await asyncio.to_thread(repository.get_resume, data["resume_id"])
            profile = source_resume["profile"]
        else:
            profile = profile_for(data) if data.get("profile") or data.get("version_id") else normalize_profile({})
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    except KeyError as exc:
        return fail(str(exc), status=404)

    if mode == "summary":
        return ok(await asyncio.to_thread(rewrite.rewrite_summary, profile, jd_text, use_llm=use_llm))
    if mode == "followups":
        return ok(
            await asyncio.to_thread(rewrite.hr_followups, profile, jd_text, use_llm=use_llm, limit=data["limit"])
        )
    result = await asyncio.to_thread(
        rewrite.rewrite_bullets,
        profile,
        jd_text,
        paths=data.get("paths") or None,
        lang=str(data.get("lang") or "zh"),
        use_llm=use_llm,
    )
    if source_resume is not None:
        result.update(source_resume_id=source_resume["id"], resume_revision=source_resume["revision"])
    return ok(result)


@router.post("/resumes/{resume_id}/apply-rewrite")
def apply_rewrite(resume_id: int, req: ApplyRewriteRequest) -> Any:
    data = req.model_dump()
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
    if e_idx < 0 or b_idx < 0:
        return fail("path 里的序号不能为负数")
    try:
        with db.tx():
            resume = repository.get_resume(resume_id)
            revision = resume["revision"]
            if req.expected_revision is not None and revision != req.expected_revision:
                raise repository.ResumeRevisionConflict(revision, "简历已更新，请重新生成改写建议")
            profile = normalize_profile(data.get("profile") or resume["profile"])
            try:
                bullets = profile[parts[0]][e_idx]["bullets"]
                old_text = bullets[b_idx]
            except (IndexError, KeyError, ValueError):
                return fail("path 指向的要点不存在")
            if req.expected_text is not None and req.expected_text != old_text:
                raise repository.ResumeRevisionConflict(revision, "原始要点已变更，请重新生成改写建议")
            bullets[b_idx] = new_text
            updated = repository.update_resume(resume_id, {"profile": profile}, expected_revision=revision)
            repository.log_event(resume_id=resume_id, kind="rewrite", message=f"替换要点：{new_text[:40]}…")
    except KeyError as exc:
        return fail(str(exc), status=404)
    except repository.ResumeRevisionConflict as exc:
        return fail(str(exc), status=409, code="revision_conflict", current_revision=exc.current_revision)
    return ok(updated)


@router.post("/profile/validate")
def validate_profile(req: ValidateProfileRequest) -> Any:
    profile = normalize_profile(req.model_dump().get("profile") or {})
    return ok({"profile": profile, "stats": profile_stats(profile), "text": profile_to_text(profile)[:4000]})


@router.post("/coverage")
def coverage(req: CoverageRequest) -> Any:
    data = req.model_dump()
    jd_text = str(data.get("jd_text") or "")
    if not jd_text.strip():
        return fail("请提供 jd_text")
    try:
        profile = (
            profile_for(data)
            if (data.get("profile") or data.get("version_id") or data.get("resume_id"))
            else repository.get_default_profile()
        )
    except HTTPException as exc:
        return fail(str(exc.detail), status=exc.status_code)
    text = profile_to_text(profile)
    return ok(
        {
            "coverage": keyword_coverage(text, jd_text),
            "similarity": semantic_similarity(text, jd_text),
        }
    )

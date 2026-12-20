"""系统与基础设施路由：健康检查、总览统计、任务队列、口令鉴权、配置管理与数据备份恢复。"""
from __future__ import annotations

import asyncio
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from .. import config, db, llm, security, tasks
from ..lexicon import STATUS_LABELS, STATUS_ORDER
from ..render import fonts
from ..schemas import LANG_CHOICES, TEMPLATES
from ..services import exporting, overview, repository
from ..utils import now_iso
from .common import MAX_UPLOAD_BYTES, LooseModel, OriginGuardRoute, fail, host_port, ok

router = APIRouter(route_class=OriginGuardRoute)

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

CONFIG_ALLOWED_KEYS: dict[str, tuple[str, ...]] = {
    "llm": ("base_url", "api_key", "model", "timeout", "temperature"),
    "embedding": ("mode", "model", "base_url", "api_key", "budget_seconds"),
    "ocr": ("enabled", "lang", "tesseract_cmd"),
    "render": ("default_template", "page_size", "font_regular", "font_bold"),
    "delivery": ("daily_limit", "min_delay_sec", "max_delay_sec"),
    "ui": ("page_size",),
}

_METADATA_HOSTS = {"169.254.169.254", "100.100.100.200", "metadata.google.internal", "metadata.goog"}
_SHELL_META_CHARS = ("\x00", "\n", "\r", ";", "&", "|", "`", "$", "<", ">", "'", '"')
_OCR_LANG_RE = re.compile(r"^[A-Za-z0-9_+-]{1,64}$")


class ListModelsRequest(LooseModel):
    base_url: str = ""
    api_key: str = ""


class LoginRequest(LooseModel):
    token: str = ""


class ConfigUpdateRequest(LooseModel):
    llm: dict[str, Any] | None = None
    embedding: dict[str, Any] | None = None
    ocr: dict[str, Any] | None = None
    render: dict[str, Any] | None = None
    delivery: dict[str, Any] | None = None
    ui: dict[str, Any] | None = None


@router.get("/health")
def health() -> dict[str, Any]:
    return ok(
        {
            "time": now_iso(),
            "db": "ok",
            "fts5": db.has_fts(),
            "fonts": fonts.font_info(),
            "llm": llm.status()["configured"],
            "templates": list(TEMPLATES),
            "langs": list(LANG_CHOICES),
            "status_order": list(STATUS_ORDER),
            "status_labels": dict(STATUS_LABELS),
            "max_upload_bytes": MAX_UPLOAD_BYTES,
        }
    )


@router.get("/stats")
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


@router.get("/overview")
def overview_data(
    days: int = Query(30, ge=1, le=180), log_limit: int = Query(30, ge=1, le=200)
) -> dict[str, Any]:
    return ok(overview.overview(days=days, log_limit=log_limit))


@router.get("/tasks")
def list_tasks(limit: int = Query(30, ge=1, le=200)) -> dict[str, Any]:
    return ok(tasks.list_tasks(limit))


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> Any:
    task = tasks.get_task(task_id)
    if not task:
        return fail(f"任务 {task_id} 不存在", status=404)
    return ok(task)


@router.get("/llm/presets")
def llm_presets() -> dict[str, Any]:
    return ok(LLM_PRESETS)


@router.post("/llm/models")
async def llm_models(req: ListModelsRequest) -> Any:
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


@router.get("/auth/status")
def auth_status(request: Request) -> Any:
    try:
        expected = security.current_token()
    except security.AccessConfigError:
        return fail("访问控制配置无法读取", status=503)
    enabled = bool(expected)
    authed = security.is_authorized(request) if enabled else True
    return ok({"enabled": enabled, "authed": authed})


@router.post("/auth/login")
def auth_login(req: LoginRequest, request: Request) -> Any:
    try:
        expected = security.current_token()
    except security.AccessConfigError:
        return fail("访问控制配置无法读取", status=503)
    if not expected:
        return ok({"enabled": False, "authed": True})
    token = str(req.data().get("token") or "")
    if not security.token_matches(token, expected):
        return fail("口令不正确", status=403)
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    is_https = request.url.scheme == "https" or forwarded_proto == "https"
    response = JSONResponse(ok({"enabled": True, "authed": True}))
    response.set_cookie(
        security.COOKIE_NAME,
        security.cookie_token_value(token),
        httponly=True,
        secure=is_https,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return response


@router.post("/auth/logout")
def auth_logout() -> Any:
    try:
        enabled = bool(security.current_token())
    except security.AccessConfigError:
        enabled = True
    response = JSONResponse(ok({"enabled": enabled, "authed": not enabled}))
    response.delete_cookie(security.COOKIE_NAME, samesite="lax")
    return response


@router.get("/llm/status")
def llm_status() -> dict[str, Any]:
    return ok(llm.status())


@router.get("/config")
def get_config() -> dict[str, Any]:
    return ok(config.public_config())


def _url_origin(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    return f"{parts.scheme.lower()}://{host_port(parts.netloc, parts.scheme.lower())}"


def _validate_base_url(value: Any, field: str) -> tuple[str, str | None]:
    if not isinstance(value, str):
        return "", f"{field} 必须是字符串"
    raw = value.strip()
    if not raw:
        return "", None
    candidate = raw if "://" in raw else "https://" + raw
    parts = urlsplit(candidate)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "", f"{field} 必须是有效的 http/https 地址"
    if parts.hostname.lower() in _METADATA_HOSTS:
        return "", f"{field} 不允许指向云元数据地址"
    return raw, None


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@router.put("/config")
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
        patch[section] = dict(value)

    current_cfg = config.load_config()

    for section in ("llm", "embedding"):
        sec_patch = patch.get(section)
        if not isinstance(sec_patch, dict):
            continue
        provided_fresh_key = False
        if "api_key" in sec_patch:
            api_key = sec_patch["api_key"]
            if not isinstance(api_key, str):
                return fail(f"{section}.api_key 必须是字符串", status=400)
            if api_key.startswith("*"):
                sec_patch.pop("api_key", None)
            else:
                provided_fresh_key = True
        if "base_url" in sec_patch:
            cleaned_url, err = _validate_base_url(sec_patch["base_url"], f"{section}.base_url")
            if err:
                return fail(err, status=400)
            sec_patch["base_url"] = cleaned_url
            old_origin = _url_origin(str((current_cfg.get(section) or {}).get("base_url") or ""))
            new_origin = _url_origin(cleaned_url)
            if old_origin and new_origin != old_origin and not provided_fresh_key:
                sec_patch["api_key"] = ""
        if "model" in sec_patch and not isinstance(sec_patch["model"], str):
            return fail(f"{section}.model 必须是字符串", status=400)

    llm_patch = patch.get("llm")
    if isinstance(llm_patch, dict):
        if "timeout" in llm_patch and (
            not _is_finite_number(llm_patch["timeout"]) or not (1 <= float(llm_patch["timeout"]) <= 600)
        ):
            return fail("llm.timeout 必须在 1 到 600 秒之间", status=400)
        if "temperature" in llm_patch and (
            not _is_finite_number(llm_patch["temperature"]) or not (0 <= float(llm_patch["temperature"]) <= 2)
        ):
            return fail("llm.temperature 必须在 0 到 2 之间", status=400)

    emb_patch = patch.get("embedding")
    if isinstance(emb_patch, dict):
        if "mode" in emb_patch and emb_patch["mode"] not in ("off", "api"):
            return fail("embedding.mode 仅支持 off 或 api", status=400)
        if "budget_seconds" in emb_patch and (
            not _is_finite_number(emb_patch["budget_seconds"]) or not (1 <= float(emb_patch["budget_seconds"]) <= 600)
        ):
            return fail("embedding.budget_seconds 必须在 1 到 600 秒之间", status=400)

    ocr_patch = patch.get("ocr")
    if isinstance(ocr_patch, dict):
        if "enabled" in ocr_patch and not isinstance(ocr_patch["enabled"], bool):
            return fail("ocr.enabled 必须是布尔值", status=400)
        if "lang" in ocr_patch:
            lang = ocr_patch["lang"]
            if not isinstance(lang, str) or (lang.strip() and not _OCR_LANG_RE.fullmatch(lang.strip())):
                return fail("ocr.lang 格式不合法", status=400)
            ocr_patch["lang"] = lang.strip()
        if "tesseract_cmd" in ocr_patch:
            cmd = ocr_patch["tesseract_cmd"]
            if not isinstance(cmd, str):
                return fail("ocr.tesseract_cmd 必须是字符串", status=400)
            cmd = cmd.strip()
            if cmd:
                if any(ch in cmd for ch in _SHELL_META_CHARS) or cmd.startswith(("\\\\", "//")):
                    return fail("ocr.tesseract_cmd 包含非法字符或不支持的网络路径", status=400)
                if Path(cmd).name.lower() not in {"tesseract", "tesseract.exe"}:
                    return fail("ocr.tesseract_cmd 仅允许指向 tesseract 可执行文件", status=400)
            ocr_patch["tesseract_cmd"] = cmd

    render_patch = patch.get("render")
    if isinstance(render_patch, dict):
        if "page_size" in render_patch:
            ps = render_patch["page_size"]
            if not isinstance(ps, str) or ps.strip().upper() not in ("A4", "LETTER"):
                return fail("render.page_size 仅支持 A4 或 LETTER", status=400)
            render_patch["page_size"] = ps.strip().upper()
        for fk in ("default_template", "font_regular", "font_bold"):
            if fk in render_patch and not isinstance(render_patch[fk], str):
                return fail(f"render.{fk} 必须是字符串", status=400)

    delivery_patch = patch.get("delivery")
    if isinstance(delivery_patch, dict):
        if "daily_limit" in delivery_patch and (
            not _is_strict_int(delivery_patch["daily_limit"]) or not (1 <= delivery_patch["daily_limit"] <= 1000)
        ):
            return fail("delivery.daily_limit 必须是 1 到 1000 的整数", status=400)
        for dk in ("min_delay_sec", "max_delay_sec"):
            if dk in delivery_patch and (
                not _is_strict_int(delivery_patch[dk]) or not (0 <= delivery_patch[dk] <= 3600)
            ):
                return fail(f"delivery.{dk} 必须是 0 到 3600 的整数", status=400)

    ui_patch = patch.get("ui")
    if (
        isinstance(ui_patch, dict)
        and "page_size" in ui_patch
        and (not _is_strict_int(ui_patch["page_size"]) or not (1 <= ui_patch["page_size"] <= 500))
    ):
        return fail("ui.page_size 必须是 1 到 500 的整数", status=400)

    merged = config.update_config(patch)
    if "embedding" in patch or "llm" in patch:
        llm.clear_embedding_cache() if hasattr(llm, "clear_embedding_cache") else llm._EMBEDDING_CACHE.clear()
    return ok(config.public_config(), saved_keys=sorted(merged.keys()))


@router.post("/config/test-llm")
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


@router.post("/config/test-embedding")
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


@router.post("/backup")
async def create_backup() -> Any:
    result = await asyncio.to_thread(repository.backup)
    return ok(result)


@router.get("/backup")
def list_backups() -> dict[str, Any]:
    return ok(repository.backup_list())


@router.post("/backup/export-json")
async def export_json() -> Any:
    return ok(await asyncio.to_thread(repository.export_all))


@router.post("/backup/restore")
async def restore_backup(request: Request) -> Any:
    ctype = (request.headers.get("content-type") or "").lower()
    filename = ""
    raw_bytes: bytes | None = None
    source_name = ""
    mode = "replace"
    restore_config = True

    if "application/json" in ctype:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return fail("无效的 JSON 请求体", status=400)
        if not isinstance(body, dict):
            return fail("请求体必须是 JSON 对象", status=400)
        filename = str(body.get("filename") or "").strip()
        mode = str(body.get("mode") or "replace").strip()
        if "restore_config" in body:
            raw_restore_config = body.get("restore_config")
            if isinstance(raw_restore_config, bool):
                restore_config = raw_restore_config
            elif isinstance(raw_restore_config, (int, float)):
                restore_config = bool(raw_restore_config)
            else:
                restore_config = str(raw_restore_config).strip().lower() not in ("", "0", "false", "no", "off")
        if not filename:
            return fail("请提供要恢复的备份 filename", status=400)
    else:
        form = await request.form()
        mode = str(form.get("mode") or "replace").strip()
        rc_val = str(form.get("restore_config") or "true").strip().lower()
        restore_config = rc_val not in ("false", "0", "no", "off")
        upload = form.get("file")
        filename = str(form.get("filename") or "").strip()
        if upload is not None and hasattr(upload, "read"):
            source_name = str(getattr(upload, "filename", "") or "backup.zip")
            raw_bytes = await upload.read(repository.MAX_RESTORE_BYTES + 1)
            if len(raw_bytes) > repository.MAX_RESTORE_BYTES:
                return fail(
                    f"备份文件超过大小上限（{repository.MAX_RESTORE_BYTES // 1024 // 1024}MB）",
                    status=413,
                )
        elif not filename:
            return fail("请上传备份文件（file）或指定已有备份名（filename）", status=400)

    try:
        result = await asyncio.to_thread(
            repository.restore_backup,
            filename=filename,
            raw_bytes=raw_bytes,
            source_name=source_name,
            mode=mode,
            restore_config=restore_config,
        )
    except FileNotFoundError as exc:
        return fail(str(exc), status=404)
    except ValueError as exc:
        return fail(str(exc), status=400)
    except Exception as exc:  # noqa: BLE001
        return fail(f"恢复备份失败：{exc}", status=500)
    return ok(result)


@router.post("/maintenance/cleanup-exports")
def cleanup_exports(keep: int = Query(default=200, ge=0, le=10000)) -> Any:
    return ok({"removed": repository.cleanup_exports(keep)})

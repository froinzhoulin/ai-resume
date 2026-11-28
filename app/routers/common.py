"""API 路由层公共组件：同源 CSRF 防护、统一响应封装、受控上传与通用辅助函数。"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict

from .. import config
from ..schemas import normalize_profile
from ..services import repository
from ..utils import norm_space, now_iso

# 上传体积闸门：限制单文件 ≤ 12MB，避免一次请求耗尽内存。
MAX_UPLOAD_BYTES = 12 * 1024 * 1024

# 允许浏览器扩展 / 小书签跨域 POST 的端点（口令校验仍由 AccessTokenMiddleware 执行）
CROSS_ORIGIN_POST_PATHS = frozenset({"/api/jobs/clip", "/api/extension/match-preview"})


def host_port(netloc: str, scheme: str = "") -> str:
    """把 Origin 的 netloc / Host 头统一成 host:port（补默认端口）用于同源比较。"""
    netloc = (netloc or "").strip().lower()
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    if netloc.startswith("["):
        host, _, rest = netloc.partition("]")
        host = host.lstrip("[")
        port = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port = netloc.partition(":")
    if not port:
        port = {"http": "80", "https": "443"}.get(scheme, "")
    return f"{host}:{port}" if port else host


def ok(data: Any = None, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True}
    if data is not None:
        payload["data"] = data
    payload.update(extra)
    return payload


def fail(message: str, *, status: int = 400, **extra: Any) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, **extra}, status_code=status)


def cors_json(payload: Any, *, methods: str = "GET, POST, OPTIONS") -> Response:
    resp = payload if isinstance(payload, JSONResponse) else JSONResponse(content=payload, status_code=200)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = methods
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Access-Token"
    resp.headers["Access-Control-Allow-Private-Network"] = "true"
    return resp


def cors_preflight(methods: str = "GET, POST, OPTIONS") -> Response:
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": methods,
            "Access-Control-Allow-Headers": "Content-Type, X-Access-Token",
            "Access-Control-Allow-Private-Network": "true",
            "Access-Control-Max-Age": "86400",
        },
    )


class OriginGuardRoute(APIRoute):
    """CSRF 防护：带 Origin 头的写请求必须与请求的 host:port 同源。"""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            if request.url.path in CROSS_ORIGIN_POST_PATHS:
                return await original(request)
            if request.method in ("POST", "PUT", "DELETE"):
                origin = request.headers.get("origin")
                if origin:
                    parts = urlsplit(origin)
                    req_scheme = (
                        (request.headers.get("x-forwarded-proto") or request.url.scheme or "http")
                        .split(",")[0]
                        .strip()
                        .lower()
                    )
                    if (
                        parts.scheme not in ("http", "https")
                        or not parts.hostname
                        or host_port(parts.netloc, parts.scheme)
                        != host_port(request.headers.get("host", ""), req_scheme)
                    ):
                        return fail("Origin 与请求主机不一致，疑似跨站请求，已拒绝", status=403)
            return await original(request)

        return guarded


class LooseModel(BaseModel):
    """允许并保留额外键：透传给业务层的 dict 不丢扩展字段。"""

    model_config = ConfigDict(extra="allow")

    def data(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


async def save_upload(file: UploadFile, suffix: str) -> Path:
    """将上传文件流式写入 data/uploads/<日期>/，超出 MAX_UPLOAD_BYTES 立即中止清理。"""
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
    try:
        with target.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件过大（上限 {MAX_UPLOAD_BYTES // 1024 // 1024}MB）",
                    )
                fh.write(chunk)
    except BaseException:
        cleanup_upload(target)
        raise
    return target


def cleanup_upload(path: Path | None) -> None:
    """删除临时上传文件及空日期目录（用后即删，失败不抛异常）。"""
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
        parent = Path(path).parent
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError:
        pass


def profile_for(payload: dict[str, Any]) -> dict[str, Any]:
    """优先取请求显式传入的 profile，其次版本快照，最后简历当前内容。"""
    if payload.get("profile"):
        return normalize_profile(payload["profile"])
    if payload.get("version_id"):
        try:
            return repository.get_version(int(payload["version_id"]))["profile"]
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=f"版本不存在：{exc}") from exc
    if payload.get("resume_id"):
        try:
            return repository.get_resume(int(payload["resume_id"]))["profile"]
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=f"简历不存在：{exc}") from exc
    raise HTTPException(status_code=400, detail="需要 profile / version_id / resume_id 之一")


def export_title(payload: dict[str, Any]) -> str:
    """导出文件名与文档元数据优先使用简历标题，其次回退到姓名。"""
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


def create_resume_accepts_lang() -> bool:
    import inspect

    return "lang" in inspect.signature(repository.create_resume).parameters

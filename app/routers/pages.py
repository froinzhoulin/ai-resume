"""SPA 页面托管、旧路由兼容重定向、导出/备份文件下载与 WebSocket 任务进度推送。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from .. import config, security, tasks
from ..services import exporting

pages = APIRouter()

SPA_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


def _redirect_to_spa(request: Request, subpath: str = "") -> RedirectResponse:
    target = f"/app/{subpath.lstrip('/')}" if subpath else "/app/"
    query = request.url.query
    if query:
        target = f"{target}?{query}"
    return RedirectResponse(target, status_code=307)


@pages.get("/app")
@pages.get("/app/{rest:path}")
def spa(rest: str = "") -> Any:
    if rest.startswith("assets/"):
        # 安全：解析后必须仍落在 dist 目录内，防止编码 ../ 目录穿越读取敏感文件
        asset = (SPA_DIST / rest).resolve()
        try:
            asset.relative_to(SPA_DIST.resolve())
        except ValueError:
            return HTMLResponse("非法的静态资源路径", status_code=404)
        if asset.is_file():
            return FileResponse(asset)
        return HTMLResponse("静态资源不存在", status_code=404)
    index = SPA_DIST / "index.html"
    if not index.is_file():
        return HTMLResponse(
            "<h1>前端尚未构建</h1>"
            "<p>请在项目根目录执行：<code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>，然后刷新本页。</p>",
            status_code=503,
        )
    return FileResponse(index)


@pages.get("/")
@pages.get("/legacy")
def root_redirect(request: Request) -> RedirectResponse:
    return _redirect_to_spa(request)


@pages.get("/resumes")
@pages.get("/resumes/new")
@pages.get("/resumes/{resume_id}")
@pages.get("/import")
@pages.get("/analyze")
@pages.get("/board")
@pages.get("/applications/{app_id}")
@pages.get("/jobs")
@pages.get("/search")
@pages.get("/settings")
def legacy_page_redirect(request: Request) -> RedirectResponse:
    return _redirect_to_spa(request, request.url.path.lstrip("/"))


@pages.get("/files/{filename}")
def serve_export(filename: str) -> Response:
    path = exporting.resolve_export(filename)
    if not path:
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    media = "application/pdf" if path.suffix == ".pdf" else "application/octet-stream"
    if path.suffix == ".docx":
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(path, media_type=media, filename=path.name.split("-", 1)[-1] if "-" in path.name else path.name)


@pages.get("/backups/{filename}")
def serve_backup(filename: str) -> Response:
    path = (config.BACKUP_DIR / Path(filename).name).resolve()
    try:
        path.relative_to(config.BACKUP_DIR.resolve())
    except ValueError:
        return JSONResponse({"ok": False, "error": "非法路径"}, status_code=400)
    if not path.is_file():
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    media = {
        ".zip": "application/zip",
        ".json": "application/json",
    }.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media, filename=path.name)


@pages.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """任务进度推送：连上先推全量快照，之后增量推送。"""
    try:
        authorized = security.is_authorized(websocket)
    except security.AccessConfigError:
        await websocket.close(code=1011)
        return
    if not authorized or not security.is_same_origin(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    queue = tasks.subscribe()
    try:
        await websocket.send_text(
            json.dumps({"type": "snapshot", "tasks": tasks.list_tasks(20)}, ensure_ascii=False)
        )
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=25)
            except TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}, ensure_ascii=False))
                continue
            await websocket.send_text(json.dumps(payload, ensure_ascii=False))
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        tasks.unsubscribe(queue)

"""页面路由（Jinja2 服务端渲染）+ WebSocket 任务进度推送（5.2）。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import config, db, security, tasks
from ..render import fonts
from ..render import pdf as pdf_render
from ..schemas import LANG_CHOICES, TEMPLATES, empty_profile
from ..services import exporting, matching, repository

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
pages = APIRouter()

from ..lexicon import STATUS_LABELS, STATUS_ORDER

templates.env.globals.update(
    STATUS_LABELS=STATUS_LABELS,
    STATUS_ORDER=STATUS_ORDER,
    TEMPLATE_LABELS=pdf_render.TEMPLATE_LABELS,
    # 小写别名：模板里用的是 status_labels / status_order
    status_labels=STATUS_LABELS,
    status_order=STATUS_ORDER,
)


def render(request: Request, name: str, **context: Any) -> HTMLResponse:
    base = {
        "request": request,
        "templates_list": [{"id": t, "label": pdf_render.TEMPLATE_LABELS.get(t, t)} for t in TEMPLATES],
        "langs": list(LANG_CHOICES),
        "nav": name,
        "status": 200,
    }
    base.update(context)
    status = int(base.pop("status", 200))
    return templates.TemplateResponse(request, name, base, status_code=status)


# ---------------------------------------------------------------- Vue SPA（/app 前缀）
# 构建产物在 frontend/dist（vite build，base=/app/）。旧 Jinja 页面保留在原路由作回退，
# 过渡期两版并存：/app/assets/* 直达静态文件，其余 /app/* 回落到 index.html
# （history 模式路由刷新不 404）。dist 不存在时给出构建指引而不是白屏。
SPA_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


@pages.get("/app")
@pages.get("/app/{rest:path}")
def spa(rest: str = "") -> Any:
    if rest.startswith("assets/"):
        # 安全：rest 来自 URL（攻击者可编码成 ../），解析后必须仍落在 dist 内。
        # 少了这步，`/app/assets/..%2f..%2f..%2fdata%2fapp.db` 能未授权下载整个
        # 数据库（含全部简历个人信息），`data/config.json` 里的 API Key 同样会泄漏。
        asset = (SPA_DIST / rest).resolve()
        try:
            asset.relative_to(SPA_DIST.resolve())
        except ValueError:
            return HTMLResponse("非法的静态资源路径", status_code=404)
        if asset.is_file():
            return FileResponse(asset)
    index = SPA_DIST / "index.html"
    if not index.is_file():
        return HTMLResponse(
            '<h1>前端尚未构建</h1><p>在项目根目录执行：<code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>'
            '，然后刷新本页。旧版界面仍可从 <a href="/">这里</a> 进入。</p>',
            status_code=503,
        )
    return FileResponse(index)


@pages.get("/")
def root_redirect() -> Any:
    """站点首页直接进 Vue 版。

    旧版 Jinja2 页面缺「AI 简历分析 / AI 智能体分析」等新入口，
    继续把 / 指向旧版会让用户以为功能没生效（真实踩过这个坑）。
    旧版仍可从 /legacy 访问，便于对比与回退。
    """
    return RedirectResponse("/app/", status_code=307)


@pages.get("/legacy", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    resumes = repository.list_resumes(limit=6)
    board_data = repository.board()
    recent = repository.timeline(limit=10)
    counts = {
        "resumes": db.query_one("SELECT COUNT(*) c FROM resumes WHERE is_archived = 0")["c"],
        "versions": db.query_one("SELECT COUNT(*) c FROM versions")["c"],
        "applications": db.query_one("SELECT COUNT(*) c FROM applications")["c"],
        "jobs": db.query_one("SELECT COUNT(*) c FROM job_descriptions")["c"],
    }
    return render(
        request,
        "dashboard.html",
        title="工作台",
        resumes=resumes,
        board=board_data,
        counts=counts,
        recent=recent,
        fonts=fonts.font_info(),
    )


@pages.get("/resumes", response_class=HTMLResponse)
def resumes_page(request: Request) -> HTMLResponse:
    return render(request, "resumes.html", title="简历库", resumes=repository.list_resumes(include_archived=True, limit=200))


@pages.get("/resumes/new", response_class=HTMLResponse)
def resume_new(request: Request) -> HTMLResponse:
    return render(request, "editor.html", title="新建简历", resume=None, profile=empty_profile(), version=None)


@pages.get("/resumes/{resume_id}", response_class=HTMLResponse)
def resume_detail(request: Request, resume_id: int) -> HTMLResponse:
    try:
        resume = repository.get_resume(resume_id, with_versions=True)
    except KeyError:
        return render(request, "error.html", title="未找到", message=f"简历 #{resume_id} 不存在", status=404)
    version_id = request.query_params.get("version")
    version = None
    if version_id:
        try:
            version = repository.get_version(int(version_id))
        except (KeyError, ValueError):
            version = None
    if version is None:
        version = repository.latest_version(resume_id)
    profile = version["profile"] if version else resume["profile"]
    events = repository.timeline(resume_id=resume_id, limit=30)
    return render(
        request,
        "editor.html",
        title=resume["title"],
        resume=resume,
        profile=profile,
        version=version,
        events=events,
    )


@pages.get("/import", response_class=HTMLResponse)
def import_page(request: Request) -> HTMLResponse:
    return render(request, "import.html", title="导入 PDF 简历")


@pages.get("/analyze", response_class=HTMLResponse)
def analyze_page(request: Request) -> HTMLResponse:
    resume_id = request.query_params.get("resume_id")
    version_id = request.query_params.get("version_id")
    profile = None
    if version_id:
        try:
            profile = repository.get_version(int(version_id))["profile"]
        except (KeyError, ValueError):
            profile = None
    if profile is None and resume_id:
        try:
            profile = repository.get_resume(int(resume_id))["profile"]
        except (KeyError, ValueError):
            profile = None
    return render(
        request,
        "analyze.html",
        title="简历诊断与匹配",
        resumes=repository.list_resumes(limit=200),
        preset_profile=profile,
        preset_resume_id=resume_id,
    )


@pages.get("/board", response_class=HTMLResponse)
def board_page(request: Request) -> HTMLResponse:
    return render(
        request,
        "board.html",
        title="投递看板",
        board=repository.board(),
        resumes=repository.list_resumes(limit=200),
        jobs=matching.list_jobs(limit=200),
        query=dict(request.query_params),
    )


@pages.get("/applications/{app_id}", response_class=HTMLResponse)
def application_page(request: Request, app_id: int) -> HTMLResponse:
    try:
        app = repository.get_application(app_id)
    except KeyError:
        return render(request, "error.html", title="未找到", message=f"投递记录 #{app_id} 不存在", status=404)
    return render(
        request,
        "application.html",
        title=f"{app['company']} · {app['role']}",
        app=app,
        events=repository.timeline(application_id=app_id, limit=200),
        versions=repository.list_versions(app["resume_id"]) if app["resume_id"] else [],
    )


@pages.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request) -> HTMLResponse:
    q = request.query_params.get("q", "")
    return render(
        request,
        "jobs.html",
        title="岗位库与匹配",
        jobs=matching.list_jobs(limit=200, query=q),
        adapters=matching.ADAPTER_INFO,
        resumes=repository.list_resumes(limit=200),
        q=q,
    )


@pages.get("/search", response_class=HTMLResponse)
def search_page(request: Request) -> HTMLResponse:
    q = request.query_params.get("q", "")
    result = repository.search(q) if q.strip() else {"query": "", "total": 0, "items": [], "engine": "fts5"}
    return render(request, "search.html", title="全文检索", result=result, q=q)


@pages.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    from .. import llm

    return render(
        request,
        "settings.html",
        title="设置",
        config_data=config.public_config(),
        llm_status=llm.status(),
        fonts=fonts.font_info(),
        backups=repository.backup_list(),
        exports=exporting.list_exports(limit=20),
    )


@pages.get("/files/{filename}")
def serve_export(filename: str):
    path = exporting.resolve_export(filename)
    if not path:
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    media = "application/pdf" if path.suffix == ".pdf" else "application/octet-stream"
    if path.suffix == ".docx":
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(path, media_type=media, filename=path.name.split("-", 1)[-1] if "-" in path.name else path.name)


@pages.get("/backups/{filename}")
def serve_backup(filename: str):
    path = (config.BACKUP_DIR / Path(filename).name).resolve()
    try:
        path.relative_to(config.BACKUP_DIR.resolve())
    except ValueError:
        return JSONResponse({"ok": False, "error": "非法路径"}, status_code=400)
    if not path.is_file():
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    return FileResponse(path, media_type="application/zip", filename=path.name)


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

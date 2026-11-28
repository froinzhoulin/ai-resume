"""FastAPI 应用装配（5.1/5.2/5.3 基础设施 + 统一异常信封 + 路由挂载）。"""
from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, db, security, tasks
from .routers import api, pages
from .seed import ensure_seed
from .services import exporting


def _format_validation_error(exc: RequestValidationError) -> str:
    errs = exc.errors()
    if not errs:
        return "请求参数不合法"
    first = errs[0]
    loc = ".".join(str(x) for x in (first.get("loc") or ()) if x != "body")
    msg = str(first.get("msg") or "参数不合法")
    return f"{loc}: {msg}" if loc else msg


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    exporting.cleanup_partials()
    seed_result = ensure_seed()
    if seed_result.get("seeded"):
        print(f"[seed] 已注入示例数据：{seed_result}")
    await tasks.start()
    print(
        f"[ai-resume] 数据目录 {config.DATA_DIR}\n"
        f"[ai-resume] 全文检索 {'FTS5 可用' if db.has_fts() else 'FTS5 不可用（退化 LIKE）'}"
    )
    try:
        yield
    finally:
        await tasks.stop()
        db.close_conn()


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI 求职工作台",
        description=(
            "本地优先的求职工作台：模块 1 简历生成 / 模块 2 优化分析 / 模块 3 简历管理 / "
            "模块 4 岗位匹配（不含自动投递）/ 模块 5 基础设施。"
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "ok": False,
                "error": _format_validation_error(exc),
                "detail": exc.errors(),
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exc_handler(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            msg = exc.detail if isinstance(exc.detail, str) else "请求失败"
            return JSONResponse(
                status_code=exc.status_code,
                content={"ok": False, "error": msg, "detail": exc.detail},
                headers=exc.headers,
            )
        return await http_exception_handler(request, exc)

    @app.exception_handler(config.ConfigError)
    async def _config_err_handler(request: Request, exc: config.ConfigError):
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})

    @app.exception_handler(sqlite3.OperationalError)
    async def _sqlite_err_handler(request: Request, exc: sqlite3.OperationalError):
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                status_code=503,
                content={"ok": False, "error": f"本地数据库繁忙或操作异常：{exc}"},
            )
        raise exc

    app.add_middleware(security.AccessTokenMiddleware)
    app.include_router(api.api)
    app.include_router(pages.pages)
    return app


app = create_app()

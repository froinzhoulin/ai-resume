"""FastAPI 应用装配（5.1/5.2/5.3 基础设施 + 路由挂载）。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import config, db, security, tasks
from .routers import api, pages
from .seed import ensure_seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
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


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI 求职工作台",
        description=(
            "本地优先的求职工作台：模块 1 简历生成 / 模块 2 优化分析 / 模块 3 简历管理 / "
            "模块 4 岗位匹配（不含自动投递）/ 模块 5 基础设施。"
        ),
        version="1.0.0",
        lifespan=lifespan,
        # 单机工具不需要对外暴露 API 文档；开了等于把 64 个端点的参数全交代出去
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # 访问口令：未设置时是空操作（本机默认体验不变）
    app.add_middleware(security.AccessTokenMiddleware)
    app.include_router(api.api)
    app.include_router(pages.pages)
    static_dir = config.BASE_DIR / "app" / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    return app


app = create_app()

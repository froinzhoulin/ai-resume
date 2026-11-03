"""访问口令中间件：给「非回环监听」加上一层最小认证。

背景
----
这个应用默认只听 127.0.0.1，本机使用无需认证。但一旦用 `--host 0.0.0.0`
或用反向代理暴露到局域网，64 个端点（含删库、下载备份、读配置）就是全开放的。
本模块提供一层可选口令：

- 默认关闭（不设口令 = 行为与之前完全一致，本机体验零变化）
- 设了口令后，所有请求要么带 `X-Access-Token` 头，要么带同名 cookie
- 口令比较使用 `hmac.compare_digest`，避免时序侧信道
- 静态资源（SPA 的 js/css/字体）与登录页本身放行，否则页面加载不出来

设置方式（任选其一）：
1. 环境变量 `AI_RESUME_ACCESS_TOKEN=xxxx`
2. 配置文件 `data/config.json` 里的 `"access_token": "xxxx"`
3. 启动参数见 run.py
"""
from __future__ import annotations

import hmac
import os
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import config

# 这些路径在未认证时也放行：页面骨架、静态资源、健康检查
PUBLIC_PREFIXES = (
    "/app/assets/",
    "/static/",
    "/favicon.ico",
)
PUBLIC_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login"}

COOKIE_NAME = "ai_resume_token"
HEADER_NAME = "x-access-token"


def current_token() -> str:
    """取当前生效的访问口令（环境变量优先，其次配置文件，空字符串表示未启用）。"""
    env = os.environ.get("AI_RESUME_ACCESS_TOKEN", "").strip()
    if env:
        return env
    try:
        cfg = config.load_config()
    except Exception:  # noqa: BLE001 - 配置坏了不能把服务卡死
        return ""
    return str(cfg.get("access_token") or "").strip()


def _is_public(path: str) -> bool:
    if path in PUBLIC_PATHS:
        return True
    return any(path.startswith(p) for p in PUBLIC_PREFIXES)


def _provided_token(request: Request) -> str:
    return request.headers.get(HEADER_NAME, "") or request.cookies.get(COOKIE_NAME, "")


class AccessTokenMiddleware(BaseHTTPMiddleware):
    """口令中间件：未启用口令时直接放行（本机默认情形）。"""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        expected = current_token()
        if not expected:
            return await call_next(request)
        if _is_public(request.url.path):
            return await call_next(request)
        provided = _provided_token(request)
        if provided and hmac.compare_digest(provided, expected):
            return await call_next(request)
        # 页面请求给可读提示，API 请求给 JSON，前端好判断
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                {"ok": False, "error": "需要访问口令，请先登录", "need_auth": True},
                status_code=401,
            )
        return Response(
            "<meta charset='utf-8'><h2>需要访问口令</h2>"
            "<p>这个工作台设置了访问口令。请在设置页或 <code>/api/auth/login</code> 输入口令后重试。</p>",
            status_code=401,
            media_type="text/html",
        )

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
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse, Response

from . import config

# 这些路径在未认证时也放行：SPA 空壳（不含用户数据）、静态资源、健康检查、登录/登出接口
PUBLIC_PREFIXES = (
    "/app/",
    "/static/",
    "/favicon.ico",
)
PUBLIC_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout", "/app"}
CORS_PREFLIGHT_PATHS = {
    "/api/jobs/clip",
    "/api/extension/match-preview",
    "/api/extension/autofill-profile",
}

COOKIE_NAME = "ai_resume_token"
HEADER_NAME = "x-access-token"


class AccessConfigError(RuntimeError):
    """Access control configuration is unavailable; deny protected access."""


def current_token() -> str:
    """取当前生效的访问口令（环境变量优先，其次配置文件，空字符串表示未启用）。"""
    env = os.environ.get("AI_RESUME_ACCESS_TOKEN", "").strip()
    if env:
        return env
    try:
        cfg = config.load_config()
    except Exception as exc:
        raise AccessConfigError("访问控制配置无法读取") from exc
    return str(cfg.get("access_token") or "").strip()


def _is_public(path: str) -> bool:
    if path in PUBLIC_PATHS:
        return True
    return any(path.startswith(p) for p in PUBLIC_PREFIXES)


def _provided_token(request: HTTPConnection) -> str:
    return request.headers.get(HEADER_NAME, "") or request.cookies.get(COOKIE_NAME, "")


def is_authorized(connection: HTTPConnection) -> bool:
    """Apply the optional access token to HTTP and WebSocket connections."""
    expected = current_token()
    if not expected:
        return True
    provided = _provided_token(connection)
    return bool(provided) and hmac.compare_digest(provided, expected)


def is_same_origin(connection: HTTPConnection) -> bool:
    """Reject browser WebSocket handshakes from a different origin."""
    origin = connection.headers.get("origin")
    if not origin:
        return True  # non-browser clients may omit Origin
    try:
        parsed = urlsplit(origin)
        request_host = urlsplit("//" + connection.headers.get("host", ""))
        expected_scheme = "https" if connection.scope.get("scheme") in ("https", "wss") else "http"
        if (
            parsed.scheme != expected_scheme
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.hostname.lower() != (request_host.hostname or "").lower()
        ):
            return False
        return (parsed.port or (443 if parsed.scheme == "https" else 80)) == (
            request_host.port or (443 if expected_scheme == "https" else 80)
        )
    except ValueError:
        return False


class AccessTokenMiddleware(BaseHTTPMiddleware):
    """口令中间件：未启用口令时直接放行（本机默认情形）。"""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        try:
            expected = current_token()
        except AccessConfigError:
            return JSONResponse({"ok": False, "error": "访问控制配置无法读取"}, status_code=503)
        if not expected:
            return await call_next(request)
        if _is_public(request.url.path):
            return await call_next(request)
        # 浏览器跨域预检不会携带自定义认证头，只放行 OPTIONS；真实 POST 仍必须校验口令
        if request.method == "OPTIONS" and request.url.path in CORS_PREFLIGHT_PATHS:
            return await call_next(request)
        provided = _provided_token(request)
        if provided and hmac.compare_digest(provided, expected):
            return await call_next(request)
        # 页面请求给可读提示，API 请求给 JSON，前端好判断
        if request.url.path.startswith("/api/"):
            headers = (
                {
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type, X-Access-Token",
                    "Access-Control-Allow-Private-Network": "true",
                }
                if request.url.path in CORS_PREFLIGHT_PATHS
                else None
            )
            return JSONResponse(
                {"ok": False, "error": "需要访问口令，请先登录", "need_auth": True},
                status_code=401,
                headers=headers,
            )
        return Response(
            "<meta charset='utf-8'><h2>需要访问口令</h2>"
            "<p>这个工作台设置了访问口令。请前往 <a href='/app/'>工作台登录页</a> 或调用 <code>/api/auth/login</code> 输入口令后重试。</p>",
            status_code=401,
            media_type="text/html",
        )

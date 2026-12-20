"""访问口令逻辑（app/security.py）测试。

不依赖 TestClient / httpx：直接测中间件用到的三个纯函数
（token 读取、公开路径判定、口令比对），避免为了测试引入新依赖。
"""
from __future__ import annotations

import asyncio
import hmac

import pytest
from starlette.requests import Request
from starlette.websockets import WebSocket

from app import config, security
from app.routers import pages, system_router


def test_no_token_means_disabled(monkeypatch):
    """未设口令 → current_token 为空，中间件直接放行（本机默认体验不变）。"""
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(security.config, "load_config", dict)
    assert security.current_token() == ""


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "from-env")
    assert security.current_token() == "from-env"


def test_unicode_access_token_creates_a_session_cookie(monkeypatch):
    token = "本地工作台口令"
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", token)
    request = Request({"type": "http", "path": "/api/auth/login", "headers": []})
    login = system_router.auth_login(system_router.LoginRequest(token=token), request)
    assert login.status_code == 200
    cookie = login.headers["set-cookie"].split(";", 1)[0]
    authorized = Request({"type": "http", "headers": [(b"cookie", cookie.encode("ascii"))]})
    assert security.is_authorized(authorized)
    denied = system_router.auth_login(system_router.LoginRequest(token="错误的口令"), request)
    assert denied.status_code == 403


def test_token_from_config(monkeypatch):
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(security.config, "load_config", lambda: {"access_token": "from-cfg"})
    assert security.current_token() == "from-cfg"


def test_broken_config_denies_access(monkeypatch):
    """配置文件损坏时拒绝受保护的请求。"""
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)

    def boom():
        raise RuntimeError("配置损坏")

    monkeypatch.setattr(security.config, "load_config", boom)
    with pytest.raises(security.AccessConfigError):
        security.current_token()

    request = Request({"type": "http", "method": "GET", "path": "/api/resumes", "headers": []})

    async def call_next(_request):
        raise AssertionError("protected route must not run")

    response = asyncio.run(security.AccessTokenMiddleware(None).dispatch(request, call_next))
    assert response.status_code == 503


def test_malformed_config_is_not_silently_replaced(monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", config.DATA_DIR / "invalid-config-test.json")
    config.CONFIG_PATH.write_text("{invalid", encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.load_config()


def test_public_paths():
    """静态资源与健康检查必须放行，否则页面加载不出来。"""
    assert security._is_public("/api/health")
    assert security._is_public("/api/auth/login")
    assert security._is_public("/app/assets/index-abc.js")
    assert security._is_public("/static/app.css")
    # 业务端点不能放行
    assert not security._is_public("/api/resumes")
    assert not security._is_public("/api/config")
    assert not security._is_public("/api/jobs/clip")
    assert not security._is_public("/")


def test_compare_digest_semantics():
    """口令比较用 compare_digest（非 ==），空口令永远不匹配。"""
    expected = "s3cret"
    assert hmac.compare_digest("s3cret", expected)
    assert not hmac.compare_digest("wrong", expected)
    assert not hmac.compare_digest("", expected)


def test_websocket_rejects_missing_access_token(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "s3cret")
    sent = []

    async def receive():
        raise AssertionError("unauthorized connection should not read messages")

    async def send(message):
        sent.append(message)

    websocket = WebSocket({"type": "websocket", "headers": []}, receive, send)
    asyncio.run(pages.websocket_endpoint(websocket))
    assert sent == [{"type": "websocket.close", "code": 1008, "reason": ""}]


def test_websocket_accepts_cookie_token(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "s3cret")
    websocket = WebSocket(
        {"type": "websocket", "headers": [(b"cookie", b"ai_resume_token=s3cret")]},
        lambda: None,
        lambda message: None,
    )
    assert security.is_authorized(websocket)


def test_websocket_rejects_cross_origin_cookie(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "s3cret")
    sent = []

    async def send(message):
        sent.append(message)

    websocket = WebSocket(
        {
            "type": "websocket",
            "scheme": "ws",
            "headers": [
                (b"host", b"127.0.0.1:8765"),
                (b"origin", b"http://127.0.0.1:9999"),
                (b"cookie", b"ai_resume_token=s3cret"),
            ],
        },
        lambda: None,
        send,
    )
    asyncio.run(pages.websocket_endpoint(websocket))
    assert sent[0]["type"] == "websocket.close"
    assert sent[0]["code"] == 1008


def test_websocket_allows_same_origin(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "s3cret")
    websocket = WebSocket(
        {
            "type": "websocket",
            "scheme": "ws",
            "headers": [
                (b"host", b"127.0.0.1:8765"),
                (b"origin", b"http://127.0.0.1:8765"),
                (b"cookie", b"ai_resume_token=s3cret"),
            ],
        },
        lambda: None,
        lambda message: None,
    )
    assert security.is_authorized(websocket) and security.is_same_origin(websocket)

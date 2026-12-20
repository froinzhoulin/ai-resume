"""浏览器书签跨域剪藏与专属令牌回归。"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.main import create_app
from app.services import integration_access


def _clip_headers(origin: str) -> dict[str, str]:
    token = integration_access.issue("bookmarklet", ["clip"])
    return {"Origin": origin, "X-Integration-Token": token}


async def _asgi_call(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_data: dict[str, Any] | None = None,
) -> tuple[int, dict[bytes, bytes], dict[str, Any] | None, bytes]:
    app = create_app()
    body = json.dumps(json_data).encode("utf-8") if json_data is not None else b""
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"host", b"127.0.0.1:8765"),
    ]
    if headers:
        for k, v in headers.items():
            raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    if json_data is not None:
        raw_headers.append((b"content-type", b"application/json"))
        raw_headers.append((b"content-length", str(len(body)).encode("ascii")))

    scope = {
        "type": "http",
        "method": method.upper(),
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": raw_headers,
    }
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    await app(scope, receive, send)

    status = sent[0]["status"]
    resp_headers = dict(sent[0].get("headers", []))
    raw_body = b"".join(m.get("body", b"") for m in sent[1:])
    try:
        parsed = json.loads(raw_body.decode("utf-8")) if raw_body else None
    except Exception:  # noqa: BLE001
        parsed = None
    return status, resp_headers, parsed, raw_body


def test_options_clip_job_cors():
    status, headers, _, _ = asyncio.run(_asgi_call("OPTIONS", "/api/jobs/clip"))
    assert status == 204
    assert headers.get(b"access-control-allow-origin") == b"*"
    assert b"POST" in headers.get(b"access-control-allow-methods", b"")
    assert b"Content-Type" in headers.get(b"access-control-allow-headers", b"")
    assert b"X-Integration-Token" in headers.get(b"access-control-allow-headers", b"")


def test_post_clip_job_cross_origin():
    payload = {
        "company": "测试科技集团",
        "title": "高级 Go 后端工程师",
        "city": "杭州",
        "salary": "30-50K",
        "url": "https://www.zhipin.com/job_detail/test12345.html",
        "raw_text": "负责核心高并发微服务设计与研发，熟练掌握 Go、MySQL、Redis、Docker、Kubernetes 等技术栈。",
        "adapter": "bookmarklet",
    }
    status, headers, data, _ = asyncio.run(
        _asgi_call(
            "POST",
            "/api/jobs/clip",
            headers=_clip_headers("https://www.zhipin.com"),
            json_data=payload,
        )
    )
    assert status == 200
    assert headers.get(b"access-control-allow-origin") == b"*"
    assert data is not None
    assert data["ok"] is True
    job = data["data"]
    assert job["company"] == "测试科技集团"
    assert job["title"] == "高级 Go 后端工程师"
    assert set(job) == {"id", "company", "title", "url", "deduped"}


def test_post_clip_job_deduplication():
    payload = {
        "company": "去重测试公司",
        "title": "系统架构师",
        "city": "北京",
        "salary": "40-60K",
        "url": "https://www.liepin.com/job/111.html",
        "raw_text": "初版 JD 描述：需要 Java 与 Spring Boot",
        "adapter": "bookmarklet",
    }
    headers = _clip_headers("https://www.liepin.com")
    status1, _, d1, _ = asyncio.run(
        _asgi_call("POST", "/api/jobs/clip", headers=headers, json_data=payload)
    )
    assert status1 == 200
    assert d1["ok"] is True

    payload["raw_text"] = "更新版 JD 描述：需要 Java、Spring Cloud、分布式中间件"
    status2, _, d2, _ = asyncio.run(
        _asgi_call("POST", "/api/jobs/clip", headers=headers, json_data=payload)
    )
    assert status2 == 200
    assert d2["ok"] is True
    assert d2["data"]["deduped"] is True


def test_post_clip_job_empty_fails_gracefully():
    headers = _clip_headers("https://www.lagou.com")
    status, headers_map, data, _ = asyncio.run(
        _asgi_call(
            "POST",
            "/api/jobs/clip",
            headers=headers,
            json_data={"company": "", "title": ""},
        )
    )
    assert status == 400
    assert headers_map.get(b"access-control-allow-origin") == b"*"
    assert data is not None
    assert data["ok"] is False
    assert "至少填写一个" in data["error"]


def test_clip_job_requires_dedicated_token(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "clip-secret-token")

    opt_status, opt_headers, _, _ = asyncio.run(_asgi_call("OPTIONS", "/api/jobs/clip"))
    assert opt_status == 204
    assert opt_headers.get(b"access-control-allow-origin") == b"*"
    assert opt_headers.get(b"access-control-allow-private-network") == b"true"

    payload = {
        "company": "口令测试公司",
        "title": "安全工程师",
        "url": "https://example.com/job/1",
        "raw_text": "负责安全防护",
    }
    status_no_token, headers_no_token, data_no_token, _ = asyncio.run(
        _asgi_call("POST", "/api/jobs/clip", headers={"Origin": "https://www.zhipin.com"}, json_data=payload)
    )
    assert status_no_token == 401
    assert headers_no_token.get(b"access-control-allow-origin") == b"*"
    assert data_no_token and data_no_token["ok"] is False

    status_old_token, _, _, _ = asyncio.run(
        _asgi_call("POST", "/api/jobs/clip", headers={"X-Access-Token": "clip-secret-token"}, json_data=payload)
    )
    assert status_old_token == 401
    status_ok, headers_ok, data_ok, _ = asyncio.run(
        _asgi_call(
            "POST",
            "/api/jobs/clip",
            headers=_clip_headers("https://www.zhipin.com"),
            json_data=payload,
        )
    )
    assert status_ok == 200
    assert headers_ok.get(b"access-control-allow-origin") == b"*"
    assert data_ok and data_ok["ok"] is True


def test_clip_job_sanitizes_non_http_url():
    """回归：拒绝 javascript:/data: 等非法协议写入岗位 url。"""
    payload = {
        "company": "链接过滤测试公司",
        "title": "前端工程师",
        "url": "javascript:alert(1)",
        "raw_text": "熟悉 Vue3",
    }
    status, _, data, _ = asyncio.run(
        _asgi_call("POST", "/api/jobs/clip", headers=_clip_headers("https://www.zhipin.com"), json_data=payload)
    )
    assert status == 200
    assert data and data["ok"] is True
    assert data["data"]["url"] == ""


def test_integration_tokens_are_client_bound_and_revocable():
    clip_token = integration_access.issue("bookmarklet", ["clip"])
    extension_token = integration_access.issue("extension", ["clip"])
    try:
        status, _, _, _ = asyncio.run(
            _asgi_call(
                "POST",
                "/api/extension/match-preview",
                headers={"X-Integration-Token": clip_token},
                json_data={"title": "后端开发"},
            )
        )
        assert status == 401

        status, _, _, _ = asyncio.run(
            _asgi_call(
                "POST",
                "/api/jobs/clip",
                headers={
                    "Origin": "https://www.zhipin.com",
                    "X-Integration-Token": extension_token,
                },
                json_data={"company": "越权测试公司", "title": "后端开发"},
            )
        )
        assert status == 401

        integration_access.revoke("bookmarklet")
        status, _, _, _ = asyncio.run(
            _asgi_call(
                "POST",
                "/api/jobs/clip",
                headers={
                    "Origin": "https://www.zhipin.com",
                    "X-Integration-Token": clip_token,
                },
                json_data={"company": "撤销测试公司", "title": "后端开发"},
            )
        )
        assert status == 401
    finally:
        integration_access.revoke("bookmarklet")
        integration_access.revoke("extension")


def test_integration_token_reissue_replaces_old_scopes():
    old = integration_access.issue("extension", ["match", "autofill"])
    assert integration_access.granted_scopes("extension", old) == frozenset({"match", "autofill"})
    new = integration_access.issue("extension", ["clip"])
    try:
        assert not integration_access.granted_scopes("extension", old)
        assert integration_access.granted_scopes("extension", new) == frozenset({"clip"})
        with pytest.raises(ValueError):
            integration_access.issue("bookmarklet", ["match"])
    finally:
        integration_access.revoke("extension")

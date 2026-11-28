"""自动排版适配测试（一键自适应一页/多页 Auto-Fit）。

测试：
1. exporting.auto_fit_custom_style 核心算法逻辑
2. POST /api/export/auto-fit API 端点
"""
from __future__ import annotations

import asyncio
import json

from app.main import create_app
from app.routers import api as api_router
from app.schemas import empty_profile
from app.services import exporting


def _short_profile():
    p = empty_profile()
    p["basics"]["name"] = "简短简历"
    p["summary"] = "后端工程师"
    p["experiences"] = [
        {"company": "科技公司", "title": "开发", "period": "2023 - 2024", "bullets": ["优化接口延迟下降 30%"]}
    ]
    return p


def _medium_profile():
    p = empty_profile()
    p["basics"]["name"] = "中等长度简历"
    p["summary"] = "五年后端工程师，主导多次中大型分布式系统架构与高并发改造。"
    p["experiences"] = [
        {
            "company": f"互联网公司 {i}",
            "title": "后端负责人",
            "period": f"202{i} - 202{i+1}",
            "bullets": [
                f"主导第 {j} 阶段系统微服务拆分，优化 RPC 调用链路，P99 延迟由 150ms 降至 45ms"
                for j in range(4)
            ],
            "tags": ["Go", "Kubernetes", "Redis", "MySQL"],
        }
        for i in range(7)
    ]
    p["skills"] = [{"group": "核心技术栈", "items": ["Java", "Python", "Go", "Redis", "MySQL", "Kafka", "Docker"]}]
    return p


def _huge_profile():
    p = empty_profile()
    p["basics"]["name"] = "超长简历"
    p["summary"] = "二十年资深工程师经验。"
    p["experiences"] = [
        {
            "company": f"大型跨国集团 {i}",
            "title": "总架构师",
            "period": f"200{i} - 201{i}",
            "bullets": [f"长期负责集团核心平台第 {j} 业务线重构与海量数据分布式存储，保障 SLA 达 99.999%" for j in range(5)],
        }
        for i in range(16)
    ]
    return p


def test_auto_fit_short_profile():
    prof = _short_profile()
    res = exporting.auto_fit_custom_style(prof, target_pages=1)
    assert res["fitted"] is True
    assert res["target_pages"] == 1
    assert res["actual_pages"] == 1
    assert "custom_style" in res


def test_auto_fit_medium_profile():
    prof = _medium_profile()
    res = exporting.auto_fit_custom_style(prof, target_pages=1)
    assert res["target_pages"] == 1
    assert res["actual_pages"] <= 1
    assert res["fitted"] is True
    assert res["custom_style"]["density"] in ("compact", "balanced")
    assert res["custom_style"]["font_scale"] <= 100


def test_auto_fit_huge_profile_fails_gracefully():
    prof = _huge_profile()
    res = exporting.auto_fit_custom_style(prof, target_pages=1)
    assert res["fitted"] is False
    assert res["target_pages"] == 1
    assert res["actual_pages"] > 1
    assert any("内容量过多" in c for c in res["changes"])


def test_api_auto_fit_endpoint():
    prof = _medium_profile()
    req = api_router.AutoFitRequest(profile=prof, target_pages=1)
    resp = asyncio.run(api_router.auto_fit_export(req))
    assert resp["ok"] is True
    data = resp["data"]
    assert data["fitted"] is True
    assert data["target_pages"] == 1
    assert "custom_style" in data


def test_http_auto_fit_route_not_shadowed():
    """回归：POST /api/export/auto-fit 不得被 /api/export/{kind} 路由遮蔽。"""
    app = create_app()
    body = json.dumps({"profile": _medium_profile(), "target_pages": 1}).encode("utf-8")
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/export/auto-fit",
        "raw_path": b"/api/export/auto-fit",
        "query_string": b"",
        "headers": [
            (b"host", b"127.0.0.1:8765"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    }
    sent = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg):
        sent.append(msg)

    asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 200
    payload = json.loads(b"".join(m.get("body", b"") for m in sent[1:]).decode("utf-8"))
    assert payload["ok"] is True
    assert payload["data"]["fitted"] is True
    assert payload["data"]["actual_pages"] <= 1

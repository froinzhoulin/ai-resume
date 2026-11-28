"""第二轮深度优化回归单测：量化统计、总览参数透传、单事务重索引、会话锁弱引用回收与 JSON 简历上传直解。"""
from __future__ import annotations

import gc
import io
import json
import re
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from app import cli
from app import main as app_main
from app.routers import jobs_apps_router
from app.schemas import profile_stats
from app.services import ai_chat, overview, repository


def test_profile_stats_includes_quantification():
    prof = {
        "basics": {"name": "李明", "email": "liming@example.com", "phone": "13800138000"},
        "summary": "五年后端经验",
        "experiences": [
            {
                "company": "示例科技",
                "title": "高级后端工程师",
                "bullets": [
                    "主导订单缓存重构，接口 P99 延迟下降 45%，QPS 提升至 12000",
                    "负责日常服务维护与团队代码评审",
                ],
            }
        ],
    }
    st = profile_stats(prof)
    assert st["bullet_count"] == 2
    assert st["quantified_bullets"] == 1
    assert st["quantified_rate"] == 50.0

    empty_st = profile_stats({})
    assert empty_st["bullet_count"] == 0
    assert empty_st["quantified_bullets"] == 0
    assert empty_st["quantified_rate"] == 0.0


def test_overview_accepts_days_and_log_limit():
    repository.create_resume("测试简历", {"basics": {"name": "王五"}})
    data = overview.overview(days=7, log_limit=3)
    assert data["trend"]["days"] == 7
    assert len(data["trend"]["series"]) == 7
    assert len(data["log"]) <= 3
    assert data["counts"]["resumes"] >= 1


def test_reindex_endpoint_returns_entity_counts():
    repository.create_resume("检索简历", {"basics": {"name": "赵六"}, "summary": "分布式存储研发"})
    res = jobs_apps_router.reindex()
    assert res["ok"] is True
    counts = res["data"]
    assert counts["resumes"] >= 1
    assert counts["versions"] >= 1
    assert "jobs" in counts and "applications" in counts


def test_session_lock_weakref_eviction():
    sid = "ephemeral-lock-check"
    lock1 = ai_chat._session_lock(sid)
    lock2 = ai_chat._session_lock(sid)
    assert lock1 is lock2
    assert sid in ai_chat._session_locks
    del lock1, lock2
    gc.collect()
    assert sid not in ai_chat._session_locks


def test_agent_review_upload_json_direct_profile():
    client = TestClient(app_main.app)
    payload = {
        "basics": {"name": "陈静", "headline": "全栈工程师", "email": "cj@example.com"},
        "summary": "四年 Web 全栈开发经验",
        "experiences": [
            {
                "company": "云智科技",
                "title": "全栈开发",
                "bullets": ["构建工作台前端性能监控体系，首屏加载耗时降低 38%"],
            }
        ],
        "skills": [{"group": "前端", "items": ["Vue 3", "TypeScript"]}],
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    resp = client.post(
        "/api/agent/review/upload",
        files={"file": ("resume.json", io.BytesIO(raw), "application/json")},
        data={"title": "陈静 JSON 简历", "use_llm": "false", "save": "true"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["data"]["parsed"]["confidence"] == 1.0
    assert body["data"]["resume_id"] is not None


def test_shared_constants_and_cli_env_defaults(monkeypatch):
    client = TestClient(app_main.app)
    health_data = client.get("/api/health").json()["data"]
    assert health_data["status_order"] == ["todo", "applied", "read", "interview", "offer", "rejected"]
    assert health_data["status_labels"]["offer"] == "Offer"
    assert health_data["max_upload_bytes"] == 12 * 1024 * 1024

    # 校验前端共享常量文件与后端单一事实源完全一致
    root = Path(__file__).resolve().parent.parent
    fe_constants = (root / "frontend" / "src" / "constants.js").read_text(encoding="utf-8")
    m_order = re.search(r"STATUS_ORDER\s*=\s*\[([^\]]+)\]", fe_constants)
    assert m_order is not None
    fe_order = [s.strip().strip("'\"") for s in m_order.group(1).split(",") if s.strip()]
    assert fe_order == health_data["status_order"]
    assert "MAX_UPLOAD_MB = 12" in fe_constants

    # 校验 CLI 监听地址与端口的环境变量回退
    captured: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app_str, **kwargs: captured.update(kwargs))
    monkeypatch.setenv("AI_RESUME_HOST", "0.0.0.0")
    monkeypatch.setenv("AI_RESUME_PORT", "19090")
    assert cli.main([]) == 0
    assert captured["host"] == "0.0.0.0"
    assert captured["port"] == 19090

    # 非数字端口环境变量应安全回退至 8765
    monkeypatch.setenv("AI_RESUME_PORT", "invalid")
    monkeypatch.delenv("PORT", raising=False)
    assert cli._default_port() == 8765

    # 校验浏览器扩展声明动态可选主机权限，支持连接局域网/自托管服务
    manifest = json.loads((root / "extension" / "manifest.json").read_text(encoding="utf-8"))
    assert "http://*/*" in manifest.get("optional_host_permissions", [])
    assert "https://*/*" in manifest.get("optional_host_permissions", [])


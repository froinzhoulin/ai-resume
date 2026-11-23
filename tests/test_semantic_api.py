"""HTTP 层验证：配置脱敏、Embedding 测试路由与异步岗位排序任务。"""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from app.seed import BACKEND_RESUME


def _client() -> TestClient:
    return TestClient(create_app())


def test_config_http_round_trip_never_returns_plain_key():
    original = config.load_config()
    try:
        with _client() as client:
            put = client.put(
                "/api/config",
                json={
                    "embedding": {
                        "mode": "api",
                        "model": "bge-m3",
                        "base_url": "https://api.example.com/v1",
                        "api_key": "super-secret-key",
                        "budget_seconds": 45,
                    }
                },
            )
            assert put.status_code == 200
            data = put.json()["data"]["embedding"]
            assert data["api_key_set"] is True
            assert data["api_key"].startswith("*")
            assert "super-secret-key" not in put.text

            fetched = client.get("/api/config")
            assert fetched.status_code == 200
            assert "super-secret-key" not in fetched.text
            assert fetched.json()["data"]["embedding"]["budget_seconds"] == 45
    finally:
        config.save_config(original)


def test_async_rank_http_task_completes_and_reports_tfidf():
    with _client() as client:
        created = client.post(
            "/api/jobs/rank/async",
            json={"profile": BACKEND_RESUME, "limit": 5},
        )
        assert created.status_code == 200
        task_id = created.json()["data"]["task_id"]
        task = None
        for _ in range(100):
            task = client.get(f"/api/tasks/{task_id}").json()["data"]
            if task["status"] in {"done", "failed"}:
                break
            time.sleep(0.02)
        assert task is not None
        assert task["status"] == "done", task.get("error")
        assert task["result"]["semantic_mode"] == "tfidf"
        assert isinstance(task["result"]["items"], list)

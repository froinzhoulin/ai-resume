"""Embedding 语义匹配：端点、向量校验、缓存隔离、故障回退与长文本分块。"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from app import analysis, config, llm
from app.routers import api as api_router
from app.services import matching, semantic


def _response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    resp.__enter__.return_value = resp
    return resp


@pytest.fixture(autouse=True)
def _clear_embedding_state(monkeypatch):
    llm._EMBEDDING_CACHE.clear()
    monkeypatch.setattr(llm, "_EMBEDDING_CACHE", {})


def test_cosine_vector_math_and_invalid_dimensions():
    assert analysis.cosine_vector([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert analysis.cosine_vector([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    with pytest.raises(llm.LLMError, match="维度"):
        analysis.cosine_vector([1.0, 0.0], [1.0])
    with pytest.raises(llm.LLMError, match="零向量"):
        analysis.cosine_vector([0.0, 0.0], [1.0, 0.0])
    with pytest.raises(llm.LLMError, match="NaN"):
        llm.validate_embedding_vector([1.0, float("nan")])


def test_endpoint_derivation_handles_compatible_proxies_and_rejects_unsafe_urls():
    assert llm._embeddings_endpoint("https://api.openai.com/v1") == "https://api.openai.com/v1/embeddings"
    assert (
        llm._embeddings_endpoint("https://api.openai.com/v1/chat/completions")
        == "https://api.openai.com/v1/embeddings"
    )
    assert llm._embeddings_endpoint("https://my-proxy.com") == "https://my-proxy.com/v1/embeddings"
    assert (
        llm._embeddings_endpoint("https://gateway.example.com/v1/embeddings")
        == "https://gateway.example.com/v1/embeddings"
    )
    assert (
        llm._embeddings_endpoint("https://dashscope.aliyuncs.com/compatible-mode/v1")
        == "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
    )
    with pytest.raises(llm.LLMError, match="http/https"):
        llm._embeddings_endpoint("file:///tmp/secret")


def test_get_embedding_and_cache_are_isolated_by_provider_and_account():
    resp = _response({"data": [{"embedding": [0.1, 0.2, 0.3], "index": 0}]})
    with patch("urllib.request.urlopen", return_value=resp) as urlopen:
        first = llm.cached_embedding("后端开发工程师", model="same-model", base_url="https://a.test/v1", api_key="key-a")
        llm.cached_embedding("后端开发工程师", model="same-model", base_url="https://a.test/v1", api_key="key-a")
        assert urlopen.call_count == 1
        llm.cached_embedding("后端开发工程师", model="same-model", base_url="https://b.test/v1", api_key="key-a")
        assert urlopen.call_count == 2
        llm.cached_embedding("后端开发工程师", model="same-model", base_url="https://a.test/v1", api_key="key-b")
        assert urlopen.call_count == 3
    assert first == [0.1, 0.2, 0.3]
    assert all("key-a" not in repr(key) and "key-b" not in repr(key) for key in llm._EMBEDDING_CACHE)


def test_semantic_session_uses_embedding_then_falls_back_for_whole_batch(monkeypatch):
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "embed-test",
        "base_url": "https://api.test/v1",
        "api_key": "sk-test",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    unique = f"批次隔离-{id(monkeypatch)}"
    resume = f"五年 Python 后端经验，熟悉 FastAPI、MySQL 和 Redis。{unique}"
    first_jd = f"招聘 Python 后端工程师，要求熟悉 FastAPI、MySQL、Redis。{unique}"
    second_jd = f"负责供应链产品需求分析与跨部门沟通。{unique}"

    success = _response({"data": [{"embedding": [0.5, 0.2, 0.1]}]})
    with patch("urllib.request.urlopen", return_value=success):
        score, details = semantic.SemanticSession().similarity(resume, first_jd)
    assert 0 <= score <= 100
    assert details["semantic_mode"] == "embedding"
    assert details["fallback"] is False
    assert details["resume_chunks"] == details["jd_chunks"] == 1

    resume += "故障批次"
    first_jd += "故障批次"
    second_jd += "故障批次"
    llm._EMBEDDING_CACHE.clear()
    session = semantic.SemanticSession()
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")) as urlopen:
        score_a, details_a = session.similarity(resume, first_jd)
        score_b, details_b = session.similarity(resume, second_jd)
    assert urlopen.call_count == 1  # 第一个失败后整批不再重复请求
    assert details_a["fallback"] is True and details_b["fallback"] is True
    assert details_a["semantic_mode"] == details_b["semantic_mode"] == "tfidf"
    assert score_a == analysis.semantic_similarity(resume, first_jd)
    assert score_b == analysis.semantic_similarity(resume, second_jd)


def test_persistent_cache_survives_new_session_and_uses_local_sqlite(monkeypatch):
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "persistent-test",
        "base_url": "https://cache.test/v1",
        "api_key": "sk-cache",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    resp = _response({"data": [{"embedding": [1.0, 0.0, 0.0]}]})
    text = "唯一测试文本：向量持久缓存隔离 " + str(id(monkeypatch))
    with patch("urllib.request.urlopen", return_value=resp) as urlopen:
        first = semantic.SemanticSession()
        first.similarity(text, "后端工程师，熟悉 Python")
        llm._EMBEDDING_CACHE.clear()
        second = semantic.SemanticSession()
        score, details = second.similarity(text, "后端工程师，熟悉 Python")
    assert urlopen.call_count == 2  # 第一轮简历 + JD；第二轮全部命中 SQLite
    assert details["cache_hits"] >= 2
    assert 0 <= score <= 100


def test_long_text_is_chunked_without_losing_tail():
    text = "岗位职责与技能要求。" * 300 + "尾部专属要求：必须掌握 Kubernetes。"
    chunks = semantic.split_text(text)
    assert 1 < len(chunks) <= semantic.MAX_CHUNKS
    assert any("Kubernetes" in chunk for chunk in chunks)
    assert all(len(chunk) <= semantic.MAX_CHUNK_CHARS for chunk in chunks)


def test_rank_jobs_uses_one_failed_remote_attempt_and_returns_metadata(monkeypatch):
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "rank-test",
        "base_url": "https://rank.test/v1",
        "api_key": "sk-rank",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    jobs = [
        {"id": i, "company": f"公司{i}", "title": f"岗位{i}", "city": "", "salary": "", "url": "", "source": "manual", "raw_text": f"Python 后端 {i}"}
        for i in range(1, 8)
    ]
    monkeypatch.setattr(matching, "list_jobs", lambda **_: jobs)
    with patch("urllib.request.urlopen", side_effect=TimeoutError("down")) as urlopen:
        result = matching.rank_jobs_for_resume({"basics": {"name": "测试"}}, limit=20)
    assert urlopen.call_count == 1
    assert result["semantic_mode"] == "tfidf"
    assert result["fallback_reason"]
    assert len(result["items"]) == 7
    assert all(item["semantic_details"]["fallback"] for item in result["items"])


def test_api_config_embedding_keys_are_masked_and_restorable():
    orig_cfg = config.load_config()
    try:
        req = api_router.ConfigUpdateRequest(
            embedding={
                "mode": "api",
                "model": "bge-m3",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-secret12345",
                "budget_seconds": 45,
            }
        )
        response = api_router.put_config(req)
        public = response["data"]["embedding"]
        assert public["mode"] == "api"
        assert public["budget_seconds"] == 45
        assert public["api_key_set"] is True
        assert public["api_key"].startswith("*") and public["api_key"].endswith("2345")

        # 回传脱敏值时保留原 Key，而不是把它写成星号字符串。
        api_router.put_config(
            api_router.ConfigUpdateRequest(embedding={"api_key": public["api_key"]})
        )
        assert config.load_config()["embedding"]["api_key"] == "sk-secret12345"
    finally:
        config.save_config(orig_cfg)


def test_api_test_embedding_endpoint_and_route():
    orig_cfg = config.load_config()
    try:
        config.update_config({"embedding": {"base_url": "", "api_key": ""}, "llm": {"base_url": "", "api_key": ""}})
        import asyncio

        response = asyncio.run(api_router.test_embedding())
        assert response.status_code == 400

        resp = _response({"data": [{"embedding": [0.1, -0.2, 0.3, -0.4, 0.5, 0.6], "index": 0}]})
        config.update_config(
            {"embedding": {"base_url": "https://api.openai.com/v1", "api_key": "sk-123", "model": "embed"}}
        )
        with patch("urllib.request.urlopen", return_value=resp):
            response = asyncio.run(api_router.test_embedding())
        assert response["ok"] is True
        assert response["data"]["dimensions"] == 6
        assert len(response["data"]["preview"]) == 5
    finally:
        config.save_config(orig_cfg)

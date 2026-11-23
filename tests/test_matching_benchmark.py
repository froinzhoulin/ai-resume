"""匹配评分基准：排序稳定性、TF-IDF 回退一致性与中英文输入边界。"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from app import analysis, config, llm
from app.routers import api as api_router
from app.seed import BACKEND_RESUME
from app.services.semantic import SemanticSession

FIXTURE = Path(__file__).parent / "fixtures" / "matching_benchmark.json"


def _cases():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


def _scores():
    return {case["id"]: analysis.match_resume_to_jd(BACKEND_RESUME, case["jd"])["score"] for case in _cases()}


def test_fixture_ranking_is_stable_and_bands_are_ordered():
    first = _scores()
    second = _scores()
    assert first == second
    same = [first[case["id"]] for case in _cases() if case["band"] == "same"]
    adjacent = [first[case["id"]] for case in _cases() if case["band"] == "adjacent"]
    unrelated = [first[case["id"]] for case in _cases() if case["band"] == "unrelated"]
    assert min(same) > max(adjacent)
    assert min(adjacent) > max(unrelated)
    assert all(0 <= score <= 100 for score in first.values())


def test_scores_can_be_ranked_and_include_semantic_provenance():
    results = [(case["id"], analysis.match_resume_to_jd(BACKEND_RESUME, case["jd"])) for case in _cases()]
    ranked = sorted(results, key=lambda item: item[1]["score"], reverse=True)
    assert {item[0] for item in ranked[:1]} == {"backend-core"}
    details = ranked[0][1]["semantic_details"]
    assert details["semantic_mode"] == "tfidf"
    assert details["fallback"] is False
    assert details["resume_chunks"] >= 1 and details["jd_chunks"] >= 1


def test_embedding_failure_returns_exact_offline_scores_for_all_cases(monkeypatch):
    offline = _scores()
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "benchmark-embed",
        "base_url": "https://benchmark.test/v1",
        "api_key": "sk-benchmark",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    session = SemanticSession()
    with patch("urllib.request.urlopen", side_effect=TimeoutError("benchmark unavailable")) as urlopen:
        remote_failed = {
            case["id"]: analysis.match_resume_to_jd(BACKEND_RESUME, case["jd"], semantic_session=session)[
                "score"
            ]
            for case in _cases()
        }
    assert remote_failed == offline
    assert urlopen.call_count == 1


def test_empty_duplicate_and_english_text_are_bounded_and_deterministic():
    for jd in ("", "   ", "Python", "Python Python Python", "Senior backend engineer with Java, Go, Redis, Kafka and MySQL."):
        first = analysis.match_resume_to_jd(BACKEND_RESUME, jd)
        second = analysis.match_resume_to_jd(BACKEND_RESUME, jd)
        assert first["score"] == second["score"]
        assert 0 <= first["score"] <= 100


def test_time_budget_guards_remote_calls(monkeypatch):
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "budget-test",
        "base_url": "https://budget.test/v1",
        "api_key": "sk-budget",
        "budget_seconds": 5,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    session = SemanticSession()
    session.started -= 10
    with patch("urllib.request.urlopen") as urlopen:
        score, details = session.similarity("Python 后端", "Python 后端")
    urlopen.assert_not_called()
    assert details["fallback"] is True
    assert "预算" in details["fallback_reason"]
    assert 0 <= score <= 100


def test_rank_route_returns_offline_metadata(monkeypatch):
    import asyncio

    jobs = [
        {
            "id": index,
            "company": "测试公司",
            "title": f"岗位 {index}",
            "city": "杭州",
            "salary": "",
            "url": "",
            "source": "manual",
            "raw_text": case["jd"],
        }
        for index, case in enumerate(_cases(), 1)
    ]
    monkeypatch.setattr("app.services.matching.list_jobs", lambda **_: jobs)
    response = asyncio.run(
        api_router.rank_jobs(api_router.RankJobsRequest(profile=BACKEND_RESUME, limit=10))
    )
    assert response["ok"] is True
    assert response["data"]["semantic_mode"] == "tfidf"
    assert len(response["data"]["items"]) == len(jobs)
    assert all(item["semantic_details"]["semantic_mode"] == "tfidf" for item in response["data"]["items"])


def test_remote_calls_are_bounded_by_chunk_limit(monkeypatch):
    cfg = config.load_config()
    cfg["embedding"] = {
        "mode": "api",
        "model": "chunk-test",
        "base_url": "https://chunk.test/v1",
        "api_key": "sk-chunk",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"data": [{"embedding": [1.0, 2.0, 3.0]}]}).encode()

    long_resume = "熟悉 Python 后端开发。" * 2000
    with patch("urllib.request.urlopen", return_value=FakeResponse()) as urlopen:
        _, details = SemanticSession().similarity(long_resume, "Python 后端工程师")
    assert urlopen.call_count <= 12
    assert details["remote_calls"] <= 12
    assert details["semantic_mode"] == "embedding"

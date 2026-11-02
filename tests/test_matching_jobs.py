"""4.2 岗位 upsert 去重 / 4.3 匹配打分与排序。"""
from __future__ import annotations

import pytest

from app import db
from app.analysis import match_resume_to_jd
from app.seed import BACKEND_RESUME
from app.services import matching

BACKEND_JD = (
    "岗位职责：负责订单与支付核心链路的后端研发，参与高并发系统设计。"
    "任职要求：精通 Java 或 Go，熟悉 MySQL、Redis、Kafka，有分库分表与微服务治理经验优先。"
)
PRODUCT_JD = (
    "岗位职责：负责供应链 B 端产品的需求分析与 PRD 撰写，推进跨部门协作。"
    "任职要求：3 年以上产品经验，熟悉 SQL 与数据看板，逻辑清晰。"
)


def _count_company_jobs(company: str) -> int:
    row = db.query_one("SELECT COUNT(*) AS c FROM job_descriptions WHERE company = ?", (company,))
    return int(row["c"])


def test_upsert_job_creates_then_dedupes_same_fingerprint():
    raw = {"company": "pytest 公司甲", "title": "高级后端工程师", "city": "杭州", "raw_text": BACKEND_JD}
    job1 = matching.upsert_job(raw)
    assert job1["deduped"] is False
    assert job1["id"] > 0
    assert job1["keywords"]  # 正文关键词被抽取出来

    job2 = matching.upsert_job({**raw, "raw_text": BACKEND_JD + "\n补充：有团队管理经验优先"})
    assert job2["deduped"] is True
    assert job2["id"] == job1["id"]
    assert _count_company_jobs("pytest 公司甲") == 1  # 同指纹不新增
    assert "团队管理" in job2["raw_text"]  # 正文被更新


def test_upsert_empty_payload_keeps_text_and_pins_keyword_behavior():
    """同指纹空 payload（无 raw_text）再导入：正文与 keywords 都保留。

    keywords 由 raw_text 派生，空 payload 派生出空列表；当前实现用
    INSERT ... ON CONFLICT DO UPDATE 且对空 keywords（'' / '[]'）保留旧值，
    满足「keywords 不被空 payload 清空」的要求。本用例把该行为钉住。
    """
    raw = {"company": "pytest 公司乙", "title": "后端工程师", "city": "上海", "raw_text": BACKEND_JD}
    job1 = matching.upsert_job(raw)
    job2 = matching.upsert_job({"company": "pytest 公司乙", "title": "后端工程师", "city": "上海"})
    assert job2["deduped"] is True
    assert job2["id"] == job1["id"]
    assert job2["raw_text"] == BACKEND_JD  # 正文不被空 payload 清空
    assert job2["keywords"] == job1["keywords"]  # keywords 不被空 payload 清空
    assert _count_company_jobs("pytest 公司乙") == 1


def test_upsert_job_requires_company_or_title():
    with pytest.raises(ValueError):
        matching.upsert_job({"raw_text": "只有正文没有公司与岗位"})


def test_bulk_import_mixed_create_and_update():
    existing = matching.upsert_job({"company": "pytest 公司丙", "title": "后端", "raw_text": BACKEND_JD})
    report = matching.bulk_import(
        [
            {"company": "pytest 公司丙", "title": "后端", "raw_text": BACKEND_JD + " 更新"},
            {"company": "pytest 公司丁", "title": "产品经理", "raw_text": PRODUCT_JD},
        ],
        adapter="json",
    )
    assert report["created"] == 1
    assert report["updated"] == 1
    assert report["errors"] == []
    assert matching.get_job(existing["id"])["raw_text"].endswith("更新")


def test_match_score_range_breakdown_and_advice():
    result = match_resume_to_jd(BACKEND_RESUME, BACKEND_JD)
    assert 0 <= result["score"] <= 100
    assert result["verdict"]
    assert set(result["breakdown"]) == {
        "keyword_coverage",
        "skill_coverage",
        "semantic_similarity",
        "quantification",
    }
    assert len(result["advice"]) >= 1


def test_backend_resume_scores_higher_on_backend_jd_than_product_jd():
    backend = match_resume_to_jd(BACKEND_RESUME, BACKEND_JD)["score"]
    product = match_resume_to_jd(BACKEND_RESUME, PRODUCT_JD)["score"]
    assert 0 <= product <= 100
    assert backend > product


def test_rank_jobs_for_resume_sorted_desc():
    matching.upsert_job({"company": "pytest 公司戊", "title": "后端", "raw_text": BACKEND_JD})
    matching.upsert_job({"company": "pytest 公司己", "title": "产品", "raw_text": PRODUCT_JD})
    ranked = matching.rank_jobs_for_resume(BACKEND_RESUME, limit=50)
    assert ranked["total"] >= 2
    scores = [item["score"] for item in ranked["items"]]
    assert scores
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 100 for s in scores)

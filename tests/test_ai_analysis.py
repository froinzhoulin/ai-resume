"""AI 简历分析（app/services/ai_analysis.py）的规则兜底与降级路径测试。

不依赖真实 LLM：只验证「未配置 → 规则版」「LLM 失败 → 降级」两条路径的结构完整性。
"""
from __future__ import annotations

from app import llm as llm_mod
from app.schemas import empty_profile, normalize_profile
from app.services import ai_analysis

JD = (
    "岗位职责：负责交易核心链路高并发设计。任职要求：精通 Java、Spring Boot、MySQL，"
    "熟悉 Redis、Kafka、Docker、Kubernetes，有分库分表与全链路压测经验。"
)


def _profile() -> dict:
    p = empty_profile()
    p["basics"]["name"] = "测试候选人"
    p["summary"] = "5 年后端开发，专注高并发与分布式系统"
    p["experiences"] = [
        {
            "company": "某电商公司",
            "title": "高级后端工程师",
            "period": "2022.03 - 2024.05",
            "bullets": [
                "主导分库分表改造，QPS 从 800 提升到 6000",
                "负责交易链路压测，P99 从 120ms 降到 45ms",
            ],
        }
    ]
    p["skills"] = [{"group": "后端", "items": ["Java", "Spring Boot", "MySQL", "Redis", "Kafka"]}]
    return normalize_profile(p)


def test_rule_report_structure(monkeypatch):
    """未配置 LLM 时返回规则版，字段结构与分数都齐全。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)
    result = ai_analysis.analyze_for_job(_profile(), JD, use_llm=True, job_title="后端工程师")

    assert result["source"] == "rule"
    assert isinstance(result["score"], float) and 0 <= result["score"] <= 100
    assert result["verdict"]
    assert set(result["breakdown"]) >= {"keyword_coverage", "skill_coverage", "semantic_similarity", "quantification"}
    assert result["summary"]
    assert isinstance(result["strengths"], list) and result["strengths"]
    assert isinstance(result["gaps"], list) and result["gaps"]
    assert isinstance(result["priority_actions"], list) and result["priority_actions"]
    assert isinstance(result["interview_questions"], list)
    # 未配置 LLM 时应提示降级原因
    assert any("未配置 LLM" in w for w in result["warnings"])


def test_rule_report_no_jd():
    """没有 JD 时不臆造匹配分，但报告结构仍完整。"""
    result = ai_analysis.analyze_for_job(_profile(), "", use_llm=False)
    assert result["source"] == "rule"
    assert result["score"] == 0.0
    assert result["summary"]
    assert isinstance(result["gaps"], list)


def test_llm_failure_falls_back(monkeypatch):
    """LLM 配置了但调用失败：降级为规则版并记录 warning，不抛异常。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def boom(*args, **kwargs):
        raise llm_mod.LLMError("模拟超时")

    monkeypatch.setattr(llm_mod, "chat_json", boom)
    result = ai_analysis.analyze_for_job(_profile(), JD, use_llm=True)
    assert result["source"] == "rule"
    assert any("LLM 分析失败" in w for w in result["warnings"])
    assert result["score"] > 0


def test_llm_success_merges(monkeypatch):
    """LLM 成功时用其文本字段覆盖规则版，分数仍取确定性值。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def fake_chat_json(messages, **kwargs):
        return {
            "summary": "LLM 总评",
            "strengths": [{"point": "LLM 优势", "evidence": "依据 A"}],
            "gaps": [{"point": "LLM 差距", "level": "high", "suggestion": "LLM 建议"}],
            "priority_actions": [{"action": "LLM 行动", "why": "原因", "impact": "high"}],
            "interview_questions": ["LLM 问题"],
        }

    monkeypatch.setattr(llm_mod, "chat_json", fake_chat_json)
    result = ai_analysis.analyze_for_job(_profile(), JD, use_llm=True)
    assert result["source"] == "llm"
    assert result["summary"] == "LLM 总评"
    assert result["strengths"][0]["point"] == "LLM 优势"
    assert result["interview_questions"] == ["LLM 问题"]
    # 分数仍是规则算出的确定性值
    from app.analysis import match_resume_to_jd

    expected = match_resume_to_jd(_profile(), JD)["score"]
    assert result["score"] == expected


def test_llm_bad_shape_keeps_rule_fields(monkeypatch):
    """LLM 返回结构不对时只用合法字段，其余保留规则版。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm_mod,
        "chat_json",
        lambda messages, **kwargs: {"summary": 123, "strengths": "not-a-list", "gaps": []},
    )
    result = ai_analysis.analyze_for_job(_profile(), JD, use_llm=True)
    assert result["source"] == "llm"
    # 非法字段被丢弃，规则版内容保留
    assert isinstance(result["summary"], str) and result["summary"]
    assert isinstance(result["strengths"], list) and result["strengths"]


def test_empty_profile_does_not_crash():
    """空简历也不能崩：给出可读的规则版报告。"""
    result = ai_analysis.analyze_for_job(empty_profile(), JD, use_llm=False)
    assert result["summary"]
    assert isinstance(result["gaps"], list)

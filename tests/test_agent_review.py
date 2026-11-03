"""AI 智能体分析（app/services/agent_review.py）测试。

覆盖：规则版点评结构、LLM 版归一、失败降级、会话创建。
"""
from __future__ import annotations

import pytest

from app import llm as llm_mod
from app.schemas import empty_profile, normalize_profile
from app.services import agent_review


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)


def _profile():
    p = empty_profile()
    p["basics"]["name"] = "智能体测试"
    p["basics"]["phone"] = "13800001111"
    p["summary"] = "5 年后端开发经验"
    p["experiences"] = [
        {
            "company": "某公司",
            "title": "后端工程师",
            "period": "2022-2024",
            "bullets": [
                "负责支付对账系统设计",
                "主导分库分表改造，QPS 从 800 提升到 6000",
            ],
        }
    ]
    p["education"] = [{"school": "浙江大学", "major": "计算机", "degree": "本科", "period": "2015-2019"}]
    p["skills"] = [{"group": "后端", "items": ["Java", "MySQL"]}]
    return normalize_profile(p)


def test_rule_review_structure():
    """没有 LLM 时也要给出完整可用的点评结构。"""
    r = agent_review.review(_profile(), use_llm=True)
    assert r["source"] == "rule"
    assert isinstance(r["score"], int)
    assert 0 <= r["score"] <= 100
    for key in ("verdict", "impression", "strengths", "issues", "suggestions", "match_ready"):
        assert key in r, f"缺少 {key}"
    assert isinstance(r["strengths"], list) and r["strengths"]
    assert isinstance(r["issues"], list) and r["issues"]
    assert isinstance(r["suggestions"], list) and r["suggestions"]
    # 降级必须有提示
    assert any("未配置 LLM" in w for w in r["warnings"])


def test_rule_review_issue_has_actionable_fields():
    """每条问题都要有「为什么」和「怎么改」，不能只丢一句结论。"""
    r = agent_review.review(_profile(), use_llm=False)
    for issue in r["issues"]:
        assert issue.get("point")
        assert issue.get("severity") in ("high", "medium", "low")
        assert issue.get("why")
        assert issue.get("fix")


def test_review_with_empty_profile():
    """空简历不能崩。"""
    r = agent_review.review(empty_profile(), use_llm=False)
    assert isinstance(r["score"], int)
    assert r["issues"]


def test_llm_review_merges(monkeypatch):
    """LLM 成功时用其内容，并标注来源。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm_mod,
        "chat_json",
        lambda messages, **kw: {
            "score": 82,
            "verdict": "LLM 结论",
            "impression": "LLM 印象",
            "strengths": [{"point": "LLM 亮点", "evidence": "依据"}],
            "issues": [{"point": "LLM 问题", "severity": "high", "why": "原因", "fix": "改法"}],
            "suggestions": [{"action": "LLM 动作", "impact": "high"}],
            "match_ready": "适合后端岗位",
        },
    )
    r = agent_review.review(_profile(), use_llm=True)
    assert r["source"] == "llm"
    assert r["score"] == 82
    assert r["verdict"] == "LLM 结论"


def test_llm_failure_falls_back(monkeypatch):
    """LLM 失败要降级并说明原因。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)

    def boom(*a, **k):
        raise llm_mod.LLMError("模拟超时")

    monkeypatch.setattr(llm_mod, "chat_json", boom)
    r = agent_review.review(_profile(), use_llm=True)
    assert r["source"] == "rule"
    assert any("LLM 点评失败" in w for w in r["warnings"])


def test_llm_returns_list_is_normalized(monkeypatch):
    """少数模型返回数组，取第一个像报告的对象。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm_mod,
        "chat_json",
        lambda messages, **kw: [{"score": 70, "verdict": "数组里的报告", "issues": []}],
    )
    r = agent_review.review(_profile(), use_llm=True)
    assert r["source"] == "llm"
    assert r["verdict"] == "数组里的报告"


def test_open_session_creates_chat_session():
    """能开一个后续可对话的智能体会话。"""
    s = agent_review.open_session(_profile(), resume_id=None, version_id=None, title="测试会话")
    assert s["id"]
    from app.services import ai_chat

    loaded = ai_chat.get_session(s["id"])
    assert loaded["id"] == s["id"]
    ai_chat.delete_session(s["id"])


def test_quick_start_returns_session_id():
    """上传即分析：一次性拿到点评 + 会话 id。"""
    r = agent_review.quick_start(_profile(), use_llm=False, title="快速开始")
    assert r["session_id"]
    assert r["source"] == "rule"
    from app.services import ai_chat

    ai_chat.delete_session(r["session_id"])

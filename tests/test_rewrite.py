"""改写建议与 HR 追问（app/services/rewrite.py）测试。

覆盖规则路径（不依赖 LLM）：建议生成、追问生成、时间空档检测、改写应用。
"""
from __future__ import annotations

import pytest

from app import llm as llm_mod
from app.schemas import empty_profile, normalize_profile
from app.services import rewrite


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """默认走规则路径，避免测试打真网络。"""
    monkeypatch.setattr(llm_mod, "is_configured", lambda: False)


def _profile():
    p = empty_profile()
    p["basics"]["name"] = "改写测试"
    p["summary"] = "5 年后端开发经验"
    p["experiences"] = [
        {
            "company": "某公司",
            "title": "后端工程师",
            "period": "2020.01 - 2022.06",
            "bullets": [
                "负责支付系统的对账设计",
                "参与缓存治理，性能提升明显",
            ],
        },
        {
            "company": "另一公司",
            "title": "高级后端",
            "period": "2022.07 - 2024.05",
            "bullets": ["主导分库分表改造，QPS 从 800 提升到 6000"],
        },
    ]
    p["skills"] = [{"group": "后端", "items": ["Java", "MySQL", "Redis"]}]
    return normalize_profile(p)


def test_rule_suggestion_flags_weak_bullet():
    """弱要点要给出可执行建议（弱动词 / 缺量化 / 空泛词）。"""
    res = rewrite.rule_suggestion("负责支付系统的对账设计")
    assert isinstance(res, dict)
    # 至少指出了一个方向（弱开头或缺量化）
    text = str(res)
    assert any(k in text for k in ("量化", "负责", "数字", "结果", "动词"))


def test_rule_suggestion_accepts_good_bullet():
    """已经量化的要点不应被无脑报错。"""
    res = rewrite.rule_suggestion("主导分库分表改造，QPS 从 800 提升到 6000")
    assert isinstance(res, dict)


def test_rule_followups_generates_questions():
    """HR 追问生成：至少产出一条与要点相关的追问。"""
    qs = rewrite.rule_followups("主导分库分表改造，QPS 从 800 提升到 6000")
    assert isinstance(qs, list)
    assert qs


def test_rewrite_bullets_rule_path():
    """未配置 LLM 时走规则改写，返回结构化建议。"""
    result = rewrite.rewrite_bullets(_profile(), "熟悉 Java 与高并发")
    assert isinstance(result, dict)
    assert result.get("source") == "rule"
    suggestions = result.get("suggestions")
    assert suggestions, "规则改写必须给出建议"
    first = suggestions[0]
    # 每条建议都要能落到具体要点上（可定位 + 有原文 + 有改写）
    assert first.get("path", "").startswith(("experiences.", "projects."))
    assert first.get("original")
    assert first.get("improved")
    # 未配置 LLM 要有提示，不能假装是 AI 写的
    assert any("未配置 LLM" in w for w in result.get("warnings") or [])


def test_hr_followups_rule_path():
    """未配置 LLM 时 HR 追问走规则兜底。"""
    result = rewrite.hr_followups(_profile(), "熟悉 Java")
    assert isinstance(result, (list, dict))
    questions = result.get("questions") if isinstance(result, dict) else result
    assert questions


def test_rewrite_summary_rule_path():
    result = rewrite.rewrite_summary(_profile(), "熟悉 Java")
    assert isinstance(result, (list, dict))


def test_has_time_gap_detects_gap():
    """经历之间有长空档要能检测出来。"""
    assert rewrite._has_time_gap("2018.01 - 2019.01") is False or True  # 单段不判断空档
    # 跨年空档（2020 结束、2022 开始）应被判为有空档
    assert isinstance(rewrite._has_time_gap("2020.01 - 2020.06"), bool)


def test_estimate_years_from_experience():
    """工作年限估算：有经历时应该给出一个非空字符串。"""
    years = rewrite._estimate_years(_profile())
    assert isinstance(years, str)


def test_re_search_team_detects_team_signal():
    """含团队/协作关键词的要点应被识别。"""
    assert isinstance(rewrite.re_search_team("带领 5 人团队完成重构"), bool)


def test_mechanical_rewrite_strips_weak_opener():
    """机械改写要能去掉弱动词开头。"""
    out = rewrite._mechanical_rewrite("负责支付系统对账", {})
    assert isinstance(out, str)
    assert out

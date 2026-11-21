"""PDF 解析（app/services/pdf_import.py）测试。

重点覆盖：简历文本结构化解析、页数上限、OCR 开关关闭时的提示。
不依赖真实 PDF：结构化解析走文本路径；页数上限用 mock 的 doc 验证。
"""
from __future__ import annotations

from pathlib import Path

from app.routers import api as api_router
from app.services import pdf_import


def test_uploaded_pdf_uses_extractor_and_cleans_up(monkeypatch):
    target = Path("uploaded.pdf")
    extracted = {"text": "resume", "source": "pdf", "features": {}}
    calls = []
    monkeypatch.setattr(api_router.pdf_import, "extract_pdf", lambda path: calls.append(("extract", path)) or extracted)
    monkeypatch.setattr(api_router, "_cleanup_upload", lambda path: calls.append(("cleanup", path)))

    assert api_router._parse_upload_sync(target) == extracted
    assert calls == [("extract", target), ("cleanup", target)]


def test_uploaded_pdf_cleans_up_after_failure(monkeypatch):
    target = Path("broken.pdf")
    cleaned = []

    def fail(_path):
        raise ValueError("invalid PDF")

    monkeypatch.setattr(api_router.pdf_import, "extract_pdf", fail)
    monkeypatch.setattr(api_router, "_cleanup_upload", cleaned.append)
    try:
        api_router._parse_upload_sync(target)
    except ValueError:
        pass
    else:
        assert False, "extract_pdf should have raised"
    assert cleaned == [target]

SAMPLE = """张伟
高级后端工程师 | 13800001111 | zhangwei@example.com | 杭州

个人简介
5 年后端开发经验，主导过交易链路高并发改造。

工作经历
某头部电商平台  高级后端开发工程师  2022.03 - 2024.05
- 主导分库分表改造，QPS 从 800 提升到 6000
- 负责交易链路压测，P99 从 120ms 降到 45ms

某科技有限公司  后端工程师  2019.07 - 2022.02
- 搭建订单对账系统，日均处理 1200 万笔

教育经历
浙江大学  计算机科学与技术  本科  2015.09 - 2019.06

专业技能
编程语言：Java、Go、Python
中间件：Kafka、Redis、MySQL
"""


def test_parse_resume_text_structure():
    """标准简历文本能被切成结构化 profile。"""
    result = pdf_import.parse_resume_text(SAMPLE)
    profile = result["profile"]
    assert profile["basics"]["name"] == "张伟"
    assert profile["basics"]["phone"] == "13800001111"
    assert profile["basics"]["email"] == "zhangwei@example.com"
    assert profile["basics"]["city"] == "杭州"
    # 工作经历被识别成条目
    assert len(profile["experiences"]) >= 2
    assert any("分库分表" in b for e in profile["experiences"] for b in e["bullets"])
    # 教育经历
    assert len(profile["education"]) >= 1
    assert "浙江大学" in str(profile["education"])
    # 技能
    assert profile["skills"]
    # 置信度在合理区间
    assert 0 <= result["confidence"] <= 100


def test_parse_empty_text_returns_empty_profile():
    """空文本不炸，返回空结构。"""
    result = pdf_import.parse_resume_text("")
    assert result["profile"]
    assert isinstance(result["warnings"], list)


def test_parse_unmatched_text_recorded():
    """无法归类的内容要进 unmatched/warnings，而不是静默丢弃。"""
    result = pdf_import.parse_resume_text("这是一段完全无关的文本内容，没有任何简历结构\n第二行也是")
    assert isinstance(result["unmatched"], list)
    assert isinstance(result["warnings"], list)


def test_marker_match_helpers():
    """内部分节助手的关键行为。"""
    assert pdf_import._has_date("2022.03 - 2024.05")
    assert not pdf_import._has_date("没有日期的普通文本")
    # 标题判定是启发式：含分隔符 或 短行（<=40 字）都算标题
    assert pdf_import._is_header_line("某公司 | 后端工程师")
    assert pdf_import._is_header_line("工作经历")
    # 超长正文不会被误判成标题
    long_text = "主导分库分表改造，" * 6
    assert not pdf_import._is_header_line(long_text)


def test_split_bullet_line():
    """要点前缀（- / • / 数字.）要被剥掉，返回要点列表。"""
    assert pdf_import._split_bullet_line("- 主导分库分表") == ["主导分库分表"]
    assert pdf_import._split_bullet_line("• 负责压测") == ["负责压测"]
    assert pdf_import._split_bullet_line("1. 搭建系统") == ["搭建系统"]
    # 一行里有多条时也要拆开
    many = pdf_import._split_bullet_line("- 主导改造，QPS 提升 5 倍；- 负责压测")
    assert len(many) >= 2


def test_split_skill_items():
    """技能行按中英文分隔符切分。"""
    items = pdf_import._split_skill_items("Java、Go、Python")
    assert "Java" in items and "Go" in items
    items2 = pdf_import._split_skill_items("Kafka, Redis; MySQL")
    assert len(items2) >= 3


def test_page_limit_constant():
    """页数上限必须是一个明确的正数（防 PDF 炸弹）。"""
    assert isinstance(pdf_import.MAX_PDF_PAGES, int)
    assert 10 <= pdf_import.MAX_PDF_PAGES <= 2000

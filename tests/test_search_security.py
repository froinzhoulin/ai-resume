"""3.5 全文检索 + 搜索摘要 XSS 防护。"""
from __future__ import annotations

import uuid

from app.seed import BACKEND_RESUME
from app.services import repository

UNIQUE = "pytest分库分表探针词"


def test_search_hits_created_resume():
    resume = repository.create_resume(f"pytest-{UNIQUE}", BACKEND_RESUME)
    hits = repository.search(UNIQUE)
    assert hits["total"] >= 1
    ids = [item["ref_id"] for item in hits["items"] if item["entity"] == "resume"]
    assert resume["id"] in ids


def test_search_no_result_is_safe():
    # 随机 hex 串确保库里任何词都命中不了（含 OR 兜底）
    miss = repository.search(uuid.uuid4().hex)
    assert miss["total"] == 0
    assert miss["items"] == []


def test_search_empty_query_short_circuits():
    empty = repository.search("   ")
    assert empty["total"] == 0


def test_snippet_escapes_script_and_keeps_mark():
    payload = "<script>alert(1)</script>"
    snip = repository._snippet(f"前缀 {payload} 命中词", ["命中词"])
    assert "<script>" not in snip
    assert "&lt;script&gt;" in snip
    assert "<mark>" in snip and "</mark>" in snip


def test_snippet_escapes_img_onerror():
    snip = repository._snippet("<img src=x onerror=alert(1)> 关键词", ["关键词"])
    assert "<img" not in snip


def test_snippet_case_insensitive_highlight_and_escape_without_match():
    assert "<mark>" in repository._snippet("Token token", ["TOKEN"])
    assert "&lt;script&gt;" in repository._snippet("<script>x</script>", ["zzz"])

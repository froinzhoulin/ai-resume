"""1.1 结构归一化：normalize_profile 幂等性与健壮性。"""
from __future__ import annotations

import copy
import json

from app.schemas import normalize_profile, profile_stats, profile_to_text
from app.seed import BACKEND_RESUME


def test_normalize_is_idempotent_on_seed_resume():
    once = normalize_profile(BACKEND_RESUME)
    twice = normalize_profile(copy.deepcopy(once))
    assert once == twice


def test_normalize_is_idempotent_across_three_passes():
    p1 = normalize_profile(BACKEND_RESUME)
    p2 = normalize_profile(p1)
    p3 = normalize_profile(p2)
    assert p1 == p2 == p3


def test_normalize_accepts_json_string_input():
    raw = json.dumps(BACKEND_RESUME, ensure_ascii=False)
    assert normalize_profile(raw) == normalize_profile(BACKEND_RESUME)


def test_normalize_garbage_input_never_raises():
    for bad in (None, 42, ["x"], "{not-json", "plain text", {}):
        prof = normalize_profile(bad)
        assert prof["basics"]["name"] == ""
        assert prof["experiences"] == []


def test_normalize_flat_input_and_period_merge():
    prof = normalize_profile(
        {
            "name": "王小明",
            "email": "a@b.c",
            "experiences": [
                {"company": "甲公司", "title": "工程师", "start": "2021.01", "end": "2023.05", "bullets": ["干了活"]}
            ],
        }
    )
    assert prof["basics"]["name"] == "王小明"
    assert prof["basics"]["email"] == "a@b.c"
    assert prof["experiences"][0]["period"] == "2021.01 - 2023.05"
    assert prof["experiences"][0]["bullets"] == ["干了活"]


def test_profile_to_text_and_stats():
    prof = normalize_profile(BACKEND_RESUME)
    text = profile_to_text(prof)
    assert "张伟" in text
    assert "分库分表" in text
    stats = profile_stats(prof)
    assert stats["completeness"] == 100.0  # seed 简历 8 项指标全填
    assert stats["bullet_count"] >= 5

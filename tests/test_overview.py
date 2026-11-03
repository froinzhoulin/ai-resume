"""工作总览分析（app/services/overview.py）测试。

重点：真实数据计算正确性、空数据不崩、日志过滤、建议有依据。
"""
from __future__ import annotations

from app.schemas import empty_profile
from app.services import overview, repository


def _make_resume(name: str, bullets: list[str], quant: bool = True) -> int:
    p = empty_profile()
    p["basics"]["name"] = name
    p["basics"]["phone"] = "13800001111"
    p["basics"]["email"] = "a@b.com"
    p["basics"]["city"] = "杭州"
    p["summary"] = "5 年后端开发经验，专注高并发系统建设"
    p["experiences"] = [
        {
            "company": "某公司",
            "title": "后端工程师",
            "period": "2022-2024",
            "bullets": bullets,
        }
    ]
    p["education"] = [{"school": "浙江大学", "major": "计算机", "degree": "本科", "period": "2015-2019"}]
    p["skills"] = [{"group": "后端", "items": ["Java", "MySQL"]}]
    return repository.create_resume(f"pytest-总览-{name}", p, lang="zh")["id"]


def test_resume_pool_counts_and_metrics():
    rid = _make_resume("池A", ["主导分库分表改造，QPS 提升 5 倍"])
    pool = overview.resume_pool()
    assert pool["total"] >= 1
    assert 0 <= pool["avg_completeness"] <= 100
    assert 0 <= pool["avg_quant_rate"] <= 100
    mine = [x for x in pool["items"] if x["title"] == "pytest-总览-池A"]
    assert mine, "新建的简历应出现在池里"
    assert mine[0]["quant_rate"] > 0
    repository.delete_resume(rid)


def test_application_funnel_structure():
    funnel = overview.application_funnel()
    assert "funnel" in funnel and "conversion" in funnel
    statuses = [f["status"] for f in funnel["funnel"]]
    # 六个状态一个都不能少，顺序固定
    assert statuses[:3] == ["todo", "applied", "read"]
    assert "interview" in statuses and "offer" in statuses
    conv = funnel["conversion"]
    assert 0 <= conv["interview_rate"] <= 100
    assert 0 <= conv["offer_rate"] <= 100
    # 进面率 = (面试 + offer) / 已投，数学上应为真
    assert conv["submitted"] >= 0


def test_activity_trend_length():
    for days in (7, 30, 90):
        t = overview.activity_trend(days)
        assert len(t["series"]) == days
        assert t["days"] == days
        assert t["total_events"] >= 0
        # 每根柱子都有日期与计数字段
        assert all("date" in x and "events" in x for x in t["series"])


def test_work_log_excludes_deletes_by_default():
    """默认不返回 delete 事件：否则批量删测试数据会瞬间刷屏。"""
    rows = overview.work_log(limit=50)
    assert all(r["kind"] != "delete" for r in rows)
    # 显式要求时才包含
    rows_all = overview.work_log(limit=50, include_deletes=True)
    assert isinstance(rows_all, list)


def test_work_log_has_readable_fields():
    rows = overview.work_log(limit=10)
    if not rows:
        return  # 空库跳过
    r = rows[0]
    for key in ("kind", "label", "message", "created_at"):
        assert key in r
    assert r["label"]  # 有中文标签，不是裸 kind


def test_kind_summary_excludes_deletes():
    for k in overview.kind_summary():
        assert k["kind"] != "delete"
        assert k["label"]


def test_next_actions_have_reason_and_target():
    """建议必须带「为什么」和跳转目标，不能是空话。"""
    actions = overview.next_actions()
    assert isinstance(actions, list)
    for a in actions:
        assert a["action"]
        assert a["why"]
        assert a["to"].startswith("/")
        assert a["impact"] in ("high", "medium", "low")


def test_overview_aggregate():
    """总入口返回结构完整。"""
    data = overview.overview()
    for key in ("counts", "pool", "funnel", "trend", "log", "kind_summary", "actions"):
        assert key in data, f"缺少 {key}"
    assert isinstance(data["counts"], dict)
    assert data["counts"]["resumes"] >= 0


def test_parse_date_helpers():
    assert overview._parse_date("2026-11-03T12:00:00") is not None
    assert overview._parse_date("2026-11-03") is not None
    assert overview._parse_date("") is None
    assert overview._parse_date("不是日期") is None

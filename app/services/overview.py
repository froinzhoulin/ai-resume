"""工作总览分析（模块 3.6+）：把散在各表里的数据聚合成一屏可读的「工作分析」。"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from .. import db
from ..analysis import _bullet_signals_aggregate
from ..schemas import normalize_profile, profile_stats
from . import repository


def _parse_date(value: str | None) -> datetime | None:
    """宽松解析各种时间字符串（ISO / YYYY-MM-DD / 带 T）。"""
    if not value:
        return None
    text = str(value).strip().replace("T", " ").replace("Z", "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[: len(text) if fmt.endswith("%f") else 19], fmt)
        except ValueError:
            continue
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[: len(fmt.replace("%f", "")) + 2], fmt)
        except ValueError:
            continue
    return None


def _days_since(value: str | None) -> int | None:
    dt = _parse_date(value)
    if dt is None:
        return None
    return max(0, (datetime.now() - dt).days)


# ------------------------------------------------------------------ 简历池分析


def resume_pool() -> dict[str, Any]:
    """简历池健康度：数量、完整度、量化率、更新时间分布。"""
    rows = db.query(
        "SELECT id, title, owner_name, lang, profile, tags, created_at, updated_at"
        " FROM resumes WHERE is_archived = 0 ORDER BY updated_at DESC"
    )
    items: list[dict[str, Any]] = []
    completeness_scores: list[float] = []
    quant_rates: list[float] = []
    stale_count = 0
    for row in rows:
        prof = normalize_profile(repository.jloads(row["profile"], {}))
        stats = profile_stats(prof)
        quant = _bullet_signals_aggregate(prof)
        completeness = float(stats.get("completeness") or 0)
        completeness_scores.append(completeness)
        quant_rates.append(float(quant.get("rate") or 0))
        idle = _days_since(row["updated_at"])
        if idle is not None and idle > 30:
            stale_count += 1
        items.append(
            {
                "id": int(row["id"]),
                "title": row["title"],
                "owner_name": row["owner_name"],
                "lang": row["lang"],
                "completeness": round(completeness, 1),
                "quant_rate": round(float(quant.get("rate") or 0), 1),
                "bullet_count": int(quant.get("total") or 0),
                "updated_at": row["updated_at"],
                "idle_days": idle,
                "tags": repository.jloads(row["tags"], []),
            }
        )
    n = len(items)
    archived_row = db.query_one("SELECT COUNT(*) c FROM resumes WHERE is_archived = 1")
    return {
        "total": n,
        "archived": int((archived_row or {"c": 0})["c"]),
        "avg_completeness": round(sum(completeness_scores) / n, 1) if n else 0,
        "avg_quant_rate": round(sum(quant_rates) / n, 1) if n else 0,
        "stale_count": stale_count,
        "items": items[:12],
    }


# ------------------------------------------------------------------ 投递漏斗


def application_funnel() -> dict[str, Any]:
    """Current status counts and all-time conversion from observed stage events."""
    from ..lexicon import STATUS_LABELS, STATUS_ORDER

    rows = db.query("SELECT id, status, applied_at FROM applications")
    counter: Counter[str] = Counter()
    for row in rows:
        counter[row["status"]] += 1
    total = sum(counter.values())

    funnel = [
        {
            "status": s,
            "label": STATUS_LABELS.get(s, s),
            "count": counter.get(s, 0),
            "rate": round(counter.get(s, 0) / total * 100, 1) if total else 0,
        }
        for s in STATUS_ORDER
    ]

    stages: dict[int, set[str]] = defaultdict(set)
    last_entry: dict[int, tuple[str, datetime]] = {}
    dwell_samples: dict[str, list[float]] = defaultdict(list)
    for event in db.query("""
        SELECT application_id, from_status, to_status, created_at FROM timeline_events
        WHERE application_id IS NOT NULL AND kind IN ('create', 'status')
        ORDER BY application_id, created_at, id
    """):
        app_id = event["application_id"]
        status = event["to_status"]
        if status not in STATUS_ORDER:
            continue
        stages[app_id].add(status)
        if event["from_status"] in STATUS_ORDER:
            stages[app_id].add(event["from_status"])
        at = _parse_date(event["created_at"])
        if at is None:
            continue
        previous = last_entry.get(app_id)
        if previous and previous[0] == status:
            continue
        if previous and previous[0] == event["from_status"] and at >= previous[1]:
            dwell_samples[previous[0]].append((at - previous[1]).total_seconds() / 86400)
        last_entry[app_id] = (status, at)

    for row in rows:
        stages[row["id"]].add(row["status"])
        if row["applied_at"]:
            stages[row["id"]].add("applied")
    submitted = sum(bool(stages[row["id"]] - {"todo"}) for row in rows)
    reached_interview = sum(bool(states & {"interview", "offer"}) for states in stages.values())
    offers = sum("offer" in states for states in stages.values())
    rejected = sum("rejected" in states for states in stages.values())
    conversion = {
        "submitted": submitted,
        "interview_rate": round(reached_interview / submitted * 100, 1) if submitted else 0,
        "offer_rate": round(offers / submitted * 100, 1) if submitted else 0,
        "reject_rate": round(rejected / submitted * 100, 1) if submitted else 0,
    }

    return {
        "total": total,
        "funnel": funnel,
        "conversion": conversion,
        "avg_dwell_days": {status: round(sum(samples) / len(samples), 1) for status, samples in dwell_samples.items()},
    }


# ------------------------------------------------------------------ 待办跟进与面试提醒


def upcoming_followups(limit: int = 8) -> list[dict[str, Any]]:
    """查询设置了跟进动作或跟进日期、且未淘汰的投递记录，按紧急程度排序。"""
    from ..lexicon import STATUS_LABELS

    rows = db.query(
        "SELECT id, company, role, status, city, next_action, next_action_at, updated_at"
        " FROM applications"
        " WHERE status != 'rejected' AND (next_action != '' OR (next_action_at IS NOT NULL AND next_action_at != ''))"
        " ORDER BY CASE WHEN next_action_at IS NULL OR next_action_at = '' THEN 1 ELSE 0 END ASC,"
        " next_action_at ASC, updated_at DESC LIMIT ?",
        (max(1, min(limit, 50)),),
    )
    today = datetime.now().date()
    items: list[dict[str, Any]] = []
    for row in rows:
        dt = _parse_date(row["next_action_at"])
        days_until = (dt.date() - today).days if dt else None
        urgency = "normal"
        if days_until is not None:
            if days_until < 0:
                urgency = "overdue"
            elif days_until <= 2:
                urgency = "soon"
        items.append(
            {
                "id": int(row["id"]),
                "company": row["company"] or "未命名公司",
                "role": row["role"] or "",
                "status": row["status"],
                "status_label": STATUS_LABELS.get(row["status"], row["status"]),
                "city": row["city"] or "",
                "next_action": row["next_action"] or "跟进投递进度",
                "next_action_at": row["next_action_at"] or "",
                "days_until": days_until,
                "urgency": urgency,
            }
        )
    return items


# ------------------------------------------------------------------ 趋势


def activity_trend(days: int = 30) -> dict[str, Any]:
    """近 N 天的活动趋势：每天的事件数、投递数、简历修改数。"""
    days = max(1, min(days, 180))
    start = (datetime.now() - timedelta(days=days - 1)).date()
    buckets: dict[str, dict[str, int]] = {}
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        buckets[d] = {"date": d, "events": 0, "applications": 0, "resume_edits": 0}

    for row in db.query("SELECT kind, created_at FROM timeline_events WHERE created_at >= ?", (start.isoformat(),)):
        day = str(row["created_at"] or "")[:10]
        if day not in buckets:
            continue
        buckets[day]["events"] += 1
        kind = row["kind"]
        if kind == "status":
            buckets[day]["applications"] += 1
        elif kind in ("rewrite", "ai_edit", "note", "create", "version"):
            buckets[day]["resume_edits"] += 1

    series = list(buckets.values())
    return {
        "days": days,
        "series": series,
        "total_events": sum(x["events"] for x in series),
        "active_days": sum(1 for x in series if x["events"] > 0),
    }


# ------------------------------------------------------------------ 工作日志


KIND_META = {
    "create": {"label": "新建", "type": "success", "icon": "DocumentAdd"},
    "version": {"label": "版本", "type": "info", "icon": "Files"},
    "rewrite": {"label": "改写", "type": "warning", "icon": "Edit"},
    "ai_edit": {"label": "AI 修改", "type": "warning", "icon": "MagicStick"},
    "ai_undo": {"label": "AI 回滚", "type": "info", "icon": "RefreshLeft"},
    "translate": {"label": "中英互译", "type": "primary", "icon": "Switch"},
    "interview": {"label": "模拟面试", "type": "success", "icon": "Microphone"},
    "status": {"label": "投递", "type": "primary", "icon": "Position"},
    "note": {"label": "备注", "type": "info", "icon": "ChatLineSquare"},
    "delete": {"label": "删除", "type": "danger", "icon": "Delete"},
    "export": {"label": "导出", "type": "info", "icon": "Download"},
    "import": {"label": "导入", "type": "info", "icon": "Upload"},
    "system": {"label": "系统", "type": "", "icon": "Setting"},
}


def work_log(limit: int = 30, *, include_deletes: bool = False) -> list[dict[str, Any]]:
    """工作日志：把 timeline_events 翻译成可读的操作记录（带分类与关联对象）。"""
    where = "" if include_deletes else "WHERE e.kind != 'delete'"
    rows = db.query(
        "SELECT e.*, r.title AS resume_title, a.company AS company, a.role AS role"
        " FROM timeline_events e"
        " LEFT JOIN resumes r ON r.id = e.resume_id"
        " LEFT JOIN applications a ON a.id = e.application_id"
        f" {where}"
        " ORDER BY e.id DESC LIMIT ?",
        (max(1, min(limit, 200)),),
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        kind = row["kind"] or "system"
        meta = KIND_META.get(kind, {"label": kind, "type": "", "icon": "InfoFilled"})
        out.append(
            {
                "id": int(row["id"]),
                "kind": kind,
                "label": meta["label"],
                "type": meta["type"],
                "icon": meta["icon"],
                "message": row["message"] or "",
                "resume_id": row["resume_id"],
                "resume_title": row["resume_title"],
                "application_id": row["application_id"],
                "company": row["company"],
                "role": row["role"],
                "created_at": row["created_at"],
            }
        )
    return out


def kind_summary() -> list[dict[str, Any]]:
    """日志类型分布：默认排除 delete。"""
    rows = db.query(
        "SELECT kind, COUNT(*) n FROM timeline_events WHERE kind != 'delete' GROUP BY kind ORDER BY n DESC"
    )
    out = []
    for row in rows:
        kind = row["kind"] or "system"
        meta = KIND_META.get(kind, {"label": kind, "type": ""})
        out.append({"kind": kind, "label": meta["label"], "type": meta["type"], "count": int(row["n"])})
    return out


# ------------------------------------------------------------------ 行动建议


def next_actions(
    *,
    pool: dict[str, Any] | None = None,
    funnel: dict[str, Any] | None = None,
    followups: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """基于真实数据推导「下一步该做什么」——支持复用外层已计算的统计避免重复查询。"""
    actions: list[dict[str, str]] = []

    if pool is None:
        pool = resume_pool()
    if funnel is None:
        funnel = application_funnel()
    if followups is None:
        followups = upcoming_followups(limit=5)

    urgent = [f for f in followups if f.get("urgency") in ("overdue", "soon")]
    if urgent:
        first = urgent[0]
        due_desc = "已逾期" if first["urgency"] == "overdue" else "近期到期"
        actions.append(
            {
                "action": f"跟进「{first['company']}」：{first['next_action']}",
                "why": f"共有 {len(urgent)} 条投递待办{due_desc}（{first['next_action_at'] or '待处理'}）",
                "to": f"/applications/{first['id']}",
                "impact": "high",
            }
        )

    if pool["total"] == 0:
        actions.append(
            {
                "action": "先建一份简历",
                "why": "简历库还是空的，后续分析与投递都需要它",
                "to": "/resumes",
                "impact": "high",
            }
        )
    else:
        if pool["avg_quant_rate"] < 60:
            actions.append(
                {
                    "action": "补充要点量化结果",
                    "why": f"简历平均量化率只有 {pool['avg_quant_rate']}%，HR 难判断贡献大小",
                    "to": "/analyze",
                    "impact": "high",
                }
            )
        if pool["stale_count"] > 0:
            actions.append(
                {
                    "action": f"更新 {pool['stale_count']} 份超过 30 天没动的简历",
                    "why": "长期未更新的简历容易与最新经历脱节",
                    "to": "/resumes",
                    "impact": "medium",
                }
            )

    conversion = funnel["conversion"]
    if funnel["total"] == 0:
        actions.append(
            {
                "action": "记录第一条投递",
                "why": "有投递数据后才能看到转化率与面试节奏",
                "to": "/board",
                "impact": "medium",
            }
        )
    elif conversion["submitted"] >= 5 and conversion["interview_rate"] < 20:
        actions.append(
            {
                "action": "针对性优化简历匹配度",
                "why": f"已投 {conversion['submitted']} 份但进面率仅 {conversion['interview_rate']}%，可能是简历与岗位匹配不足",
                "to": "/ai-analyze",
                "impact": "high",
            }
        )
    elif conversion["submitted"] and conversion["interview_rate"] >= 20:
        actions.append(
            {
                "action": "进行 AI 模拟面试演练",
                "why": f"进面率 {conversion['interview_rate']}% 表现良好，提前演练高频追问可提升通过率",
                "to": "/interview",
                "impact": "low",
            }
        )

    try:
        from .. import llm

        if not llm.is_configured():
            actions.append(
                {
                    "action": "接入大模型解锁 AI 分析",
                    "why": "当前只有规则引擎，接入后可获得更深入的岗位匹配分析与模拟面试",
                    "to": "/settings",
                    "impact": "low",
                }
            )
    except Exception:  # noqa: BLE001
        pass

    return actions[:5]


# ------------------------------------------------------------------ 汇总


def overview(days: int = 30, log_limit: int = 20) -> dict[str, Any]:
    """总览页数据总入口（单次快照读取，消除重复计算）。"""
    with db.read_snapshot():
        counts = {
            "resumes": int((db.query_one("SELECT COUNT(*) c FROM resumes WHERE is_archived = 0") or {"c": 0})["c"]),
            "versions": int((db.query_one("SELECT COUNT(*) c FROM versions") or {"c": 0})["c"]),
            "applications": int((db.query_one("SELECT COUNT(*) c FROM applications") or {"c": 0})["c"]),
            "jobs": int((db.query_one("SELECT COUNT(*) c FROM job_descriptions") or {"c": 0})["c"]),
            "timeline": int((db.query_one("SELECT COUNT(*) c FROM timeline_events") or {"c": 0})["c"]),
        }
        pool = resume_pool()
        funnel = application_funnel()
        followups = upcoming_followups(limit=8)
        trend = activity_trend(days)
        log = work_log(limit=log_limit)
        summary = kind_summary()
    actions = next_actions(pool=pool, funnel=funnel, followups=followups)
    return {
        "counts": counts,
        "pool": pool,
        "funnel": funnel,
        "followups": followups,
        "trend": trend,
        "log": log,
        "kind_summary": summary,
        "actions": actions,
    }

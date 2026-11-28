"""多版本简历结构化对比（模块级 Diff 与一键合并右侧数据）。"""
from __future__ import annotations

import difflib
from typing import Any

from ..schemas import normalize_profile, profile_stats

DIFF_SECTIONS: tuple[tuple[str, str], ...] = (
    ("basics", "基本信息"),
    ("summary", "个人简介"),
    ("experiences", "工作经历"),
    ("projects", "项目经历"),
    ("education", "教育背景"),
    ("skills", "专业技能"),
    ("certificates", "证书资质"),
    ("awards", "荣誉奖项"),
    ("languages", "语言能力"),
    ("custom", "自定义板块"),
)


def _section_lines(prof: dict[str, Any], key: str) -> list[str]:
    if key == "basics":
        b = prof.get("basics") or {}
        lines = []
        for field, label in (("name", "姓名"), ("headline", "求职意向"), ("phone", "电话"), ("email", "邮箱"), ("city", "城市")):
            if b.get(field):
                lines.append(f"{label}：{b[field]}")
        for link in b.get("links") or []:
            if link.get("url") or link.get("label"):
                lines.append(f"链接：{link.get('label') or ''} {link.get('url') or ''}".strip())
        for ex in b.get("extra") or []:
            lines.append(f"附加：{ex}")
        if b.get("photo"):
            lines.append("头像：[已设置]")
        return lines
    if key == "summary":
        s = (prof.get("summary") or "").strip()
        return [s] if s else []
    if key in ("experiences", "projects", "education"):
        out: list[str] = []
        for idx, it in enumerate(prof.get(key) or [], 1):
            head = " | ".join(
                x for x in (it.get("company"), it.get("title") or it.get("role"), it.get("degree"), it.get("period"), it.get("location")) if x
            )
            out.append(f"[{idx}] {head}")
            if it.get("summary"):
                out.append(f"  简介：{it['summary']}")
            for b in it.get("bullets") or []:
                out.append(f"  - {b}")
            if it.get("courses"):
                out.append(f"  课程：{'、'.join(it['courses'])}")
            if it.get("tags"):
                out.append(f"  技术栈：{'、'.join(it['tags'])}")
        return out
    if key == "skills":
        return [f"{g.get('group') or '技能'}：{'、'.join(g.get('items') or [])}" for g in (prof.get("skills") or [])]
    if key in ("certificates", "awards"):
        return [f"- {x}" for x in (prof.get(key) or [])]
    if key == "languages":
        return [f"{lang.get('name') or ''}{('（' + lang['level'] + '）') if lang.get('level') else ''}" for lang in (prof.get("languages") or [])]
    if key == "custom":
        out = []
        for blk in prof.get("custom") or []:
            out.append(f"【{blk.get('heading') or '自定义'}】")
            for item in blk.get("items") or []:
                out.append(f"  - {item}")
        return out
    return []


def diff_profiles(
    left_profile: dict[str, Any],
    right_profile: dict[str, Any],
    *,
    left_label: str = "基准版本",
    right_label: str = "对比版本",
) -> dict[str, Any]:
    """按模块对比两份简历结构化内容，产出可视化 Diff 与可一键合并的右侧模块数据。"""
    lp = normalize_profile(left_profile)
    rp = normalize_profile(right_profile)
    sections: list[dict[str, Any]] = []
    all_before: list[str] = []
    all_after: list[str] = []
    changed_count = 0

    for key, label in DIFF_SECTIONS:
        l_lines = _section_lines(lp, key)
        r_lines = _section_lines(rp, key)
        if l_lines:
            all_before.append(f"## {label}")
            all_before.extend(l_lines)
        if r_lines:
            all_after.append(f"## {label}")
            all_after.extend(r_lines)

        if l_lines == r_lines:
            status = "unchanged"
            diff_lines: list[str] = []
        else:
            changed_count += 1
            if not l_lines and r_lines:
                status = "added"
            elif l_lines and not r_lines:
                status = "removed"
            else:
                status = "modified"
            diff_lines = list(
                difflib.unified_diff(
                    l_lines,
                    r_lines,
                    fromfile=f"{left_label} · {label}",
                    tofile=f"{right_label} · {label}",
                    lineterm="",
                    n=2,
                )
            )
        sections.append(
            {
                "key": key,
                "label": label,
                "status": status,
                "left_lines": l_lines,
                "right_lines": r_lines,
                "diff_lines": diff_lines[:160],
                "right_value": rp.get(key),
            }
        )

    unified = list(
        difflib.unified_diff(all_before, all_after, fromfile=left_label, tofile=right_label, lineterm="", n=1)
    )
    l_stats = profile_stats(lp)
    r_stats = profile_stats(rp)
    return {
        "changed": changed_count > 0,
        "changed_sections_count": changed_count,
        "left_label": left_label,
        "right_label": right_label,
        "left_stats": l_stats,
        "right_stats": r_stats,
        "sections": sections,
        "unified_diff": unified[:300],
    }

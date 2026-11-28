"""中文专业版模板（1.5）：单栏、深蓝标题、信息密度优先，适合国内 HR 阅读。

排版要点：
  · 头部左侧文字（姓名/定位/联系方式）、右上角可选照片，文字与照片下方一条强调线；
  · 章节标题 = 小标题 + 细线，整体不可分割，避免标题孤立在页尾；
  · 每条经历四层结构：标题行（公司·职位 / 时间地点）→ 概述 → 要点 → 技术栈；
  · 要点使用悬挂缩进，换行后与首行文字对齐，而不是与项目符号对齐。
"""
from __future__ import annotations

from typing import Any

from reportlab.platypus import Paragraph

from .base import bullet, esc, header_block, section_heading, spacer, strong, two_col

SECTION_TITLES = {
    "zh": {
        "summary": "个人简介",
        "experiences": "工作经历",
        "projects": "项目经历",
        "education": "教育背景",
        "skills": "专业技能",
        "certificates": "证书 / 资质",
        "awards": "荣誉奖项",
        "languages": "语言能力",
        "custom": "",
    },
    "en": {
        "summary": "SUMMARY",
        "experiences": "EXPERIENCE",
        "projects": "PROJECTS",
        "education": "EDUCATION",
        "skills": "SKILLS",
        "certificates": "CERTIFICATIONS",
        "awards": "AWARDS",
        "languages": "LANGUAGES",
        "custom": "",
    },
}


def render(profile: dict[str, Any], styles, lang: str = "zh", photo_cache: dict | None = None) -> list:
    t = SECTION_TITLES.get(lang, SECTION_TITLES["zh"])
    flow: list = []

    flow += header_block(profile, styles, lang=lang, photo_cache=photo_cache)

    if profile.get("summary"):
        flow += section_heading(t["summary"], styles)
        flow.append(Paragraph(esc(profile["summary"]), styles.summary))

    if profile["experiences"]:
        flow += section_heading(t["experiences"], styles)
        for exp in profile["experiences"]:
            flow += _entry(exp, styles, role_key="title")

    if profile["projects"]:
        flow += section_heading(t["projects"], styles)
        for proj in profile["projects"]:
            flow += _entry(proj, styles, role_key="role", is_project=True)

    if profile["education"]:
        flow += section_heading(t["education"], styles)
        for edu in profile["education"]:
            flow += _education(edu, styles)

    if profile["skills"]:
        flow += section_heading(t["skills"], styles)
        for group in profile["skills"]:
            items = "、".join(group.get("items") or [])
            if not items:
                continue
            label = group.get("group") or "技能"
            flow.append(Paragraph(f"{strong(label, styles)}　{esc(items)}", styles.skill_group))

    if profile["certificates"]:
        flow += section_heading(t["certificates"], styles)
        for cert in profile["certificates"]:
            flow.append(bullet(cert, styles))

    if profile["awards"]:
        flow += section_heading(t["awards"], styles)
        for award in profile["awards"]:
            flow.append(bullet(award, styles))

    if profile["languages"]:
        flow += section_heading(t["languages"], styles)
        text = "、".join(
            f"{l.get('name')}{('（' + l['level'] + '）') if l.get('level') else ''}"
            for l in profile["languages"]
        )
        flow.append(Paragraph(esc(text), styles.body))

    for block in profile["custom"]:
        items = block.get("items") or []
        heading_text = (block.get("heading") or "").strip()
        if not heading_text and not items:
            continue
        if heading_text:
            flow += section_heading(heading_text, styles)
        for item in items:
            flow.append(bullet(item, styles))

    return flow


def _entry(entry: dict[str, Any], styles, role_key: str = "title", is_project: bool = False) -> list:
    left = " · ".join(x for x in (entry.get("company"), entry.get(role_key) or entry.get("title")) if x)
    meta_parts = [entry.get("period"), entry.get("location")]
    if is_project and entry.get("link"):
        meta_parts.append(entry["link"])
    meta = " | ".join(x for x in meta_parts if x)

    flow: list = [spacer(2.5), two_col(left, styles.entry_title, meta, styles.entry_meta)]
    if entry.get("summary"):
        flow.append(Paragraph(esc(entry["summary"]), styles.entry_note))
    for item in entry.get("bullets") or []:
        flow.append(bullet(item, styles))
    tags = entry.get("tags") or []
    if tags:
        flow.append(Paragraph("技术栈：" + esc("、".join(tags)), styles.tag))
    return flow


def _education(edu: dict[str, Any], styles) -> list:
    title = " · ".join(x for x in (edu.get("company"), edu.get("title"), edu.get("degree")) if x)
    meta = " | ".join(x for x in (edu.get("period"), edu.get("location"), edu.get("gpa")) if x)
    flow: list = [spacer(2), two_col(title, styles.entry_title, meta, styles.entry_meta)]
    if edu.get("courses"):
        flow.append(Paragraph("主修课程：" + esc("、".join(edu["courses"])), styles.small))
    if edu.get("summary"):
        flow.append(Paragraph(esc(edu["summary"]), styles.small))
    return flow

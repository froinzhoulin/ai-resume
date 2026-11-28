"""English Minimal 模板（1.5）：极简黑白、适合海外投递；支持英文简历与中文内容混排。

排版要点：
  · 头部与 cn_pro 共用 header_block（含右上角可选照片），但使用全大写小标题 + 细灰线；
  · 经历用 `公司 — 职位` 与右对齐时间地点同行，要点用短破折号悬挂缩进；
  · 视觉上刻意不引入任何彩色，符合欧美简历习惯。
"""
from __future__ import annotations

from typing import Any

from reportlab.platypus import Paragraph

from .base import bullet as bullet_flow
from .base import esc, header_block, section_heading, spacer, strong, two_col


def render(profile: dict[str, Any], styles, lang: str = "en", photo_cache: dict | None = None) -> list:
    zh = lang == "zh"
    flow: list = []

    flow += header_block(profile, styles, lang=lang, photo_cache=photo_cache)

    if profile.get("summary"):
        flow += section_heading("简介" if zh else "Summary", styles)
        flow.append(Paragraph(esc(profile["summary"]), styles.summary))

    if profile["experiences"]:
        flow += section_heading("工作经历" if zh else "Experience", styles)
        for exp in profile["experiences"]:
            left = " — ".join(x for x in (exp.get("company"), exp.get("title")) if x)
            meta = " | ".join(x for x in (exp.get("period"), exp.get("location")) if x)
            flow.append(spacer(2.5))
            flow.append(two_col(left, styles.entry_title, meta, styles.entry_meta))
            if exp.get("summary"):
                flow.append(Paragraph(esc(exp["summary"]), styles.entry_note))
            for item in exp.get("bullets") or []:
                flow.append(bullet_flow(item, styles, marker="–"))
            if exp.get("tags"):
                flow.append(Paragraph(("技术栈：" if zh else "") + esc(", ".join(exp["tags"])), styles.tag))

    if profile["projects"]:
        flow += section_heading("项目经历" if zh else "Projects", styles)
        for proj in profile["projects"]:
            left = " — ".join(x for x in (proj.get("company") or proj.get("title"), proj.get("role")) if x)
            meta = " | ".join(x for x in (proj.get("period"), proj.get("link")) if x)
            flow.append(spacer(2.5))
            flow.append(two_col(left, styles.entry_title, meta, styles.entry_meta))
            if proj.get("summary"):
                flow.append(Paragraph(esc(proj["summary"]), styles.entry_note))
            for item in proj.get("bullets") or []:
                flow.append(bullet_flow(item, styles, marker="–"))
            if proj.get("tags"):
                flow.append(Paragraph(("技术栈：" if zh else "") + esc(", ".join(proj["tags"])), styles.tag))

    if profile["education"]:
        flow += section_heading("教育背景" if zh else "Education", styles)
        for edu in profile["education"]:
            left = " — ".join(x for x in (edu.get("company"), edu.get("degree") or edu.get("title")) if x)
            meta = " | ".join(
                x for x in (edu.get("period"), edu.get("location"), edu.get("gpa")) if x
            )
            flow.append(spacer(2))
            flow.append(two_col(left, styles.entry_title, meta, styles.entry_meta))

    if profile["skills"]:
        flow += section_heading("技能" if zh else "Skills", styles)
        for group in profile["skills"]:
            items = ", ".join(group.get("items") or [])
            if not items:
                continue
            head = group.get("group") or ("技能" if zh else "Skills")
            flow.append(Paragraph(f"{strong(head, styles)}　{esc(items)}", styles.skill_group))

    if profile["certificates"]:
        flow += section_heading("证书" if zh else "Certifications", styles)
        for cert in profile["certificates"]:
            flow.append(bullet_flow(cert, styles, marker="–"))

    if profile.get("awards"):
        flow += section_heading("奖项" if zh else "Awards", styles)
        for award in profile["awards"]:
            flow.append(bullet_flow(award, styles, marker="–"))

    if profile.get("languages"):
        flow += section_heading("语言" if zh else "Languages", styles)
        for item in profile["languages"]:
            flow.append(
                bullet_flow(f"{item.get('name', '')} {item.get('level', '')}".strip(), styles, marker="–")
            )

    for block in profile.get("custom") or []:
        items = block.get("items") or []
        heading_text = (block.get("heading") or "").strip()
        if not heading_text and not items:
            continue
        if heading_text:
            flow += section_heading(heading_text, styles)
        for item in items:
            flow.append(bullet_flow(item, styles, marker="–"))

    return flow

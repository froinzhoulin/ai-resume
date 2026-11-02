"""模块 1.4：Word (.docx) 导出，版式与 PDF 模板对应。

注意：照片不参与 Word 导出（basics.photo 仅 PDF 渲染），见 README「已知限制」。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

from ..schemas import normalize_profile
from ..utils import safe_filename
from . import base

ACCENT = RGBColor(0x1F, 0x4E, 0x79)
SUB = RGBColor(0x55, 0x60, 0x6B)


def _set_font(run, name: str, size: float, *, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    # 中文字体需要单独设置 eastAsia，否则 Word 会回退到默认宋体
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def _para(doc, *, space_before: float = 0, space_after: float = 2, align=None):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    return p


def _bullet(doc, text: str, font: str, size: float) -> None:
    p = doc.add_paragraph(style="List Bullet")
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(1)
    pf.line_spacing = 1.12
    run = p.add_run(text)
    _set_font(run, font, size)


def _section(doc, title: str, font: str) -> None:
    p = _para(doc, space_before=8, space_after=2)
    run = p.add_run(title)
    _set_font(run, font, 12, bold=True, color=ACCENT)


def _entry_line(doc, left: str, right: str, font: str, size: float) -> None:
    p = _para(doc, space_before=2, space_after=1)
    run = p.add_run(left)
    _set_font(run, font, size + 0.5, bold=True)
    if right:
        # 右对齐制表位按当前节内容宽度设置，时间才能落到页面右缘
        sec = doc.sections[0]
        content_width = Emu(sec.page_width - sec.left_margin - sec.right_margin)
        p.paragraph_format.tab_stops.add_tab_stop(content_width, WD_TAB_ALIGNMENT.RIGHT)
        run2 = p.add_run("\t" + right)
        _set_font(run2, font, size - 0.8, color=SUB)


def build_docx(
    profile: dict[str, Any],
    out_path: str | Path,
    *,
    template: str = "cn_pro",
    lang: str | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = base.pick_lang(prof, lang, template)
    zh = lang == "zh"
    font = "微软雅黑" if zh else "Calibri"
    size = 10.0

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(1.5)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name = font
    normal.font.size = Pt(size)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), font)

    basics = prof["basics"]
    if basics.get("name"):
        p = _para(doc, space_after=2)
        _set_font(p.add_run(basics["name"]), font, 20, bold=True, color=ACCENT)
    if basics.get("headline"):
        p = _para(doc, space_after=2)
        _set_font(p.add_run(basics["headline"]), font, 11, color=SUB)
    contact_bits = [v for v in (basics.get("phone"), basics.get("email"), basics.get("city")) if v]
    contact_bits += [l.get("url") or l.get("label") for l in basics.get("links") or []]
    contact_bits += list(basics.get("extra") or [])
    if contact_bits:
        p = _para(doc, space_after=2)
        _set_font(p.add_run(" | ".join(contact_bits)), font, 9, color=SUB)

    def heading(key: str, en: str, zh_title: str) -> None:
        _section(doc, zh_title if zh else en, font)

    if prof.get("summary"):
        heading("summary", "SUMMARY", "个人简介")
        p = _para(doc)
        _set_font(p.add_run(prof["summary"]), font, size)

    if prof["experiences"]:
        heading("exp", "EXPERIENCE", "工作经历")
        for exp in prof["experiences"]:
            _entry_line(doc, " · ".join(x for x in (exp.get("company"), exp.get("title")) if x),
                        " | ".join(x for x in (exp.get("period"), exp.get("location")) if x), font, size)
            if exp.get("summary"):
                p = _para(doc)
                _set_font(p.add_run(exp["summary"]), font, size)
            for b in exp.get("bullets") or []:
                _bullet(doc, b, font, size)
            if exp.get("tags"):
                p = _para(doc)
                _set_font(p.add_run(("技术栈：" if zh else "Tech: ") + "、".join(exp["tags"])), font, size - 1, color=SUB)

    if prof["projects"]:
        heading("proj", "PROJECTS", "项目经历")
        for proj in prof["projects"]:
            _entry_line(doc, " · ".join(x for x in (proj.get("company"), proj.get("role") or proj.get("title")) if x),
                        " | ".join(x for x in (proj.get("period"), proj.get("link")) if x), font, size)
            if proj.get("summary"):
                p = _para(doc)
                _set_font(p.add_run(proj["summary"]), font, size)
            for b in proj.get("bullets") or []:
                _bullet(doc, b, font, size)
            if proj.get("tags"):
                p = _para(doc)
                _set_font(p.add_run(("技术栈：" if zh else "Tech: ") + "、".join(proj["tags"])), font, size - 1, color=SUB)

    if prof["education"]:
        heading("edu", "EDUCATION", "教育背景")
        for edu in prof["education"]:
            _entry_line(doc, " · ".join(x for x in (edu.get("company"), edu.get("title"), edu.get("degree")) if x),
                        " | ".join(x for x in (edu.get("period"), edu.get("gpa")) if x), font, size)

    if prof["skills"]:
        heading("skills", "SKILLS", "专业技能")
        for group in prof["skills"]:
            p = _para(doc)
            _set_font(p.add_run(f"{group.get('group') or '技能'}："), font, size, bold=True)
            _set_font(p.add_run("、".join(group.get("items") or [])), font, size)

    for key, en, zh_title in (("certificates", "CERTIFICATIONS", "证书 / 资质"), ("awards", "AWARDS", "荣誉奖项")):
        if prof[key]:
            heading(key, en, zh_title)
            for item in prof[key]:
                _bullet(doc, item, font, size)

    if prof["languages"]:
        heading("lang", "LANGUAGES", "语言能力")
        p = _para(doc)
        _set_font(p.add_run("、".join(f"{l.get('name')}{('（' + l['level'] + '）') if l.get('level') else ''}" for l in prof["languages"])), font, size)

    for block in prof["custom"]:
        items = block.get("items") or []
        heading_text = (block.get("heading") or "").strip()
        if not heading_text and not items:
            continue
        if heading_text:
            _section(doc, heading_text, font)
        for item in items:
            _bullet(doc, item, font, size)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return {"path": str(out), "filename": out.name, "template": template, "lang": lang, "size": out.stat().st_size}


def default_filename(profile: dict[str, Any], template: str, lang: str) -> str:
    prof = normalize_profile(profile)
    name = prof["basics"].get("name") or "resume"
    tag = "专业版" if template == "cn_pro" else "Minimal"
    suffix = "中文" if lang == "zh" else "EN"
    return safe_filename(f"{name}_{tag}_{suffix}_简历.docx")

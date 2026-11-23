"""模块 1.4：Word (.docx) 导出，版式与 PDF 模板对应。

注意：照片不参与 Word 导出（basics.photo 仅 PDF 渲染），见 README「已知限制」。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

from ..schemas import normalize_profile
from ..utils import safe_filename
from . import base
from .custom import normalize_custom_style, pale_color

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


def _shade_paragraph(paragraph, fill: str) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill.lstrip("#"))
    paragraph._p.get_or_add_pPr().append(shading)


def _rule_paragraph(paragraph, color: str) -> None:
    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:color"), color.lstrip("#"))
    border.append(bottom)
    paragraph._p.get_or_add_pPr().append(border)


def _section(doc, title: str, font: str, *, color: RGBColor = ACCENT, compact: bool = False,
             style: str = "plain", scale: float = 1.0) -> None:
    p = _para(doc, space_before=5 if compact else 8, space_after=1 if compact else 2)
    run = p.add_run(title)
    _set_font(run, font, (10.5 if compact else 12) * scale, bold=True, color=color)
    if style == "block":
        _shade_paragraph(p, pale_color("#" + str(color)))
        p.paragraph_format.left_indent = Cm(0.15)
    elif style == "line":
        _rule_paragraph(p, str(color))


def _entry_line(doc, left: str, right: str, font: str, size: float, *, columns: bool = False) -> None:
    p = _para(doc, space_before=2, space_after=1)
    run = p.add_run(left)
    _set_font(run, font, size + 0.5, bold=True)
    if right:
        # 右对齐制表位按当前节内容宽度设置，时间才能落到页面右缘
        sec = doc.sections[-1]
        content_width = Emu(sec.page_width - sec.left_margin - sec.right_margin)
        if columns:
            content_width = Emu((content_width - Cm(0.6)) / 2)
        p.paragraph_format.tab_stops.add_tab_stop(content_width, WD_TAB_ALIGNMENT.RIGHT)
        run2 = p.add_run("\t" + right)
        _set_font(run2, font, size - 0.8, color=SUB)


def build_docx(
    profile: dict[str, Any],
    out_path: str | Path,
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    document_title: str = "",
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = base.pick_lang(prof, lang, template)
    appearance = normalize_custom_style(custom_style) if template == "custom" else None
    zh = lang == "zh"
    font = "微软雅黑" if zh else "Calibri"
    if appearance:
        family = appearance["font_family"]
        font = ({"sans": "微软雅黑", "serif": "宋体", "bold": "黑体"} if zh else
                {"sans": "Calibri", "serif": "Georgia", "bold": "Arial"})[family]
    density = appearance["density"] if appearance else "balanced"
    scale = appearance["font_scale"] / 100 if appearance else 1.0
    size = (9.0 if template == "cn_compact" or density == "compact" else 10.5 if density == "spacious" else 10.0) * scale
    accent = {
        "cn_modern": RGBColor(0x08, 0x7E, 0x80),
        "cn_compact": RGBColor(0x26, 0x37, 0x46),
        "cn_warm": RGBColor(0x9A, 0x61, 0x48),
        "en_min": RGBColor(0x11, 0x11, 0x11),
    }.get(template, RGBColor.from_string(appearance["accent"][1:]) if appearance else ACCENT)
    muted = RGBColor.from_string(appearance["muted_color"][1:]) if appearance else SUB
    compact = template == "cn_compact" or density == "compact"
    spacious = density == "spacious"
    columns = bool(appearance and appearance["layout"] == "columns")

    doc = Document()
    doc.core_properties.title = document_title or f"{prof['basics'].get('name') or 'resume'} - {template}"
    doc.core_properties.author = prof["basics"].get("name") or ""
    section = doc.sections[0]
    section.top_margin = Cm(1.3 if compact else 1.8 if spacious else 1.5)
    section.bottom_margin = Cm(1.3 if compact else 1.8 if spacious else 1.5)
    section.left_margin = Cm(1.5 if compact else 2.0 if spacious else 1.8)
    section.right_margin = Cm(1.5 if compact else 2.0 if spacious else 1.8)
    if appearance:
        section.top_margin = Cm(appearance["margin_mm"] / 10)
        section.bottom_margin = Cm(appearance["margin_mm"] / 10)
        section.left_margin = Cm(appearance["margin_mm"] / 10)
        section.right_margin = Cm(appearance["margin_mm"] / 10)
    normal = doc.styles["Normal"]
    normal.font.name = font
    normal.font.size = Pt(size)
    if appearance:
        normal.font.color.rgb = RGBColor.from_string(appearance["text_color"][1:])
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), font)

    basics = prof["basics"]
    header_paragraphs = []
    if basics.get("name"):
        p = _para(doc, space_after=2)
        header_paragraphs.append(p)
        if template == "cn_warm" or (appearance and appearance["align"] == "center"):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(basics["name"]), font, (18 if compact else 21 if template == "cn_modern" else 20) * scale, bold=True, color=accent)
    if basics.get("headline"):
        p = _para(doc, space_after=2)
        header_paragraphs.append(p)
        if template == "cn_warm" or (appearance and appearance["align"] == "center"):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(basics["headline"]), font, 11 * scale, color=muted)
    contact_bits = [v for v in (basics.get("phone"), basics.get("email"), basics.get("city")) if v]
    contact_bits += [l.get("url") or l.get("label") for l in basics.get("links") or []]
    contact_bits += list(basics.get("extra") or [])
    if contact_bits:
        p = _para(doc, space_after=2)
        header_paragraphs.append(p)
        if template == "cn_warm" or (appearance and appearance["align"] == "center"):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(" | ".join(contact_bits)), font, 9 * scale, color=muted)

    if appearance and appearance["layout"] == "banner":
        for paragraph in header_paragraphs:
            _shade_paragraph(paragraph, appearance["accent"])
            paragraph.paragraph_format.left_indent = Cm(0.2)
            for run in paragraph.runs:
                run.font.color.rgb = RGBColor(255, 255, 255)

    if columns:
        body_section = doc.add_section(WD_SECTION_START.CONTINUOUS)
        body_section.top_margin = section.top_margin
        body_section.bottom_margin = section.bottom_margin
        body_section.left_margin = section.left_margin
        body_section.right_margin = section.right_margin
        cols = body_section._sectPr.xpath("./w:cols")
        col_node = cols[0] if cols else OxmlElement("w:cols")
        col_node.set(qn("w:num"), "2")
        col_node.set(qn("w:space"), "340")
        if not cols:
            body_section._sectPr.append(col_node)

    def heading(key: str, en: str, zh_title: str) -> None:
        _section(doc, zh_title if zh else en, font, color=accent, compact=compact,
                 style=appearance["section_style"] if appearance else "plain", scale=scale)

    if prof.get("summary"):
        heading("summary", "SUMMARY", "个人简介")
        p = _para(doc)
        _set_font(p.add_run(prof["summary"]), font, size)

    if prof["experiences"]:
        heading("exp", "EXPERIENCE", "工作经历")
        for exp in prof["experiences"]:
            _entry_line(doc, " · ".join(x for x in (exp.get("company"), exp.get("title")) if x),
                        " | ".join(x for x in (exp.get("period"), exp.get("location")) if x), font, size, columns=columns)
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
                        " | ".join(x for x in (proj.get("period"), proj.get("link")) if x), font, size, columns=columns)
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
                        " | ".join(x for x in (edu.get("period"), edu.get("gpa")) if x), font, size, columns=columns)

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
            _section(doc, heading_text, font, color=accent, compact=compact,
                     style=appearance["section_style"] if appearance else "plain", scale=scale)
        for item in items:
            _bullet(doc, item, font, size)

    out = Path(out_path)
    if appearance:
        for paragraph in doc.paragraphs:
            paragraph.paragraph_format.line_spacing = 1.0 if compact else 1.3 if spacious else 1.15
            for run in paragraph.runs:
                if run.font.color.rgb == SUB:
                    run.font.color.rgb = muted
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return {"path": str(out), "filename": out.name, "template": template, "lang": lang, "size": out.stat().st_size, "custom_style": appearance}


def default_filename(
    profile: dict[str, Any],
    template: str,
    lang: str,
    *,
    title: str = "",
) -> str:
    prof = normalize_profile(profile)
    name = str(title or "").strip() or prof["basics"].get("name") or "resume"
    tag = {"cn_pro": "专业版", "cn_modern": "现代蓝绿", "cn_compact": "紧凑商务", "cn_warm": "暖色典雅", "en_min": "Minimal", "custom": "自定义"}.get(template, template)
    suffix = "中文" if lang == "zh" else "EN"
    stem = f"{name}_{tag}_{suffix}" if title else f"{name}_{tag}_{suffix}_简历"
    return safe_filename(f"{stem}.docx")

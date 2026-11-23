"""模块 1.2：多模板 PDF 渲染入口（HTML-CSS 等价排版，ReportLab Platypus 实现）。

对外只暴露 build_pdf(profile, template, lang, page_size, out_path)。
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    NextPageTemplate,
    PageTemplate,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..schemas import TEMPLATES, normalize_profile
from ..utils import safe_filename
from . import base, fonts
from .custom import normalize_custom_style

TEMPLATE_LABELS = {
    "cn_pro": "中文专业版（单栏 · 深蓝标题）",
    "cn_modern": "现代蓝绿（清爽 · 强调重点）",
    "cn_compact": "紧凑商务（高密度 · 清晰）",
    "cn_warm": "暖色典雅（柔和 · 居中标题）",
    "en_min": "English Minimal（单栏 · 极简黑白）",
    "custom": "自定义模板（字体 · 布局 · 配色）",
}


def _header_footer(canvas, doc, styles, footer_text: str, template: str = "cn_pro") -> None:
    canvas.saveState()
    width, height = doc.pagesize
    if template == "cn_modern":
        canvas.setFillColor(styles.accent)
        canvas.rect(0, 0, 4 * mm, height, fill=1, stroke=0)
        canvas.rect(0, height - 5 * mm, width, 5 * mm, fill=1, stroke=0)
    elif template == "cn_warm":
        canvas.setFillColor(styles.rule_color)
        canvas.rect(doc.leftMargin, height - 10 * mm, width - doc.leftMargin - doc.rightMargin, 1 * mm, fill=1, stroke=0)
    canvas.setStrokeColor(base.RULE)
    canvas.setLineWidth(0.4)
    canvas.line(doc.leftMargin, 12 * mm, width - doc.rightMargin, 12 * mm)
    canvas.setFont(styles.font_regular, 7.4)
    canvas.setFillColor(base.TEXT_SUB)
    canvas.drawString(doc.leftMargin, 8.2 * mm, footer_text)
    total = getattr(doc, "total_pages", 0) or 0
    label = f"{doc.page} / {total}" if total else str(doc.page)
    canvas.drawRightString(width - doc.rightMargin, 8.2 * mm, label)
    canvas.restoreState()


def _count_pages(path: Path) -> int:
    try:
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            return doc.page_count
    except Exception:  # noqa: BLE001
        return 0


def build_pdf(
    profile: dict[str, Any],
    out_path: str | Path,
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    page_size: str = "A4",
    footer: str = "",
    document_title: str = "",
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """渲染 PDF。返回 {path, template, lang, size, pages, font}。"""
    template = template if template in TEMPLATES else "cn_pro"
    prof = normalize_profile(profile)
    lang = base.pick_lang(prof, lang, template)

    appearance = normalize_custom_style(custom_style) if template == "custom" else None
    styles = base.make_styles(template, lang, appearance)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    page = base.PAGE_SIZES.get(page_size.upper(), base.PAGE_SIZES["A4"])
    compact = template == "cn_compact" or (appearance is not None and appearance["density"] == "compact")
    spacious = appearance is not None and appearance["density"] == "spacious"
    margin = (appearance["margin_mm"] if appearance else 14 if compact else 19 if spacious else 16) * mm
    top_margin = (12 if compact else 17 if spacious else 14) * mm
    bottom_margin = (14 if compact else 19 if spacious else 17) * mm
    if appearance:
        top_margin = appearance["margin_mm"] * mm
        bottom_margin = max(17, appearance["margin_mm"]) * mm

    def make_doc() -> SimpleDocTemplate | BaseDocTemplate:
        common = {
            "pagesize": page,
            "leftMargin": margin,
            "rightMargin": margin,
            "topMargin": top_margin,
            "bottomMargin": bottom_margin,
            "title": document_title or f"{prof['basics'].get('name') or 'resume'} - {template}",
            "author": prof["basics"].get("name") or "",
            "subject": "Resume",
            "creator": "AI 求职工作台",
        }
        if not appearance or appearance["layout"] != "columns":
            return SimpleDocTemplate(str(out), **common)
        doc = BaseDocTemplate(str(out), **common)
        gutter = 8 * mm
        column_width = (page[0] - 2 * margin - gutter) / 2
        header_height = 40 * mm
        first_top = page[1] - top_margin - header_height - 3 * mm
        later_height = page[1] - top_margin - bottom_margin
        padding = {"leftPadding": 0, "rightPadding": 0, "topPadding": 0, "bottomPadding": 0}
        left_x = margin
        right_x = margin + column_width + gutter
        first_frames = [
            Frame(margin, first_top + 3 * mm, page[0] - 2 * margin, header_height, id="header", **padding),
            Frame(left_x, bottom_margin, column_width, first_top - bottom_margin, id="left", **padding),
            Frame(right_x, bottom_margin, column_width, first_top - bottom_margin, id="right", **padding),
        ]
        later_frames = [
            Frame(left_x, bottom_margin, column_width, later_height, id="later_left", **padding),
            Frame(right_x, bottom_margin, column_width, later_height, id="later_right", **padding),
        ]
        doc.addPageTemplates([
            PageTemplate(id="first", frames=first_frames, onPage=on_page),
            PageTemplate(id="later", frames=later_frames, onPage=on_page),
        ])
        return doc

    if template == "en_min":
        from .en_min import render
    else:
        from .cn_pro import render

    # 照片在同一份文档里可能被渲染两遍（页数统计 + 正式输出），缓存解析结果避免重复下载/解码
    photo_cache: dict = {}

    def body_profile() -> dict[str, Any]:
        content = dict(prof)
        content["basics"] = {}
        return content

    def build_flow() -> list:
        if appearance and appearance["layout"] == "columns":
            header = base.header_block(prof, styles, lang=lang, photo_cache=photo_cache)
            body = render(body_profile(), styles, lang, photo_cache)
            return [*(header or [Spacer(1, 1)]), NextPageTemplate("later"), FrameBreak(), *(body or [base.Paragraph("(empty resume)", styles.body)])]
        if appearance and appearance["layout"] == "banner":
            header_styles = copy.copy(styles)
            for name in ("name", "headline", "contact"):
                paragraph_style = copy.copy(getattr(styles, name))
                paragraph_style.textColor = colors.white
                setattr(header_styles, name, paragraph_style)
            header_styles.rule_color = colors.white
            header = base.header_block(prof, header_styles, lang=lang, photo_cache=photo_cache)
            band = Table([[header or [Spacer(1, 1)]]], colWidths=[page[0] - 2 * margin])
            band.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), styles.accent),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]))
            return [band, *render(body_profile(), styles, lang, photo_cache)]
        # 注意：Platypus flowable 是有状态的，二次渲染必须重建，否则内容为空
        flow = render(prof, styles, lang, photo_cache)
        return flow or [base.Paragraph("(empty resume)", styles.body)]

    footer_text = footer or (prof["basics"].get("name") or "")

    def on_page(canvas, d):
        _header_footer(canvas, d, styles, footer_text, template)
        if appearance and appearance["layout"] == "columns":
            canvas.saveState()
            canvas.setStrokeColor(styles.rule_color)
            canvas.setLineWidth(0.35)
            top = page[1] - top_margin - (43 * mm if d.page == 1 else 0)
            canvas.line(page[0] / 2, bottom_margin, page[0] / 2, top)
            canvas.restoreState()

    def build_document(doc) -> None:
        if appearance and appearance["layout"] == "columns":
            doc.build(build_flow())
        else:
            doc.build(build_flow(), onFirstPage=on_page, onLaterPages=on_page)

    build_document(make_doc())
    pages = _count_pages(out)
    # 第二遍渲染仅为写入「第 X / Y 页」的准确总页数（简历体量下开销可忽略）
    if pages > 1:
        doc2 = make_doc()
        doc2.total_pages = pages  # type: ignore[attr-defined]
        build_document(doc2)
    return {
        "path": str(out),
        "filename": out.name,
        "template": template,
        "lang": lang,
        "page_size": page_size.upper(),
        "pages": pages,
        "font": fonts.font_info(),
        "size": out.stat().st_size if out.exists() else 0,
        "custom_style": appearance,
    }


def default_filename(
    profile: dict[str, Any],
    template: str,
    lang: str,
    ext: str = "pdf",
    *,
    title: str = "",
) -> str:
    prof = normalize_profile(profile)
    name = str(title or "").strip() or prof["basics"].get("name") or "resume"
    suffix = "中文" if lang == "zh" else "EN"
    tag = {"cn_pro": "专业版", "cn_modern": "现代蓝绿", "cn_compact": "紧凑商务", "cn_warm": "暖色典雅", "en_min": "Minimal", "custom": "自定义"}.get(template, template)
    stem = f"{name}_{tag}_{suffix}" if title else f"{name}_{tag}_{suffix}_简历"
    return safe_filename(f"{stem}.{ext}")

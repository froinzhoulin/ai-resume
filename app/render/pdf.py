"""模块 1.2：多模板 PDF 渲染入口（HTML-CSS 等价排版，ReportLab Platypus 实现）。

对外只暴露 build_pdf(profile, template, lang, page_size, out_path)。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate

from ..schemas import TEMPLATES, normalize_profile
from ..utils import safe_filename
from . import base, fonts

TEMPLATE_LABELS = {
    "cn_pro": "中文专业版（单栏 · 深蓝标题）",
    "en_min": "English Minimal（单栏 · 极简黑白）",
}


def _header_footer(canvas, doc, styles, footer_text: str) -> None:
    canvas.saveState()
    width, _height = doc.pagesize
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
) -> dict[str, Any]:
    """渲染 PDF。返回 {path, template, lang, size, pages, font}。"""
    template = template if template in TEMPLATES else "cn_pro"
    prof = normalize_profile(profile)
    lang = base.pick_lang(prof, lang, template)

    styles = base.make_styles(template, lang)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    page = base.PAGE_SIZES.get(page_size.upper(), base.PAGE_SIZES["A4"])
    margin = 16 * mm
    top_margin = 14 * mm
    bottom_margin = 17 * mm

    def make_doc() -> SimpleDocTemplate:
        return SimpleDocTemplate(
            str(out),
            pagesize=page,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=top_margin,
            bottomMargin=bottom_margin,
            title=f"{prof['basics'].get('name') or 'resume'} - {template}",
            author=prof["basics"].get("name") or "",
            subject="Resume",
            creator="AI 求职工作台",
        )

    if template == "en_min":
        from .en_min import render
    else:
        from .cn_pro import render

    # 照片在同一份文档里可能被渲染两遍（页数统计 + 正式输出），缓存解析结果避免重复下载/解码
    photo_cache: dict = {}

    def build_flow() -> list:
        # 注意：Platypus flowable 是有状态的，二次渲染必须重建，否则内容为空
        flow = render(prof, styles, lang, photo_cache)
        return flow or [base.Paragraph("(empty resume)", styles.body)]

    footer_text = footer or (prof["basics"].get("name") or "")

    def on_page(canvas, d):
        _header_footer(canvas, d, styles, footer_text)

    make_doc().build(build_flow(), onFirstPage=on_page, onLaterPages=on_page)
    pages = _count_pages(out)
    # 第二遍渲染仅为写入「第 X / Y 页」的准确总页数（简历体量下开销可忽略）
    if pages > 1:
        doc2 = make_doc()
        doc2.total_pages = pages  # type: ignore[attr-defined]
        doc2.build(build_flow(), onFirstPage=on_page, onLaterPages=on_page)
    return {
        "path": str(out),
        "filename": out.name,
        "template": template,
        "lang": lang,
        "page_size": page_size.upper(),
        "pages": pages,
        "font": fonts.font_info(),
        "size": out.stat().st_size if out.exists() else 0,
    }


def default_filename(profile: dict[str, Any], template: str, lang: str, ext: str = "pdf") -> str:
    prof = normalize_profile(profile)
    name = prof["basics"].get("name") or "resume"
    suffix = "中文" if lang == "zh" else "EN"
    tag = "专业版" if template == "cn_pro" else "Minimal"
    return safe_filename(f"{name}_{tag}_{suffix}_简历.{ext}")

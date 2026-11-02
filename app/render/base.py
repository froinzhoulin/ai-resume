"""渲染工具：Platypus 基础样式与可复用 flowable。"""
from __future__ import annotations

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, Spacer, Table, TableStyle

from ..utils import norm_space
from . import fonts, photo

ACCENT = colors.HexColor("#1F4E79")
ACCENT_LIGHT = colors.HexColor("#6E8FB5")
ACCENT_SOFT = colors.HexColor("#E8F0F8")
TEXT_MAIN = colors.HexColor("#1A1A1A")
TEXT_SUB = colors.HexColor("#55606B")
RULE = colors.HexColor("#C9D3DD")
RULE_SOFT = colors.HexColor("#E3E9EF")

PAGE_SIZES = {"A4": (210 * mm, 297 * mm), "LETTER": (216 * mm, 279 * mm)}

# 照片统一按 23mm 宽、29mm 高 的框等比缩放（证件照比例附近，竖图横图都不变形）。
# 宽度刻意留得保守：联系方式往往长达一行，照片再宽会把文字挤到第二行。
PHOTO_BOX_W = 23 * mm
PHOTO_BOX_H = 29 * mm


def esc(text: str) -> str:
    """转义为 ReportLab Paragraph 可用的内联标记。"""
    return (
        norm_space(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def strong(text: str, styles: "StyleSet") -> str:
    """行内加粗。

    不能直接用 `<b>`：中文字体是以自定义名字注册的 TTFont，没有注册 bold 家族映射，
    ReportLab 会静默忽略 `<b>`，导致加粗失效。这里显式指定字体名。
    """
    return f'<font name="{styles.font_bold}">{esc(text)}</font>'


class StyleSet:
    """一套模板样式，中英文共用结构、参数不同。"""

    def __init__(
        self,
        *,
        font_regular: str,
        font_bold: str,
        base_size: float = 9.7,
        name_size: float = 21,
        section_size: float = 11.6,
        leading_ratio: float = 1.52,
        accent: colors.Color = ACCENT,
        rule_color: colors.Color | None = None,
        section_rule: bool = True,
        uppercase_sections: bool = False,
    ) -> None:
        self.font_regular = font_regular
        self.font_bold = font_bold
        self.accent = accent
        self.rule_color = rule_color or accent
        self.section_rule = section_rule
        self.uppercase_sections = uppercase_sections

        self.name = ParagraphStyle(
            "name",
            fontName=font_bold,
            fontSize=name_size,
            leading=name_size * 1.16,
            textColor=accent,
            spaceAfter=2,
        )
        self.headline = ParagraphStyle(
            "headline",
            fontName=font_regular,
            fontSize=base_size + 1.3,
            leading=(base_size + 1.3) * 1.38,
            textColor=TEXT_SUB,
            spaceAfter=3,
        )
        self.contact = ParagraphStyle(
            "contact",
            fontName=font_regular,
            fontSize=base_size - 0.5,
            leading=(base_size - 0.5) * 1.45,
            textColor=TEXT_SUB,
        )
        self.section = ParagraphStyle(
            "section",
            fontName=font_bold,
            fontSize=section_size,
            leading=section_size * 1.2,
            textColor=accent,
            spaceBefore=0,
            spaceAfter=0,
        )
        self.body = ParagraphStyle(
            "body",
            fontName=font_regular,
            fontSize=base_size,
            leading=base_size * leading_ratio,
            textColor=TEXT_MAIN,
            alignment=TA_JUSTIFY,
        )
        self.summary = ParagraphStyle(
            "summary",
            parent=self.body,
            leading=base_size * (leading_ratio + 0.06),
        )
        self.bullet = ParagraphStyle(
            "bullet",
            parent=self.body,
            leftIndent=10,
            bulletIndent=1,
            bulletFontSize=base_size - 1.4,
            bulletColor=accent,
            spaceAfter=1.6,
            alignment=TA_LEFT,
        )
        self.entry_title = ParagraphStyle(
            "entry_title",
            fontName=font_bold,
            fontSize=base_size + 0.7,
            leading=(base_size + 0.7) * 1.32,
            textColor=TEXT_MAIN,
        )
        self.entry_meta = ParagraphStyle(
            "entry_meta",
            fontName=font_regular,
            fontSize=base_size - 0.6,
            leading=(base_size - 0.6) * 1.32,
            textColor=TEXT_SUB,
            alignment=2,  # 右对齐
        )
        self.entry_note = ParagraphStyle(
            "entry_note",
            fontName=font_regular,
            fontSize=base_size - 0.2,
            leading=(base_size - 0.2) * 1.45,
            textColor=TEXT_SUB,
        )
        self.tag = ParagraphStyle(
            "tag",
            fontName=font_regular,
            fontSize=base_size - 0.9,
            leading=(base_size - 0.9) * 1.45,
            textColor=TEXT_SUB,
        )
        self.small = ParagraphStyle(
            "small",
            fontName=font_regular,
            fontSize=base_size - 1.1,
            leading=(base_size - 1.1) * 1.45,
            textColor=TEXT_SUB,
        )
        self.skill_group = ParagraphStyle(
            "skill_group",
            parent=self.body,
            spaceAfter=1.4,
        )
        self.title = ParagraphStyle(
            "title",
            fontName=font_bold,
            fontSize=13,
            leading=16,
            textColor=TEXT_MAIN,
            spaceAfter=4,
        )
        self.mono = ParagraphStyle(
            "mono",
            fontName="Courier",
            fontSize=base_size - 1,
            leading=(base_size - 1) * 1.3,
            textColor=TEXT_MAIN,
        )


_EN_FONTS: tuple[str, str] | None = None


def en_fonts() -> tuple[str, str]:
    """英文排版字体：本机没有中文字体时用 Helvetica，否则统一用中文字体家族。

    混用 Helvetica 与 CJK 字体在同一行会导致字号视觉不一致，且中文会变豆腐块，
    因此只在系统完全没有中文字体时才真正退到 Helvetica。
    """
    global _EN_FONTS
    info = fonts.resolve()
    if not info["has_cjk"]:
        return "Helvetica", "Helvetica-Bold"
    if _EN_FONTS is None:
        _EN_FONTS = (str(info["regular"]), str(info["bold"]))
    return _EN_FONTS


def make_styles(template: str, lang: str = "") -> StyleSet:
    """字体按「内容语言」选择，而不是按模板名。

    en_min 只是排版风格（极简黑白）；内容是中文时同样使用中文字体，
    否则汉字会渲染成豆腐块。
    """
    regular, bold = fonts.font_names("regular") if lang == "zh" else en_fonts()
    if template == "en_min":
        # 极简黑白：无彩色分隔线，用小字号全大写标题 + 细灰线
        return StyleSet(
            font_regular=regular,
            font_bold=bold,
            base_size=9.9,
            name_size=20,
            section_size=10.4,
            leading_ratio=1.46,
            accent=colors.HexColor("#111111"),
            rule_color=colors.HexColor("#9AA3AC"),
            section_rule=True,
            uppercase_sections=True,
        )
    return StyleSet(font_regular=regular, font_bold=bold, rule_color=ACCENT_LIGHT)


def pick_lang(profile: dict, requested: str | None, template: str) -> str:
    """决定渲染语言：显式指定 > 模板默认 > 内容语言推断。

    - 显式 zh/en 优先。
    - en_min 是面向海外投递的英文版式，未指定时按英文标签渲染（中文字段仍用中文字体，不会变豆腐块）。
    - cn_pro 未指定时按内容语言判断，避免中文简历被套上英文小标题。
    """
    if requested in ("zh", "en"):
        return requested
    if template == "en_min":
        return "en"
    text = " ".join(
        str(profile.get("summary") or "")
        + str((profile.get("basics") or {}).get("headline") or "")
        + " ".join(b for e in (profile.get("experiences") or []) for b in (e.get("bullets") or []))
    )
    return "en" if text.strip() and not fonts.has_han(text) else "zh"


def section_heading(text: str, styles: StyleSet, *, rule: bool | None = None, uppercase: bool | None = None) -> list:
    """章节标题：标题 + 细分隔线，整体 KeepTogether，避免标题孤立在页尾。"""
    use_upper = styles.uppercase_sections if uppercase is None else uppercase
    use_rule = styles.section_rule if rule is None else rule
    label = text.upper() if use_upper else text
    title = Paragraph(esc(label), styles.section)
    if not use_rule:
        return [KeepTogether([Spacer(1, 7.5), title])]
    rule_flow = HRFlowable(
        width="100%",
        thickness=0.8,
        color=styles.rule_color,
        spaceBefore=1.6,
        spaceAfter=4.2,
    )
    return [KeepTogether([Spacer(1, 7.5), title, rule_flow])]


def bullet(text: str, styles: StyleSet, marker: str = "•") -> Paragraph:
    return Paragraph(f"<bullet>{marker}</bullet>{esc(text)}", styles.bullet)


def two_col(left: str, left_style, right: str, right_style, *, left_ratio: float = 0.72) -> Table:
    """左右两栏：左侧标题 / 右侧时间地点，宽度按比例分配。"""
    table = Table(
        [[Paragraph(esc(left), left_style), Paragraph(esc(right), right_style)]],
        colWidths=[f"{int(left_ratio * 100)}%", f"{100 - int(left_ratio * 100)}%"],
    )
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
            ]
        )
    )
    return table


def header_block(profile: dict, styles: StyleSet, *, lang: str, photo_cache: dict | None = None) -> list:
    """简历头部：姓名 / 一句话定位 / 联系方式，可选照片放右上角。

    照片存在时用两栏表格（文字左、照片右上）；不存在时退化为普通段落，
    不产生任何多余空白——照片始终是可选的。
    装饰线在照片下方，保证头部与正文视觉分离。
    """
    basics = profile.get("basics") or {}
    flow: list = []

    text_flow: list = []
    if basics.get("name"):
        text_flow.append(Paragraph(esc(basics["name"]), styles.name))
    if basics.get("headline"):
        text_flow.append(Paragraph(esc(basics["headline"]), styles.headline))

    contacts = [v for v in (basics.get("phone"), basics.get("email"), basics.get("city")) if v]
    contacts += [str(l.get("url") or l.get("label") or "") for l in (basics.get("links") or []) if isinstance(l, dict)]
    contacts += [str(v) for v in (basics.get("extra") or [])]
    contacts = [c for c in contacts if c.strip()]
    if contacts:
        text_flow.append(Paragraph(esc("  |  ".join(contacts)), styles.contact))

    photo_flow = photo.make_flowable(
        str(basics.get("photo") or ""), PHOTO_BOX_W, PHOTO_BOX_H, cache=photo_cache
    )
    if photo_flow is not None and text_flow:
        gap = 5 * mm
        table = Table(
            [[text_flow, photo_flow]],
            colWidths=[None, PHOTO_BOX_W],
        )
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (0, 0), "TOP"),
                    ("VALIGN", (1, 0), (1, 0), "TOP"),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (0, 0), gap),
                    ("RIGHTPADDING", (1, 0), (1, 0), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        flow.append(table)
    elif text_flow:
        flow.extend(text_flow)
    elif photo_flow is not None:
        # 只有照片没有文字（极少见）：仍然显示照片，避免整块空白
        flow.append(photo_flow)

    if flow:
        flow.append(HRFlowable(width="100%", thickness=1.1, color=styles.rule_color, spaceBefore=5, spaceAfter=1))
    return flow


def keep(flowables: list) -> KeepTogether:
    return KeepTogether(flowables)


def spacer(height: float = 3) -> Spacer:
    return Spacer(1, height)

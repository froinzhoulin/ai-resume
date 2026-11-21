"""字体解析：优先嵌入本机中文字体（跨阅读器一致），退化到 CID 字体。

ReportLab 默认字体不含中文字形，必须显式注册。这里做三级降级：
  1) 本机 TTF/TTC（msyh/simsun/Deng 等），嵌入子集，任何阅读器都能显示；
  2) ReportLab 内置 CID 字体 STSong-Light（依赖阅读器自带中文字体）；
  3) 英文场景直接用 Helvetica。
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont

_WINDOWS_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_LINUX_FONT_DIRS = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]
_MAC_FONT_DIRS = [Path("/System/Library/Fonts"), Path("/Library/Fonts")]

# (文件名, TTC 内索引, 展示名)
_CJK_CANDIDATES: list[tuple[str, int]] = [
    ("msyh.ttc", 0),      # 微软雅黑
    ("msyh.ttf", 0),
    ("Deng.ttf", 0),      # 等线
    ("simsun.ttc", 0),    # 宋体
    ("simhei.ttf", 0),    # 黑体
    ("msjh.ttc", 0),      # 微软正黑（繁体）
    ("NotoSansCJK-Regular.ttc", 0),
    ("NotoSansSC-Regular.otf", 0),
    ("SourceHanSansSC-Regular.otf", 0),
    ("PingFang.ttc", 0),
    ("Hiragino Sans GB.ttc", 0),
]
_BOLD_CANDIDATES: list[tuple[str, int]] = [
    ("msyhbd.ttc", 0),
    ("Dengb.ttf", 0),
    ("simhei.ttf", 0),
    ("msjhbd.ttc", 0),
]

_lock = threading.RLock()
_state: dict[str, object] = {"resolved": False}
_custom_families: dict[str, tuple[str, str]] = {}


def _font_dirs() -> list[Path]:
    dirs = [_WINDOWS_FONTS, *_LINUX_FONT_DIRS, *_MAC_FONT_DIRS, Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
    return [d for d in dirs if d and d.exists()]


def _find(filename: str) -> Path | None:
    for d in _font_dirs():
        candidate = d / filename
        if candidate.exists():
            return candidate
        # 递归一层，兼容 Noto 的目录结构
        for sub in d.glob(f"*/{filename}"):
            return sub
    return None


def _register(name: str, path: Path, index: int) -> bool:
    try:
        pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=index))
        return True
    except Exception:  # noqa: BLE001 - 字体文件千奇百怪，失败就降级
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
            return True
        except Exception:  # noqa: BLE001
            return False


def resolve() -> dict[str, object]:
    """返回 {'regular': 字体名, 'bold': 字体名, 'has_cjk': bool, 'source': str}"""
    with _lock:
        if _state["resolved"]:
            return dict(_state)
        regular: str | None = None
        bold: str | None = None
        source = "none"

        for filename, index in _CJK_CANDIDATES:
            path = _find(filename)
            if path and _register("CJK", path, index):
                regular = "CJK"
                source = str(path)
                break
        if regular is None:
            try:
                pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
                regular = "STSong-Light"
                source = "cid:STSong-Light"
            except Exception:  # noqa: BLE001
                regular = "Helvetica"
                source = "helvetica"

        for filename, index in _BOLD_CANDIDATES:
            path = _find(filename)
            if path and _register("CJK-Bold", path, index):
                bold = "CJK-Bold"
                break
        if bold is None:
            bold = regular if regular != "Helvetica" else "Helvetica-Bold"

        _state.update({"regular": regular, "bold": bold, "has_cjk": regular != "Helvetica", "source": source, "resolved": True})
        return dict(_state)


def font_names(style: str = "regular") -> tuple[str, str]:
    """按模板偏好给出 (正文字体, 标题字体)。"""
    info = resolve()
    if style == "sans_en":
        return "Helvetica", "Helvetica-Bold"
    return str(info["regular"]), str(info["bold"])


def custom_font_names(family: str) -> tuple[str, str]:
    """Register optional CJK families once; fall back to the installed default."""
    if family == "sans":
        return font_names()
    with _lock:
        if family in _custom_families:
            return _custom_families[family]
        candidates = {
            "serif": [("simsun.ttc", 0), ("NotoSerifCJK-Regular.ttc", 0), ("SourceHanSerifSC-Regular.otf", 0)],
            "bold": [("simhei.ttf", 0), ("msyhbd.ttc", 0), ("NotoSansCJK-Bold.ttc", 0)],
        }.get(family, [])
        result = font_names()
        for filename, index in candidates:
            path = _find(filename)
            if path and _register(f"CJK-Custom-{family}", path, index):
                result = (f"CJK-Custom-{family}", f"CJK-Custom-{family}")
                break
        _custom_families[family] = result
        return result


def font_info() -> dict[str, object]:
    info = resolve()
    return {"regular": info["regular"], "bold": info["bold"], "has_cjk": info["has_cjk"], "source": info["source"]}


def has_han(text: str) -> bool:
    """是否包含汉字——决定该用中文字体还是英文字体。"""
    return any("\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" for ch in (text or ""))

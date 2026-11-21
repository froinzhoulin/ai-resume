"""导出服务：把简历/版本渲染为 PDF / DOCX 并落到 data/exports。

写入采用「先生成 .part 临时文件，成功后原子替换」：渲染中途失败（字体缺字形、
表格超宽、磁盘满等）不会留下半截文件，也不会出现在导出列表或被下载。
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .. import config
from ..render import base as render_base
from ..render import docx as docx_render
from ..render import pdf as pdf_render
from ..schemas import normalize_profile
from ..utils import norm_space, now_iso, now_stamp, safe_filename

PART_SUFFIX = ".part"


def _file_url(name: str) -> str:
    """文件名含中文，必须 URL 编码后才能放进 href。"""
    return "/files/" + quote(name, safe="")


def _out_path(filename: str) -> Path:
    """生成导出目标路径，文件名在目录内唯一。

    now_stamp() 在进程内严格递增，连续导出不会撞名；这里的 exists() 检查
    只是兜底（跨进程重启、或历史遗留文件恰好同名）。
    """
    stem = f"{now_stamp()}-{filename}"
    target = config.EXPORT_DIR / stem
    if not target.exists():
        return target
    base, suffix = target.stem, target.suffix
    for n in range(2, 100):
        candidate = config.EXPORT_DIR / f"{base}-{n}{suffix}"
        if not candidate.exists():
            return candidate
    return config.EXPORT_DIR / f"{base}-{uuid.uuid4().hex[:8]}{suffix}"


def atomic_path(target: str | Path) -> tuple[Path, Path]:
    """返回 (临时文件路径, 正式文件路径)。"""
    final = Path(target)
    return final.with_name(final.name + PART_SUFFIX), final


@contextmanager
def _atomic_output(target: Path) -> Iterator[Path]:
    """在临时路径上渲染，成功后原子替换目标；失败时清理临时文件。

    注意：这里假设调用方在临时路径上渲染（渲染器本身不做原子保护），
    因此必须先把渲染器的输出指向 part 路径。
    """
    part, final = atomic_path(target)
    part.parent.mkdir(parents=True, exist_ok=True)
    try:
        yield part
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    if not part.exists() or part.stat().st_size == 0:
        part.unlink(missing_ok=True)
        raise RuntimeError("渲染未产出有效文件")
    os.replace(part, final)


def cleanup_partials() -> int:
    """清理历史上残留的 .part 文件（进程被杀等极端情况）。"""
    removed = 0
    for path in config.EXPORT_DIR.glob(f"*{PART_SUFFIX}"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def export_pdf(
    profile: dict[str, Any],
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    page_size: str | None = None,
    footer: str = "",
    filename: str | None = None,
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = render_base.pick_lang(prof, lang, template)
    render_cfg = config.load_config().get("render") or {}
    page_size = (page_size or render_cfg.get("page_size") or "A4").upper()
    name = safe_filename(filename) if filename else pdf_render.default_filename(prof, template, lang)
    path = _out_path(name)
    with _atomic_output(path) as part:
        result = pdf_render.build_pdf(prof, part, template=template, lang=lang, page_size=page_size, footer=footer, custom_style=custom_style)
    result["kind"] = "pdf"
    result["display_name"] = name
    result["path"] = str(path)
    result["filename"] = path.name
    result["url"] = _file_url(path.name)
    return result


def export_docx(
    profile: dict[str, Any],
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    filename: str | None = None,
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = render_base.pick_lang(prof, lang, template)
    name = safe_filename(filename) if filename else docx_render.default_filename(prof, template, lang)
    path = _out_path(name)
    with _atomic_output(path) as part:
        result = docx_render.build_docx(prof, part, template=template, lang=lang, custom_style=custom_style)
    result["kind"] = "docx"
    result["display_name"] = name
    result["path"] = str(path)
    result["filename"] = path.name
    result["url"] = _file_url(path.name)
    return result


def export_both(profile: dict[str, Any], *, template: str = "cn_pro", lang: str | None = None, custom_style: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "pdf": export_pdf(profile, template=template, lang=lang, custom_style=custom_style),
        "docx": export_docx(profile, template=template, lang=lang, custom_style=custom_style),
    }


def list_exports(limit: int = 50) -> list[dict[str, Any]]:
    files = [
        p
        for p in config.EXPORT_DIR.glob("*")
        if p.is_file() and p.suffix != PART_SUFFIX and not p.name.endswith(PART_SUFFIX)
    ]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    files = files[:limit]
    out = []
    for path in files:
        if not path.is_file():
            continue
        out.append(
            {
                "filename": path.name,
                "kind": path.suffix.lstrip(".").lower(),
                "size": path.stat().st_size,
                "mtime": path.stat().st_mtime,
                "url": _file_url(path.name),
                "display_name": path.name.split("-", 1)[-1] if "-" in path.name else path.name,
            }
        )
    return out


def resolve_export(filename: str) -> Path | None:
    """安全解析导出文件路径（防目录穿越，并拒绝未完成的 .part 文件）。"""
    safe = Path(filename).name
    if safe.endswith(PART_SUFFIX):
        return None
    candidate = (config.EXPORT_DIR / safe).resolve()
    try:
        candidate.relative_to(config.EXPORT_DIR.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def delete_export(filename: str) -> bool:
    path = resolve_export(filename)
    if not path:
        return False
    path.unlink()
    return True


def suggest_version_name(profile: dict[str, Any], template: str, jd_title: str = "") -> str:
    date = now_iso()[:10]
    tail = norm_space(jd_title)[:20]
    label = {
        "cn_pro": "中文专业版", "cn_modern": "现代蓝绿",
        "cn_compact": "紧凑商务", "cn_warm": "暖色典雅",
        "en_min": "English Minimal",
        "custom": "自定义模板",
    }.get(template, template)
    return " · ".join(x for x in (date, tail or label, "") if x).strip(" ·")

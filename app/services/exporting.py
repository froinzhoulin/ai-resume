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
from ..render import custom as custom_render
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


def _normalize_export_name(filename: str, expected_ext: str) -> str:
    """规范化用户指定的导出文件名：强约束扩展名与长度，防止任意扩展名落盘。"""
    ext = expected_ext if expected_ext.startswith(".") else f".{expected_ext}"
    cleaned = safe_filename(filename).strip()
    if cleaned.lower().endswith(ext.lower()):
        stem = cleaned[: -len(ext)]
    else:
        stem = Path(cleaned).stem or cleaned
    stem = stem[:80].strip(" ._") or "resume"
    return safe_filename(f"{stem}{ext}")


def export_pdf(
    profile: dict[str, Any],
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    page_size: str | None = None,
    footer: str = "",
    filename: str | None = None,
    title: str = "",
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = render_base.pick_lang(prof, lang, template)
    render_cfg = config.load_config().get("render") or {}
    page_size = (page_size or render_cfg.get("page_size") or "A4").upper()
    name = (
        _normalize_export_name(filename, ".pdf")
        if filename
        else pdf_render.default_filename(prof, template, lang, title=title)
    )
    path = _out_path(name)
    with _atomic_output(path) as part:
        result = pdf_render.build_pdf(
            prof,
            part,
            template=template,
            lang=lang,
            page_size=page_size,
            footer=footer,
            document_title=title,
            custom_style=custom_style,
        )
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
    page_size: str | None = None,
    filename: str | None = None,
    title: str = "",
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    lang = render_base.pick_lang(prof, lang, template)
    render_cfg = config.load_config().get("render") or {}
    effective_page_size = (page_size or render_cfg.get("page_size") or "A4").upper()
    name = (
        _normalize_export_name(filename, ".docx")
        if filename
        else docx_render.default_filename(prof, template, lang, title=title)
    )
    path = _out_path(name)
    with _atomic_output(path) as part:
        result = docx_render.build_docx(
            prof,
            part,
            template=template,
            lang=lang,
            page_size=effective_page_size,
            document_title=title,
            custom_style=custom_style,
        )
    result["kind"] = "docx"
    result["display_name"] = name
    result["path"] = str(path)
    result["filename"] = path.name
    result["url"] = _file_url(path.name)
    return result


def export_both(
    profile: dict[str, Any],
    *,
    template: str = "cn_pro",
    lang: str | None = None,
    page_size: str | None = None,
    title: str = "",
    custom_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "pdf": export_pdf(profile, template=template, lang=lang, page_size=page_size, title=title, custom_style=custom_style),
        "docx": export_docx(profile, template=template, lang=lang, page_size=page_size, title=title, custom_style=custom_style),
    }


def list_exports(limit: int = 50) -> list[dict[str, Any]]:
    dated: list[tuple[float, int, Path]] = []
    for p in config.EXPORT_DIR.glob("*"):
        if p.suffix == PART_SUFFIX or p.name.endswith(PART_SUFFIX) or not p.is_file():
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        dated.append((st.st_mtime, st.st_size, p))
    dated.sort(key=lambda item: item[0], reverse=True)
    out = []
    for mtime, size, path in dated[:limit]:
        out.append(
            {
                "filename": path.name,
                "kind": path.suffix.lstrip(".").lower(),
                "size": size,
                "mtime": mtime,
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


def auto_fit_custom_style(
    profile: dict[str, Any],
    *,
    target_pages: int = 1,
    base_style: dict[str, Any] | None = None,
    lang: str | None = None,
    page_size: str | None = None,
) -> dict[str, Any]:
    """计算能将简历恰好排入 target_pages 页的最优自定义排版参数。"""
    prof = normalize_profile(profile)
    lang = render_base.pick_lang(prof, lang, "custom")
    render_cfg = config.load_config().get("render") or {}
    effective_page_size = (page_size or render_cfg.get("page_size") or "A4").upper()
    style = custom_render.normalize_custom_style(base_style)
    tmp_path = config.EXPORT_DIR / f".probe-{uuid.uuid4().hex[:10]}.pdf{PART_SUFFIX}"

    def _probe_pages(test_style: dict[str, Any]) -> int:
        try:
            res = pdf_render.build_pdf(
                prof,
                tmp_path,
                template="custom",
                lang=lang,
                page_size=effective_page_size,
                custom_style=test_style,
            )
            return int(res.get("pages") or 1)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    orig_pages = _probe_pages(style)
    if orig_pages == target_pages:
        best_style = dict(style)
        for scale in (style["font_scale"] + 5, style["font_scale"] + 10):
            if scale <= 120:
                cand = dict(style, font_scale=scale)
                if _probe_pages(cand) == target_pages:
                    best_style = cand
        return {
            "fitted": True,
            "target_pages": target_pages,
            "original_pages": orig_pages,
            "actual_pages": target_pages,
            "custom_style": best_style,
            "changes": [f"字号比例优化为 {best_style['font_scale']}%"] if best_style != style else ["已完美符合目标页数"],
        }

    if orig_pages < target_pages:
        for scale in (105, 110, 115, 120):
            cand = dict(style, font_scale=scale, density="spacious", margin_mm=max(style["margin_mm"], 18))
            p = _probe_pages(cand)
            if p == target_pages:
                return {
                    "fitted": True,
                    "target_pages": target_pages,
                    "original_pages": orig_pages,
                    "actual_pages": p,
                    "custom_style": cand,
                    "changes": ["字号放大至较宽松排版以契合目标页数"],
                }
        return {
            "fitted": False,
            "target_pages": target_pages,
            "original_pages": orig_pages,
            "actual_pages": orig_pages,
            "custom_style": style,
            "changes": ["内容量较少，无需强行填充至更多页数"],
        }

    candidates = [
        dict(style, density="compact"),
        dict(style, density="compact", margin_mm=14),
        dict(style, density="compact", margin_mm=13),
    ]
    for scale in (95, 90, 88, 85):
        candidates.append(dict(style, density="compact", margin_mm=14, font_scale=scale))
        candidates.append(dict(style, density="compact", margin_mm=13, font_scale=scale))
        candidates.append(dict(style, density="compact", margin_mm=12, font_scale=scale))

    best_match = None
    best_match_pages = target_pages
    min_pages_achieved = orig_pages
    best_loss_cand = candidates[-1]

    for cand in candidates:
        p = _probe_pages(cand)
        if p < min_pages_achieved:
            min_pages_achieved = p
            best_loss_cand = cand
        if p <= target_pages:
            best_match = cand
            best_match_pages = p
            break

    if best_match:
        changes = []
        if best_match["density"] != style["density"]:
            changes.append(f"内容密度：{style['density']} → {best_match['density']}")
        if best_match["margin_mm"] != style["margin_mm"]:
            changes.append(f"页边距：{style['margin_mm']}mm → {best_match['margin_mm']}mm")
        if best_match["font_scale"] != style["font_scale"]:
            changes.append(f"字号：{style['font_scale']}% → {best_match['font_scale']}%")
        return {
            "fitted": True,
            "target_pages": target_pages,
            "original_pages": orig_pages,
            "actual_pages": best_match_pages,
            "custom_style": best_match,
            "changes": changes or ["微调样式适配目标页数"],
        }

    return {
        "fitted": False,
        "target_pages": target_pages,
        "original_pages": orig_pages,
        "actual_pages": min_pages_achieved,
        "custom_style": best_loss_cand,
        "changes": [f"内容量过多，极限压缩后仍需 {min_pages_achieved} 页，建议适当精简要点"],
    }

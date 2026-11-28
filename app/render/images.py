"""图片工具：把图片字节解析为 ReportLab ImageReader 并读取原始尺寸。

单独抽出来是为了让 photo.py 与渲染层都不直接依赖 PIL——ReportLab 自带的
ImageReader 已能处理 PNG/JPEG/GIF/BMP，WebP 则依赖 Pillow（有则用，无则跳过）。
"""
from __future__ import annotations

import io
from typing import Any


def normalize_image_bytes(raw: bytes) -> bytes:
    """规范化图片字节：对带 EXIF 旋转标记的照片做摆正，并将 WebP 等非原生格式转为 PNG。

    普通正向 JPEG/PNG 直接原样返回，避免不必要的重编码损失；Pillow 不可用时原样返回。
    """
    if not raw:
        return raw
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            exif = img.getexif()
            orientation = exif.get(274, 1) if exif else 1
            needs_convert = fmt not in ("JPEG", "PNG", "GIF", "BMP")
            if orientation == 1 and not needs_convert:
                return raw
            fixed = ImageOps.exif_transpose(img)
            buffer = io.BytesIO()
            if fmt == "JPEG" and not needs_convert:
                fixed.convert("RGB").save(buffer, format="JPEG", quality=92)
            else:
                mode = "RGBA" if "A" in fixed.getbands() else "RGB"
                fixed.convert(mode).save(buffer, format="PNG")
            return buffer.getvalue()
    except Exception:  # noqa: BLE001
        return raw


def open_image(raw: bytes) -> Any:
    """解析图片字节，失败返回 None。"""
    if not raw:
        return None
    from reportlab.lib.utils import ImageReader

    normalized = normalize_image_bytes(raw)
    try:
        return ImageReader(io.BytesIO(normalized))
    except Exception:  # noqa: BLE001
        pass
    # 兜底：直接用 Pillow 转成 RGB PNG
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(io.BytesIO(raw)) as img:
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:  # noqa: BLE001
                pass
            buffer = io.BytesIO()
            img.convert("RGB").save(buffer, format="PNG")
            buffer.seek(0)
            return ImageReader(buffer)
    except Exception:  # noqa: BLE001
        return None

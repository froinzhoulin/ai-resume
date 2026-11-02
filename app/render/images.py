"""图片工具：把图片字节解析为 ReportLab ImageReader 并读取原始尺寸。

单独抽出来是为了让 photo.py 与渲染层都不直接依赖 PIL——ReportLab 自带的
ImageReader 已能处理 PNG/JPEG/GIF/BMP，WebP 则依赖 Pillow（有则用，无则跳过）。
"""
from __future__ import annotations

import io
from typing import Any


def open_image(raw: bytes) -> Any:
    """解析图片字节，失败返回 None。"""
    if not raw:
        return None
    from reportlab.lib.utils import ImageReader

    try:
        return ImageReader(io.BytesIO(raw))
    except Exception:  # noqa: BLE001
        pass
    # ReportLab 原生不认 WebP 等格式时，尝试借助 Pillow 转成 PNG
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(io.BytesIO(raw)) as img:
            # 手机照片常带 EXIF 方向标记，转 PNG 前先摆正，否则横竖颠倒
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


def sniff_format(raw: bytes) -> str:
    """按魔数判断图片格式，用于给上传文件起合适的后缀。"""
    if raw[:3] == b"\xff\xd8\xff":
        return "jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if raw[:2] == b"BM":
        return "bmp"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return "png"

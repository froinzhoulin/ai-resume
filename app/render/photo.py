"""简历照片（可选）：从 data URL / HTTP(S) / 本地路径加载并等比缩放到指定框内。

设计要点：
  · 照片完全可选。`basics.photo` 为空、路径失效、格式不支持时**静默跳过**，
    绝不因为一张照片让整份简历导出失败——这是最容易踩的坑。
  · 支持三种来源：`data:image/...;base64,...`（编辑器上传后直接内嵌，无需落盘）、
    `http(s)://`（外链头像）、本地文件路径或 /files/ 下的相对路径。
  · 统一按「框内等比缩放」计算尺寸，避免竖图被拉伸变形。
"""
from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import re
import socket
import urllib.parse
import urllib.request
from pathlib import Path

DATA_URL_RE = re.compile(r"^data:image/(png|jpe?g|gif|webp|bmp);base64,(.+)$", re.IGNORECASE | re.DOTALL)

# 导出时读取外链的超时，避免一份简历因为外链头像卡住整个请求
REMOTE_TIMEOUT = 8
MAX_BYTES = 12 * 1024 * 1024

# data URL 是 base64 文本，长度约为解码后字节数的 4/3；先按文本长度粗筛，
# 避免为了判断大小而把几百 MB 的字符串整个解码进内存。
DATA_URL_MAX_CHARS = (MAX_BYTES // 3) * 4 + 1024


class PhotoError(RuntimeError):
    pass


# 常见代理/TUN 模式（如 Clash/Mihomo）分配的 Fake-IP 段 (RFC 2544)，用于代理外网域名
_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _is_public_host(host: str) -> bool:
    """判定主机是否可安全外联（SSRF 防护）。

    简历照片的 URL 完全由用户输入控制，服务端会主动发起请求。若不加限制，
    就成为一个 SSRF 跳板：可探测内网服务、读取云元数据（169.254.169.254）等。
    这里解析出所有 IP，只要有一个落在回环/私网/链路本地/保留段就拒绝。
    """
    if not host:
        return False
    # 显式拒绝常见本地主机名
    if host.lower() in ("localhost", "localhost.localdomain", "127.0.0.1", "::1", "[::1]"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    if not infos:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr.split("%")[0])  # 去掉 IPv6 scope id
        except ValueError:
            return False
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if ip.version == 4 and ip in _FAKE_IP_NET:
            continue
        # not ip.is_global 会同时拦截 RFC 6598 运营商级 NAT（如阿里云元数据 100.100.100.200）及所有保留/内网段
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False
    return True


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重定向也必须重新校验目标，否则 302 到内网即可绕过白名单。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme not in ("http", "https") or not _is_public_host(parsed.hostname or ""):
            raise PhotoError(f"重定向目标被拒绝：{newurl[:80]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_remote(url: str) -> bytes:
    """外链照片读取。

    已知残留风险：DNS rebinding TOCTOU（_is_public_host 校验与实际连接各解析一次 DNS）。
    本地单用户威胁模型下可接受；若公网部署，需把校验通过的 IP 绑定到实际连接。
    """
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        raise PhotoError(f"仅支持 http/https 外链：{parsed.scheme or '(空)'}")
    if not _is_public_host(parsed.hostname or ""):
        # 回环/私网/链路本地一律拒绝，避免成为内网探测跳板
        raise PhotoError(f"外链主机不允许访问（内网/本地地址）：{parsed.hostname}")
    opener = urllib.request.build_opener(_SafeRedirectHandler)
    req = urllib.request.Request(url, headers={"User-Agent": "ai-resume/1.0"})
    with opener.open(req, timeout=REMOTE_TIMEOUT) as resp:
        if resp.status != 200:
            raise PhotoError(f"HTTP {resp.status}")
        return resp.read(MAX_BYTES)


def _read_limited(path: Path) -> bytes:
    """流式限量读取：本地文件同样遵守 MAX_BYTES，不能先整体读进内存再截断。"""
    chunks: list[bytes] = []
    remaining = MAX_BYTES
    with path.open("rb") as fh:
        while remaining > 0:
            chunk = fh.read(min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    return b"".join(chunks)


def _read_local(value: str) -> bytes | None:
    """本地路径白名单：resolve 后必须落在 UPLOAD_DIR 或 EXPORT_DIR 内，防穿越读取数据库/配置。

    支持 /files/xxx.png 与 uploads/xxx.png 写法，拒绝 DATA_DIR 下其他敏感文件（如 app.db、config.json）。
    """
    from .. import config

    cleaned = value.replace("\\", "/").lstrip("/")
    candidates = [
        config.DATA_DIR / cleaned,
        config.DATA_DIR / cleaned.replace("files/", "uploads/", 1),
        config.UPLOAD_DIR / cleaned,
    ]
    allowed_roots = (config.UPLOAD_DIR.resolve(), config.EXPORT_DIR.resolve())
    for base_child in candidates:
        try:
            path = base_child.resolve()
        except OSError:
            continue
        if not any(_is_within(path, root) for root in allowed_roots):
            continue
        try:
            if path.is_file():
                return _read_limited(path)
        except OSError:
            continue
    return None


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def load_bytes(value: str) -> bytes:
    """把任意形式的照片引用解析为图片字节。"""
    text = (value or "").strip()
    if not text:
        raise PhotoError("照片为空")

    matched = DATA_URL_RE.match(text)
    if matched:
        payload = matched.group(2)
        if len(payload) > DATA_URL_MAX_CHARS:
            raise PhotoError(
                f"照片过大（base64 长度 {len(payload) // 1024 // 1024}MB，上限 {MAX_BYTES // 1024 // 1024}MB）"
            )
        try:
            raw = base64.b64decode(payload, validate=False)
        except (binascii.Error, ValueError) as exc:
            raise PhotoError(f"data URL 解码失败：{exc}") from exc
        if len(raw) > MAX_BYTES:
            raise PhotoError(f"照片过大（{len(raw) // 1024 // 1024}MB，上限 {MAX_BYTES // 1024 // 1024}MB）")
        return raw

    if text.startswith(("http://", "https://")):
        return _read_remote(text)

    data = _read_local(text)
    if data is None:
        raise PhotoError(f"找不到照片文件：{text[:80]}")
    return data


def image_dimensions(raw: bytes) -> tuple[float, float]:
    """读取图片摆正（EXIF 转置）后的原始像素尺寸，失败返回 (0, 0)。

    ReportLab 的 ImageReader 只在需要时才解析数据，创建后立刻读 width/height
    并不可靠（可能返回 None），这里优先用 PIL（含 EXIF 方向校正），退化再试 ImageReader。
    """
    if not raw:
        return 0.0, 0.0
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(io.BytesIO(raw)) as img:
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:  # noqa: BLE001
                pass
            return float(img.width), float(img.height)
    except Exception:  # noqa: BLE001
        pass
    try:
        from reportlab.lib.utils import ImageReader

        reader = ImageReader(io.BytesIO(raw))
        width, height = reader.getSize()
        return float(width), float(height)
    except Exception:  # noqa: BLE001
        return 0.0, 0.0


def scaled_size(width: float, height: float, max_w: float, max_h: float) -> tuple[float, float]:
    """把 width×height 等比缩放进 max_w × max_h 框内。

    尺寸未知时按框内接一个正方形返回（保守选择），绝不返回整个框——
    后者会把方形照片拉成长方形。
    """
    if width <= 0 or height <= 0:
        side = min(max_w, max_h)
        return side, side
    ratio = min(max_w / width, max_h / height)
    return width * ratio, height * ratio


def make_flowable(value: str, max_w: float, max_h: float, *, cache: dict | None = None):
    """返回一个可放入 Platypus 文档的 Image，失败返回 None（照片可选，不阻断导出）。

    cache 用于同一次导出内复用已解析的字节（同一份简历可能渲染两遍）。
    """
    if not (value or "").strip():
        return None
    cache = cache if cache is not None else {}
    key = value.strip()
    try:
        from reportlab.platypus import Image

        from . import images as image_utils

        raw = cache.get(key)
        if raw is None:
            raw = load_bytes(key)
            if not raw:
                return None
            # 统一完成 EXIF 方向摆正与 WebP -> PNG 转换，避免 ReportLab 倒图或报错
            raw = image_utils.normalize_image_bytes(raw)
            cache[key] = raw

        width, height = image_dimensions(raw)
        source: object = io.BytesIO(raw)
        if width <= 0 or height <= 0:
            reader = image_utils.open_image(raw)
            if reader is None:
                return None
            width, height = reader.getSize()
            source = reader
        if width <= 0 or height <= 0:
            return None

        draw_w, draw_h = scaled_size(width, height, max_w, max_h)
        flow = Image(source, width=draw_w, height=draw_h)
        flow.hAlign = "RIGHT"
        return flow
    except Exception:  # noqa: BLE001 - 照片是可选装饰，任何问题都不应影响导出
        return None

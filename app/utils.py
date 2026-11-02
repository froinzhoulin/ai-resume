"""通用工具：时间、文本、JSON、ID。"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable

_stamp_lock = threading.Lock()
_last_stamp: str | None = None

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#./-]*|\d+(?:\.\d+)?%?|[\u4e00-\u9fff]")
SENT_SPLIT_RE = re.compile(r"[。！？；;\n]+|(?<=[.!?])\s+")
WS_RE = re.compile(r"[ \t\u3000]+")


def now_iso() -> str:
    """本地时间的 ISO 字符串（秒级，直接可读）。"""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def now_stamp() -> str:
    """紧凑时间戳（毫秒精度），用于导出/备份文件名。

    在进程内严格递增：同一毫秒内连续调用会得到不同的值，
    否则连续两次导出会撞到同一路径、互相覆盖。
    """
    global _last_stamp
    with _stamp_lock:
        now = datetime.now()
        stamp = now.strftime("%Y%m%dT%H%M%S") + f"{now.microsecond // 1000:03d}"
        if _last_stamp is not None and stamp <= _last_stamp:
            # 同一毫秒（或系统时钟回拨）则在上一个值上进位，保证严格递增
            head, ms = _last_stamp[:14], int(_last_stamp[14:])
            ms += 1
            if ms > 999:
                head = (datetime.strptime(head, "%Y%m%dT%H%M%S") + timedelta(seconds=1)).strftime(
                    "%Y%m%dT%H%M%S"
                )
                ms = 0
            stamp = head + f"{ms:03d}"
        _last_stamp = stamp
        return stamp


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def jloads(text: str | None, default: Any) -> Any:
    if not text:
        return default
    if isinstance(text, (dict, list)):
        return text
    try:
        val = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return default
    return default if val is None else val


def jdumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def norm_space(text: str) -> str:
    """归一化空白，保留段落换行。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(WS_RE.sub(" ", line).strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def fullwidth_to_half(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def sha1(text: str) -> str:
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def slug_fingerprint(*parts: str) -> str:
    """岗位指纹：小写、去空白与标点后拼接哈希（4.2 去重归一化）。"""
    cleaned = []
    for part in parts:
        s = fullwidth_to_half(norm_space(part or "")).lower()
        s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)
        cleaned.append(s)
    return sha1("|".join(cleaned))


def tokens(text: str) -> list[str]:
    """统一分词：英文按词，中文按字（无需第三方分词器即可离线匹配）。"""
    return [t.lower() for t in WORD_RE.findall(fullwidth_to_half(text or ""))]


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in SENT_SPLIT_RE.split(norm_space(text or ""))]
    return [p for p in parts if p]


def dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        k = (it or "").strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


def pct(num: float, den: float, default: float = 0.0) -> float:
    if not den:
        return default
    return round(num / den * 100, 1)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def truncate(text: str, limit: int = 160) -> str:
    text = norm_space(text or "").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def safe_filename(name: str, fallback: str = "file") -> str:
    """生成安全的下载文件名（保留中文，去掉路径与非法字符）。"""
    name = norm_space(name or "").replace("/", "-").replace("\\", "-")
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "", name).strip(" .")
    return name or fallback

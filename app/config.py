"""全局配置：路径、默认值、LLM 设置读写（本地优先，全部落在 data/ 目录）。"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent


def _default_data_dir() -> Path:
    """源码目录运行时使用项目下 data/；打包安装至 site-packages 时自动切到用户数据目录。"""
    if "site-packages" in {p.lower() for p in BASE_DIR.parts}:
        user_root = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share"))
        return user_root / "ai-resume" / "data"
    return BASE_DIR / "data"


DATA_DIR = Path(os.environ.get("AI_RESUME_DATA") or _default_data_dir())
DB_PATH = DATA_DIR / "app.db"
CONFIG_PATH = DATA_DIR / "config.json"
EXPORT_DIR = DATA_DIR / "exports"
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = DATA_DIR / "backups"

for _d in (DATA_DIR, EXPORT_DIR, UPLOAD_DIR, BACKUP_DIR):
    _d.mkdir(parents=True, exist_ok=True)

_lock = threading.RLock()


class ConfigError(RuntimeError):
    """The saved configuration cannot be read safely."""

DEFAULT_CONFIG: dict[str, Any] = {
    # 5.3 LLM 接入：OpenAI 兼容接口；留空则全部走规则引擎降级
    # 注意：环境变量 AI_RESUME_LLM_* 在 load_config() 读取时动态兜底，绝不把环境变量里的 API Key 落盘写进 config.json
    "llm": {
        "base_url": "",
        "api_key": "",
        "model": "gpt-4o-mini",
        "timeout": 60,
        "temperature": 0.3,
    },
    # 2.4 语义相似度：off=纯统计（默认，离线秒级）/ api=OpenAI兼容 Embedding 向量增强
    "embedding": {
        "mode": "off",
        "model": "text-embedding-3-small",
        "base_url": "",
        "api_key": "",
        "budget_seconds": 90,
    },
    # 2.2 扫描件 OCR 兜底：需要本机安装 tesseract 并 pip install pytesseract pillow
    "ocr": {"enabled": False, "lang": "chi_sim+eng", "tesseract_cmd": ""},
    # 渲染
    "render": {
        "default_template": "cn_pro",
        "page_size": "A4",
        "font_regular": "",
        "font_bold": "",
    },
    # 4.10 预留：投递节流（MVP 不做自动投递，仅记录参数）
    "delivery": {"daily_limit": 10, "min_delay_sec": 30, "max_delay_sec": 120},
    "ui": {"page_size": 20},
}


def _mask(key: str) -> str:
    """API Key 脱敏：长 key 保留末 4 位，短 key 只保留末 1 位。

    前端据此判断「已配置」，并把脱敏值原样回传时由 API 层保留旧 key
    （见 routers/api.py::put_config），所以脱敏值本身不能等于原 key——
    连单字符 key 也要打码，否则等于没脱敏。
    """
    if not key:
        return ""
    keep = 4 if len(key) > 4 else (1 if len(key) > 1 else 0)
    masked = "*" * (len(key) - keep)
    if keep:
        masked += key[-keep:]
    return masked


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _load_persisted_config() -> dict[str, Any]:
    """读取落盘配置（与 DEFAULT_CONFIG 合并），不混入运行时环境变量密钥。"""
    with _lock:
        if not CONFIG_PATH.exists():
            save_config(DEFAULT_CONFIG)
            return json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise ConfigError("配置文件无法读取，请修复 data/config.json") from exc
        if not isinstance(raw, dict):
            raise ConfigError("配置文件格式错误，请修复 data/config.json")
        return _deep_merge(DEFAULT_CONFIG, raw)


def _apply_env_fallbacks(cfg: dict[str, Any]) -> dict[str, Any]:
    """把环境变量作为空字段的运行时兜底，避免把敏感环境变量持久化到磁盘。"""
    out = _deep_merge({}, cfg)
    llm_cfg = dict(out.get("llm") or {})
    if not llm_cfg.get("base_url") and os.environ.get("AI_RESUME_LLM_BASE_URL"):
        llm_cfg["base_url"] = os.environ["AI_RESUME_LLM_BASE_URL"]
    if not llm_cfg.get("api_key") and os.environ.get("AI_RESUME_LLM_API_KEY"):
        llm_cfg["api_key"] = os.environ["AI_RESUME_LLM_API_KEY"]
    if (not llm_cfg.get("model") or llm_cfg.get("model") == DEFAULT_CONFIG["llm"]["model"]) and os.environ.get(
        "AI_RESUME_LLM_MODEL"
    ):
        llm_cfg["model"] = os.environ["AI_RESUME_LLM_MODEL"]
    out["llm"] = llm_cfg
    return out


def load_config() -> dict[str, Any]:
    return _apply_env_fallbacks(_load_persisted_config())


def save_config(cfg: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        merged = _deep_merge(DEFAULT_CONFIG, cfg or {})
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONFIG_PATH)
        return _apply_env_fallbacks(merged)


def update_config(patch: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        return save_config(_deep_merge(_load_persisted_config(), patch or {}))


def public_config() -> dict[str, Any]:
    """给前端用的配置：API Key 脱敏。

    脱敏必须保证「短 key 也不泄漏」：key 长度 <= 4 时保留末位、其余全部打码，
    否则形如 "abcd" 的短 key 会被原样返回，等于没脱敏。
    """
    cfg = load_config()
    llm = dict(cfg.get("llm") or {})
    key = llm.get("api_key") or ""
    llm["api_key_set"] = bool(key)
    llm["api_key"] = _mask(key)

    emb = dict(cfg.get("embedding") or {})
    emb_key = emb.get("api_key") or ""
    emb["api_key_set"] = bool(emb_key)
    emb["api_key"] = _mask(emb_key)

    return {
        "llm": llm,
        "embedding": emb,
        "ocr": cfg.get("ocr"),
        "render": cfg.get("render"),
        "delivery": cfg.get("delivery"),
        "ui": cfg.get("ui"),
    }

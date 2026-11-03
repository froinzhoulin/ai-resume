"""模块 5.3：LLM 接入（OpenAI 兼容接口，零第三方依赖，纯 urllib）。

设计原则：LLM 是增强项而非依赖。未配置 / 超时 / 报错时，上层自动降级到规则引擎，
并把失败原因记录到 llm_calls 表，前端可见。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import config, db
from .utils import now_iso


class LLMError(RuntimeError):
    pass


def llm_settings() -> dict[str, Any]:
    return config.load_config().get("llm") or {}


def is_configured() -> bool:
    cfg = llm_settings()
    return bool((cfg.get("base_url") or "").strip() and (cfg.get("model") or "").strip())


def _endpoint(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise LLMError("未配置 Base URL")
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        # urlopen 会照单全收 file:// 等 scheme，等于把本地文件读回来当响应
        raise LLMError(f"Base URL 仅支持 http/https：{base}")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    if "/v1" in base:
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _audit(scene: str, model: str, ok: bool, duration_ms: int, error: str = "") -> None:
    try:
        db.execute(
            "INSERT INTO llm_calls (scene, model, ok, duration_ms, error, created_at) VALUES (?,?,?,?,?,?)",
            (scene, model, 1 if ok else 0, duration_ms, error[:400], now_iso()),
        )
    except Exception:  # noqa: BLE001
        pass


def chat(
    messages: list[dict[str, str]],
    *,
    scene: str = "generic",
    json_mode: bool = False,
    max_tokens: int = 1200,
) -> str:
    return chat_with_tools(messages, scene=scene, json_mode=json_mode, max_tokens=max_tokens)["content"]


def chat_with_tools(
    messages: list[dict[str, Any]],
    *,
    scene: str = "generic",
    json_mode: bool = False,
    max_tokens: int = 1200,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """调用 OpenAI 兼容接口，返回 {"content": str, "tool_calls": [...]}。

    tools 为空时等价于 chat()；传了 tools 则模型可能返回 tool_calls
    （function calling），调用方执行工具后把结果回传，继续对话。
    """
    cfg = llm_settings()
    if not is_configured():
        raise LLMError("未配置 LLM（设置页填写 Base URL / Model 即可启用）")
    payload: dict[str, Any] = {
        "model": cfg.get("model"),
        "messages": messages,
        "temperature": float(cfg["temperature"]) if cfg.get("temperature") is not None else 0.3,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    request = urllib.request.Request(_endpoint(cfg.get("base_url") or ""), data=data, headers=headers, method="POST")

    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=float(cfg.get("timeout") or 60)) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), f"HTTP {exc.code}: {detail}")
        raise LLMError(f"LLM 返回 HTTP {exc.code}：{detail}") from exc
    except Exception as exc:
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), str(exc))
        raise LLMError(f"LLM 调用失败：{exc}") from exc

    try:
        message = body["choices"][0]["message"]
        content = message.get("content") or ""
    except (KeyError, IndexError, TypeError) as exc:
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), f"响应结构异常: {str(body)[:200]}")
        raise LLMError(f"LLM 响应结构异常：{str(body)[:200]}") from exc

    tool_calls: list[dict[str, Any]] = []
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") or {}
        raw_args = fn.get("arguments") or "{}"
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {}
        else:
            args = raw_args
        tool_calls.append(
            {
                "id": call.get("id") or "",
                "name": str(fn.get("name") or ""),
                "arguments": args if isinstance(args, dict) else {},
            }
        )
    _audit(scene, str(cfg.get("model")), True, int((time.perf_counter() - started) * 1000))
    return {"content": content, "tool_calls": tool_calls}


def extract_json(text: str) -> Any:
    """从模型输出中稳健地取出 JSON（容忍 ```json 包裹与前后废话）。"""
    if not text:
        raise LLMError("空响应")
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = cleaned.find(opener)
        end = cleaned.rfind(closer)
        if start >= 0 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("无法解析模型返回的 JSON")


def chat_json(messages: list[dict[str, str]], *, scene: str = "generic", max_tokens: int = 1400) -> Any:
    return extract_json(chat(messages, scene=scene, json_mode=True, max_tokens=max_tokens))


def recent_calls(limit: int = 20) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT scene, model, ok, duration_ms, error, created_at FROM llm_calls ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


def status() -> dict[str, Any]:
    cfg = llm_settings()
    return {
        "configured": is_configured(),
        "model": cfg.get("model") or "",
        "base_url": cfg.get("base_url") or "",
        "recent": recent_calls(10),
    }

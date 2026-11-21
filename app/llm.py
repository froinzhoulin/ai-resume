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
from collections.abc import Iterator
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
    timeout: float | None = None,
) -> str:
    return chat_with_tools(
        messages, scene=scene, json_mode=json_mode, max_tokens=max_tokens, timeout=timeout
    )["content"]


def stream_chat(
    messages: list[dict[str, Any]],
    *,
    scene: str = "generic",
    max_tokens: int = 1200,
    timeout: float | None = None,
) -> Iterator[str]:
    """流式调用 OpenAI 兼容接口，逐 chunk 产生文本。"""
    cfg = llm_settings()
    if not is_configured():
        raise LLMError("未配置 LLM（设置页填写 Base URL / Model 即可启用）")
    payload: dict[str, Any] = {
        "model": cfg.get("model"),
        "messages": messages,
        "temperature": float(cfg["temperature"]) if cfg.get("temperature") is not None else 0.3,
        "max_tokens": max_tokens,
        "stream": True,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    request = urllib.request.Request(_endpoint(cfg.get("base_url") or ""), data=data, headers=headers, method="POST")

    started = time.perf_counter()
    effective_timeout = float(timeout) if timeout is not None else float(cfg.get("timeout") or 60)
    try:
        resp = urllib.request.urlopen(request, timeout=effective_timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), f"HTTP {exc.code}: {detail}")
        raise LLMError(f"LLM 返回 HTTP {exc.code}：{detail}") from exc
    except Exception as exc:
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), str(exc))
        raise LLMError(f"LLM 调用失败：{exc}") from exc

    full_chunks: list[str] = []
    with resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", "replace").strip()
            if not line:
                continue
            if line.startswith("data:"):
                payload_str = line[5:].strip()
                if payload_str == "[DONE]":
                    break
                try:
                    chunk_data = json.loads(payload_str)
                    choices = chunk_data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content_piece = delta.get("content") or ""
                    if content_piece:
                        full_chunks.append(content_piece)
                        yield content_piece
                except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                    continue

    _audit(scene, str(cfg.get("model")), True, int((time.perf_counter() - started) * 1000))


def chat_with_tools(
    messages: list[dict[str, Any]],
    *,
    scene: str = "generic",
    json_mode: bool = False,
    max_tokens: int = 1200,
    tools: list[dict[str, Any]] | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """调用 OpenAI 兼容接口，返回 {"content": str, "tool_calls": [...]}。

    tools 为空时等价于 chat()；传了 tools 则模型可能返回 tool_calls
    （function calling），调用方执行工具后把结果回传，继续对话。

    timeout 显式指定时覆盖配置里的默认值（长输出场景如简历点评需要更长时间）。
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
        effective_timeout = float(timeout) if timeout is not None else float(cfg.get("timeout") or 60)
        with urllib.request.urlopen(request, timeout=effective_timeout) as resp:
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
        finish_reason = body["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError) as exc:
        _audit(scene, str(cfg.get("model")), False, int((time.perf_counter() - started) * 1000), f"响应结构异常: {str(body)[:200]}")
        raise LLMError(f"LLM 响应结构异常：{str(body)[:200]}") from exc

    # 推理型模型（deepseek-r1 / o1 / v4 等）的思考过程也计入 max_tokens。
    # 额度不够时 token 全耗在 reasoning_content 上，content 为空、finish_reason=length，
    # 表面看就是「模型返回空响应」，极难排查。这里明确报出来。
    if not content and finish_reason == "length":
        reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
        hint = f"（已消耗约 {len(reasoning)} 字推理内容）" if reasoning else ""
        _audit(
            scene,
            str(cfg.get("model")),
            False,
            int((time.perf_counter() - started) * 1000),
            f"输出被 max_tokens={max_tokens} 截断，content 为空{hint}",
        )
        raise LLMError(
            f"模型输出被 max_tokens={max_tokens} 截断，没有产出正文{hint}。"
            "推理型模型的思考过程也占额度，请调大 max_tokens 或换用非推理模型。"
        )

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


def chat_json(
    messages: list[dict[str, str]],
    *,
    scene: str = "generic",
    max_tokens: int = 1400,
    timeout: float | None = None,
) -> Any:
    return extract_json(chat(messages, scene=scene, json_mode=True, max_tokens=max_tokens, timeout=timeout))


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


def _models_endpoint(base_url: str) -> str:
    """把 Base URL 推导成 /models 端点。

    OpenAI 兼容服务的约定是 `GET {base}/v1/models`，
    兼容用户填 `https://x.com/v1`、`https://x.com` 两种写法。
    """
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise LLMError("未配置 Base URL")
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        raise LLMError(f"Base URL 仅支持 http/https：{base}")
    # 用户可能直接填了 chat/completions 或 models 地址，退回到同级的 /models
    for suffix in ("/chat/completions", "/completions", "/models"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    if base.endswith("/v1"):
        return base + "/models"
    if "/v1" in base:
        # 形如 https://host/v1/xxx → 截到 /v1
        idx = base.find("/v1") + len("/v1")
        return base[:idx] + "/models"
    return base + "/v1/models"


def list_models(
    base_url: str = "",
    api_key: str = "",
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """拉取服务端可用模型列表（OpenAI 兼容 `GET /v1/models`）。

    - base_url / api_key 留空时用已保存的配置（这样设置页点「获取模型」不用重填 Key）
    - 返回值做归一化：不同厂商字段略有出入（id / name / model），统一成 id + 展示名
    - 按 id 排序，优先把常见对话模型排在前面
    """
    cfg = llm_settings()
    base = (base_url or cfg.get("base_url") or "").strip()
    key = (api_key or cfg.get("api_key") or "").strip()
    if not base:
        raise LLMError("请先填写 Base URL")

    url = _models_endpoint(base)
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, headers=headers, method="GET")

    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:200]
        _audit("list_models", "-", False, int((time.perf_counter() - started) * 1000), f"HTTP {exc.code}: {detail}")
        if exc.code in (401, 403):
            raise LLMError(f"认证失败（HTTP {exc.code}）：请检查 API Key 是否正确") from exc
        raise LLMError(f"获取模型列表失败（HTTP {exc.code}）：{detail}") from exc
    except Exception as exc:
        _audit("list_models", "-", False, int((time.perf_counter() - started) * 1000), str(exc))
        raise LLMError(f"获取模型列表失败：{exc}") from exc
    _audit("list_models", "-", True, int((time.perf_counter() - started) * 1000))

    raw = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        raise LLMError("服务端返回格式不认识（期望 {\"data\": [...]}）")

    models: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            mid, label = item, item
        elif isinstance(item, dict):
            mid = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
            label = str(item.get("name") or item.get("display_name") or mid).strip()
        else:
            continue
        if not mid or mid in seen:
            continue
        seen.add(mid)
        models.append({"id": mid, "label": label or mid})

    if not models:
        raise LLMError("服务端返回了空列表（可能这个端点不支持 /models）")

    # 排序：常见的对话模型优先，其余按字母序，避免 embed/tts 之类混在最上面
    def rank(m: dict[str, str]) -> tuple[int, str]:
        low = m["id"].lower()
        if any(k in low for k in ("embed", "tts", "whisper", "dall", "moderation", "rerank")):
            return (2, low)
        if any(k in low for k in ("chat", "instruct", "qwen", "gpt", "glm", "deepseek", "claude", "llama", "mistral")):
            return (0, low)
        return (1, low)

    models.sort(key=rank)
    return {"base_url": base, "endpoint": url, "count": len(models), "models": models}

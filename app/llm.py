"""模块 5.3：LLM 接入（OpenAI 兼容接口，零第三方依赖，纯 urllib）。

设计原则：LLM 是增强项而非依赖。未配置 / 超时 / 报错时，上层自动降级到规则引擎，
并把失败原因记录到 llm_calls 表，前端可见。
"""
from __future__ import annotations

import json
import math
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


def _normalize_base(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise LLMError("未配置 Base URL")
    # urlopen 会照单全收 file:// 等 scheme，等于把本地文件读回来当响应。
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        raise LLMError(f"Base URL 仅支持不带查询参数的 http/https 地址：{base}")
    return base


def _api_root(base_url: str) -> str:
    """统一剥离已知端点；/v1 后的兼容路径截到 /v1，避免重复拼接。"""
    base = _normalize_base(base_url)
    for suffix in ("/chat/completions", "/completions", "/models", "/embeddings"):
        if base.endswith(suffix):
            return base[: -len(suffix)]
    idx = base.find("/v1/")
    if idx >= 0:
        return base[: idx + len("/v1")]
    return base


def _service_endpoint(base_url: str, endpoint: str) -> str:
    root = _api_root(base_url)
    if root.endswith("/v1") or "/v1/" in root:
        return f"{root}/{endpoint}"
    return f"{root}/v1/{endpoint}"


def _endpoint(base_url: str) -> str:
    return _service_endpoint(base_url, "chat/completions")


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
    """把 Base URL 推导成 OpenAI 兼容 /models 端点。"""
    return _service_endpoint(base_url, "models")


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


def _embeddings_endpoint(base_url: str) -> str:
    """把 Base URL 推导成 /embeddings 端点。"""
    return _service_endpoint(base_url, "embeddings")


def validate_embedding_vector(value: Any) -> list[float]:
    if not isinstance(value, list) or not value:
        raise LLMError("Embedding 响应缺少有效向量数据")
    try:
        vector = [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise LLMError("Embedding 向量包含非数值数据") from exc
    if not all(math.isfinite(item) for item in vector):
        raise LLMError("Embedding 向量包含 NaN 或无穷大")
    if not any(item != 0 for item in vector):
        raise LLMError("Embedding 服务返回了零向量")
    return vector


def cosine_embedding(v1: list[float], v2: list[float]) -> float:
    left, right = validate_embedding_vector(v1), validate_embedding_vector(v2)
    if len(left) != len(right):
        raise LLMError(f"Embedding 向量维度不一致：{len(left)} 与 {len(right)}")
    norm_left = math.sqrt(sum(item * item for item in left))
    norm_right = math.sqrt(sum(item * item for item in right))
    return sum(a * b for a, b in zip(left, right)) / (norm_left * norm_right)


_EMBEDDING_CACHE: dict[tuple[str, str, str, str], list[float]] = {}


def embedding_cache_key(text: str, *, model: str, base_url: str, api_key: str = "") -> tuple[str, str, str, str]:
    """内存缓存隔离服务端点、模型、账户和文本；Key 仅存不可逆摘要。"""
    import hashlib

    endpoint = _embeddings_endpoint(base_url).lower()
    account = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16] if api_key else "anonymous"
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return endpoint, model, account, text_hash



def get_embedding(
    text: str,
    *,
    model: str = "text-embedding-3-small",
    base_url: str = "",
    api_key: str = "",
    timeout: float = 15,
) -> list[float]:
    """调用 OpenAI 兼容接口生成文本向量。"""
    cfg = llm_settings()
    effective_base = (base_url or cfg.get("base_url") or "").strip()
    effective_key = (api_key or cfg.get("api_key") or "").strip()
    effective_model = (model or "text-embedding-3-small").strip()

    if not effective_base:
        raise LLMError("未配置 Embedding Base URL")

    url = _embeddings_endpoint(effective_base)
    payload = json.dumps({"model": effective_model, "input": text}).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "ai-resume/1.0",
    }
    if effective_key:
        headers["Authorization"] = f"Bearer {effective_key}"

    started = time.perf_counter()
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:200]
        _audit(
            "embedding",
            effective_model,
            False,
            int((time.perf_counter() - started) * 1000),
            f"HTTP {exc.code}: {detail}",
        )
        if exc.code in (401, 403):
            raise LLMError(f"Embedding 认证失败（HTTP {exc.code}）：请检查 API Key") from exc
        raise LLMError(f"Embedding 调用失败（HTTP {exc.code}）：{detail}") from exc
    except Exception as exc:
        _audit("embedding", effective_model, False, int((time.perf_counter() - started) * 1000), str(exc))
        raise LLMError(f"Embedding 连接失败：{exc}") from exc

    _audit("embedding", effective_model, True, int((time.perf_counter() - started) * 1000))
    try:
        resp_data = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise LLMError("Embedding 服务端返回非标准 JSON") from exc

    data_list = resp_data.get("data") if isinstance(resp_data, dict) else None
    if not isinstance(data_list, list) or not data_list or not isinstance(data_list[0], dict):
        raise LLMError("Embedding 响应缺少 data 数组")
    return validate_embedding_vector(data_list[0].get("embedding"))


def cached_embedding(
    text: str,
    model: str = "text-embedding-3-small",
    base_url: str = "",
    api_key: str = "",
    timeout: float = 15,
) -> list[float]:
    """内存缓存的向量生成；密钥只参与摘要，不作为缓存内容保存。"""
    cache_key = embedding_cache_key(text, model=model, base_url=base_url, api_key=api_key)
    if cache_key in _EMBEDDING_CACHE:
        return _EMBEDDING_CACHE[cache_key]
    vec = get_embedding(text, model=model, base_url=base_url, api_key=api_key, timeout=timeout)
    if len(_EMBEDDING_CACHE) >= 1000:
        _EMBEDDING_CACHE.clear()
    _EMBEDDING_CACHE[cache_key] = vec
    return vec

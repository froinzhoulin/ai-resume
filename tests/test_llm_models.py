"""模型列表自动获取（app/llm.py list_models）测试。

不联网：用 monkeypatch 替换 urllib.request.urlopen，验证端点推导、
字段归一化、排序、错误处理。
"""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from app import llm as llm_mod


def _fake_response(payload: dict | list) -> io.BytesIO:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    resp = io.BytesIO(body)
    resp.__enter__ = lambda self=resp: self  # type: ignore[method-assign]
    resp.__exit__ = lambda *a, **k: False  # type: ignore[method-assign]
    return resp


@pytest.fixture(autouse=True)
def _clear_config(monkeypatch):
    """默认用空的已保存配置，避免读到真实 config.json。"""
    monkeypatch.setattr(llm_mod, "llm_settings", dict)


# ---------------------------------------------------------------- 端点推导


@pytest.mark.parametrize(
    "base,expected",
    [
        ("https://api.deepseek.com/v1", "https://api.deepseek.com/v1/models"),
        ("https://api.openai.com/v1", "https://api.openai.com/v1/models"),
        ("https://api.openai.com", "https://api.openai.com/v1/models"),
        ("http://127.0.0.1:11434/v1", "http://127.0.0.1:11434/v1/models"),
        ("https://x.com/v1/chat/completions", "https://x.com/v1/models"),
        ("https://dashscope.aliyuncs.com/compatible-mode/v1", "https://dashscope.aliyuncs.com/compatible-mode/v1/models"),
    ],
)
def test_models_endpoint_derivation(base, expected):
    assert llm_mod._models_endpoint(base) == expected


def test_models_endpoint_rejects_bad_scheme():
    with pytest.raises(llm_mod.LLMError):
        llm_mod._models_endpoint("file:///etc/passwd")
    with pytest.raises(llm_mod.LLMError):
        llm_mod._models_endpoint("")


# ---------------------------------------------------------------- 拉取与归一


def test_list_models_normalizes_and_sorts(monkeypatch):
    payload = {
        "data": [
            {"id": "text-embedding-3-large", "object": "model"},
            {"id": "gpt-4o-mini", "display_name": "GPT-4o mini"},
            {"id": "gpt-4o"},
            {"id": "whisper-1"},
            {"id": "gpt-4o"},  # 重复项要去重
        ]
    }
    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", lambda req, timeout=0: _fake_response(payload))
    result = llm_mod.list_models("https://api.openai.com/v1", "sk-test")

    assert result["count"] == 4  # 去重后 4 个
    ids = [m["id"] for m in result["models"]]
    assert len(ids) == len(set(ids))
    # 对话模型（gpt-*）排在 embedding / whisper 前面
    assert ids.index("gpt-4o") < ids.index("text-embedding-3-large")
    assert ids.index("gpt-4o-mini") < ids.index("whisper-1")
    assert result["endpoint"].endswith("/v1/models")


def test_list_models_accepts_plain_string_list(monkeypatch):
    """有些兼容服务直接返回字符串数组。"""
    monkeypatch.setattr(
        llm_mod.urllib.request, "urlopen", lambda req, timeout=0: _fake_response(["qwen-plus", "qwen-turbo"])
    )
    result = llm_mod.list_models("https://x.com/v1", "k")
    assert result["count"] == 2
    assert {m["id"] for m in result["models"]} == {"qwen-plus", "qwen-turbo"}


def test_list_models_requires_base_url():
    with pytest.raises(llm_mod.LLMError) as ei:
        llm_mod.list_models("", "")
    assert "Base URL" in str(ei.value)


def test_list_models_empty_list_raises(monkeypatch):
    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", lambda req, timeout=0: _fake_response({"data": []}))
    with pytest.raises(llm_mod.LLMError) as ei:
        llm_mod.list_models("https://x.com/v1", "k")
    assert "空列表" in str(ei.value)


def test_list_models_bad_shape_raises(monkeypatch):
    monkeypatch.setattr(
        llm_mod.urllib.request, "urlopen", lambda req, timeout=0: _fake_response({"unexpected": "format"})
    )
    with pytest.raises(llm_mod.LLMError):
        llm_mod.list_models("https://x.com/v1", "k")


def test_list_models_401_mentions_key(monkeypatch):
    """认证失败要给出「检查 API Key」这种可操作提示，而不是丢原始堆栈。"""

    def boom(req, timeout=0):
        raise urllib.error.HTTPError("https://x.com/v1/models", 401, "Unauthorized", {}, io.BytesIO(b'{"error":"bad key"}'))

    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", boom)
    with pytest.raises(llm_mod.LLMError) as ei:
        llm_mod.list_models("https://x.com/v1", "wrong")
    msg = str(ei.value)
    assert "401" in msg and "API Key" in msg


def test_list_models_uses_saved_config_when_args_empty(monkeypatch):
    """设置页点「获取模型」时 Key 留空 → 用已保存的 Base URL 和 Key。"""
    seen: dict[str, str] = {}

    def capture(req, timeout=0):
        seen["url"] = req.full_url
        seen["auth"] = req.get_header("Authorization") or ""
        return _fake_response({"data": [{"id": "deepseek-chat"}]})

    monkeypatch.setattr(llm_mod, "llm_settings", lambda: {"base_url": "https://api.deepseek.com/v1", "api_key": "sk-saved"})
    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", capture)

    result = llm_mod.list_models("", "")
    assert result["count"] == 1
    assert seen["url"] == "https://api.deepseek.com/v1/models"
    assert seen["auth"] == "Bearer sk-saved"

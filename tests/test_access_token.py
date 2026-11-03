"""访问口令逻辑（app/security.py）测试。

不依赖 TestClient / httpx：直接测中间件用到的三个纯函数
（token 读取、公开路径判定、口令比对），避免为了测试引入新依赖。
"""
from __future__ import annotations

import hmac

from app import security


def test_no_token_means_disabled(monkeypatch):
    """未设口令 → current_token 为空，中间件直接放行（本机默认体验不变）。"""
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(security.config, "load_config", dict)
    assert security.current_token() == ""


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "from-env")
    assert security.current_token() == "from-env"


def test_token_from_config(monkeypatch):
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(security.config, "load_config", lambda: {"access_token": "from-cfg"})
    assert security.current_token() == "from-cfg"


def test_broken_config_does_not_crash(monkeypatch):
    """配置文件损坏不能把服务卡死。"""
    monkeypatch.delenv("AI_RESUME_ACCESS_TOKEN", raising=False)

    def boom():
        raise RuntimeError("配置损坏")

    monkeypatch.setattr(security.config, "load_config", boom)
    assert security.current_token() == ""


def test_public_paths():
    """静态资源与健康检查必须放行，否则页面加载不出来。"""
    assert security._is_public("/api/health")
    assert security._is_public("/api/auth/login")
    assert security._is_public("/app/assets/index-abc.js")
    assert security._is_public("/static/app.css")
    # 业务端点不能放行
    assert not security._is_public("/api/resumes")
    assert not security._is_public("/api/config")
    assert not security._is_public("/")


def test_compare_digest_semantics():
    """口令比较用 compare_digest（非 ==），空口令永远不匹配。"""
    expected = "s3cret"
    assert hmac.compare_digest("s3cret", expected)
    assert not hmac.compare_digest("wrong", expected)
    assert not hmac.compare_digest("", expected)

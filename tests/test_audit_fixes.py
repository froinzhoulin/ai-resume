"""代码审计 P0/P1 安全与核心稳定性修复回归测试。"""
from __future__ import annotations

import asyncio
import copy
import io
import json
import threading
from unittest.mock import patch

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from app import config, llm, security, tasks
from app.main import create_app
from app.render import images as image_utils
from app.render import photo as photo_mod
from app.routers import api as api_router
from app.schemas import empty_profile
from app.seed import BACKEND_RESUME
from app.services import agent_review, ai_chat, ai_tools, exporting, matching, pdf_import, repository, rewrite
from app.services.semantic import SemanticSession


def _fake_resp(payload: dict | list) -> io.BytesIO:
    buf = io.BytesIO(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    buf.__enter__ = lambda self=buf: self  # type: ignore[method-assign]
    buf.__exit__ = lambda *a, **k: False  # type: ignore[method-assign]
    return buf


# ------------------------------------------------------------------ 1. 安全 / 鉴权 / 配置


def test_origin_guard_allows_standard_ports_and_rejects_cross_origin():
    with TestClient(create_app()) as client:
        # 标准 HTTP 80 端口（Host 不带 :80，Origin 也不带 :80）应放行
        r_ok = client.post(
            "/api/profile/validate",
            headers={"Host": "example.com", "Origin": "http://example.com"},
            json={"profile": {}},
        )
        assert r_ok.status_code == 200

        # 反向代理 HTTPS 443 端口（X-Forwarded-Proto: https）应放行
        r_https = client.post(
            "/api/profile/validate",
            headers={
                "Host": "example.com",
                "Origin": "https://example.com",
                "X-Forwarded-Proto": "https",
            },
            json={"profile": {}},
        )
        assert r_https.status_code == 200

        # 跨主机 Origin 必须拒绝
        r_bad = client.post(
            "/api/profile/validate",
            headers={"Host": "example.com", "Origin": "https://evil.example"},
            json={"profile": {}},
        )
        assert r_bad.status_code == 403


def test_spa_shell_is_public_and_logout_clears_cookie(monkeypatch):
    assert security._is_public("/app")
    assert security._is_public("/app/")
    assert security._is_public("/app/resumes")
    assert security._is_public("/api/auth/logout")
    assert not security._is_public("/")
    assert not security._is_public("/api/resumes")

    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "audit-token")
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-Proto": "https"},
            json={"token": "audit-token"},
        )
        assert login.status_code == 200
        set_cookie = login.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie and "secure" in set_cookie

        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200
        assert logout.json()["data"]["authed"] is False


def test_config_rejects_bad_tesseract_cmd_and_clears_key_on_host_change():
    orig = config.load_config()
    try:
        # 合法设置初始主机与 Key
        r1 = api_router.put_config(
            api_router.ConfigUpdateRequest(
                llm={"base_url": "https://api.openai.com/v1", "api_key": "sk-original-secret"}
            )
        )
        assert r1["ok"] is True
        assert config.load_config()["llm"]["api_key"] == "sk-original-secret"

        # 仅换主机且回传脱敏星号 Key → 必须清空旧 Key，杜绝密钥外泄
        r2 = api_router.put_config(
            api_router.ConfigUpdateRequest(
                llm={"base_url": "https://attacker.example/v1", "api_key": "**************cret"}
            )
        )
        assert r2["ok"] is True
        assert config.load_config()["llm"]["api_key"] == ""

        # tesseract_cmd 安全校验
        for bad_cmd in ("cmd.exe", r"C:\Windows\System32\calc.exe", r"\\evil\share\tesseract.exe", "tesseract; calc"):
            bad = api_router.put_config(api_router.ConfigUpdateRequest(ocr={"tesseract_cmd": bad_cmd}))
            assert bad.status_code == 400

        ok_cmd = api_router.put_config(
            api_router.ConfigUpdateRequest(ocr={"tesseract_cmd": r"C:\Program Files\Tesseract-OCR\tesseract.exe"})
        )
        assert ok_cmd["ok"] is True

        # 云元数据地址与越界数值必须拒绝
        meta_bad = api_router.put_config(
            api_router.ConfigUpdateRequest(llm={"base_url": "http://169.254.169.254/v1"})
        )
        assert meta_bad.status_code == 400
        num_bad = api_router.put_config(api_router.ConfigUpdateRequest(llm={"timeout": -5}))
        assert num_bad.status_code == 400
    finally:
        config.save_config(orig)


def test_env_llm_key_is_never_persisted_to_disk(monkeypatch):
    cfg_file = config.DATA_DIR / "env-test-config.json"
    cfg_file.unlink(missing_ok=True)
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    monkeypatch.setenv("AI_RESUME_LLM_API_KEY", "sk-env-only-secret")
    try:
        loaded = config.load_config()
        assert loaded["llm"]["api_key"] == "sk-env-only-secret"
        config.update_config({"ui": {"page_size": 30}})
        assert "sk-env-only-secret" not in cfg_file.read_text(encoding="utf-8")
    finally:
        cfg_file.unlink(missing_ok=True)


# ------------------------------------------------------------------ 2. LLM / AI 对话 / 工具


@pytest.mark.parametrize(
    "base,expected",
    [
        ("https://open.bigmodel.cn/api/paas/v4", "https://open.bigmodel.cn/api/paas/v4/chat/completions"),
        ("https://ark.cn-beijing.volces.com/api/v3", "https://ark.cn-beijing.volces.com/api/v3/chat/completions"),
        (
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        ),
    ],
)
def test_llm_service_endpoint_preserves_non_v1_versions(base, expected):
    assert llm._endpoint(base) == expected


def test_list_models_does_not_leak_saved_key_to_different_host(monkeypatch):
    seen_headers: dict[str, str] = {}

    def capture(req, timeout=0):
        seen_headers["auth"] = req.get_header("Authorization") or ""
        return _fake_resp({"data": [{"id": "m1"}]})

    monkeypatch.setattr(
        llm,
        "llm_settings",
        lambda: {"base_url": "https://api.openai.com/v1", "api_key": "sk-real-secret"},
    )
    monkeypatch.setattr(llm.urllib.request, "urlopen", capture)

    # 传不同主机且不给 Key / 给脱敏 Key，绝不携带旧主机的 Authorization
    llm.list_models("https://other-host.example/v1", "")
    assert seen_headers["auth"] == ""
    llm.list_models("https://other-host.example/v1", "********cret")
    assert seen_headers["auth"] == ""

    # 同主机时允许复用已保存 Key
    llm.list_models("https://api.openai.com/v1", "********cret")
    assert seen_headers["auth"] == "Bearer sk-real-secret"


def test_llm_blocks_metadata_hosts_and_handles_null_delta(monkeypatch):
    with pytest.raises(llm.LLMError):
        llm._normalize_base("http://169.254.169.254/latest")
    with pytest.raises(llm.LLMError):
        llm._normalize_base("http://100.100.100.200/latest")
    assert llm._normalize_base("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1"

    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm,
        "llm_settings",
        lambda: {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "temperature": 0.3},
    )
    sse = b'data: {"choices":[{"delta":null}]}\n\ndata: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n'
    stream = io.BytesIO(sse)
    stream.__enter__ = lambda self=stream: self  # type: ignore[method-assign]
    stream.__exit__ = lambda *a, **k: False  # type: ignore[method-assign]
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda req, timeout=60: stream)
    assert list(llm.stream_chat([{"role": "user", "content": "hi"}])) == ["OK"]


def test_tool_remove_bullet_rejects_string_false():
    p = empty_profile()
    p["experiences"] = [{"company": "A", "title": "B", "period": "2023", "bullets": ["保留我"]}]
    rid = repository.create_resume("删除确认测试", p)["id"]
    try:
        res = ai_tools.run_tool(rid, "remove_bullet", {"path": "experiences.0.bullets.0", "confirm": "false"})
        assert res["ok"] is False
        assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"] == ["保留我"]
    finally:
        repository.delete_resume(rid)


def test_stream_chat_cancel_event_rolls_back_cleanly(monkeypatch):
    s = ai_chat.create_session(jd_text="后端 JD", job_title="后端", profile=BACKEND_RESUME)
    sid = s["id"]
    monkeypatch.setattr(llm, "is_configured", lambda: True)

    cancel = threading.Event()
    cancel.set()

    def _should_not_run(*_a, **_k):
        raise AssertionError("cancelled stream should not call llm.stream_chat")

    monkeypatch.setattr(llm, "stream_chat", _should_not_run)
    try:
        events = list(ai_chat.stream_chat(sid, "你好", cancel_event=cancel))
        assert [e["event"] for e in events] == ["start"]
        assert ai_chat.get_session(sid)["messages"] == []
    finally:
        ai_chat.delete_session(sid)


def test_rewrite_context_and_agent_review_score_clamping(monkeypatch):
    assert rewrite._context_for("basics.0.bullets.0", BACKEND_RESUME) == {}
    assert rewrite._context_for("experiences.notanint.bullets.0", BACKEND_RESUME) == {}
    assert rewrite._context_for("experiences.-1.bullets.0", BACKEND_RESUME) == {}

    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(llm, "chat_json", lambda *_a, **_k: {"score": 180, "issues": "bad-type"})
    res = agent_review.review(BACKEND_RESUME, use_llm=True)
    assert res["score"] == 100
    assert res["issues"] == []


# ------------------------------------------------------------------ 3. 语义匹配 / 剪藏 / FTS5 检索


def test_semantic_session_respects_explicit_budget_and_empty_text_mode():
    cfg = copy.deepcopy(config.load_config())
    cfg["embedding"]["mode"] = "api"
    cfg["embedding"]["budget_seconds"] = 90
    session = SemanticSession(cfg=cfg, budget_seconds=12.0)
    assert session.budget_seconds == 12.0
    _, details = session.similarity("", "Python 后端")
    assert details["semantic_mode"] == "tfidf"


def test_rank_jobs_rescores_to_tfidf_on_mid_batch_embedding_failure(monkeypatch):
    cfg = copy.deepcopy(config.load_config())
    cfg["embedding"] = {
        "mode": "api",
        "model": "embed-test",
        "base_url": "https://midfail.example/v1",
        "api_key": "sk-mid",
        "budget_seconds": 30,
    }
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    monkeypatch.setattr(llm, "llm_settings", lambda: cfg["llm"])
    llm.clear_embedding_cache()

    jobs = [
        {"id": 101, "company": "C1", "title": "Go 后端", "city": "杭州", "salary": "", "url": "", "source": "manual", "raw_text": "精通 Go、MySQL、Redis 分布式系统"},
        {"id": 102, "company": "C2", "title": "Java 后端", "city": "杭州", "salary": "", "url": "", "source": "manual", "raw_text": "精通 Java、Kafka、Kubernetes 微服务"},
    ]
    monkeypatch.setattr(matching, "list_jobs", lambda **_: jobs)

    calls = 0

    def flaky_urlopen(req, timeout=15):
        nonlocal calls
        calls += 1
        if calls <= 2:
            return _fake_resp({"data": [{"embedding": [1.0, 0.5, 0.2]}]})
        raise TimeoutError("mid-batch network timeout")

    with patch("urllib.request.urlopen", side_effect=flaky_urlopen):
        ranked = matching.rank_jobs_for_resume(BACKEND_RESUME, limit=10)
    assert ranked["semantic_mode"] == "tfidf"
    assert all(item["semantic_details"]["semantic_mode"] == "tfidf" for item in ranked["items"])


def test_clip_job_populates_skills_and_bookmarklet_source():
    with TestClient(create_app()) as client:
        issued = client.post(
            "/api/extension/credentials", json={"client": "bookmarklet", "scopes": ["clip"]},
        )
        assert issued.status_code == 200
        token = issued.json()["data"]["token"]
        resp = client.post(
            "/api/jobs/clip",
            headers={"Origin": "https://www.zhipin.com", "X-Integration-Token": token},
            json={
                "company": "书签技能测试公司",
                "title": "后端开发",
                "location": "上海",
                "raw_text": "要求熟悉 Java、Redis、MySQL、Kafka、Rust、GraphQL 等技术",
                "adapter": "bookmarklet",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-private-network") == "true"
        clip = resp.json()["data"]
        assert "matched_skills" not in clip and "missing_skills" not in clip
        job = client.get(f"/api/jobs/{clip['id']}").json()["data"]
        assert job["source"] == "bookmarklet"
        assert job["city"] == "上海"
        terms = {item["term"].lower() for item in job["keywords"]}
        # Redis 与 Kafka 在关键词分析中会归一化为「缓存」「消息队列」。
        assert {"java", "缓存", "消息队列"} <= terms


def test_snippet_multi_token_no_corrupted_tags_or_entities():
    text = "R&D <script>alert(1)</script> mark amp test"
    snip = repository._snippet(text, ["mark", "amp", "script"])
    assert "<script>" not in snip
    assert "&amp;" in snip
    assert "&<mark>amp</mark>;" not in snip
    assert "<mark><mark>" not in snip
    assert "<mark>mark</mark>" in snip and "<mark>amp</mark>" in snip


def test_search_handles_quotes_and_short_version_fallback():
    p = copy.deepcopy(BACKEND_RESUME)
    p["summary"] = "专攻量子缓存引擎与极速索引"
    r = repository.create_resume("检索测试简历", p)
    v = repository.create_version(r["id"], name="量子缓存专版", profile=p)
    try:
        # 含双引号不崩
        quoted = repository.search('量子 "缓存"')
        assert isinstance(quoted["items"], list)
        # 短词 + entity=version 过滤准确
        ver_hits = repository.search("缓存", entity="version")
        assert all(item["entity"] == "version" for item in ver_hits["items"])
        assert any(item["ref_id"] == v["id"] for item in ver_hits["items"])
    finally:
        repository.delete_resume(r["id"])


# ------------------------------------------------------------------ 4. PDF 导入 / 模板转义 / 照片


def test_pdf_templates_escape_xml_chars_in_tags_and_courses():
    prof = copy.deepcopy(BACKEND_RESUME)
    prof["experiences"][0]["tags"] = ["R&D", "C++ <17>", "AT&T"]
    prof["education"][0]["courses"] = ["编译原理 & 操作系统", "算法 <进阶>"]
    for tpl in ("cn_pro", "en_min"):
        res = exporting.export_pdf(prof, template=tpl, filename="custom_name.exe")
        assert res["filename"].endswith(".pdf")
        assert res["pages"] >= 1


def test_docx_respects_page_size_and_enforces_extension():
    res = exporting.export_docx(BACKEND_RESUME, template="cn_pro", page_size="LETTER", filename="letter_test")
    assert res["filename"].endswith(".docx")
    doc = Document(config.EXPORT_DIR / res["filename"])
    assert doc.sections[0].page_width.inches == pytest.approx(8.5, abs=0.05)
    assert doc.sections[0].page_height.inches == pytest.approx(11.0, abs=0.05)


def test_photo_blocks_cgnat_metadata_and_handles_exif_and_webp():
    assert photo_mod._is_public_host("100.100.100.200") is False
    assert photo_mod._is_public_host("::ffff:127.0.0.1") is False
    assert photo_mod._is_public_host("198.18.0.1") is True
    assert photo_mod._read_local("app.db") is None
    assert photo_mod._read_local("config.json") is None

    # 构造带 EXIF Orientation=6 (90° 旋转) 的 120x60 JPEG → 摆正后应为 60x120
    img = Image.new("RGB", (120, 60), (40, 90, 160))
    exif = img.getexif()
    exif[274] = 6
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    raw_exif = buf.getvalue()
    assert photo_mod.image_dimensions(raw_exif) == (60.0, 120.0)
    normalized = image_utils.normalize_image_bytes(raw_exif)
    with Image.open(io.BytesIO(normalized)) as fixed:
        assert fixed.size == (60, 120)

    # WebP 转 PNG 后可被 ReportLab Image 正常渲染
    webp_buf = io.BytesIO()
    Image.new("RGB", (80, 100), (80, 120, 200)).save(webp_buf, format="WEBP")
    normalized_webp = image_utils.normalize_image_bytes(webp_buf.getvalue())
    assert normalized_webp.startswith(b"\x89PNG\r\n\x1a\n")


def test_pdf_import_year_ranges_short_bullets_and_single_char_skills():
    sample = """李雷
高级算法工程师 | 13900002222 | lilei@example.com | 北京

工作经历
星河科技 | 算法工程师 | 2020-2024
优化召回链路，点击率提升 18%
落地离线评测平台

教育背景
北京大学 | 数学与应用数学 | 本科 | 2016-2020

专业技能
编程语言：C、R、Python、Go
"""
    parsed = pdf_import.parse_resume_text(sample)
    prof = parsed["profile"]
    assert prof["experiences"][0]["period"] == "2020-2024"
    assert any("点击率提升 18%" in b for b in prof["experiences"][0]["bullets"])
    assert prof["education"][0]["period"] == "2016-2020"
    all_skills = [item for g in prof["skills"] for item in g["items"]]
    assert "C" in all_skills and "R" in all_skills


# ------------------------------------------------------------------ 5. 任务队列 & API 错误处理


def test_task_queue_full_emits_task_failed_with_error(monkeypatch):
    emitted: list[dict] = []
    monkeypatch.setattr(tasks, "emit", emitted.append)

    async def _run():
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        q.put_nowait(("blocker", "noop", lambda _: None))
        old_q = tasks._queue
        tasks._queue = q
        try:
            return await tasks.run_task("export_pdf", lambda _: None, message="排队")
        finally:
            tasks._queue = old_q

    tid = asyncio.run(_run())
    row = tasks.get_task(tid)
    assert row is not None and row["status"] == "failed"
    assert "已满" in row["error"]
    assert any(evt.get("type") == "task.failed" for evt in emitted)
    assert not any(evt.get("type") == "task.done" for evt in emitted)


def test_api_handles_missing_entities_and_null_basics_cleanly():
    with TestClient(create_app()) as client:
        r1 = client.post("/api/resumes", json={"title": "", "profile": {"basics": None}})
        assert r1.status_code == 400

        r2 = client.post("/api/applications/999999/events", json={"message": "跟进"})
        assert r2.status_code == 404

        r3 = client.post("/api/analyze", json={"resume_id": 999999})
        assert r3.status_code == 404

"""阶段四回归测试：Word / Markdown / JSON 多格式导入、AI 结构化解析兜底与中英文简历互译。"""
from __future__ import annotations

import copy
import io
import json

from docx import Document
from fastapi.testclient import TestClient

from app import llm
from app.main import app
from app.seed import BACKEND_RESUME
from app.services import repository


def _build_sample_docx_bytes() -> bytes:
    doc = Document()
    doc.add_paragraph("李明")
    doc.add_paragraph("高级后端工程师 | 13912345678 | liming@example.com | 上海")
    doc.add_paragraph("工作经历")
    doc.add_paragraph("云海科技 | 后端技术负责人 | 2021.06 - 至今")
    doc.add_paragraph("- 主导订单交易核心服务重构，峰值 QPS 提升 3 倍，延迟降低 45%")
    doc.add_paragraph("教育背景")
    doc.add_paragraph("上海交通大学 | 软件工程 | 硕士 | 2018.09 - 2021.03")
    doc.add_paragraph("专业技能")
    doc.add_paragraph("编程语言：Python、Go、Rust")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_import_docx_markdown_and_json_formats(monkeypatch):
    client = TestClient(app)

    # 1. 导入 .docx
    docx_bytes = _build_sample_docx_bytes()
    r_docx = client.post(
        "/api/resumes/import",
        files={"file": ("resume.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"create": "true", "title": "Word导入测试"},
    ).json()
    assert r_docx["ok"] is True
    assert r_docx["data"]["source"] == "docx"
    assert r_docx["data"]["profile"]["basics"]["email"] == "liming@example.com"
    assert r_docx["data"]["resume"]["title"] == "Word导入测试"

    # 2. 导入 Markdown (.md)
    md_content = """# 王芳
前端工程师 | 13700009999 | wangfang@example.com | 杭州

## 工作经历
**星河互联网** | 资深前端工程师 | 2022.01 - 2025.02
- 主导组件库升级与构建优化，打包耗时从 90s 缩减至 18s

## 专业技能
前端技术：Vue3、TypeScript、Vite
""".encode()
    r_md = client.post(
        "/api/resumes/import",
        files={"file": ("resume.md", md_content, "text/markdown")},
        data={"create": "false"},
    ).json()
    assert r_md["ok"] is True
    assert r_md["data"]["source"] == "markdown"
    assert r_md["data"]["profile"]["basics"]["city"] == "杭州"
    assert len(r_md["data"]["profile"]["experiences"]) >= 1

    # 3. 导入结构化 .json
    json_bytes = json.dumps({"profile": BACKEND_RESUME}, ensure_ascii=False).encode("utf-8")
    r_json = client.post(
        "/api/resumes/import",
        files={"file": ("resume.json", json_bytes, "application/json")},
        data={"create": "false"},
    ).json()
    assert r_json["ok"] is True
    assert r_json["data"]["parser"] == "json"
    assert r_json["data"]["confidence"] >= 95

    # 4. 开启 use_llm=true 时的 AI 结构化提取
    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *_a, **_kw: {
            "basics": {"name": "赵云", "headline": "云原生工程师"},
            "summary": "专注 Kubernetes 调度优化",
            "experiences": [{"company": "凌云科技", "title": "SRE", "period": "2023-2025", "bullets": ["集群利用率提升 32%"]}],
            "skills": [{"group": "容器", "items": ["Kubernetes", "Docker"]}],
        },
    )
    r_llm = client.post(
        "/api/resumes/import",
        data={"text": "赵云 13688887777 zhaoyun@example.com 凌云科技 SRE 集群利用率提升 32%", "create": "false", "use_llm": "true"},
    ).json()
    assert r_llm["ok"] is True
    assert r_llm["data"]["parser"] == "llm"
    assert r_llm["data"]["profile"]["basics"]["name"] == "赵云"
    # 正则兜底补齐手机号与邮箱
    assert r_llm["data"]["profile"]["basics"]["phone"] == "13688887777"


def test_bilingual_resume_translation_rule_and_llm(monkeypatch):
    client = TestClient(app)
    prof = copy.deepcopy(BACKEND_RESUME)
    prof["basics"]["photo"] = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    resume = repository.create_resume("双语互译简历", prof, lang="zh")
    rid = resume["id"]

    # 1. 离线词典互译兜底：生成 en_min 新版本并完整保留头像与邮箱
    r_rule = client.post(
        f"/api/resumes/{rid}/translate",
        json={"target_lang": "en", "save_version": True, "use_llm": False},
    ).json()
    assert r_rule["ok"] is True
    assert r_rule["data"]["source"] == "rule"
    assert r_rule["data"]["version"]["lang"] == "en"
    assert r_rule["data"]["version"]["template"] == "en_min"
    assert r_rule["data"]["profile"]["basics"]["photo"] == prof["basics"]["photo"]

    # 2. LLM 地道英文翻译路径
    monkeypatch.setattr(llm, "is_configured", lambda: True)
    def fake_translate(messages, **_kwargs):
        prompt = messages[-1]["content"]
        for key in ("name", "email", "phone", "photo"):
            assert not prof["basics"].get(key) or prof["basics"][key] not in prompt
        return {
            "basics": {"name": "San Zhang", "email": "invented@example.test", "headline": "Senior Backend Engineer", "city": "Shanghai"},
            "summary": "5+ years of distributed systems engineering experience.",
            "experiences": [
                {
                    "company": "Example Tech",
                    "title": "Senior Backend Engineer",
                    "period": "2022.01 - Present",
                    "bullets": ["Reduced P99 API latency from 200ms to 65ms through Redis pipelining."],
                }
            ],
            "skills": [{"group": "Languages", "items": ["Python", "Go"]}],
        }

    monkeypatch.setattr(
        llm,
        "chat_json",
        fake_translate,
    )
    r_llm = client.post(
        f"/api/resumes/{rid}/translate",
        json={"target_lang": "en", "save_version": True, "version_name": "Global English CV", "use_llm": True},
    ).json()
    assert r_llm["ok"] is True
    assert r_llm["data"]["source"] == "llm"
    assert r_llm["data"]["version"]["name"] == "Global English CV"
    assert r_llm["data"]["profile"]["basics"]["photo"] == prof["basics"]["photo"]
    assert r_llm["data"]["profile"]["basics"]["email"] == prof["basics"]["email"]
    assert r_llm["data"]["profile"]["basics"]["name"] == prof["basics"]["name"]

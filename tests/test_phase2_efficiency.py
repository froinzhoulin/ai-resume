"""阶段二回归测试：打招呼话术/求职信生成、Agent 全字段工具扩充与多版本结构化 Diff。"""
from __future__ import annotations

import copy

from fastapi.testclient import TestClient

from app import llm
from app.main import app
from app.seed import BACKEND_RESUME
from app.services import ai_tools, repository


def test_pitch_generator_rule_and_llm(monkeypatch):
    client = TestClient(app)
    resume = repository.create_resume("话术测试简历", BACKEND_RESUME)
    app_card = repository.create_application(
        {
            "company": "远航智算",
            "role": "高级 Python 后端工程师",
            "resume_id": resume["id"],
            "jd_snapshot": "要求熟悉 Python、FastAPI、Redis 高并发架构优化与缓存治理。",
        }
    )

    # 规则模板路径（中/英文 + 三种体裁）
    for style in ("greeting", "referral", "cover_letter"):
        res = client.post(
            "/api/ai/pitch",
            json={"application_id": app_card["id"], "style": style, "lang": "zh", "use_llm": False},
        ).json()
        assert res["ok"] is True
        assert res["data"]["source"] == "rule"
        assert "远航智算" in res["data"]["content"]
        assert res["data"]["char_count"] > 40

    en_res = client.post(
        "/api/ai/pitch",
        json={"resume_id": resume["id"], "company": "Acme AI", "job_title": "Backend Engineer", "style": "cover_letter", "lang": "en", "use_llm": False},
    ).json()
    assert en_res["ok"] is True
    assert "Acme AI" in en_res["data"]["content"]

    # Mock LLM 路径
    monkeypatch.setattr(llm, "is_configured", lambda: True)
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *_a, **_kw: {
            "subject": "应聘高级后端 - 定制自荐",
            "content": "您好！看到远航智算在招高级 Python 后端，我曾主导高并发改造将延迟降低 60%，期待沟通！",
            "highlights_used": ["延迟降低 60%"],
            "tips": ["附带 PDF 版本简历发送效果更佳"],
        },
    )
    llm_res = client.post(
        "/api/ai/pitch",
        json={"application_id": app_card["id"], "style": "greeting", "use_llm": True},
    ).json()
    assert llm_res["ok"] is True
    assert llm_res["data"]["source"] == "llm"
    assert "远航智算" in llm_res["data"]["content"]


def test_expanded_ai_tools_summary_skills_reorder_and_project():
    prof = copy.deepcopy(BACKEND_RESUME)
    rid = repository.create_resume("Agent全工具测试简历", prof)["id"]

    # 1. update_summary
    r_sum = ai_tools.run_tool(rid, "update_summary", {"text": "7 年高并发服务端架构与云原生实践经验。"})
    assert r_sum["ok"] is True
    assert repository.get_resume(rid)["profile"]["summary"].startswith("7 年高并发")

    # 2. update_skills
    r_sk = ai_tools.run_tool(
        rid,
        "update_skills",
        {"skills": [{"group": "核心栈", "items": ["Python", "Go", "PostgreSQL"]}]},
    )
    assert r_sk["ok"] is True
    assert repository.get_resume(rid)["profile"]["skills"][0]["items"] == ["Python", "Go", "PostgreSQL"]

    # 3. reorder_bullets（合法排列通过，非法缺项/重复排列拒绝）
    orig_bullets = list(repository.get_resume(rid)["profile"]["experiences"][0]["bullets"])
    assert len(orig_bullets) >= 2
    rev_order = list(reversed(range(len(orig_bullets))))
    r_ord = ai_tools.run_tool(rid, "reorder_bullets", {"path": "experiences.0", "order": rev_order})
    assert r_ord["ok"] is True
    assert repository.get_resume(rid)["profile"]["experiences"][0]["bullets"] == list(reversed(orig_bullets))

    bad_ord = ai_tools.run_tool(rid, "reorder_bullets", {"path": "experiences.0", "order": [0, 0]})
    assert bad_ord["ok"] is False

    # 4. add_project
    r_proj = ai_tools.run_tool(
        rid,
        "add_project",
        {
            "name": "实时风控规则引擎",
            "role": "负责人",
            "period": "2025.01 - 2025.08",
            "bullets": ["支持每秒 5 万笔交易实时策略评估，P99 耗时 < 8ms"],
            "tags": ["Go", "Redis"],
        },
    )
    assert r_proj["ok"] is True
    projects = repository.get_resume(rid)["profile"]["projects"]
    assert any(p["company"] == "实时风控规则引擎" for p in projects)

    # 5. WRITE_TOOLS 覆盖全部写操作，保证触发快照
    assert {"update_summary", "update_skills", "reorder_bullets", "add_project"} <= ai_tools.WRITE_TOOLS


def test_multi_version_structured_diff():
    client = TestClient(app)
    p1 = copy.deepcopy(BACKEND_RESUME)
    resume = repository.create_resume("Diff测试简历", p1)
    rid = resume["id"]
    v1 = repository.list_versions(rid)[0]

    p2 = copy.deepcopy(p1)
    p2["summary"] = "专为金融核心交易岗位定制的个人总结。"
    p2["awards"] = ["年度优秀技术突破奖"]
    v2 = repository.create_version(rid, name="金融定制版", profile=p2)

    resp = client.get(f"/api/resumes/{rid}/versions/diff", params={"left": v1["id"], "right": v2["id"]}).json()
    assert resp["ok"] is True
    data = resp["data"]
    assert data["changed"] is True
    by_key = {s["key"]: s for s in data["sections"]}
    assert by_key["summary"]["status"] == "modified"
    assert by_key["summary"]["right_value"] == "专为金融核心交易岗位定制的个人总结。"
    assert by_key["awards"]["status"] in ("added", "modified")

    # POST 支持传入编辑器实时未保存草稿对比
    draft = copy.deepcopy(p2)
    draft["summary"] = "草稿中实时修改的总结"
    post_resp = client.post(
        f"/api/resumes/{rid}/versions/diff",
        json={"left": v2["id"], "right": "current", "right_profile": draft},
    ).json()
    assert post_resp["ok"] is True
    assert post_resp["data"]["changed"] is True

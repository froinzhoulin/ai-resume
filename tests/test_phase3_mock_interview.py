"""阶段三回归测试：AI 模拟面试官（建场、STAR 逐轮评估、SSE 流式回答、完场报告与投递归档）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.seed import BACKEND_RESUME
from app.services import repository


def test_mock_interview_full_lifecycle_and_archive():
    client = TestClient(app)
    resume = repository.create_resume("模拟面试简历", BACKEND_RESUME)
    app_card = repository.create_application(
        {
            "company": "极光基础架构",
            "role": "后端研发工程师",
            "status": "interview",
            "resume_id": resume["id"],
            "jd_snapshot": "负责高并发微服务与缓存一致性架构演进，熟悉 Redis 与 MySQL。",
        }
    )

    # 1. 创建技术深挖模拟面试（离线规则引擎）
    start_res = client.post(
        "/api/interviews",
        json={"application_id": app_card["id"], "style": "tech", "use_llm": False},
    ).json()
    assert start_res["ok"] is True
    session = start_res["data"]
    sid = session["id"]
    assert session["status"] == "active"
    assert len(session["turns"]) == 1
    assert session["turns"][0]["role"] == "interviewer"

    # 2. 提交结构完整的 STAR 回答，校验得分与四要素识别
    ans_res = client.post(
        f"/api/interviews/{sid}/answer",
        json={
            "content": (
                "当时大促峰值面临数据库 CPU 飙高至 95% 的瓶颈，目标是把核心下单接口延迟压到 50ms 以内。"
                "我主导设计并引入了本地二级缓存与 Redis 热点分片方案，排查解决了缓存击穿问题，"
                "上线后接口 P99 延迟下降 65%，QPS 提升 4 倍，全年大促零故障。"
            ),
            "use_llm": False,
        },
    ).json()
    assert ans_res["ok"] is True
    ev = ans_res["data"]["evaluation"]
    assert ev["score"] >= 75
    assert ev["star_check"]["action"] is True
    assert ev["star_check"]["result"] is True

    # 3. 测试 SSE 流式作答接口
    with client.stream(
        "POST",
        f"/api/interviews/{sid}/answer/stream",
        json={"content": "针对慢查询我们通过复合索引重构与读写分离，将耗时从 320ms 降低到 28ms。", "use_llm": False},
    ) as stream_resp:
        assert stream_resp.status_code == 200
        raw_sse = "".join(stream_resp.iter_text())
    assert "event: evaluation" in raw_sse
    assert "event: delta" in raw_sse
    assert "event: done" in raw_sse

    # 4. 提前结束并生成整场复盘报告
    fin_res = client.post(f"/api/interviews/{sid}/finish", params={"use_llm": "false"}).json()
    assert fin_res["ok"] is True
    assert fin_res["data"]["status"] == "completed"
    assert fin_res["data"]["report"]["overall_score"] > 0

    # 5. 一键归档至投递卡片时间线，并可被全局检索搜出
    arch_res = client.post(f"/api/interviews/{sid}/archive", json={"append_note": True}).json()
    assert arch_res["ok"] is True
    assert arch_res["data"]["application_id"] == app_card["id"]

    tl = client.get(f"/api/applications/{app_card['id']}/timeline").json()["data"]
    assert any(e["kind"] == "interview" and "AI 模拟面试复盘" in e["message"] for e in tl["events"])
    assert "模拟面试" in tl["application"]["note"]

    search_hit = client.get("/api/search", params={"q": "模拟面试复盘", "entity": "application"}).json()
    assert any(it["ref_id"] == app_card["id"] for it in search_hit["data"]["items"])

    # 6. 列表与删除清理
    listed = client.get("/api/interviews").json()
    assert any(x["id"] == sid for x in listed["data"])
    del_res = client.delete(f"/api/interviews/{sid}").json()
    assert del_res["ok"] is True

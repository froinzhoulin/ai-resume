"""智能体工具（app/services/ai_tools.py）测试。

重点验证安全边界：path 格式与越界、删除必须确认、basics 白名单、写操作落日志。
"""
from __future__ import annotations

from app.schemas import empty_profile
from app.services import ai_tools, repository


def _make_resume() -> int:
    p = empty_profile()
    p["basics"]["name"] = "工具测试"
    p["basics"]["headline"] = "后端工程师"
    p["experiences"] = [
        {
            "company": "某公司",
            "title": "后端",
            "period": "2022-2024",
            "bullets": ["负责支付对账系统搭建，日均处理 1200 万笔", "参与缓存治理"],
        }
    ]
    p["projects"] = [{"title": "某项目", "bullets": ["主导分库分表改造，QPS 提升 5 倍"]}]
    return repository.create_resume("工具测试简历", p, lang="zh")["id"]


def _bullets(rid: int, bucket: str = "experiences") -> list[str]:
    return repository.get_resume(rid)["profile"][bucket][0]["bullets"]


def test_update_bullet_writes_through():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "update_bullet", {"path": "experiences.0.bullets.0", "text": "主导支付对账系统重构，日均处理 1200 万笔，失败率下降 80%"})
    assert res["ok"] is True
    assert res["new"].startswith("主导支付对账")
    assert _bullets(rid)[0].startswith("主导支付对账")
    # 原要点被替换，不是追加
    assert len(_bullets(rid)) == 2


def test_update_bullet_invalid_path_rejected():
    rid = _make_resume()
    for bad in ("experiences.0", "skills.0.bullets.0", "experiences.x.bullets.0", "experiences.0.bullets.y"):
        res = ai_tools.run_tool(rid, "update_bullet", {"path": bad, "text": "新文案"})
        assert res["ok"] is False, f"非法 path 应被拒绝：{bad}"
        assert "error" in res


def test_update_bullet_out_of_range_rejected():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "update_bullet", {"path": "experiences.9.bullets.0", "text": "越界"})
    assert res["ok"] is False
    assert "不存在" in res["error"]


def test_empty_text_rejected():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "update_bullet", {"path": "experiences.0.bullets.0", "text": "   "})
    assert res["ok"] is False


def test_add_bullet():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "add_bullet", {"path": "experiences.0", "text": "主导稳定性治理，线上故障率下降 60%"})
    assert res["ok"] is True
    assert len(_bullets(rid)) == 3
    assert "稳定性治理" in _bullets(rid)[2]


def test_remove_bullet_requires_confirm():
    rid = _make_resume()
    # 未确认 → 拒绝，且不改动简历
    res = ai_tools.run_tool(rid, "remove_bullet", {"path": "experiences.0.bullets.1"})
    assert res["ok"] is False
    assert "确认" in res["error"]
    assert len(_bullets(rid)) == 2

    # 已确认 → 执行
    res2 = ai_tools.run_tool(rid, "remove_bullet", {"path": "experiences.0.bullets.1", "confirm": True})
    assert res2["ok"] is True
    assert len(_bullets(rid)) == 1


def test_update_basics_whitelist():
    rid = _make_resume()
    # 白名单内 → 成功
    res = ai_tools.run_tool(rid, "update_basics", {"field": "headline", "value": "高级后端工程师"})
    assert res["ok"] is True
    assert repository.get_resume(rid)["profile"]["basics"]["headline"] == "高级后端工程师"

    # 白名单外 → 拒绝（不能改 name/photo 等）
    res2 = ai_tools.run_tool(rid, "update_basics", {"field": "name", "value": "张三"})
    assert res2["ok"] is False
    assert repository.get_resume(rid)["profile"]["basics"]["name"] == "工具测试"


def test_save_version():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "save_version", {"name": "AI 定制版", "note": "改了两条要点"})
    assert res["ok"] is True
    versions = repository.list_versions(rid)
    assert any(v["name"] == "AI 定制版" for v in versions)


def test_get_snapshot_lists_bullets():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "get_resume_snapshot", {})
    assert res["ok"] is True
    paths = [b["path"] for b in res["bullets"]]
    assert "experiences.0.bullets.0" in paths
    assert "projects.0.bullets.0" in paths


def test_unknown_tool():
    rid = _make_resume()
    res = ai_tools.run_tool(rid, "no_such_tool", {})
    assert res["ok"] is False
    assert "未知工具" in res["error"]


def test_edits_are_logged():
    """AI 改简历要留痕（timeline 可见）。"""
    rid = _make_resume()
    ai_tools.run_tool(rid, "update_bullet", {"path": "experiences.0.bullets.0", "text": "新文案，含 42% 提升"})
    events = repository.timeline(resume_id=rid)
    assert any(e.get("kind") == "ai_edit" for e in events)

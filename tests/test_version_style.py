"""custom_style 随版本持久化回归：存、读、改、按版本导出复现。"""
from __future__ import annotations

import asyncio

from app.routers import api as api_router
from app.schemas import empty_profile
from app.services import exporting, repository

STYLE = {
    "accent": "#28756A",
    "text_color": "#203A36",
    "muted_color": "#5F7470",
    "font_family": "serif",
    "font_scale": 110,
    "layout": "banner",
    "density": "balanced",
    "align": "left",
    "section_style": "line",
    "margin_mm": 20,
}


def test_version_stores_and_returns_style():
    rid = repository.create_resume("样式版本测试", empty_profile())["id"]
    res = api_router.create_version(
        rid, api_router.CreateVersionRequest(name="自定义外观", template="custom", custom_style=STYLE)
    )
    assert res["ok"]
    vid = res["data"]["id"]
    assert res["data"]["custom_style"]["accent"] == "#28756A"
    assert res["data"]["custom_style"]["layout"] == "banner"
    got = repository.get_version(vid)
    assert got["custom_style"] == res["data"]["custom_style"]
    # 列表接口（不带 profile）也带外观参数
    listed = next(v for v in repository.list_versions(rid) if v["id"] == vid)
    assert listed["custom_style"]["font_scale"] == 110
    repository.delete_resume(rid)


def test_plain_version_style_is_none():
    rid = repository.create_resume("普通版本测试", empty_profile())["id"]
    res = api_router.create_version(rid, api_router.CreateVersionRequest(name="默认外观"))
    assert res["ok"] and res["data"]["custom_style"] is None
    repository.delete_resume(rid)


def test_invalid_style_rejected():
    rid = repository.create_resume("非法样式测试", empty_profile())["id"]
    res = api_router.create_version(
        rid, api_router.CreateVersionRequest(name="坏颜色", template="custom", custom_style={"accent": "red"})
    )
    assert res.status_code == 400
    # create_resume 自带一个默认版本；非法请求不应再多存一个
    assert all(v["name"] != "坏颜色" for v in repository.list_versions(rid))
    repository.delete_resume(rid)


def test_update_version_style():
    rid = repository.create_resume("更新样式测试", empty_profile())["id"]
    vid = api_router.create_version(rid, api_router.CreateVersionRequest(name="待更新"))["data"]["id"]
    res = api_router.update_version(vid, api_router.UpdateVersionRequest(custom_style=STYLE))
    assert res["ok"] and res["data"]["custom_style"]["accent"] == "#28756A"
    # 清空：传 null 之外，空对象也应归一化为默认值而不是报错
    cleared = api_router.update_version(vid, api_router.UpdateVersionRequest(custom_style={}))
    assert cleared["ok"] and cleared["data"]["custom_style"]["accent"] == "#476A88"
    repository.delete_resume(rid)


def test_export_by_version_reproduces_style():
    """按版本导出且未显式指定外观 → 沿用版本的模板与 custom_style。"""
    rid = repository.create_resume("导出复现测试", empty_profile())["id"]
    vid = api_router.create_version(
        rid, api_router.CreateVersionRequest(name="外观快照", template="custom", custom_style=STYLE)
    )["data"]["id"]
    res = asyncio.run(api_router.export_now("pdf", api_router.ExportRequest(version_id=vid)))
    assert res["ok"], res
    data = res["data"]
    assert data["template"] == "custom"
    assert data["custom_style"]["accent"] == "#28756A"
    assert data["custom_style"]["layout"] == "banner"
    exporting.delete_export(data["filename"])
    repository.delete_resume(rid)


def test_export_explicit_style_overrides_version():
    """显式传 custom_style 时优先于版本保存的值。"""
    rid = repository.create_resume("导出覆盖测试", empty_profile())["id"]
    vid = api_router.create_version(
        rid, api_router.CreateVersionRequest(name="外观快照", template="custom", custom_style=STYLE)
    )["data"]["id"]
    override = {**STYLE, "accent": "#9A6148"}
    res = asyncio.run(
        api_router.export_now("pdf", api_router.ExportRequest(version_id=vid, custom_style=override))
    )
    assert res["ok"]
    assert res["data"]["custom_style"]["accent"] == "#9A6148"
    exporting.delete_export(res["data"]["filename"])
    repository.delete_resume(rid)
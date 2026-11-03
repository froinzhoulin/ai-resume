"""3.1 简历 CRUD + 版本管理（含默认版本切换）。"""
from __future__ import annotations

import pytest

from app import db
from app.schemas import normalize_profile
from app.seed import BACKEND_RESUME
from app.services import repository


def _default_count(resume_id: int) -> int:
    row = db.query_one(
        "SELECT COUNT(*) AS c FROM versions WHERE resume_id = ? AND is_default = 1", (resume_id,)
    )
    return int(row["c"])


def test_create_resume_normalizes_and_autocreates_default_version():
    resume = repository.create_resume("pytest-主简历", BACKEND_RESUME, tags=["pytest"])
    assert resume["id"] > 0
    assert resume["profile"]["basics"]["name"] == "张伟"
    assert len(resume["profile"]["experiences"]) == 2
    assert resume["stats"]["completeness"] > 50
    versions = repository.list_versions(resume["id"])
    assert len(versions) == 1
    assert versions[0]["is_default"] is True
    assert versions[0]["name"] == "默认版本"


def test_get_resume_missing_raises_keyerror():
    with pytest.raises(KeyError):
        repository.get_resume(999999)


def test_update_resume_patch():
    resume = repository.create_resume("pytest-待更新", {"name": "旧名字"})
    updated = repository.update_resume(
        resume["id"],
        {"title": "pytest-已更新", "tags": ["新标签"], "profile": {"name": "新名字"}},
    )
    assert updated["title"] == "pytest-已更新"
    assert updated["tags"] == ["新标签"]
    assert updated["profile"]["basics"]["name"] == "新名字"
    assert updated["owner_name"] == "新名字"


def test_create_version_and_default_switching():
    resume = repository.create_resume("pytest-版本机", BACKEND_RESUME)
    rid = resume["id"]
    first_id = repository.list_versions(rid)[0]["id"]

    v2 = repository.create_version(
        rid, name="pytest-裁剪版", profile={"name": "张伟", "summary": "裁剪后的简介"}, is_default=True
    )
    assert v2["id"] != first_id
    assert v2["is_default"] is True
    assert _default_count(rid) == 1  # 全程恰好一个默认版本
    flags = {v["id"]: v["is_default"] for v in repository.list_versions(rid)}
    assert flags[v2["id"]] is True and flags[first_id] is False

    back = repository.update_version(first_id, {"is_default": True})  # 切回第一版
    assert back["is_default"] is True
    assert _default_count(rid) == 1
    assert repository.get_default_profile(rid)["summary"].startswith("5 年")


def test_create_version_same_name_does_not_overwrite():
    """同名保存不能覆盖旧版本——旧内容必须能回退（曾因 upsert 静默丢历史）。"""
    resume = repository.create_resume("pytest-同名版本", BACKEND_RESUME)
    rid = resume["id"]
    v1 = repository.create_version(rid, name="pytest-同name", profile=BACKEND_RESUME)
    v2 = repository.create_version(rid, name="pytest-同name", profile=BACKEND_RESUME, note="第二次")
    assert v2["id"] != v1["id"], "同名应生成新版本，而不是覆盖"
    versions = repository.list_versions(rid)
    assert len(versions) == 3  # 自动默认版 + 两版「同name」
    names = [v["name"] for v in versions]
    assert "pytest-同name" in names
    assert "pytest-同name (2)" in names
    # 第一版的内容与备注保持原样，没被第二次冲掉
    assert repository.get_version(v1["id"])["note"] == ""
    assert repository.get_version(v2["id"])["note"] == "第二次"


def test_version_stores_profile_snapshot():
    resume = repository.create_resume("pytest-快照", BACKEND_RESUME)
    trimmed = {"name": "张伟", "summary": "极简版"}
    v = repository.create_version(resume["id"], name="pytest-极简", profile=trimmed)
    stored = repository.get_version(v["id"])
    assert stored["profile"] == normalize_profile(trimmed)
    assert stored["source_hash"]
    assert "used_count" in stored


def test_delete_resume_cascades_versions():
    resume = repository.create_resume("pytest-将删除", BACKEND_RESUME)
    rid = resume["id"]
    repository.create_version(rid, name="pytest-将被级联", profile=BACKEND_RESUME)
    repository.delete_resume(rid)
    with pytest.raises(KeyError):
        repository.get_resume(rid)
    left = db.query_one("SELECT COUNT(*) AS c FROM versions WHERE resume_id = ?", (rid,))
    assert left["c"] == 0

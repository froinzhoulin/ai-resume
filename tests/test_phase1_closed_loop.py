"""阶段一回归测试：Word 头像嵌入、全局全文检索（岗位/投递）与备份一键恢复。"""
from __future__ import annotations

import base64
import copy
import io
import json
import zipfile

from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app
from app.seed import BACKEND_RESUME
from app.services import exporting, matching, repository


def _make_photo_data_url() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (240, 300), (42, 96, 164)).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def test_docx_embeds_valid_photo_and_gracefully_skips_invalid():
    prof = copy.deepcopy(BACKEND_RESUME)
    prof["basics"]["photo"] = _make_photo_data_url()

    res = exporting.export_docx(prof, template="cn_pro", lang="zh")
    assert res["has_photo"] is True
    doc = Document(config.EXPORT_DIR / res["filename"])
    assert len(doc.inline_shapes) == 1
    assert len(doc.tables) >= 1
    assert prof["basics"]["name"] in doc.tables[0].rows[0].cells[0].text

    # banner 自定义布局下同样支持嵌入头像
    banner_res = exporting.export_docx(
        prof,
        template="custom",
        lang="zh",
        custom_style={"layout": "banner", "accent": "#1e3a8a"},
    )
    assert banner_res["has_photo"] is True

    # 损坏或私网外链头像必须静默跳过，不能阻断导出
    bad_prof = copy.deepcopy(BACKEND_RESUME)
    bad_prof["basics"]["photo"] = "data:image/png;base64,not-valid-base64!!!"
    bad_res = exporting.export_docx(bad_prof, template="cn_pro", lang="zh")
    assert bad_res["has_photo"] is False
    assert (config.EXPORT_DIR / bad_res["filename"]).exists()


def test_global_search_covers_jobs_and_applications():
    job = matching.upsert_job(
        {
            "company": "星辰云原生科技",
            "title": "分布式存储架构师",
            "city": "深圳",
            "salary": "45-65K",
            "raw_text": "负责 Ceph 与 Raft 一致性引擎深度调优，要求高可用容灾经验。",
        }
    )
    app_item = repository.create_application(
        {
            "company": "星辰云原生科技",
            "role": "分布式存储架构师",
            "status": "interview",
            "city": "深圳",
            "note": "一面重点考察了跳表与 LSM-Tree 写放大优化",
        }
    )
    repository.log_event(
        application_id=app_item["id"],
        kind="note",
        message="二面追问了 Raft 脑裂恢复细节",
    )

    client = TestClient(app)
    # FTS5 (>= 3 字符) 检索岗位与投递时间线
    r_job = client.get("/api/search", params={"q": "一致性引擎", "entity": "job"}).json()
    assert r_job["ok"] is True
    assert any(it["entity"] == "job" and it["ref_id"] == job["id"] for it in r_job["data"]["items"])

    r_app = client.get("/api/search", params={"q": "脑裂恢复", "entity": "application"}).json()
    assert r_app["ok"] is True
    assert any(it["entity"] == "application" and it["ref_id"] == app_item["id"] for it in r_app["data"]["items"])

    # 短关键词 (< 3 字符) 自动切换 LIKE 兜底，同样覆盖 job / application
    r_short = client.get("/api/search", params={"q": "跳表", "entity": "application"}).json()
    assert r_short["ok"] is True
    assert any(it["ref_id"] == app_item["id"] for it in r_short["data"]["items"])

    # 重建索引接口返回四类实体统计
    r_reindex = client.post("/api/search/reindex").json()
    assert r_reindex["ok"] is True
    assert {"resumes", "versions", "jobs", "applications"} <= set(r_reindex["data"])

    # 删除后不再出现在检索结果中
    matching.delete_job(job["id"])
    repository.delete_application(app_item["id"])
    r_after = client.get("/api/search", params={"q": "脑裂恢复", "entity": "application"}).json()
    assert not any(it["ref_id"] == app_item["id"] for it in r_after["data"]["items"])


def test_backup_restore_zip_and_json_preserve_secrets_and_safety_snapshot():
    client = TestClient(app)
    original_cfg = config.load_config()
    baseline_snap = repository.backup(prefix="test-suite-baseline")

    try:
        config.update_config({"llm": {"api_key": "sk-keep-me-on-restore"}})
        created = repository.create_resume("恢复前基准简历-Alpha", BACKEND_RESUME)
        snap = repository.backup()

        # 制造一个将被回滚的新简历
        temp_res = repository.create_resume("误操作新增简历-Beta", BACKEND_RESUME)
        assert repository.get_resume(temp_res["id"])["id"] == temp_res["id"]

        # 1) 按备份文件名恢复 ZIP
        resp = client.post("/api/backup/restore", json={"filename": snap["filename"]})
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["data"]["safety_backup"].startswith("pre-restore-")
        assert repository.get_resume(created["id"])["title"] == "恢复前基准简历-Alpha"
        # Beta 在快照之后创建，恢复后应当消失
        assert not any(r["title"] == "误操作新增简历-Beta" for r in repository.list_resumes(limit=200))
        # 本机 API Key 必须保留，未被备份里的空串覆盖
        assert config.load_config()["llm"]["api_key"] == "sk-keep-me-on-restore"

        # 2) 上传单份简历 JSON 导入
        single_payload = json.dumps({"title": "单份JSON导入简历", "profile": BACKEND_RESUME}, ensure_ascii=False).encode("utf-8")
        up_resp = client.post(
            "/api/backup/restore",
            files={"file": ("single.json", single_payload, "application/json")},
            data={"mode": "merge"},
        ).json()
        assert up_resp["ok"] is True
        assert up_resp["data"]["kind"] == "single_resume_json"
        assert up_resp["data"]["resume"]["title"] == "单份JSON导入简历"

        # 3) 全量 JSON 导出并 merge 恢复
        exported = repository.export_all()
        merge_resp = client.post(
            "/api/backup/restore",
            json={"filename": exported["filename"], "mode": "merge"},
        ).json()
        assert merge_resp["ok"] is True
        assert merge_resp["data"]["kind"] == "json"

        # 4) Zip-Slip 恶意路径拦截
        evil_buf = io.BytesIO()
        with zipfile.ZipFile(evil_buf, "w") as zf:
            zf.writestr("../evil.txt", b"boom")
        bad_resp = client.post(
            "/api/backup/restore",
            files={"file": ("evil.zip", evil_buf.getvalue(), "application/zip")},
        )
        assert bad_resp.status_code == 400
        assert bad_resp.json()["ok"] is False
    finally:
        repository.restore_backup(filename=baseline_snap["filename"], restore_config=False)
        config.save_config(original_cfg)

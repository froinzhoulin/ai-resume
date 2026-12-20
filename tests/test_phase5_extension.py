"""MV3 扩展配对、能力隔离、最小网申字段与 ZIP 下载。"""
from __future__ import annotations

import copy
import io
import json
import zipfile

from fastapi.testclient import TestClient

from app.main import app
from app.seed import BACKEND_RESUME
from app.services import repository


def test_extension_endpoints_cors_autofill_match_and_package(monkeypatch):
    client = TestClient(app)
    prof = copy.deepcopy(BACKEND_RESUME)
    prof["basics"]["photo"] = "data:image/png;base64,AAAA"
    prof["basics"]["links"] = [{"label": "GitHub", "url": "https://github.com/candidate-dev"}]
    resume = repository.create_resume("浏览器扩展测试简历", prof)

    assert client.get("/api/extension/autofill-profile").status_code == 401
    credential = client.post(
        "/api/extension/credentials", json={"client": "extension", "scopes": ["match", "clip", "autofill"]},
    ).json()["data"]["token"]
    auth = {"X-Integration-Token": credential, "Origin": "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
    match_resp = client.post(
        "/api/extension/match-preview",
        headers=auth,
        json={
            "company": "瀚海智能",
            "title": "Python 后端开发",
            "city": "北京",
            "salary": "35-50K",
            "url": "https://www.zhipin.com/job_detail/12345.html",
            "raw_text": "熟悉 Python、Redis、MySQL 高并发服务研发与性能优化。",
            "resume_id": resume["id"],
            "save_job": True,
            "create_todo": True,
        },
    )
    assert match_resp.status_code == 200
    assert "access-control-allow-origin" not in match_resp.headers
    m_data = match_resp.json()["data"]
    assert m_data["score"] > 0
    assert m_data["existing_job_id"] is not None
    assert m_data["existing_app_id"] is not None
    assert "application" not in m_data

    fill_resp = client.get(
        "/api/extension/autofill-profile",
        params={"resume_id": resume["id"], "fields": "email,github,photo"},
        headers=auth,
    )
    assert fill_resp.status_code == 200
    assert "access-control-allow-origin" not in fill_resp.headers
    f_data = fill_resp.json()["data"]
    assert f_data == {"fields": {"email": prof["basics"]["email"], "github": "https://github.com/candidate-dev"}}

    # 3. GET /api/extension/package.zip（校验扩展压缩包结构与 manifest.json 合法性）
    pkg_resp = client.get("/api/extension/package.zip")
    assert pkg_resp.status_code == 200
    assert pkg_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(pkg_resp.content)) as zf:
        names = set(zf.namelist())
        assert "ai-resume-extension/manifest.json" in names
        assert "ai-resume-extension/background.js" in names
        assert "ai-resume-extension/content.js" in names
        manifest = json.loads(zf.read("ai-resume-extension/manifest.json").decode("utf-8"))
        assert manifest["manifest_version"] == 3

    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "ext-secret-token")
    admin = {"X-Access-Token": "ext-secret-token"}
    assert client.get("/api/extension/autofill-profile", headers=admin).status_code == 401
    assert client.get("/api/extension/resumes", headers=auth).status_code == 200
    assert client.get("/api/config", headers=auth).status_code == 401
    assert client.delete("/api/extension/credentials/extension", headers=admin).status_code == 200
    assert client.get("/api/extension/resumes", headers=auth).status_code == 401


def test_extension_match_token_cannot_read_fill_fields_or_write_jobs():
    client = TestClient(app)
    assert client.post(
        "/api/extension/credentials", headers={"Origin": "https://jobs.example"},
        json={"client": "extension", "scopes": ["autofill"]},
    ).status_code == 403
    credential = client.post(
        "/api/extension/credentials", json={"client": "extension", "scopes": ["match"]},
    ).json()["data"]["token"]
    auth = {"X-Integration-Token": credential}
    assert client.get("/api/extension/autofill-profile", params={"fields": "email"}, headers=auth).status_code == 403
    response = client.post(
        "/api/extension/match-preview", headers=auth, json={"title": "Python 开发", "save_job": True},
    )
    assert response.status_code == 403

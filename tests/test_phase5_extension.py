"""阶段五回归测试：MV3 浏览器扩展后端接口（跨域匹配预览、网申填充字典、ZIP 下载与口令鉴权）。"""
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

    # 1. 跨域 POST /api/extension/match-preview（模拟从招聘网站或 chrome-extension 发起）
    match_resp = client.post(
        "/api/extension/match-preview",
        headers={"Origin": "https://www.zhipin.com"},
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
    assert match_resp.headers.get("access-control-allow-origin") == "*"
    m_data = match_resp.json()["data"]
    assert m_data["score"] > 0
    assert m_data["existing_job_id"] is not None
    assert m_data["existing_app_id"] is not None

    # 2. GET /api/extension/autofill-profile（剔除 base64 头像，返回扁平网申字段）
    fill_resp = client.get("/api/extension/autofill-profile", params={"resume_id": resume["id"]})
    assert fill_resp.status_code == 200
    assert fill_resp.headers.get("access-control-allow-origin") == "*"
    f_data = fill_resp.json()["data"]
    assert "photo" not in f_data["profile"]["basics"]
    fields = f_data["fields"]
    assert fields["email"] == prof["basics"]["email"]
    assert fields["github"] == "https://github.com/candidate-dev"
    assert fields["skills_text"]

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

    # 4. 启用访问口令时：OPTIONS 预检放行，未带口令拦截 401（含 CORS 头），携带正确口令放行
    monkeypatch.setenv("AI_RESUME_ACCESS_TOKEN", "ext-secret-token")
    opt_resp = client.options("/api/extension/match-preview")
    assert opt_resp.status_code == 204

    unauth_resp = client.get("/api/extension/autofill-profile")
    assert unauth_resp.status_code == 401
    assert unauth_resp.headers.get("access-control-allow-origin") == "*"

    auth_resp = client.get(
        "/api/extension/autofill-profile",
        headers={"X-Access-Token": "ext-secret-token"},
    )
    assert auth_resp.status_code == 200
    assert auth_resp.json()["ok"] is True

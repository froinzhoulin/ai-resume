"""Regression checks for application history, ranking and safe import retries."""
from __future__ import annotations

import io
import time

from docx import Document
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.services import matching, mock_interview, overview, repository


def test_submission_keeps_selected_version_and_does_not_lose_history():
    client = TestClient(app)
    main = repository.create_resume("升级验收简历", {"summary": "Ruby"})
    other = repository.create_resume("另一份升级验收简历")
    version = repository.create_version(
        main["id"], name="当时投递版本", template="en_min", lang="en", profile={
            "basics": {"name": "Historical candidate"}, "summary": "Python FastAPI PostgreSQL",
        },
    )
    jd = "负责 Python FastAPI 服务，使用 PostgreSQL。"
    job = matching.upsert_job({"company": "升级验收公司", "title": "开发工程师", "raw_text": jd})
    body = {"resume_id": main["id"], "version_id": version["id"], "jd_id": job["id"], "auto_match": True}
    assert client.post("/api/applications", json={**body, "resume_id": other["id"]}).status_code == 400

    draft = client.post("/api/applications", json=body).json()["data"]
    assert draft["submission_snapshot"] is None
    assert draft["match_score"] > 0
    assert draft["match_detail"]["source"]["version_id"] == version["id"]
    url = f"/api/applications/{draft['id']}"
    submitted = client.post(f"{url}/move", json={"status": "applied"}).json()["data"]["submission_snapshot"]
    assert submitted["jd_text"] == jd
    assert submitted["resume"]["template"] == "en_min"
    assert submitted["match"]["source"]["version_id"] == version["id"]

    repository.update_version(version["id"], {"profile": {"summary": "Later draft"}})
    matching.delete_job(job["id"])
    repository.delete_resume(main["id"])
    result = client.get(f"{url}/timeline").json()["data"]
    assert result["application"]["submission_snapshot"] == submitted
    assert any(event["to_status"] == "applied" for event in result["events"])
    exported = client.get(f"{url}/submission/export?fmt=docx")
    assert exported.status_code == 200
    document = Document(io.BytesIO(exported.content))
    assert any("Python FastAPI PostgreSQL" in para.text for para in document.paragraphs)


def test_board_counts_all_filtered_records_and_reorders_ties():
    client = TestClient(app)
    cards = [repository.create_application({"company": "系统升级分页测试", "role": str(i)}) for i in range(5)]
    query = {"q": "系统升级分页测试", "limit": 2}
    board = client.get("/api/applications/board", params=query).json()["data"]
    assert board["total"] == 5
    assert board["columns"][0]["count"] == 5
    assert len(board["columns"][0]["items"]) == 2
    params = {**query, "status": "todo", "offset": 2}
    next_page = client.get("/api/applications", params=params).json()["data"]
    assert [row["id"] for row in next_page] == [cards[2]["id"], cards[1]["id"]]
    move = client.post(
        f"/api/applications/{cards[0]['id']}/move", json={"status": "todo", "before_id": cards[3]["id"]}
    )
    assert move.status_code == 200
    sorted_cards = repository.list_applications(query="系统升级分页测试")
    assert [row["id"] for row in sorted_cards] == [cards[i]["id"] for i in (4, 0, 3, 2, 1)]


def test_rejection_after_interview_preserves_historical_conversion():
    item = repository.create_application({"company": "升级阶段统计", "role": "测试", "status": "interview"})
    before = overview.application_funnel()["conversion"]
    repository.update_application(item["id"], {"status": "rejected"})
    after = overview.application_funnel()["conversion"]
    assert after["interview_rate"] == before["interview_rate"]
    assert after["submitted"] == before["submitted"]


def test_repeated_file_import_reuses_resume_across_sync_and_background_modes():
    files = {"file": ("retry.md", b"# Resume\n\nPython engineer delivering reliable services.", "text/markdown")}
    data = {"title": "升级导入重试验收", "create": "true", "use_llm": "false"}
    with TestClient(app) as client:
        first = client.post("/api/resumes/import", files=files, data=data).json()["data"]
        assert not first["reused"]
        task = client.post("/api/resumes/import/async", files=files, data=data).json()["data"]
        for _ in range(150):
            row = client.get(f"/api/tasks/{task['task_id']}").json()["data"]
            if row["status"] in {"done", "failed"}:
                break
            time.sleep(0.02)
        assert row["status"] == "done", row
        assert row["result"]["reused"]
        assert row["result"]["resume"]["id"] == first["resume"]["id"]


def test_preview_confirm_shares_idempotency_with_direct_import():
    files = {"file": ("preview.md", b"# Preview\n\nUnique preview idempotency resume.", "text/markdown")}
    form = {"title": "预览确认幂等验收", "create": "false", "use_llm": "false"}
    with TestClient(app) as client:
        preview = client.post("/api/resumes/import", files=files, data=form).json()["data"]
        receipt = preview["import_receipt"]
        assert receipt
        payload = {
            "receipt": receipt,
            "profile": preview["profile"],
            "title": form["title"],
            "source": preview["source"],
            "confidence": preview["confidence"],
        }
        first = client.post("/api/resumes/import/confirm", json=payload).json()["data"]
        repeated = client.post("/api/resumes/import/confirm", json=payload).json()["data"]
        assert not first["reused"]
        assert repeated["reused"]
        assert repeated["resume"]["id"] == first["resume"]["id"]

        direct = client.post(
            "/api/resumes/import", files=files, data={**form, "create": "true"},
        ).json()["data"]
        assert direct["reused"]
        assert direct["resume"]["id"] == first["resume"]["id"]
        repository.delete_resume(first["resume"]["id"])


def test_mock_interview_keeps_frozen_submission_provenance():
    client = TestClient(app)
    old_resume = repository.create_resume("旧投递简历", {"summary": "OLD-SNAPSHOT-TOKEN"})
    old_version = repository.create_version(
        old_resume["id"], name="旧投递版本", profile={"summary": "OLD-SNAPSHOT-TOKEN"},
    )
    new_resume = repository.create_resume("新关联简历", {"summary": "NEW-CURRENT-TOKEN"})
    new_version = repository.create_version(
        new_resume["id"], name="新关联版本", profile={"summary": "NEW-CURRENT-TOKEN"},
    )
    old_job = matching.upsert_job({"company": "旧公司", "title": "旧岗位", "raw_text": "OLD-JD-TOKEN"})
    new_job = matching.upsert_job({"company": "新公司", "title": "新岗位", "raw_text": "NEW-JD-TOKEN"})
    application = repository.create_application({
        "company": "旧公司",
        "role": "旧岗位",
        "resume_id": old_resume["id"],
        "version_id": old_version["id"],
        "jd_id": old_job["id"],
    })
    repository.update_application(application["id"], {"status": "applied"})
    repository.update_application(application["id"], {
        "resume_id": new_resume["id"],
        "version_id": new_version["id"],
        "jd_id": new_job["id"],
    })

    started = client.post(
        "/api/interviews",
        json={"application_id": application["id"], "use_llm": False, "style": "tech"},
    )
    assert started.status_code == 200
    session_id = started.json()["data"]["id"]
    row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (session_id,))
    assert row["resume_id"] == old_resume["id"]
    assert row["version_id"] == old_version["id"]
    assert row["job_id"] == old_job["id"]
    assert "OLD-SNAPSHOT-TOKEN" in row["profile_snapshot"]
    assert "NEW-CURRENT-TOKEN" not in row["profile_snapshot"]
    assert row["jd_text"] == "OLD-JD-TOKEN"
    mock_interview.delete_interview(session_id)

    repository.delete_resume(old_resume["id"])
    matching.delete_job(old_job["id"])
    frozen = client.post(
        "/api/interviews",
        json={"application_id": application["id"], "use_llm": False, "style": "tech"},
    )
    assert frozen.status_code == 200
    frozen_id = frozen.json()["data"]["id"]
    frozen_row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (frozen_id,))
    assert frozen_row["resume_id"] is None
    assert frozen_row["version_id"] is None
    assert frozen_row["job_id"] is None
    assert "OLD-SNAPSHOT-TOKEN" in frozen_row["profile_snapshot"]
    assert frozen_row["jd_text"] == "OLD-JD-TOKEN"

    mock_interview.delete_interview(frozen_id)
    repository.delete_application(application["id"])
    repository.delete_resume(new_resume["id"])
    matching.delete_job(new_job["id"])


def test_mock_interview_explicit_material_overrides_application_links():
    client = TestClient(app)
    old_resume = repository.create_resume("面试旧简历", {"summary": "OLD-MATERIAL"})
    old_version = repository.create_version(
        old_resume["id"], name="面试旧版本", profile={"summary": "OLD-VERSION"},
    )
    new_resume = repository.create_resume("面试新简历", {"summary": "NEW-CURRENT"})
    new_version = repository.create_version(
        new_resume["id"], name="面试新版本", profile={"summary": "NEW-VERSION"},
    )
    application = repository.create_application({
        "company": "面试边界公司",
        "role": "面试边界岗位",
        "resume_id": old_resume["id"],
        "version_id": old_version["id"],
    })
    repository.update_application(application["id"], {"status": "applied"})

    by_resume = client.post(
        "/api/interviews",
        json={"application_id": application["id"], "resume_id": new_resume["id"], "use_llm": False},
    )
    assert by_resume.status_code == 200
    resume_session_id = by_resume.json()["data"]["id"]
    resume_row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (resume_session_id,))
    assert resume_row["resume_id"] == new_resume["id"]
    assert resume_row["version_id"] is None
    assert "NEW-CURRENT" in resume_row["profile_snapshot"]

    by_version = client.post(
        "/api/interviews",
        json={"application_id": application["id"], "version_id": new_version["id"], "use_llm": False},
    )
    assert by_version.status_code == 200
    version_session_id = by_version.json()["data"]["id"]
    version_row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (version_session_id,))
    assert version_row["resume_id"] == new_resume["id"]
    assert version_row["version_id"] == new_version["id"]
    assert "NEW-VERSION" in version_row["profile_snapshot"]

    mismatch = client.post(
        "/api/interviews",
        json={
            "application_id": application["id"],
            "resume_id": old_resume["id"],
            "version_id": new_version["id"],
            "use_llm": False,
        },
    )
    assert mismatch.status_code == 400

    mock_interview.delete_interview(resume_session_id)
    mock_interview.delete_interview(version_session_id)
    repository.delete_application(application["id"])
    repository.delete_resume(old_resume["id"])
    repository.delete_resume(new_resume["id"])

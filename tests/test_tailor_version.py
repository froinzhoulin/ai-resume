"""Regression tests for tailoring a saved version or an editor draft."""
from fastapi.testclient import TestClient

from app.main import app
from app.services import repository

JD = "Python FastAPI PostgreSQL"


def test_tailor_saves_a_separate_version_with_selected_content_and_style():
    client = TestClient(app)
    main = repository.create_resume("主简历", {"summary": "Main profile"})
    rid = main["id"]
    source = repository.create_version(
        rid,
        name="English snapshot",
        template="custom",
        lang="en",
        custom_style={"accent": "#28756A", "layout": "banner"},
        profile={
            "summary": "Selected profile",
            "experiences": [{"company": "Demo", "bullets": ["Design", "Python FastAPI PostgreSQL"]}],
        },
    )
    response = client.post(
        f"/api/resumes/{rid}/tailor",
        json={"version_id": source["id"], "jd_text": JD, "max_bullets": 1, "save_version": True},
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    saved = repository.get_version(result["version"]["id"])
    assert saved["id"] != source["id"]
    assert saved["resume_id"] == rid
    assert saved["profile"] == result["profile"]
    assert saved["profile"]["summary"] == "Selected profile"
    assert result["before"]["bullet_count"] == 2
    assert result["after"]["bullet_count"] == 1
    for field in ("template", "lang", "custom_style"):
        assert saved[field] == source[field]
    assert repository.get_version(source["id"]) == source
    current = repository.get_resume(rid)
    assert current["profile"] == main["profile"]
    assert current["revision"] == main["revision"]


def test_tailor_preview_prefers_a_draft_and_falls_back_to_main_without_a_version():
    client = TestClient(app)
    rid = repository.create_resume("主简历", {"summary": "Main profile"})["id"]
    version = repository.create_version(rid, name="Snapshot", profile={"summary": "Saved profile"})
    url = f"/api/resumes/{rid}/tailor"
    versions = repository.list_versions(rid)
    for fields, expected in [
        ({}, "Main profile"),
        ({"profile": {"summary": "Draft"}}, "Draft"),
        ({"version_id": version["id"], "profile": {"summary": "Draft"}}, "Draft"),
    ]:
        response = client.post(url, json={"jd_text": JD, **fields})
        assert response.status_code == 200, response.text
        assert response.json()["data"]["profile"]["summary"] == expected
    assert repository.list_versions(rid) == versions


def test_tailor_rejects_mismatched_or_missing_versions_before_saving():
    client = TestClient(app)
    rid = repository.create_resume("目标简历")["id"]
    other = repository.create_resume("其他简历")["id"]
    version_id = repository.list_versions(other)[0]["id"]
    url = f"/api/resumes/{rid}/tailor"
    versions = repository.list_versions(rid)
    payload = {"version_id": version_id, "jd_text": JD, "save_version": True}
    assert client.post(url, json=payload).status_code == 400
    assert client.post(url, json={**payload, "profile": {"summary": "Draft"}}).status_code == 400
    repository.delete_version(version_id)
    assert client.post(url, json=payload).status_code == 404
    assert repository.list_versions(rid) == versions

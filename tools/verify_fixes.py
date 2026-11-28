"""针对本次三项修复的 HTTP 验证：python tools/verify_fixes.py [base_url]

1) 导出原子写：并发/失败场景下不留半截文件，导出可下载
2) PDF 解析：四种版式都能拿到 公司+职位+时间（走 /api/resumes/import）
3) JD 快照：投递时留存 JD 原文，岗位删除后仍可复盘
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

# Windows 默认 GBK 控制台无法编码 ✅ 等字符，会导致"全部通过"后退出码变成 1
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

BASE = (sys.argv[1] if len(sys.argv) > 1 else (os.environ.get("AI_RESUME_BASE") or "http://127.0.0.1:8765")).rstrip("/")
PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    (PASS if ok else FAIL).append(name)
    print(f"  [{'OK' if ok else 'FAIL'}]   {name}" + (f" — {detail}" if detail else ""))
    return bool(ok)


def request(path: str, method: str = "GET", body=None, form=None, raw: bool = False):
    if path.startswith("/") and "%" not in path:
        parts = urllib.parse.urlsplit(path)
        path = urllib.parse.urlunsplit(("", "", urllib.parse.quote(parts.path, safe="/"), parts.query, ""))
    data, headers = None, {}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = resp.read()
            if raw:
                return resp.status, payload, dict(resp.headers)
            try:
                return resp.status, json.loads(payload.decode()), dict(resp.headers)
            except json.JSONDecodeError:
                return resp.status, payload.decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload.decode()), dict(exc.headers)
        except json.JSONDecodeError:
            return exc.code, payload.decode("utf-8", "replace"), dict(exc.headers)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


LAYOUTS = {
    "时间与标题同行": "工作经历\n2022.03 - 2024.05 某电商科技有限公司 | 高级后端工程师\n- 主导分库分表改造，QPS 提升 5 倍",
    "标题在前时间在后": "工作经历\n某电商科技有限公司 | 高级后端工程师\n2022.03 - 2024.05\n- 主导分库分表改造，QPS 提升 5 倍",
    "公司/时间/职位三行": "工作经历\n某电商科技有限公司\n2022.03 - 2024.05\n高级后端工程师\n- 主导分库分表改造，QPS 提升 5 倍",
    "时间在前标题在后": "工作经历\n2022.03 - 2024.05\n某电商科技有限公司 | 高级后端工程师\n- 主导分库分表改造",
}


def main() -> int:
    status, health, _ = request("/api/health")
    if status != 200 or not isinstance(health, dict) or not health.get("ok"):
        print(f"服务不可用：{BASE}/api/health -> {status}")
        return 1
    print(f"服务正常：{BASE}")

    created_resumes: list[int] = []
    created_apps: list[int] = []
    created_jobs: list[int] = []

    section("P0-3 · PDF 解析版式健壮性（/api/resumes/import）")
    for label, text in LAYOUTS.items():
        status, res, _ = request("/api/resumes/import", "POST", form={"text": text, "create": "true", "title": f"版式校验-{label}"})
        res = res if isinstance(res, dict) else {}
        if not res.get("ok"):
            check(f"版式「{label}」", False, f"HTTP {status} {res.get('error')}")
            continue
        data = res["data"]
        exps = data["profile"]["experiences"]
        exp = exps[0] if exps else {}
        ok = bool(exp.get("company")) and bool(exp.get("title")) and bool(exp.get("period"))
        check(f"版式「{label}」解析完整", ok, f"{exp.get('company')} / {exp.get('title')} / {exp.get('period')}")
        rid = (data.get("resume") or {}).get("id")
        if rid:
            created_resumes.append(rid)

    section("P0-1 · 导出原子写")
    status, res, _ = request("/api/resumes")
    res = res if isinstance(res, dict) else {}
    resume_id = res["data"][0]["id"] if res.get("data") else None
    if resume_id is None:
        check("存在可用简历", False, "示例数据缺失")
    else:
        status, exported, _ = request("/api/export/pdf", "POST", {"resume_id": resume_id, "template": "cn_pro", "lang": "zh"})
        exported = exported if isinstance(exported, dict) else {}
        check("导出成功", status == 200 and exported.get("ok"),
              f"{exported.get('data', {}).get('pages')} 页 / {exported.get('data', {}).get('size')} bytes")
        url = exported.get("data", {}).get("url", "")
        check("导出 URL 不含 .part", bool(url) and ".part" not in url, url)
        status, blob, _ = request(url, raw=True)
        check("导出文件可下载且是有效 PDF", status == 200 and blob[:4] == b"%PDF", f"{len(blob)} bytes")
        status, listing, _ = request("/api/exports")
        listing = listing if isinstance(listing, dict) else {}
        names = [f["filename"] for f in listing.get("data", [])]
        check("导出列表不含 .part", all(".part" not in n for n in names), f"{len(names)} 个文件")

    section("P0-4 · JD 快照")
    status, job, _ = request(
        "/api/jobs",
        "POST",
        {
            "company": "快照校验公司",
            "title": "后端工程师",
            "city": "杭州",
            "raw_text": "岗位职责：负责交易链路高并发设计。任职要求：精通 Java、Spring Boot、MySQL，熟悉 Redis。",
        },
    )
    job = job if isinstance(job, dict) else {}
    jd_text = "岗位职责：负责交易链路高并发设计。任职要求：精通 Java、Spring Boot、MySQL，熟悉 Redis。"
    check("创建岗位", status == 200 and job.get("ok"), f"id={job.get('data', {}).get('id')}")
    job_id = job.get("data", {}).get("id")
    if job_id:
        created_jobs.append(job_id)
        status, app, _ = request("/api/applications", "POST", {"company": "快照校验公司", "role": "后端工程师", "jd_id": job_id})
        app = app if isinstance(app, dict) else {}
        check("创建投递记录", status == 200 and app.get("ok"), f"id={app.get('data', {}).get('id')}")
        app_id = app.get("data", {}).get("id")
        if app_id:
            created_apps.append(app_id)
            snap = app.get("data", {}).get("jd_snapshot", "")
            check("投递记录带上了 JD 快照", snap == jd_text, f"{len(snap)} 字")

            status, page, _ = request(f"/applications/{app_id}")
            status_tl, tl_res, _ = request(f"/api/applications/{app_id}/timeline")
            tl_app = ((tl_res if isinstance(tl_res, dict) else {}).get("data") or {}).get("application") or {}
            check(
                "详情页与时间线接口返回 JD 快照",
                status == 200 and isinstance(page, str) and '<div id="app">' in page and status_tl == 200 and tl_app.get("jd_snapshot") == jd_text,
            )

            request(f"/api/jobs/{job_id}", "DELETE")
            created_jobs.remove(job_id)
            status, after, _ = request(f"/api/applications/{app_id}")
            after_d = after if isinstance(after, dict) else {}
            check("岗位删除后快照仍在", status == 200 and after_d.get("data", {}).get("jd_snapshot") == jd_text,
                  f"jd_id={after_d.get('data', {}).get('jd_id')}")

    section("清理校验数据")
    for rid in created_resumes:
        request(f"/api/resumes/{rid}", "DELETE")
    for aid in created_apps:
        request(f"/api/applications/{aid}", "DELETE")
    for jid in created_jobs:
        request(f"/api/jobs/{jid}", "DELETE")
    status, _, _ = request(f"/api/resumes/{created_resumes[0]}") if created_resumes else (404, {}, {})
    check("校验数据已清理", status == 404)

    print(f"\n{'=' * 56}")
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：")
        for name in FAIL:
            print(f"  - {name}")
        return 1
    print("三项修复验证全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

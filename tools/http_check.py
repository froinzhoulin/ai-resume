"""HTTP 层端到端校验：python tools/http_check.py [base_url]

需要先启动服务：.\\\\.venv\\\\Scripts\\\\python.exe run.py
覆盖所有页面路由 + 主要 API + 导出下载 + WebSocket 握手。
"""
from __future__ import annotations

import json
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

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    (PASS if ok else FAIL).append(name)
    print(f"  [{'OK' if ok else 'FAIL'}]   {name}" + (f" — {detail}" if detail else ""))
    return ok


def request(path: str, method: str = "GET", body=None, headers=None, raw: bool = False, form=None):
    # 文件名可能含中文：未编码时统一编码一次；已含 % 的（如导出返回的 URL）原样使用
    if path.startswith("/") and "%" not in path:
        split = urllib.parse.urlsplit(path)
        path = urllib.parse.urlunsplit(
            (split.scheme, split.netloc, urllib.parse.quote(split.path, safe="/"), split.query, split.fragment)
        )
    url = BASE + path
    data = None
    hdrs = dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = resp.read()
            if raw:
                return resp.status, payload, dict(resp.headers)
            try:
                return resp.status, json.loads(payload.decode("utf-8")), dict(resp.headers)
            except json.JSONDecodeError:
                return resp.status, payload.decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload.decode("utf-8")), dict(exc.headers)
        except json.JSONDecodeError:
            return exc.code, payload.decode("utf-8", "replace"), dict(exc.headers)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def as_dict(res: object) -> dict:
    """服务端 500 时返回的是纯文本，统一收敛成 dict 以免校验脚本自身报错。"""
    return res if isinstance(res, dict) else {}


def _strip_css_comments(css: str) -> str:
    """去掉 /* ... */ 注释——注释里的示例选择器会干扰规则解析。"""
    import re as _re

    return _re.sub(r"/\*.*?\*/", "", css or "", flags=_re.DOTALL)


def _css_rules(css: str, prop: str = "display") -> dict[str, str]:
    """解析 CSS，返回 {选择器: 该属性值}，用于断言规则是否按预期生效。

    只关心单条声明（不处理嵌套媒体查询），足够覆盖导航这类结构断言。
    """
    import re as _re

    rules: dict[str, str] = {}
    for match in _re.finditer(r"([^{}]+)\{([^{}]*)\}", _strip_css_comments(css)):
        selector = " ".join(match.group(1).split())
        if not selector or selector.startswith("@"):
            continue
        for decl in match.group(2).split(";"):
            if ":" not in decl:
                continue
            key, _, value = decl.partition(":")
            if key.strip() == prop:
                rules[selector] = value.strip()
    return rules


def main() -> int:
    section("页面路由")
    status, health, _ = request("/api/health")
    check("GET /api/health", status == 200 and health.get("ok"), json.dumps(health.get("data", {}).get("fonts", {}), ensure_ascii=False))

    # / 已切到 Vue 版（307 跳到 /app/），旧版首页在 /legacy
    status_root, root_body, _ = request("/")
    root_body = root_body if isinstance(root_body, str) else ""
    check(
        "GET / 跳转到 Vue 版",
        status_root in (301, 302, 307, 308) or 'id="app"' in root_body,
        f"HTTP {status_root}",
    )
    status, home, _ = request("/legacy")
    home = home if isinstance(home, str) else ""
    check("GET /legacy 旧版首页可用", status == 200 and len(home) > 500, f"{len(home)} bytes")

    pages = [
        ("/resumes", "简历库"),
        ("/resumes/new", "新建简历"),
        ("/import", "导入"),
        ("/analyze", "诊断"),
        ("/board", "看板"),
        ("/jobs", "岗位"),
        ("/search?q=" + urllib.parse.quote("分库分表"), "检索"),
        ("/settings", "设置"),
    ]
    for path, label in pages:
        status, html, _ = request(path, raw=False)
        ok = status == 200 and isinstance(html, str) and "<html" in html
        missing = "模板变量未渲染" if (ok and "{{" in html) else ""
        check(f"GET {path} ({label})", ok and not missing, missing or f"{len(html) if isinstance(html, str) else 0} 字节")

    section("简历 API")
    status, res, _ = request("/api/resumes")
    check("GET /api/resumes", status == 200 and res.get("ok"), f"{len(res.get('data', []))} 份（含示例数据）")
    resume_id = res["data"][0]["id"] if res.get("data") else None
    check("示例数据已注入", resume_id is not None, f"resume #{resume_id}")

    status, detail, _ = request(f"/resumes/{resume_id}")
    check(f"GET /resumes/{resume_id} 编辑器渲染", status == 200 and "editor.js" in detail)

    status, created, _ = request(
        "/api/resumes",
        "POST",
        {"title": "HTTP 校验简历", "profile": {"basics": {"name": "校验员", "email": "check@example.com"}}, "tags": ["校验"]},
    )
    check("POST /api/resumes", status == 200 and created.get("ok"), f"id={created.get('data', {}).get('id')}")
    new_id = created["data"]["id"]

    status, updated, _ = request(
        f"/api/resumes/{new_id}",
        "PUT",
        {"profile": {"basics": {"name": "校验员", "email": "check@example.com"}, "summary": "负责分库分表治理，QPS 提升 5 倍",
                     "experiences": [{"company": "验证公司", "title": "后端", "period": "2021.01 - 2024.01",
                                      "bullets": ["主导分库分表改造，QPS 从 800 提升到 6000"]}]}},
    )
    check("PUT /api/resumes/{id}", status == 200 and updated.get("ok"), f"要点 {updated.get('data', {}).get('stats', {}).get('bullet_count')} 条")

    section("分析 / 匹配 API")
    jd = "岗位职责：负责交易核心链路高并发设计。任职要求：精通 Java、Spring Boot、MySQL，熟悉 Redis、Kafka、Docker、Kubernetes，有分库分表与全链路压测经验。"
    status, match, _ = request("/api/match", "POST", {"resume_id": new_id, "jd_text": jd})
    check("POST /api/match", status == 200 and match.get("ok"), f"匹配分 {match.get('data', {}).get('score')}")

    status, analysis, _ = request("/api/analyze", "POST", {"resume_id": new_id, "jd_text": jd})
    check("POST /api/analyze", status == 200 and analysis.get("ok"),
          f"量化率 {analysis.get('data', {}).get('quantification', {}).get('rate')}% / 空泛词 {analysis.get('data', {}).get('cliches', {}).get('count')}")

    status, cov, _ = request("/api/coverage", "POST", {"resume_id": new_id, "jd_text": jd})
    check("POST /api/coverage", status == 200 and cov.get("ok"), f"覆盖率 {cov.get('data', {}).get('coverage', {}).get('coverage')}%")

    status, tailor, _ = request(f"/api/resumes/{new_id}/tailor", "POST", {"jd_text": jd, "keep_ratio": 0.7, "save_version": True})
    check("POST /api/resumes/{id}/tailor", status == 200 and tailor.get("ok"),
          f"{tailor.get('data', {}).get('match_before')} → {tailor.get('data', {}).get('match_after')}")

    status, rw, _ = request("/api/rewrite", "POST", {"resume_id": new_id, "jd_text": jd, "mode": "bullets", "use_llm": False})
    rw = as_dict(rw)
    check("POST /api/rewrite（bullets）", status == 200 and rw.get("ok"), f"{len(rw.get('data', {}).get('suggestions', []))} 条建议 / source={rw.get('data', {}).get('source')}")

    status, fq, _ = request("/api/rewrite", "POST", {"resume_id": new_id, "jd_text": jd, "mode": "followups", "use_llm": False})
    fq = as_dict(fq)
    check("POST /api/rewrite（HR 追问）", status == 200 and fq.get("ok"), f"{len(fq.get('data', {}).get('questions', []))} 个问题")

    status, sm, _ = request("/api/rewrite", "POST", {"resume_id": new_id, "mode": "summary", "use_llm": False})
    sm = as_dict(sm)
    check("POST /api/rewrite（简介）", status == 200 and sm.get("ok"))

    section("导出 API")
    status, pdf, _ = request("/api/export/pdf", "POST", {"resume_id": new_id, "template": "cn_pro", "lang": "zh"})
    check("POST /api/export/pdf", status == 200 and pdf.get("ok"), f"{pdf.get('data', {}).get('pages')} 页 / {pdf.get('data', {}).get('size')} bytes")
    pdf_url = pdf["data"]["url"]

    status, blob, headers = request(pdf_url, raw=True)
    check("GET 导出文件（PDF 下载）", status == 200 and blob[:4] == b"%PDF", f"{len(blob)} bytes / {headers.get('content-type')}")

    status, docx, _ = request("/api/export/docx", "POST", {"resume_id": new_id, "template": "en_min", "lang": "en"})
    check("POST /api/export/docx", status == 200 and docx.get("ok"), f"{docx.get('data', {}).get('size')} bytes")

    versions = request(f"/api/resumes/{new_id}/versions")[1]["data"]
    vid = versions[0]["id"]
    status, vpdf, headers = request(f"/api/versions/{vid}/export?fmt=pdf", raw=True)
    check("GET /api/versions/{id}/export?fmt=pdf", status == 200 and vpdf[:4] == b"%PDF", f"{len(vpdf)} bytes")

    section("版本 / 投递 / 时间线 / 检索")
    status, v, _ = request(f"/api/versions/{vid}")
    check("GET /api/versions/{id}", status == 200 and v.get("ok"), f"被投递 {v.get('data', {}).get('used_count')} 次")

    status, app, _ = request("/api/applications", "POST", {"company": "HTTP 校验公司", "role": "后端工程师", "status": "todo", "resume_id": new_id, "version_id": vid})
    check("POST /api/applications", status == 200 and app.get("ok"), f"id={app.get('data', {}).get('id')}")
    app_id = app["data"]["id"]

    status, moved, _ = request(f"/api/applications/{app_id}", "PUT", {"status": "interview"})
    check("PUT /api/applications/{id}（状态流转）", status == 200 and moved.get("data", {}).get("status") == "interview")

    status, tl, _ = request(f"/api/applications/{app_id}/timeline")
    check("GET /api/applications/{id}/timeline", status == 200 and tl.get("ok", True), f"{len(tl.get('data', {}).get('events', []))} 条事件")

    # 详情页依赖 status_labels 全局变量，这里做回归防护
    status, detail_html, _ = request(f"/applications/{app_id}")
    check("GET /applications/{id} 详情页渲染", status == 200 and isinstance(detail_html, str) and "时间线" in detail_html,
          f"{len(detail_html) if isinstance(detail_html, str) else 0} 字节")

    status, editor_html, _ = request(f"/resumes/{new_id}?version={vid}")
    check("GET /resumes/{id}?version= 指定版本渲染", status == 200 and isinstance(editor_html, str) and "editor.js" in editor_html)

    status, board, _ = request("/api/applications/board")
    check("GET /api/applications/board", status == 200 and board.get("ok"), f"{len(board.get('data', {}).get('columns', []))} 列")

    status, srch, _ = request("/api/search?q=" + urllib.parse.quote("分库分表"))
    check("GET /api/search（中文词组）", status == 200 and srch.get("data", {}).get("total", 0) > 0,
          f"引擎 {srch.get('data', {}).get('engine')} / {srch.get('data', {}).get('total')} 条")

    status, page, _ = request("/search?q=" + urllib.parse.quote("分库分表"))
    check("检索页渲染命中结果", status == 200 and "<mark>" in page)

    section("岗位 API")
    status, job, _ = request("/api/jobs", "POST", {"company": "HTTP 校验公司", "title": "后端工程师", "city": "杭州", "raw_text": jd})
    check("POST /api/jobs", status == 200 and job.get("ok"), f"id={job.get('data', {}).get('id')} 去重={job.get('data', {}).get('deduped')}")
    job_id = job["data"]["id"]

    status, dup, _ = request("/api/jobs", "POST", {"company": "HTTP 校验公司", "title": "后端工程师", "city": "杭州", "raw_text": jd})
    check("重复岗位被去重", dup.get("data", {}).get("deduped") is True and dup.get("data", {}).get("id") == job_id)

    status, ranked, _ = request("/api/jobs/rank", "POST", {"resume_id": new_id, "limit": 10})
    check("POST /api/jobs/rank", status == 200 and ranked.get("ok"), f"{ranked.get('data', {}).get('total')} 个岗位参与排序")

    status, mj, _ = request("/api/match", "POST", {"job_id": job_id, "resume_id": new_id})
    check("POST /api/match（按岗位）", status == 200 and mj.get("ok"), f"匹配分 {mj.get('data', {}).get('score')}")

    section("导入 / 提取 API")
    status, ext, _ = request("/api/extract", "POST", form={"text": "熟悉 Redis 与分库分表"})
    ext = as_dict(ext)
    check("POST /api/extract（文本）", status == 200 and ext.get("ok"), f"{len(ext.get('data', {}).get('keywords', []))} 个关键词")

    sample_text = (
        "张伟\n后端工程师\n13800000009\nzhangwei@example.com\n\n"
        "工作经历\n2022.03 - 至今 某公司 | 后端工程师\n- 主导分库分表改造，QPS 提升 5 倍\n\n"
        "专业技能\n语言：Java、Go"
    )
    status, imp, _ = request("/api/resumes/import", "POST", form={"text": sample_text, "create": "true", "title": "HTTP 校验导入"})
    imp = as_dict(imp)
    check("POST /api/resumes/import（粘贴文本解析）", status == 200 and imp.get("ok"),
          f"置信度 {imp.get('data', {}).get('confidence')}% / 经历 {len(imp.get('data', {}).get('profile', {}).get('experiences', []))} 段")
    imported_id = (imp.get("data", {}).get("resume") or {}).get("id")

    section("安全回归：/search 摘要 XSS")
    xss_marker = "httpxsszq"
    xss_payload = "<script>document.title='PWNED'</script>"
    status, xss_res, _ = request(
        "/api/resumes",
        "POST",
        body={
            "title": "HTTP XSS 校验",
            "profile": {"basics": {"name": xss_marker}, "summary": f"{xss_marker} {xss_payload} {xss_marker}"},
        },
    )
    xss_res = as_dict(xss_res)
    xss_id = xss_res.get("data", {}).get("id")
    check("POST /api/resumes（XSS 载荷入库）", status == 200 and bool(xss_id))

    status, page_res, _ = request(f"/search?q={xss_marker}", raw=True)
    if isinstance(page_res, bytes):
        page_html = page_res.decode("utf-8", "replace")
    else:
        page_html = str(page_res)
    check("/search 页面不输出可执行 script 标签", xss_payload not in page_html,
          "未转义即存在存储型 XSS")
    check("/search 页面输出转义实体", "&lt;script&gt;" in page_html)
    check("/search 高亮 <mark> 仍生效", "<mark>" in page_html)

    status, img_page, _ = request("/api/search?q=" + xss_marker)
    img_page = as_dict(img_page)
    snippet = ((img_page.get("data") or {}).get("items") or [{}])[0].get("snippet", "")
    check("API 摘要不含未转义标签", "<script>" not in snippet, f"得到 {snippet[:50]!r}")

    if xss_id:
        request(f"/api/resumes/{xss_id}", "DELETE")

    section("安全回归：照片外链 SSRF")
    ssrf_payload = f"{BASE}/api/config"
    status, ssrf_res, _ = request(
        "/api/resumes",
        "POST",
        body={"title": "HTTP SSRF 校验", "profile": {"basics": {"name": "ssrf", "photo": ssrf_payload}}},
    )
    ssrf_res = as_dict(ssrf_res)
    ssrf_id = ssrf_res.get("data", {}).get("id")
    # 内网照片应被静默跳过：导出必须成功，且不因照片失败而报错
    status, exp, _ = request("/api/export/pdf", "POST", body={"resume_id": ssrf_id, "template": "cn_pro"})
    exp = as_dict(exp)
    check("内网照片不阻断 PDF 导出（静默降级）", status == 200 and exp.get("ok"),
          f"pages={exp.get('data', {}).get('pages')}")
    if ssrf_id:
        request(f"/api/resumes/{ssrf_id}", "DELETE")

    section("回归：异步导入 create 开关")
    _, before_stats, _ = request("/api/stats")
    before_n = as_dict(before_stats).get("data", {}).get("counts", {}).get("resumes", 0)
    # 同步端点 create=false 明确不建简历
    status, noimp, _ = request("/api/resumes/import", "POST", form={"text": sample_text, "create": "false"})
    noimp = as_dict(noimp)
    check("同步导入 create=false 不建简历", status == 200 and noimp.get("data", {}).get("resume") is None)
    _, after_stats, _ = request("/api/stats")
    after_n = as_dict(after_stats).get("data", {}).get("counts", {}).get("resumes", 0)
    check("create=false 后简历数不变", after_n == before_n, f"{before_n} -> {after_n}")

    section("静态路由优先级")
    status, adapters, _ = request("/api/jobs/adapters")
    adapters = as_dict(adapters)
    check("GET /api/jobs/adapters（不被 /jobs/{job_id} 抢占）", status == 200 and adapters.get("ok"),
          f"已实现 {len(adapters.get('data', {}).get('adapters', []))} 个 / 待做 {len(adapters.get('data', {}).get('pending', []))} 个")
    status, _, _ = request("/api/versions/999999")
    check("不存在版本返回 404（不误匹配其它路由）", status == 404)

    section("界面：可展开导航列与设计令牌")
    import re as _re

    # / 已跳到 Vue 版，旧版页面的检查从 /legacy 取
    status, home, _ = request("/legacy")
    home = home if isinstance(home, str) else ""
    groups = len(_re.findall(r'class="nav-group"', home))
    children = sum(
        len(_re.findall(r"<a href=", seg))
        for seg in _re.findall(r'<div class="nav-children">(.*?)</div>\s*</div>', home, _re.DOTALL)
    )
    check("侧边栏为可展开列（6 组 / 9 子项）", groups == 6 and children == 9, f"{groups} 组 / {children} 子项")
    check("组标题是按钮且带 aria-expanded", home.count("nav-group-toggle") == 6 and 'aria-expanded="true"' in home)
    check("有整栏收起按钮", 'id="navCollapse"' in home)
    check("有窄屏抽屉按钮与遮罩", 'id="navToggle"' in home and 'id="scrim"' in home)
    check("有跳转到主内容的 skip-link", 'class="skip-link"' in home and 'id="main-content"' in home)
    check("模板无未渲染残留", "{{" not in home and "{%" not in home)

    # 每个页面都必须正好高亮一个导航项，且该高亮项真的存在于侧边栏
    highlight_issues = []
    for path, _label in pages:
        _s, body, _ = request(path)
        if not isinstance(body, str):
            continue
        active = _re.findall(r'<a href="([^"]+)" class="active"', body)
        if len(active) != 1:
            highlight_issues.append(f"{path} 高亮 {len(active)} 项")
    check("每个页面恰好高亮一个导航项", not highlight_issues, "；".join(highlight_issues) or "全部正常")

    status, css, _ = request("/static/app.css")
    css = css if isinstance(css, str) else ""
    check("CSS 提供设计令牌", "--c-brand:" in css and "--sp-4:" in css and "--fs-md:" in css)
    check("CSS 有键盘焦点样式", ":focus-visible" in css)
    check("CSS 支持收起为图标列", ".layout.nav-collapsed" in css)
    check("CSS 窄屏侧边栏改为抽屉（不再 display:none）",
          "@media (max-width: 1080px)" in css and "translateX(-102%)" in css)
    check("CSS 尊重减少动效偏好", "prefers-reduced-motion" in css)

    status, js, _ = request("/static/app.js")
    js = js if isinstance(js, str) else ""
    check("JS 实现分组展开与状态记忆", "bindGroups" in js and "resume_nav_groups" in js)
    check("JS 实现整栏收起与状态记忆", "setCollapsed" in js and "resume_nav_collapsed" in js)
    check("JS 自动展开当前页所在分组", "autoOpenActive" in js)

    # 回归防护：曾因「同优先级选择器重复定义、后者覆盖前者」导致折叠动画永远停在 0fr
    css_rules = _css_rules(css)
    check("折叠态用 display 切换（不依赖同优先级覆盖）",
          css_rules.get(".nav-children") == "none",
          f".nav-children display={css_rules.get('.nav-children')}")
    check("展开态用更高优先级选择器",
          css_rules.get('.nav-group[data-open="1"] > .nav-children') == "block")
    check("已移除会覆盖展开态的 grid-template-rows 折叠",
          "grid-template-rows" not in _strip_css_comments(css))
    check("收起态会强制展开子项（图标列里折叠无意义）",
          css_rules.get(".layout.nav-collapsed .nav-children") == "block")

    # 回归防护：折叠时 display:none，天然不会产生「可聚焦但看不见」的链接
    check("折叠态子项不可聚焦（display:none）", css_rules.get(".nav-children") == "none")
    # 子项没有可见文字，必须有可访问名称与悬停提示
    child_links = _re.findall(r'<a href="[^"]+"[^>]*aria-label="[^"]+"[^>]*title="[^"]+"[^>]*>', home)
    check("折叠为图标列时子项可辨认（aria-label + title）", len(child_links) == 9, f"{len(child_links)} 个")
    check("收起态子项有首字标记", home.count("nav-abbr") == 9, f"{home.count('nav-abbr')} 个")

    section("任务队列 / WebSocket / 设置 / 备份")
    status, tasks, _ = request("/api/tasks")
    check("GET /api/tasks", status == 200 and tasks.get("ok"), f"{len(tasks.get('data', []))} 个任务")

    status, conf, _ = request("/api/config")
    check("GET /api/config", status == 200 and conf.get("ok"), f"LLM 已配置={conf.get('data', {}).get('llm', {}).get('api_key_set')}")

    status, saved, _ = request("/api/config", "PUT", {"render": {"default_template": "cn_pro", "page_size": "A4"}})
    check("PUT /api/config", status == 200 and saved.get("ok"))

    status, backup, _ = request("/api/backup", "POST")
    check("POST /api/backup", status == 200 and backup.get("ok"), f"{backup.get('data', {}).get('filename')} / {backup.get('data', {}).get('size')} bytes")

    status, blist, _ = request("/api/backup")
    check("GET /api/backup", status == 200 and blist.get("ok"), f"{len(blist.get('data', []))} 个备份")

    status, zblob, _ = request("/backups/" + urllib.parse.quote(backup["data"]["filename"]), raw=True)
    check("GET /backups/{file} 下载", status == 200 and zblob[:2] == b"PK", f"{len(zblob)} bytes")

    ws_ok = check_websocket()
    check("WebSocket /ws 握手", ws_ok, "收到 snapshot 或 ping 帧")

    section("AI 智能体分析")
    # 选已有简历 → 点评 + 开会话（不配 LLM 时走规则版，仍应返回完整结构）
    status, agent, _ = request(
        "/api/agent/review",
        "POST",
        {"resume_id": new_id, "use_llm": False, "open_session": True},
    )
    adata = agent.get("data", {}) if isinstance(agent, dict) else {}
    check("POST /api/agent/review（选已有简历）", status == 200 and agent.get("ok"), f"score={adata.get('score')}")
    check("点评返回归属 resume_id", adata.get("resume_id") == new_id, str(adata.get("resume_id")))
    check("点评创建了对话会话", bool(adata.get("session_id")), str(adata.get("session_id")))
    check(
        "点评包含问题与建议",
        isinstance(adata.get("issues"), list) and isinstance(adata.get("suggestions"), list),
        f"{len(adata.get('issues') or [])} 个问题 / {len(adata.get('suggestions') or [])} 条建议",
    )
    if adata.get("session_id"):
        request(f"/api/ai/sessions/{adata['session_id']}", "DELETE")

    section("错误处理")
    status, _, _ = request("/api/resumes/999999")
    check("不存在资源返回 404", status == 404)
    status, err, _ = request("/api/match", "POST", {"resume_id": new_id})
    check("缺少参数返回友好错误", status == 400 and err.get("ok") is False, str(err.get("error"))[:40])

    section("清理校验数据")
    request(f"/api/resumes/{new_id}", "DELETE")
    request(f"/api/applications/{app_id}", "DELETE")
    request(f"/api/jobs/{job_id}", "DELETE")
    if imported_id:
        request(f"/api/resumes/{imported_id}", "DELETE")

    # 兜底清理：按测试数据特征再扫一遍，避免 id 变量失效时残留污染真实看板
    # （曾出现过「HTTP 校验公司」的记录留在 applications 里，看板显示假数据）
    test_prefixes = ("HTTP 校验", "HTTP SSRF", "HTTP 校验公司")
    for path, field in (
        ("/api/applications", "company"),
        ("/api/jobs", "company"),
        ("/api/resumes", "title"),
    ):
        _, listing, _ = request(f"{path}?limit=500")
        for item in as_dict(listing).get("data") or []:
            if isinstance(item, dict) and str(item.get(field) or "").startswith(test_prefixes):
                request(f"{path}/{item['id']}", "DELETE")

    status, _, _ = request(f"/api/resumes/{new_id}")
    check("校验数据已清理", status == 404)

    print(f"\n{'=' * 56}")
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：")
        for name in FAIL:
            print(f"  - {name}")
        return 1
    print("HTTP 层校验全部通过 ✅")
    return 0


def check_websocket() -> bool:
    """用标准库做一次真实的 WebSocket 握手与单帧读取。"""
    import base64
    import os
    import socket
    import struct

    # base_url 可能不带端口（如 http://127.0.0.1），不能用 split(":") 硬拆
    parsed = urllib.parse.urlsplit(BASE)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    key = base64.b64encode(os.urandom(16)).decode()
    try:
        sock = socket.create_connection((host, int(port)), timeout=20)
    except OSError as exc:
        print(f"    websocket 连接失败: {exc}")
        return False
    handshake = (
        f"GET /ws HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    )
    try:
        sock.sendall(handshake.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                return False
            buf += chunk
        if b"101" not in buf.split(b"\r\n")[0]:
            return False
        _, _, rest = buf.partition(b"\r\n\r\n")
        frame = rest
        while len(frame) < 2:
            frame += sock.recv(4096)
        length = frame[1] & 0x7F
        offset = 2
        if length == 126:
            while len(frame) < 4:
                frame += sock.recv(4096)
            length = struct.unpack(">H", frame[2:4])[0]
            offset = 4
        while len(frame) < offset + length:
            frame += sock.recv(8192)
        payload = frame[offset : offset + length].decode("utf-8", "replace")
        return "snapshot" in payload or "ping" in payload
    except OSError:
        return False
    finally:
        sock.close()


if __name__ == "__main__":
    raise SystemExit(main())

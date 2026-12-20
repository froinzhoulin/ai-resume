"""Vue SPA（/app 前缀）的 HTTP 层自检。

与 tools/http_check.py 互补：那个脚本验旧版 Jinja 界面与全部 API，
这个脚本验 Vue 构建产物的可访问性与关键路由回落。

用法（需先启动服务）：
    .\\.venv\\Scripts\\python.exe tools\\spa_check.py [base_url]
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass

BASE = (sys.argv[1] if len(sys.argv) > 1 else (os.environ.get("AI_RESUME_BASE") or "http://127.0.0.1:8765")).rstrip("/")

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    (PASS if ok else FAIL).append(name)
    print(f"  [{'OK' if ok else 'FAIL'}]   {name}" + (f" — {detail}" if detail else ""))
    return ok


def fetch(path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    section("SPA 入口")
    status, html = fetch("/app/")
    check("GET /app/ 返回 200", status == 200, f"HTTP {status}")
    check("含 Vue 挂载点 <div id=\"app\">", '<div id="app">' in html)
    check("引用了构建后的 JS 产物", bool(re.search(r'/app/assets/[\w.-]+\.js', html)), html[:80])

    section("history 模式路由回落")
    for path in ("/app/resumes", "/app/templates", "/app/analyze", "/app/board", "/app/settings", "/app/resumes/1"):
        st, body = fetch(path)
        check(f"GET {path} 回落 index.html", st == 200 and '<div id="app">' in body, f"HTTP {st}")

    section("静态资源")
    match = re.search(r'(/app/assets/[\w.-]+\.js)', html)
    if match:
        st, body = fetch(match.group(1))
        check("主 JS 产物可下载", st == 200 and len(body) > 1000, f"{len(body)} bytes")
        check("JS 含 Vue 运行时特征", "createApp" in body or "createRouter" in body or "__VUE" in body)
    else:
        check("能定位 JS 产物", False)

    css = re.search(r'(/app/assets/[\w.-]+\.css)', html)
    if css:
        st, body = fetch(css.group(1))
        check("主 CSS 产物可下载", st == 200 and len(body) > 500, f"{len(body)} bytes")
    else:
        check("能定位 CSS 产物", False)

    # 安全回归：静态资源路由必须拒绝目录穿越，否则能读 data/app.db 与 config.json
    # （曾真实存在：/app/assets/..%2f..%2f..%2fdata%2fapp.db 返回整个数据库）
    for name, payload in (
        ("穿越读数据库", "/app/assets/..%2f..%2f..%2fdata%2fapp.db"),
        ("穿越读配置", "/app/assets/..%2f..%2f..%2fdata%2fconfig.json"),
        ("穿越读源码", "/app/assets/..%2f..%2f..%2frun.py"),
    ):
        st, body = fetch(payload)
        check(f"静态资源拒绝{name}", st == 404 and "SQLite format" not in body)

    section("SPA 依赖的后端端点")
    for path, key in (
        ("/api/health", "db"),
        ("/api/stats", "counts"),
        ("/api/resumes", None),
        ("/api/templates", "templates"),
        ("/api/llm/status", "configured"),
        ("/api/jobs/adapters", "adapters"),
        ("/api/applications/board", "columns"),
    ):
        st, body = fetch(path)
        ok = st == 200
        detail = f"HTTP {st}"
        if ok and key:
            try:
                data = json.loads(body)
                ok = key in (data.get("data") or {})
                detail = f"HTTP {st} · 含 {key}"
            except json.JSONDecodeError:
                ok = False
        check(f"GET {path}", ok, detail)

    section("旧路由兼容重定向")
    st, body = fetch("/")
    check("GET / 跳转到 Vue 版", st in (301, 302, 307, 308) or 'id="app"' in body, f"HTTP {st}")
    for path in ("/legacy", "/resumes", "/analyze", "/board", "/settings"):
        st, body = fetch(path)
        check(f"GET {path} 重定向到 Vue 版", st == 200 and 'id="app"' in body, f"HTTP {st}")

    section("Element Plus 组件库产物校验")
    # 从构建产物里取 JS/CSS（直接读 dist，不依赖浏览器）
    dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    assets = dist / "assets"
    if not assets.is_dir():
        check("frontend/dist 存在（先 npm run build）", False, str(dist))
    else:
        js_blob = "".join(p.read_text(encoding="utf-8", errors="replace") for p in assets.glob("*.js"))
        css_blob = "".join(p.read_text(encoding="utf-8", errors="replace") for p in assets.glob("*.css"))
        for name, needle in (
            ("Element Plus 运行时已打包", "element-plus"),
            ("el-menu 组件已打包", "ElMenu"),
            ("el-drawer 组件已打包", "ElDrawer"),
            ("ElMessage 提示已打包", "ElMessage"),
            ("侧栏图标已打包", "DArrowRight"),
        ):
            check(name, needle in js_blob)
        for name, needle in (
            ("品牌主题色跟随强调色令牌", "--el-color-primary: var(--accent)"),
            ("圆角令牌生效", "--el-border-radius-base: var(--radius-control)"),
            ("毛玻璃面板令牌生效", "--bg-panel: rgba(255, 255, 255, .86)"),
            ("深色模式令牌生效", "--bg: #080a0f"),
            ("双轴强调色令牌生效", "--accent: #4f46e5"),
            ("内嵌圆角画布令牌生效", "--radius-canvas: 16px"),
            ("菜单激活态样式", "el-menu-item.is-active"),
            # 回归：折叠态必须隐藏 el-sub-menu 的文字与箭头，
            # 否则 64px 宽度里会溢出（导航伸缩的真实 bug 防护）。
            # 注意构建压缩会去掉选择器空格，这里匹配压缩后的形式。
            ("折叠态隐藏子菜单文字", "is-collapsed .side-menu .el-sub-menu__title>span"),
            ("折叠态隐藏展开箭头", "is-collapsed .side-menu .el-sub-menu__icon-arrow"),
            # 回归：手风琴子菜单区必须透明跟随侧栏主题（Element Plus 默认白底）
            ("手风琴子菜单背景跟随主题", "el-menu--inline"),
        ):
            check(name, needle in css_blob)

    print(f"\n{'=' * 56}")
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：" + "、".join(FAIL))
        return 1
    print("SPA 层校验全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

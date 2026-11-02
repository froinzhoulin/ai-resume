"""启动入口：python run.py

默认 127.0.0.1:8765（本地优先，不监听外网）。首次启动自动建库并注入示例数据。
"""
from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _prefer_workspace_tmp() -> None:
    """部分受限环境无法写入系统临时目录，这里把 TMP 指到工作区。"""
    tmp = BASE_DIR / ".work" / "tmp"
    try:
        tmp.mkdir(parents=True, exist_ok=True)
        probe = tmp / ".writable"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        return
    os.environ.setdefault("TMPDIR", str(tmp))
    os.environ["TMP"] = str(tmp)
    os.environ["TEMP"] = str(tmp)


def main() -> int:
    _prefer_workspace_tmp()
    parser = argparse.ArgumentParser(description="AI 求职工作台（本地优先）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--reload", action="store_true", help="开发模式：代码变更自动重载")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    parser.add_argument("--no-seed", action="store_true", help="跳过示例数据注入")
    args = parser.parse_args()

    if args.no_seed:
        os.environ["AI_RESUME_NO_SEED"] = "1"

    import uvicorn

    url = f"http://{args.host}:{args.port}/"
    print(f"[ai-resume] 启动中… {url}")
    print("[ai-resume] 首次启动会自动初始化 SQLite 并注入示例简历 / 岗位 / 投递记录")
    if args.open:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""命令行启动入口（支持 `python run.py` 与打包安装后的 `ai-resume` 命令）。"""
from __future__ import annotations

import argparse
import os
import webbrowser
from pathlib import Path


def _prefer_writable_tmp() -> None:
    """在系统临时目录受限的环境下，自动将 TMP 指向数据目录下的可写子目录。"""
    base_dir = Path(__file__).resolve().parent.parent
    candidate_root = Path(os.environ["AI_RESUME_DATA"]) if os.environ.get("AI_RESUME_DATA") else (base_dir / ".work")
    tmp = candidate_root / "tmp"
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


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def _default_host() -> str:
    return (os.environ.get("AI_RESUME_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST


def _default_port() -> int:
    raw = (os.environ.get("AI_RESUME_PORT") or os.environ.get("PORT") or "").strip()
    if raw:
        try:
            port = int(raw)
            if 1 <= port <= 65535:
                return port
        except ValueError:
            pass
    return DEFAULT_PORT


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI 求职工作台（本地优先）")
    parser.add_argument(
        "--host",
        default=_default_host(),
        help="监听地址（默认读取 AI_RESUME_HOST 或 127.0.0.1）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=_default_port(),
        help="监听端口（默认读取 AI_RESUME_PORT / PORT 或 8765）",
    )
    parser.add_argument("--data-dir", default="", help="自定义数据目录路径（等价于 AI_RESUME_DATA）")
    parser.add_argument("--reload", action="store_true", help="开发模式：代码变更自动重载")
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    parser.add_argument("--no-seed", action="store_true", help="首次启动跳过示例数据注入")
    args = parser.parse_args(argv)

    if args.data_dir:
        os.environ["AI_RESUME_DATA"] = str(Path(args.data_dir).expanduser().resolve())
    if args.no_seed:
        os.environ["AI_RESUME_NO_SEED"] = "1"

    _prefer_writable_tmp()

    import uvicorn

    url = f"http://{args.host}:{args.port}/app/"
    print(f"[ai-resume] 启动中… {url}")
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

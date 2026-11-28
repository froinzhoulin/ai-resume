"""项目根目录快捷启动入口：委托给 app.cli:main，保持与 `ai-resume` 命令完全一致。"""
from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

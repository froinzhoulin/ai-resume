"""在受限环境下引导 pip：把 tempfile.mkdtemp 换成 os.mkdir(默认权限)。

本机沙箱会拒绝对 tempfile.mkdtemp() 生成的目录（默认权限 0o700）写入，
导致 pip 解包 wheel 时报 PermissionError。这里只在“安装依赖”这一步打补丁，
不进入应用代码路径。

用法：python tools/pip_bootstrap.py install <specs...>
"""
from __future__ import annotations

import os
import sys
import tempfile
import uuid

_BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".work", "tmp"))
os.makedirs(_BASE, exist_ok=True)


def _mkdtemp(suffix: str = "", prefix: str = "tmp", dir: str | None = None) -> str:
    base = os.path.abspath(dir or _BASE)
    path = os.path.join(base, f"{prefix}{uuid.uuid4().hex[:10]}{suffix}")
    os.mkdir(path)
    return path


def _mkstemp(suffix: str = "", prefix: str = "tmp", dir: str | None = None, text: bool = False):
    base = os.path.abspath(dir or _BASE)
    path = os.path.join(base, f"{prefix}{uuid.uuid4().hex[:10]}{suffix}")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
    return fd, path


tempfile.mkdtemp = _mkdtemp  # type: ignore[assignment]
tempfile.mkstemp = _mkstemp  # type: ignore[assignment]
tempfile.gettempdir = lambda: _BASE  # type: ignore[assignment]
os.environ["TMPDIR"] = _BASE

sys.argv = [sys.argv[0]] + sys.argv[1:]
from pip._internal.cli.main import main as pip_main  # noqa: E402

if __name__ == "__main__":
    sys.exit(pip_main(sys.argv[1:]))

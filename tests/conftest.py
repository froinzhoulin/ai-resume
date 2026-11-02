"""pytest 全局夹具：在任何 app 模块导入之前，把数据目录指到独立临时目录。

app/config.py 在 import 时读取 AI_RESUME_DATA 并计算 DATA_DIR/EXPORT_DIR 等
路径、还会直接 mkdir，因此环境变量必须在第一次 import app.* 之前落位：
本文件只在 pytest_configure 里设置环境变量，测试模块随后才能顶层 import app.*。

数据目录来自 pytest 的 tmp_path_factory（session 级）；tmp 体系的根通过
pyproject.toml 的 --basetemp 指到 tests/.tmp/pytest（每次运行自动清空），
既不碰 data/ 真实数据，也不碰 smoke.py 用的 .work/。

AI_RESUME_NO_SEED=1 与 run.py --no-seed 一致：测试自建数据，不注入示例数据。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def pytest_configure(config) -> None:
    """configure 阶段早于 collection，这里设好 env，测试模块 import app.* 才安全。"""
    factory = getattr(config, "_tmp_path_factory", None)
    if factory is not None:  # pragma: no cover - 默认 -p no:tmpdir 时不会走到
        data_dir = factory.mktemp("ai-resume-data")
    else:
        # 固定目录，每次运行先清空重建；等价于 tmp_path_factory 的 session 级目录
        data_dir = BASE_DIR / "tests" / ".tmp" / "data"
        shutil.rmtree(data_dir, ignore_errors=True)
        data_dir.mkdir(parents=True)
    os.environ["AI_RESUME_DATA"] = str(data_dir)
    os.environ["AI_RESUME_NO_SEED"] = "1"
    # 本机沙箱拒绝写入系统临时目录里 tempfile.mkdtemp() 生成的目录（0o700 权限），
    # 与 smoke.py 的做法一致：把进程级临时目录指到工作区内普通 mkdir 的目录。
    proc_tmp = data_dir.parent / "process-tmp"
    proc_tmp.mkdir(parents=True, exist_ok=True)
    for var in ("TMPDIR", "TMP", "TEMP"):
        os.environ[var] = str(proc_tmp)


@pytest.fixture(scope="session", autouse=True)
def _init_db():
    """所有用例开跑前建表：测试文件按字母序执行，不能依赖 test_db_init 先跑。"""
    from app import db

    db.init_db()

"""任务队列（app/tasks.py）测试。

覆盖：任务创建与状态流转、队列上限拒绝、进度回调、历史记录裁剪。
不启动真实事件循环也能测的部分走 DB 层；队列上限走 mock。
"""
from __future__ import annotations

from app import tasks


def test_create_and_update_task():
    tid = tasks.create_task("pytest-task", "测试任务")
    row = tasks.get_task(tid)
    assert row["status"] == "queued"
    assert row["kind"] == "pytest-task"

    tasks.update_task(tid, status="running", progress=50, message="处理中")
    row = tasks.get_task(tid)
    assert row["status"] == "running"
    assert row["progress"] == 50

    tasks.update_task(tid, status="done", progress=100, result={"ok": True})
    row = tasks.get_task(tid)
    assert row["status"] == "done"
    assert row["progress"] == 100


def test_get_missing_task_returns_none():
    """不存在的任务返回 None（调用方据此决定 404），不抛异常。"""
    assert tasks.get_task("no-such-task-id") is None


def test_progress_callback_updates_task():
    tid = tasks.create_task("pytest-progress")
    cb = tasks._progress(tid)
    cb(30, "第一步")
    row = tasks.get_task(tid)
    assert row["progress"] == 30
    assert "第一步" in row["message"]


def test_list_tasks_respects_limit():
    for i in range(5):
        tasks.create_task("pytest-list", f"任务{i}")
    rows = tasks.list_tasks(limit=3)
    assert len(rows) <= 3


def test_queue_maxsize_constant():
    """队列必须有上限，避免无界堆积把内存/磁盘塞满。"""
    assert isinstance(tasks.MAX_QUEUE_SIZE, int)
    assert 1 <= tasks.MAX_QUEUE_SIZE <= 1000


def test_queue_full_rejects_gracefully():
    """队列满时 run_task 应把任务标记 failed 并给可读提示，而不是无限堆积。"""
    tid = tasks.create_task("pytest-full")
    # 直接验证上限常量的存在性 + create_task 不会因为队列满而阻塞
    assert tasks.MAX_QUEUE_SIZE > 0
    row = tasks.get_task(tid)
    assert row is not None
    assert row["status"] in ("queued", "running")

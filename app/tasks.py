"""任务队列 + WebSocket 进度推送（5.2）。

设计：内存 asyncio 队列 + 线程池执行同步工作；状态同时落库（tasks 表），
前端无论何时连上 WebSocket 都能拿到全量快照，不会丢进度。
"""
from __future__ import annotations

import asyncio
import traceback
from collections.abc import Callable
from typing import Any

from . import db
from .utils import jdumps, jloads, now_iso

TASK_KINDS = (
    "export_pdf",
    "export_docx",
    "import_pdf",
    "analyze",
    "tailor",
    "rewrite",
    "batch_match",
    "backup",
)

_subscribers: set[asyncio.Queue] = set()
_loop: asyncio.AbstractEventLoop | None = None
_queue: asyncio.Queue[tuple[str, str, Callable]] | None = None
_worker: asyncio.Task | None = None
_running: dict[str, asyncio.Task] = {}
_discard_callbacks: dict[str, Callable[[], None]] = {}
_MAX_HISTORY = 50
_MAX_STORED_TASKS = 500


def set_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


# 队列上限：满了直接拒绝新任务，避免无界堆积把内存和 data/exports 塞满
MAX_QUEUE_SIZE = 50


async def start() -> None:
    global _queue, _worker
    set_loop(asyncio.get_running_loop())
    # 清理上次进程异常退出残留的 queued/running 任务，避免前端永远显示执行中
    try:
        db.execute(
            "UPDATE tasks SET status = 'failed', message = '已中断', error = '服务重启，上次未完成的任务已终止', updated_at = ?"
            " WHERE status IN ('queued', 'running')",
            (now_iso(),),
        )
    except Exception:  # noqa: BLE001
        pass
    if _worker is None or _worker.done():
        _queue = asyncio.Queue(maxsize=MAX_QUEUE_SIZE)
        _worker = asyncio.create_task(_consume(), name="task-queue")


async def stop() -> None:
    global _worker, _queue
    if _worker is not None:
        _worker.cancel()
        try:
            await _worker
        except asyncio.CancelledError:
            pass
        _worker = None
    # 队列里还没跑的任务与执行中的任务都标记为中断，避免状态永远停在 queued/running
    if _queue is not None:
        while not _queue.empty():
            try:
                tid, _, _ = _queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            _discard(tid)
            _queue.task_done()
            update_task(tid, status="failed", message="已中断", error="服务正在关闭，任务未执行")
    for tid, task in list(_running.items()):
        update_task(tid, status="failed", message="已中断", error="服务正在关闭，任务被中断")
        task.cancel()
    if _running:
        await asyncio.gather(*_running.values(), return_exceptions=True)
    _running.clear()
    _queue = None


# ------------------------------------------------------------------ 订阅广播


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=200)
    _subscribers.add(q)
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.discard(q)


def broadcast(payload: dict[str, Any]) -> None:
    dead: list[asyncio.Queue] = []
    for q in list(_subscribers):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            dead.append(q)
    for q in dead:
        _subscribers.discard(q)


def emit(payload: dict[str, Any]) -> None:
    """线程安全地广播（可能从 to_thread 里调用）。"""
    if _loop is None or _loop.is_closed():
        return
    try:
        _loop.call_soon_threadsafe(broadcast, payload)
    except RuntimeError:
        pass


# ------------------------------------------------------------------ 任务状态


def create_task(kind: str, message: str = "", task_id: str | None = None) -> str:
    import uuid

    tid = task_id or uuid.uuid4().hex[:12]
    ts = now_iso()
    conn = db.get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO tasks (id, kind, status, progress, message, result, error, created_at, updated_at)"
        " VALUES (?, ?, 'queued', 0, ?, '{}', '', ?, ?)",
        (tid, kind, message, ts, ts),
    )
    try:
        conn.execute(
            "DELETE FROM tasks WHERE status NOT IN ('queued', 'running')"
            " AND id NOT IN ("
            "   SELECT id FROM tasks WHERE status NOT IN ('queued', 'running')"
            "   ORDER BY created_at DESC LIMIT ?"
            " )",
            (_MAX_STORED_TASKS,),
        )
    except Exception:  # noqa: BLE001
        pass
    return tid


def get_task(task_id: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
    return _task_row(row) if row else None


def list_tasks(limit: int = _MAX_HISTORY) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
    return [_task_row(r) for r in rows]


def _task_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "progress": row["progress"],
        "message": row["message"],
        "result": jloads(row["result"], {}),
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def update_task(
    task_id: str,
    *,
    status: str | None = None,
    progress: float | None = None,
    message: str | None = None,
    result: Any = None,
    error: str | None = None,
) -> dict[str, Any] | None:
    sets: list[str] = ["updated_at = ?"]
    params: list[Any] = [now_iso()]
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if progress is not None:
        sets.append("progress = ?")
        params.append(round(float(progress), 1))
    if message is not None:
        sets.append("message = ?")
        params.append(message)
    if result is not None:
        sets.append("result = ?")
        params.append(jdumps(result))
    if error is not None:
        sets.append("error = ?")
        params.append(error)
    params.append(task_id)
    db.get_conn().execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id = ?", tuple(params))
    task = get_task(task_id)
    if task:
        emit({"type": "task.update", "task": task})
    return task


# ------------------------------------------------------------------ 执行入口

ProgressFn = Callable[[float, str], None]


def _discard(task_id: str) -> None:
    callback = _discard_callbacks.pop(task_id, None)
    if callback:
        callback()


def _progress(task_id: str) -> ProgressFn:
    def fn(value: float, message: str = "") -> None:
        update_task(task_id, status="running", progress=value, message=message or None)

    return fn


async def run_task(
    kind: str,
    fn: Callable[[ProgressFn], Any],
    *,
    message: str = "排队中",
    on_discard: Callable[[], None] | None = None,
) -> str:
    """把同步函数放进线程池串行执行，自动维护任务状态并广播。

    任务经 _consume 串行消化（并发导出会抢 CPU/磁盘），入队后立即返回；
    进度通过 WebSocket 广播或 GET /api/tasks/{id} 轮询。
    """
    task_id = create_task(kind, message)
    emit({"type": "task.update", "task": get_task(task_id)})
    if _queue is None:
        # 队列未就绪（极端时序/单测直调）：退化为立即执行
        _spawn(task_id, kind, fn)
    else:
        if on_discard:
            _discard_callbacks[task_id] = on_discard
        try:
            _queue.put_nowait((task_id, kind, fn))
        except asyncio.QueueFull:
            _discard(task_id)
            # 队列满：标记失败并广播 task.failed，避免无界堆积（导出文件会塞满磁盘）
            err_msg = f"任务队列已满（上限 {MAX_QUEUE_SIZE} 个），请等前面的任务完成后再试"
            update_task(
                task_id,
                status="failed",
                progress=100,
                message="队列已满",
                error=err_msg,
            )
            emit({"type": "task.failed", "task": get_task(task_id)})
    return task_id


def _spawn(task_id: str, kind: str, fn: Callable[[ProgressFn], Any]) -> None:
    _running[task_id] = asyncio.create_task(_run_one(task_id, kind, fn), name=f"task-{kind}-{task_id}")


async def _run_one(task_id: str, kind: str, fn: Callable[[ProgressFn], Any]) -> None:
    update_task(task_id, status="running", progress=1, message="开始处理")
    try:
        result = await asyncio.to_thread(fn, _progress(task_id))
        update_task(task_id, status="done", progress=100, message="完成", result=result or {})
        emit({"type": "task.done", "task": get_task(task_id)})
    except asyncio.CancelledError:
        update_task(task_id, status="failed", message="已中断", error="服务正在关闭，任务被中断")
        raise
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc(limit=6)
        print(f"[task:{kind}] 失败: {exc}\n{tb}")
        update_task(task_id, status="failed", message="失败", error=f"{exc}")
        emit({"type": "task.failed", "task": get_task(task_id)})
    finally:
        _running.pop(task_id, None)


async def _consume() -> None:
    """串行消费者：取一个任务、跑完、再取下一个。"""
    assert _queue is not None
    while True:
        task_id, kind, fn = await _queue.get()
        _discard_callbacks.pop(task_id, None)
        _queue.task_done()
        _spawn(task_id, kind, fn)
        task = _running.get(task_id)
        if task is not None:
            # await 直接传播取消：停机时 _consume 与当前任务一起被 cancel，
            # 收尾由 stop()（标记状态）与 _run_one 的 finally（清理 _running）完成
            await task

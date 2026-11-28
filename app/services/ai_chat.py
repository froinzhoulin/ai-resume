"""AI 对话智能体（2.10+）：围绕「简历 × 岗位」的多轮会话，保留分析上下文。

设计：
- 会话落库（ai_sessions / ai_messages），重启不丢；每个会话绑定一份简历 + 一份 JD。
- 智能体把「简历全文 + JD + 规则基线分数」注入 system prompt，
  每轮只带最近 HISTORY_WINDOW 条消息，避免 token 越滚越大。
- 未配置 LLM / 调用失败时抛 LLMError（对话能力依赖大模型，不走规则兜底——
  一次性报告已经由 ai_analysis 提供规则版）。
"""
from __future__ import annotations

import json
import threading
import uuid
import weakref
from collections.abc import Iterator
from typing import Any

from .. import analysis, db, llm
from ..schemas import normalize_profile
from ..utils import now_iso
from . import ai_tools
from .resume_text import fit_resume_text

# 单次请求携带的历史消息条数（一轮问答 = 2 条；20 条 ≈ 最近 10 轮）
HISTORY_WINDOW = 20
MAX_RESUME_CHARS = 2600
MAX_JD_CHARS = 2000
MAX_MESSAGE_CHARS = 4000

# 单轮对话内最多连续执行的工具次数（防止模型无限调用）
MAX_TOOL_ROUNDS = 4

# 会话级串行锁：同一会话同一时刻只允许一轮对话在跑。
# 否则两个标签页同时发消息会读到同一份历史、把对方的消息挤掉，
# 甚至两轮工具调用同时改同一条要点。
class _SessionLock:
    """包装 threading.Lock 以支持 WeakValueDictionary 自动回收空闲会话锁。"""

    __slots__ = ("__weakref__", "_lock")

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        return self._lock.acquire(blocking, timeout)

    def release(self) -> None:
        self._lock.release()


_session_locks: weakref.WeakValueDictionary[str, _SessionLock] = weakref.WeakValueDictionary()
_locks_guard = threading.Lock()


def _session_lock(session_id: str) -> _SessionLock:
    with _locks_guard:
        lock = _session_locks.get(session_id)
        if lock is None:
            lock = _SessionLock()
            _session_locks[session_id] = lock
        return lock

AGENT_SYSTEM = (
    "你是候选人的专属求职教练（智能体），熟悉这份简历和目标岗位的全部细节，会与候选人持续对话。"
    "规则：\n"
    "1. 只基于下方提供的简历与 JD 的真实内容回答，禁止编造候选人没有的经历；不确定时明确说需要补充什么。\n"
    "2. 回答要具体、可执行：需要改写时直接给出可以粘贴使用的文字。\n"
    "3. 主动指出风险与机会，必要时引用规则分析基线（匹配分、四维明细）。\n"
    "4. 简洁：默认 3-6 句话；候选人明确要求展开时再详细说明。\n"
    "5. 用中文回答。\n"
    "6. 你可以调用工具直接修改简历：候选人说「帮我改」「帮我优化这条」「重写个人总结」「重排要点/整理技能/新增项目」时，"
    "应当调用工具真正改写（支持改写/新增/删除/重排要点、更新个人总结 summary、更新技能分组 skills、新增项目经历 add_project、更新基本信息），"
    "而不是只把建议文本贴出来。改写前先用 get_resume_snapshot 确认当前内容与序号。"
    "删除内容前必须先问过用户，得到同意后才调用 remove_bullet。"
)


class ChatError(RuntimeError):
    """对话相关的可预期错误（会话不存在等）。"""


# ------------------------------------------------------------------ 会话 CRUD


def create_session(
    *,
    resume_id: int | None = None,
    version_id: int | None = None,
    job_id: int | None = None,
    job_title: str = "",
    jd_text: str = "",
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """创建会话；profile 用于冻结当时的简历内容（避免后续编辑影响上下文）。"""
    sid = uuid.uuid4().hex[:12]
    ts = now_iso()
    db.get_conn().execute(
        "INSERT INTO ai_sessions (id, resume_id, version_id, job_id, job_title, jd_text, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sid, resume_id, version_id, job_id, job_title or "", jd_text or "", ts, ts),
    )
    if profile:
        # 首条消息前先存一份「分析快照」，作为会话上下文的一部分（role=system 不展示给用户）
        append_message(sid, "context", _profile_digest(profile))
    return get_session(sid)


def _profile_digest(profile: dict[str, Any]) -> str:
    prof = normalize_profile(profile)
    return fit_resume_text(prof, MAX_RESUME_CHARS)


def get_session(session_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM ai_sessions WHERE id = ?", (session_id,))
    if not row:
        raise ChatError(f"会话 {session_id} 不存在")
    messages = [
        {
            "id": int(m["id"]),
            "role": m["role"],
            "content": m["content"],
            "created_at": m["created_at"],
        }
        for m in db.query("SELECT * FROM ai_messages WHERE session_id = ? ORDER BY id", (session_id,))
    ]
    return {
        "id": row["id"],
        "resume_id": row["resume_id"],
        "version_id": row["version_id"],
        "job_id": row["job_id"],
        "job_title": row["job_title"],
        "jd_text": row["jd_text"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        # role=context 的内部快照不返回给前端；role=tool 的工具调用记录会返回
        "messages": [m for m in messages if m["role"] != "context"],
    }


def list_sessions(limit: int = 20) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT s.*, (SELECT COUNT(*) FROM ai_messages m WHERE m.session_id = s.id AND m.role != 'context') AS msg_count"
        " FROM ai_sessions s ORDER BY s.updated_at DESC LIMIT ?",
        (limit,),
    )
    return [
        {
            "id": r["id"],
            "resume_id": r["resume_id"],
            "job_title": r["job_title"],
            "msg_count": int(r["msg_count"] or 0),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def delete_session(session_id: str) -> bool:
    row = db.query_one("SELECT id FROM ai_sessions WHERE id = ?", (session_id,))
    if not row:
        return False
    db.get_conn().execute("DELETE FROM ai_messages WHERE session_id = ?", (session_id,))
    db.get_conn().execute("DELETE FROM ai_sessions WHERE id = ?", (session_id,))
    with _locks_guard:
        _session_locks.pop(session_id, None)
    return True


def _compact_tool_payload(item: dict[str, Any]) -> str:
    """把工具记录序列化为不超过 MAX_MESSAGE_CHARS 的合法 JSON，避免截断破坏 JSON 结构。"""
    raw = json.dumps(item, ensure_ascii=False)
    if len(raw) <= MAX_MESSAGE_CHARS:
        return raw
    compact = dict(item)
    res = item.get("result")
    if isinstance(res, dict):
        slim_res: dict[str, Any] = {
            "ok": bool(res.get("ok")),
            "message": str(res.get("message") or res.get("error") or "")[:300],
            "truncated": True,
        }
        if "path" in res:
            slim_res["path"] = res["path"]
        if "version_id" in res:
            slim_res["version_id"] = res["version_id"]
        if isinstance(res.get("bullets"), list):
            slim_res["bullet_count"] = len(res["bullets"])
        compact["result"] = slim_res
    encoded = json.dumps(compact, ensure_ascii=False)
    if len(encoded) <= MAX_MESSAGE_CHARS:
        return encoded
    fallback = {
        "name": str(item.get("name") or ""),
        "label": str(item.get("label") or ""),
        "ok": bool(item.get("ok")),
        "result": {"ok": bool(item.get("ok")), "truncated": True},
    }
    return json.dumps(fallback, ensure_ascii=False)[:MAX_MESSAGE_CHARS]


def _fetch_resume_profile(resume_id: int | None) -> dict[str, Any] | None:
    if not resume_id:
        return None
    from . import repository

    try:
        return repository.get_resume(int(resume_id))["profile"]
    except KeyError:
        return None


def _session_resume_id(session: dict[str, Any]) -> int | None:
    """解析会话可调用工具的目标 resume_id：优先显式 resume_id，其次从 version_id 反查所属简历。"""
    rid = session.get("resume_id")
    if rid:
        return int(rid)
    vid = session.get("version_id")
    if vid:
        from . import repository

        try:
            ver = repository.get_version(int(vid), with_profile=False)
            if ver.get("resume_id"):
                return int(ver["resume_id"])
        except (KeyError, TypeError, ValueError):
            return None
    return None


def append_message(session_id: str, role: str, content: str) -> dict[str, Any]:
    ts = now_iso()
    cur = db.get_conn().execute(
        "INSERT INTO ai_messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
        (session_id, role, content[:MAX_MESSAGE_CHARS], ts),
    )
    db.get_conn().execute("UPDATE ai_sessions SET updated_at = ? WHERE id = ?", (ts, session_id))
    return {"id": int(cur.lastrowid), "role": role, "content": content[:MAX_MESSAGE_CHARS], "created_at": ts}


# ------------------------------------------------------------------ 对话


def chat(session_id: str, user_message: str, *, use_llm: bool = True) -> dict[str, Any]:
    """追加一轮对话并返回 AI 回复（同步阻塞，调用方放线程池）。

    支持工具调用：模型请求修改简历时，智能体执行 update_bullet / add_bullet 等工具，
    把执行结果回传给模型继续对话，直到模型给出最终文字回复。
    同一会话内串行执行（会话级锁），避免并发消息串上下文。
    """
    if not use_llm or not llm.is_configured():
        raise llm.LLMError("对话式分析需要配置大模型（设置页「快速接入」可一键填入常见厂商）")
    # 先截到落库上限再往下传：append_message 里还会截一次，
    # 否则超长消息传给 _history_messages 的 current 与库里截断后的内容不一致，
    # 去重判断失效，当前消息会在 LLM 上下文里出现两遍。
    message = (user_message or "").strip()[:MAX_MESSAGE_CHARS]
    if not message:
        raise ChatError("消息不能为空")
    lock = _session_lock(session_id)
    # 不无限等待：拿不到锁说明该会话已有一轮在跑，直接告诉用户稍后重试
    if not lock.acquire(timeout=90):
        raise ChatError("这个会话正在处理上一条消息，请稍候再发")
    try:
        return _chat_locked(session_id, message)
    finally:
        lock.release()


def _chat_locked(session_id: str, message: str) -> dict[str, Any]:
    session = get_session(session_id)
    user_message = append_message(session_id, "user", message)

    history = _history_messages(session, message)
    resume_id = _session_resume_id(session)
    tools = ai_tools.tool_schemas(int(resume_id)) if resume_id else None

    tool_log: list[dict[str, Any]] = []
    # convo 累积本次工具往返（function calling 需要把 tool 结果回传给模型）
    convo: list[dict[str, Any]] = [{"role": "system", "content": _system_prompt(session)}, *history]
    turn_state: dict[str, Any] = {"mutated": False, "tool_msg_ids": [], "snapshot_version_id": None}

    try:
        reply, snapshot_version_id = _run_tool_loop(
            session_id, convo, tools, resume_id, tool_log, turn_state=turn_state
        )
    except Exception as exc:
        # 失败清理策略：
        # - 尚未产生任何持久化写入 → 回滚本轮 user 与只读 tool 消息，会话回到「未发送」
        # - 已执行过写工具 → 保留上下文并落一条 assistant 说明，附加快照 ID 方便撤销
        if not turn_state["mutated"]:
            for mid in turn_state["tool_msg_ids"]:
                _delete_message(session_id, mid)
            _delete_message(session_id, user_message["id"])
        else:
            append_message(
                session_id,
                "assistant",
                f"（处理这条消息时模型调用中断，但此前的 {len(tool_log)} 次工具操作已执行，可在时间线核对。）",
            )
            if turn_state["snapshot_version_id"] is not None:
                try:
                    exc.snapshot_version_id = turn_state["snapshot_version_id"]  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001
                    pass
        raise

    ai_message = append_message(session_id, "assistant", reply.strip() or "（无回复内容）")
    return {
        "session_id": session_id,
        "reply": ai_message["content"],
        "message": ai_message,
        "tools": tool_log,
        # 本轮有写操作时非空：前端据此显示「查看改动 / 撤销本轮修改」
        "snapshot_version_id": snapshot_version_id,
    }


def stream_chat(
    session_id: str,
    user_message: str,
    *,
    use_llm: bool = True,
    cancel_event: threading.Event | None = None,
) -> Iterator[dict[str, Any]]:
    """流式会话问答：获取锁、持久化用户消息、执行工具循环，最后流式输出回复文本并落库。"""
    if not use_llm or not llm.is_configured():
        raise llm.LLMError("对话式分析需要配置大模型（设置页「快速接入」可一键填入常见厂商）")
    message = (user_message or "").strip()[:MAX_MESSAGE_CHARS]
    if not message:
        raise ChatError("消息不能为空")
    lock = _session_lock(session_id)
    if not lock.acquire(timeout=90):
        raise ChatError("这个会话正在处理上一条消息，请稍候再发")
    try:
        yield from _stream_chat_locked(session_id, message, cancel_event=cancel_event)
    finally:
        lock.release()


def _stream_chat_locked(
    session_id: str,
    message: str,
    *,
    cancel_event: threading.Event | None = None,
) -> Iterator[dict[str, Any]]:
    session = get_session(session_id)
    user_msg = append_message(session_id, "user", message)
    history = _history_messages(session, message)
    resume_id = _session_resume_id(session)
    tools = ai_tools.tool_schemas(int(resume_id)) if resume_id else None

    tool_log: list[dict[str, Any]] = []
    tool_msg_ids: list[int] = []
    mutated = False
    convo: list[dict[str, Any]] = [{"role": "system", "content": _system_prompt(session)}, *history]

    yield {"event": "start", "session_id": session_id, "user_message_id": user_msg["id"]}

    snapshot_version_id: int | None = None
    pre_profile: dict[str, Any] | None = None
    direct_reply = ""
    got_direct_reply = False
    emitted_parts: list[str] = []

    def _is_cancelled() -> bool:
        return bool(cancel_event is not None and cancel_event.is_set())

    try:
        edited_resume = False
        for _ in range(MAX_TOOL_ROUNDS):
            if _is_cancelled():
                break
            if not tools:
                break
            resp = llm.chat_with_tools(convo, scene="ai_chat", max_tokens=1200, tools=tools)
            if _is_cancelled():
                break
            calls = resp.get("tool_calls") or []
            if not calls:
                # 已经拿到最终回复（即使正文为空）时直接复用，避免再发起一次重复的 stream_chat 调用
                direct_reply = resp.get("content") or ""
                got_direct_reply = True
                break
            convo.append(
                {
                    "role": "assistant",
                    "content": resp.get("content") or "",
                    "tool_calls": [
                        {
                            "id": c.get("id") or "",
                            "type": "function",
                            "function": {
                                "name": c.get("name") or "",
                                "arguments": json.dumps(c.get("arguments") or {}, ensure_ascii=False),
                            },
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                if _is_cancelled():
                    break
                name = call.get("name") or ""
                args = call.get("arguments") or {}
                # 在首次真正写简历之前实时抓取当前简历作为撤销快照，避免快照过期
                if resume_id and name in ai_tools.WRITE_TOOLS and pre_profile is None:
                    pre_profile = _fetch_resume_profile(int(resume_id))
                result = (
                    ai_tools.run_tool(int(resume_id), name, args)
                    if resume_id
                    else {"ok": False, "error": "当前会话未绑定简历，无法执行工具"}
                )
                if result.get("ok") and name in ai_tools.WRITE_TOOLS:
                    mutated = True
                    edited_resume = True
                    if snapshot_version_id is None and pre_profile is not None:
                        snapshot_version_id = _snapshot_before_ai_edit(int(resume_id), pre_profile)
                elif result.get("ok") and name != "get_resume_snapshot":
                    mutated = True
                item = {
                    "name": name,
                    "label": ai_tools.tool_label(name),
                    "arguments": args,
                    "result": result,
                    "ok": bool(result.get("ok")),
                }
                tool_log.append(item)
                # 工具调用同步落库（安全压缩，保证仍是合法 JSON），刷新页面后仍能还原工具卡片
                t_msg = append_message(session_id, "tool", _compact_tool_payload(item))
                tool_msg_ids.append(int(t_msg["id"]))
                yield {"event": "tool", "tool": item}
                convo.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or "",
                        "name": name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
            if edited_resume:
                fresh_session = get_session(session_id)
                convo[0] = {"role": "system", "content": _system_prompt(fresh_session)}
                edited_resume = False

        if _is_cancelled():
            if not mutated:
                for mid in tool_msg_ids:
                    _delete_message(session_id, mid)
                _delete_message(session_id, user_msg["id"])
            else:
                append_message(
                    session_id,
                    "assistant",
                    f"（已停止生成；此前的 {len(tool_log)} 次工具操作已执行，可在时间线核对或一键撤销。）",
                )
            return

        if got_direct_reply:
            # 复用 chat_with_tools 的正文按小块吐出，兼顾前端流式体验且不重复消耗 token
            step = 24
            for i in range(0, len(direct_reply), step):
                if _is_cancelled():
                    break
                piece = direct_reply[i : i + step]
                emitted_parts.append(piece)
                yield {"event": "chunk", "delta": piece}
            reply_text = ("".join(emitted_parts) if _is_cancelled() else direct_reply).strip() or "（无回复内容）"
        else:
            stream_kwargs: dict[str, Any] = {"scene": "ai_chat", "max_tokens": 1500}
            if tools and tool_log:
                stream_kwargs["tools"] = tools
            for chunk in llm.stream_chat(convo, **stream_kwargs):
                if _is_cancelled():
                    break
                emitted_parts.append(chunk)
                yield {"event": "chunk", "delta": chunk}
            reply_text = "".join(emitted_parts).strip() or "（无回复内容）"

        if _is_cancelled():
            partial = "".join(emitted_parts).strip()
            if partial:
                append_message(session_id, "assistant", partial + "\n\n（已停止生成）")
            elif not mutated:
                for mid in tool_msg_ids:
                    _delete_message(session_id, mid)
                _delete_message(session_id, user_msg["id"])
            else:
                append_message(
                    session_id,
                    "assistant",
                    f"（已停止生成；此前的 {len(tool_log)} 次工具操作已执行，可在时间线核对或一键撤销。）",
                )
            return

        ai_message = append_message(session_id, "assistant", reply_text)
        yield {
            "event": "done",
            "session_id": session_id,
            "message": ai_message,
            "reply": ai_message["content"],
            "tools": tool_log,
            "snapshot_version_id": snapshot_version_id,
        }
    except Exception as exc:
        if not mutated:
            for mid in tool_msg_ids:
                _delete_message(session_id, mid)
            _delete_message(session_id, user_msg["id"])
        else:
            append_message(
                session_id,
                "assistant",
                f"（处理这条消息时模型调用中断，但此前的 {len(tool_log)} 次工具操作已执行，可在时间线核对。）",
            )
            if snapshot_version_id is not None:
                try:
                    exc.snapshot_version_id = snapshot_version_id  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001
                    pass
        raise


def _run_tool_loop(
    session_id: str,
    convo: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    resume_id: int | None,
    tool_log: list[dict[str, Any]],
    pre_profile: dict[str, Any] | None = None,
    *,
    turn_state: dict[str, Any] | None = None,
) -> tuple[str, int | None]:
    """执行「LLM ↔ 工具」循环直到模型给出最终文字回复。

    返回 (回复文本, 本轮自动快照的版本 id)；tool_log 就地累积；
    LLM 调用失败时向上抛 LLMError（调用方负责清理）。
    """
    reply = ""
    edited_resume = False
    snapshot_version_id: int | None = None
    for _ in range(MAX_TOOL_ROUNDS + 1):
        resp = llm.chat_with_tools(convo, scene="ai_chat", max_tokens=1200, tools=tools)
        calls = resp.get("tool_calls") or []
        if not calls:
            # 模型不再要求调工具 → 这是最终回复
            reply = resp.get("content") or ""
            break
        # 有工具调用：执行后把结果回传，进入下一轮让模型基于结果继续
        convo.append(
            {
                "role": "assistant",
                "content": resp.get("content") or "",
                "tool_calls": [
                    {
                        "id": c.get("id") or "",
                        "type": "function",
                        "function": {
                            "name": c.get("name") or "",
                            "arguments": json.dumps(c.get("arguments") or {}, ensure_ascii=False),
                        },
                    }
                    for c in calls
                ],
            }
        )
        for call in calls:
            name = call.get("name") or ""
            args = call.get("arguments") or {}
            if resume_id and name in ai_tools.WRITE_TOOLS and pre_profile is None:
                pre_profile = _fetch_resume_profile(int(resume_id))
            result = (
                ai_tools.run_tool(int(resume_id), name, args)
                if resume_id
                else {"ok": False, "error": "当前会话未绑定简历，无法执行工具"}
            )
            if result.get("ok") and name in ai_tools.WRITE_TOOLS:
                if turn_state is not None:
                    turn_state["mutated"] = True
                edited_resume = True
                if snapshot_version_id is None and pre_profile is not None:
                    # 本轮第一次真正改简历：先把改之前的内容存成快照（撤销的回到点）
                    snapshot_version_id = _snapshot_before_ai_edit(int(resume_id), pre_profile)
                    if turn_state is not None:
                        turn_state["snapshot_version_id"] = snapshot_version_id
            elif result.get("ok") and name != "get_resume_snapshot" and turn_state is not None:
                turn_state["mutated"] = True
            item = {
                "name": name,
                "label": ai_tools.tool_label(name),
                "arguments": args,
                "result": result,
                "ok": bool(result.get("ok")),
            }
            tool_log.append(item)
            # 工具调用也落库，刷新页面后仍能看到 AI 改了什么
            t_msg = append_message(session_id, "tool", _compact_tool_payload(item))
            if turn_state is not None:
                turn_state["tool_msg_ids"].append(int(t_msg["id"]))
            convo.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
        if edited_resume:
            # 简历被本轮工具改过：用最新内容重建 system prompt（含新基线分数），
            # 让模型下一轮看到改完后的真实状态
            fresh_session = get_session(session_id)
            convo[0] = {"role": "system", "content": _system_prompt(fresh_session)}
            edited_resume = False
    else:
        # 连续调用工具超过上限仍未给出最终回复
        reply = reply or "（工具调用次数已达上限，已暂停。可以让我总结一下刚才做了什么。）"
    return reply, snapshot_version_id


def _snapshot_before_ai_edit(resume_id: int, pre_profile: dict[str, Any]) -> int | None:
    """把 AI 动手前的简历存成命名版本；失败不打断对话（返回 None）。"""
    from . import repository

    try:
        base = repository.get_resume(resume_id)
        version = repository.create_version(
            resume_id,
            name=f"AI 修改前快照 · {now_iso()[5:16].replace('T', ' ')}",
            profile=pre_profile,
            lang=base.get("lang") or "zh",
            note="智能体修改前自动保存，可用于一键撤销",
        )
        repository.log_event(
            resume_id=resume_id,
            version_id=int(version["id"]),
            kind="ai_snapshot",
            message=f"AI 修改前自动快照「{version['name']}」",
        )
        return int(version["id"])
    except Exception:  # noqa: BLE001 - 快照只是安全网，失败不应让整轮对话报错
        return None


def _delete_message(session_id: str, message_id: int) -> None:
    db.get_conn().execute(
        "DELETE FROM ai_messages WHERE session_id = ? AND id = ?", (session_id, message_id)
    )


def _system_prompt(session: dict[str, Any]) -> str:
    # 优先用会话绑定的真实简历当前内容；简历被 AI 工具改过之后，
    # 冻结的 context 快照就过期了，继续用它模型会基于旧文本给建议。
    # 取不到绑定（会话只传了 profile / 简历已删）时退回建会话时的快照。
    real_profile = _session_profile(session)
    if real_profile is not None:
        resume_text = fit_resume_text(real_profile, MAX_RESUME_CHARS)
    else:
        resume_text = ""
        for m in db.query(
            "SELECT content FROM ai_messages WHERE session_id = ? AND role = 'context' ORDER BY id LIMIT 1",
            (session["id"],),
        ):
            resume_text = m["content"]
    jd = (session.get("jd_text") or "")[:MAX_JD_CHARS]
    baseline = ""
    if resume_text and jd:
        try:
            # 基线必须用真实结构算：早先传 {"summary": resume_text} 是假的 profile，
            # 所有要点都不存在，量化率恒为 0，会让 AI 误判「简历没有量化结果」。
            if real_profile is not None:
                match = analysis.match_resume_to_jd(real_profile, jd)
            else:
                match = analysis.match_resume_to_jd(normalize_profile({"summary": resume_text}), jd)
            baseline = f"规则基线：匹配分 {match['score']}（{match['verdict']}），四维明细 {match['breakdown']}。"
        except Exception:  # noqa: BLE001 - 基线只是辅助信息，失败不影响对话
            baseline = ""
    parts = [AGENT_SYSTEM]
    if session.get("job_title"):
        parts.append(f"目标岗位：{session['job_title']}")
    if jd:
        parts.append(f"岗位 JD：\n{jd}")
    if resume_text:
        parts.append(f"候选人简历（快照）：\n{resume_text}")
    if baseline:
        parts.append(baseline)
    return "\n\n".join(parts)


def _session_profile(session: dict[str, Any]) -> dict[str, Any] | None:
    """取会话绑定的真实简历结构（优先版本快照，其次简历本体）。

    返回 None 表示取不到（简历被删了）——调用方应退回纯文本基线。
    """
    from . import repository

    version_id = session.get("version_id")
    resume_id = session.get("resume_id")
    try:
        if version_id:
            return normalize_profile(repository.get_version(int(version_id))["profile"])
        if resume_id:
            return normalize_profile(repository.get_resume(int(resume_id))["profile"])
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _history_messages(session: dict[str, Any], current: str) -> list[dict[str, str]]:
    """取最近 HISTORY_WINDOW 条（含本轮 user），拼成 LLM messages。"""
    rows = db.query(
        "SELECT role, content FROM ai_messages WHERE session_id = ? AND role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
        (session["id"], HISTORY_WINDOW),
    )
    rows = list(reversed(rows))
    messages = [{"role": r["role"], "content": r["content"]} for r in rows]
    # 当前这条刚刚写入，去重：最后一条必须是当前消息
    if not messages or messages[-1]["content"] != current:
        messages.append({"role": "user", "content": current})
    return messages

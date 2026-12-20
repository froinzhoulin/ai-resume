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
from . import ai_changes, ai_tools, repository
from .resume_text import (
    MODEL_SAFE_PREFIX,
    fit_resume_text,
    likely_legacy_name,
    redact_legacy_model_text,
    redact_model_text,
)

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
    return MODEL_SAFE_PREFIX + fit_resume_text(prof, MAX_RESUME_CHARS - len(MODEL_SAFE_PREFIX))


def get_session(session_id: str, *, include_changes: bool = True) -> dict[str, Any]:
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
    result = {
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
    if include_changes:
        result["proposals"], result["snapshot_version_id"] = ai_changes.session_changes(session_id)
    return result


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
    with db.tx():
        row = db.query_one("SELECT id FROM ai_sessions WHERE id = ?", (session_id,))
        if not row:
            return False
        db.execute("DELETE FROM ai_resume_changes WHERE session_id = ? AND state = 'pending'", (session_id,))
        db.execute("DELETE FROM ai_messages WHERE session_id = ?", (session_id,))
        db.execute("DELETE FROM ai_sessions WHERE id = ?", (session_id,))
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


def _draft_for(resume_id: int | None) -> ai_changes.Draft | None:
    if resume_id:
        try:
            return ai_changes.Draft(repository.get_resume(resume_id))
        except KeyError:
            return None
    return None


def _legacy_context_redaction_profile(session_id: str) -> dict[str, Any] | None:
    row = db.query_one(
        "SELECT content FROM ai_messages WHERE session_id = ? AND role = 'context' ORDER BY id LIMIT 1",
        (session_id,),
    )
    if not row:
        return None
    stored = row["content"]
    if stored.startswith(MODEL_SAFE_PREFIX):
        return None
    name = likely_legacy_name(stored)
    return {"basics": {"name": name}} if name else None


def _start_turn(
    session_id: str, user_message: str, *, stage_writes: bool
) -> tuple[dict[str, Any], ai_changes.Draft | None, list[dict[str, Any]], list[dict[str, Any]] | None]:
    session = get_session(session_id, include_changes=False)
    draft = _draft_for(_session_resume_id(session))
    resume_id = draft.resume["id"] if draft else None
    profile = _session_profile(session) if session.get("version_id") or not draft else draft.profile
    system = _system_prompt(session, profile)
    if draft and session.get("version_id"):
        system += "\n当前讨论的材料是历史版本。修改提案会针对当前主简历，修改前用 get_resume_snapshot 核对主简历中的要点。"
    if stage_writes:
        system += "\n所有工具修改都只形成提案，必须由用户在界面确认。请明确说明内容尚未写入。"
    message = append_message(session_id, "user", user_message)
    history = _history_messages(session, user_message)
    redaction_profile = profile or _legacy_context_redaction_profile(session_id)
    for item in history:
        item["content"] = redact_model_text(item["content"], redaction_profile)
        if draft and session.get("version_id"):
            item["content"] = redact_model_text(item["content"], draft.resume["profile"])
    convo = [{"role": "system", "content": system}, *history]
    return message, draft, convo, ai_tools.tool_schemas(resume_id) if resume_id else None


def _outbound(value: Any, profile: dict[str, Any] | None) -> Any:
    if isinstance(value, str):
        return redact_model_text(value, profile)
    if isinstance(value, list):
        return [_outbound(item, profile) for item in value]
    if isinstance(value, dict):
        return {key: _outbound(item, profile) for key, item in value.items()}
    return value


def _execute_tools(
    session_id: str,
    convo: list[dict[str, Any]],
    response: dict[str, Any],
    draft: ai_changes.Draft | None,
    tool_records: list[dict[str, Any]],
    message_ids: list[int],
    cancelled,
) -> Iterator[dict[str, Any]]:
    calls = response["tool_calls"]
    profile = draft.resume["profile"] if draft else _legacy_context_redaction_profile(session_id)
    convo.append(
        {
            "role": "assistant",
            "content": redact_model_text(response.get("content") or "", profile),
            "tool_calls": [
                {
                    "id": call.get("id") or "",
                    "type": "function",
                    "function": {
                        "name": call.get("name") or "",
                        "arguments": json.dumps(_outbound(call.get("arguments") or {}, profile), ensure_ascii=False),
                    },
                }
                for call in calls
            ],
        }
    )
    for call in calls:
        if cancelled():
            return
        name, args = call.get("name") or "", call.get("arguments") or {}
        if draft is not None:
            result = ai_tools.run_tool(draft.resume["id"], name, args, draft=draft)
        else:
            result = {"ok": False, "error": "当前会话未绑定简历，无法执行工具"}
        tool = {
            "name": name,
            "label": ai_tools.tool_label(name),
            "arguments": args,
            "result": result,
            "ok": bool(result.get("ok")),
        }
        tool_records.append(tool)
        message = append_message(session_id, "tool", _compact_tool_payload(tool))
        message_ids.append(message["id"])
        convo.append(
            {
                "role": "tool",
                "tool_call_id": call.get("id") or "",
                "name": name,
                "content": json.dumps(_outbound(result, profile), ensure_ascii=False),
            }
        )
        yield tool


def _finish_turn(
    session_id: str,
    reply: str,
    draft: ai_changes.Draft | None,
    tools: list[dict[str, Any]],
    *,
    stage_writes: bool,
) -> dict[str, Any]:
    change = ai_changes.finish(draft, session_id=session_id, stage=stage_writes) if draft and draft.changed else {}
    assistant = append_message(session_id, "assistant", reply.strip() or "（无回复内容）")
    return {
        "session_id": session_id,
        "reply": assistant["content"],
        "message": assistant,
        "tools": tools,
        "snapshot_version_id": change.get("snapshot_version_id"),
        "proposal": change if stage_writes and change else None,
    }


def chat(
    session_id: str, user_message: str, *, use_llm: bool = True, stage_writes: bool = False
) -> dict[str, Any]:
    """Generate a reply and finish one revision-checked editing turn."""
    events = stream_chat(session_id, user_message, use_llm=use_llm, stage_writes=stage_writes, stream_reply=False)
    result = None
    for event in events:
        if event["event"] == "done":
            result = {key: value for key, value in event.items() if key != "event"}
    if result is None:
        raise ChatError("会话未完成")
    return result


def stream_chat(
    session_id: str,
    user_message: str,
    *,
    use_llm: bool = True,
    stage_writes: bool = False,
    cancel_event: threading.Event | None = None,
    stream_reply: bool = True,
) -> Iterator[dict[str, Any]]:
    """Stage an AI editing turn locally and emit its final proposal or committed revision."""
    if not use_llm or not llm.is_configured():
        raise llm.LLMError("对话式分析需要配置大模型（设置页「快速接入」可一键填入常见厂商）")
    message = (user_message or "").strip()[:MAX_MESSAGE_CHARS]
    if not message:
        raise ChatError("消息不能为空")
    lock = _session_lock(session_id)
    if not lock.acquire(timeout=90):
        raise ChatError("这个会话正在处理上一条消息，请稍候再发")
    try:
        yield from _stream_chat_locked(session_id, message, stage_writes, cancel_event, stream_reply)
    finally:
        lock.release()


def _stream_chat_locked(
    session_id: str,
    message: str,
    stage_writes: bool,
    cancel_event: threading.Event | None,
    stream_reply: bool,
) -> Iterator[dict[str, Any]]:
    user, draft, convo, tools = _start_turn(session_id, message, stage_writes=stage_writes)
    tool_records: list[dict[str, Any]] = []
    tool_message_ids: list[int] = []
    chunks: list[str] = []

    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    def remove_tools() -> None:
        for message_id in tool_message_ids:
            _delete_message(session_id, message_id)

    completed = False
    try:
        yield {"event": "start", "session_id": session_id, "user_message_id": user["id"]}
        reply = ""
        if tools is not None or not stream_reply:
            for _ in range(MAX_TOOL_ROUNDS):
                if cancelled():
                    return
                response = llm.chat_with_tools(convo, scene="ai_chat", max_tokens=1200, tools=tools)
                if cancelled():
                    return
                if not response.get("tool_calls"):
                    reply = response.get("content") or ""
                    break
                for tool in _execute_tools(session_id, convo, response, draft, tool_records, tool_message_ids, cancelled):
                    yield {"event": "tool", "tool": tool}
                if draft is not None and draft.changed:
                    convo[0]["content"] = _system_prompt(get_session(session_id, include_changes=False), draft.profile)
                    if stage_writes:
                        convo[0]["content"] += "\n当前内容仅为待用户确认的草稿，尚未写入简历。"
            else:
                reply = "已达到本轮工具调用上限。"

        if cancelled():
            return
        if stream_reply:
            parts = (
                llm.stream_chat(convo, scene="ai_chat", max_tokens=1500)
                if tools is None
                else (reply[i : i + 24] for i in range(0, len(reply), 24))
            )
            for chunk in parts:
                if cancelled():
                    return
                chunks.append(chunk)
                yield {"event": "chunk", "delta": chunk}
            reply = "".join(chunks)

        if cancelled():
            return
        result = _finish_turn(session_id, reply, draft, tool_records, stage_writes=stage_writes)
        completed = True
        yield {"event": "done", **result}
    except llm.LLMError as exc:
        if not stage_writes and draft is not None and draft.changed and not cancelled():
            change = ai_changes.finish(draft, session_id=session_id, stage=False)
            append_message(
                session_id, "assistant", "（模型调用中断，此前的工具操作已执行，可在时间线核对。）"
            )
            exc.snapshot_version_id = change["snapshot_version_id"]
            completed = True
        raise
    finally:
        if not completed:
            remove_tools()
            partial = "".join(chunks).strip()
            if partial and cancelled():
                append_message(session_id, "assistant", partial + "\n\n（已停止生成，修改建议未写入简历）")
            else:
                _delete_message(session_id, user["id"])


def _delete_message(session_id: str, message_id: int) -> None:
    db.get_conn().execute(
        "DELETE FROM ai_messages WHERE session_id = ? AND id = ?", (session_id, message_id)
    )


def _system_prompt(session: dict[str, Any], profile: dict[str, Any] | None = None) -> str:
    # 优先用会话绑定的真实简历当前内容；简历被 AI 工具改过之后，
    # 冻结的 context 快照就过期了，继续用它模型会基于旧文本给建议。
    # 取不到绑定（会话只传了 profile / 简历已删）时退回建会话时的快照。
    real_profile = profile if profile is not None else _session_profile(session)
    if real_profile is not None:
        resume_text = fit_resume_text(real_profile, MAX_RESUME_CHARS)
    else:
        resume_text = ""
        for m in db.query(
            "SELECT content FROM ai_messages WHERE session_id = ? AND role = 'context' ORDER BY id LIMIT 1",
            (session["id"],),
        ):
            stored = m["content"]
            resume_text = (
                stored[len(MODEL_SAFE_PREFIX) :]
                if stored.startswith(MODEL_SAFE_PREFIX)
                else redact_legacy_model_text(stored)
            )
    jd = redact_model_text(session.get("jd_text") or "", real_profile)[:MAX_JD_CHARS]
    resume_text = redact_model_text(resume_text, real_profile)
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
        parts.append(f"目标岗位：{redact_model_text(session['job_title'], real_profile)}")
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

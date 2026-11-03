"""AI 对话智能体（2.10+）：围绕「简历 × 岗位」的多轮会话，保留分析上下文。

设计：
- 会话落库（ai_sessions / ai_messages），重启不丢；每个会话绑定一份简历 + 一份 JD。
- 智能体把「简历全文 + JD + 规则基线分数」注入 system prompt，
  每轮只带最近 HISTORY_WINDOW 条消息，避免 token 越滚越大。
- 未配置 LLM / 调用失败时抛 LLMError（对话能力依赖大模型，不走规则兜底——
  一次性报告已经由 ai_analysis 提供规则版）。
"""
from __future__ import annotations

import uuid
from typing import Any

from .. import analysis, db, llm
from ..schemas import normalize_profile, profile_to_text
from ..utils import now_iso

# 单次请求携带的历史消息条数（一轮问答 = 2 条；20 条 ≈ 最近 10 轮）
HISTORY_WINDOW = 20
MAX_RESUME_CHARS = 2600
MAX_JD_CHARS = 2000
MAX_MESSAGE_CHARS = 4000

AGENT_SYSTEM = (
    "你是候选人的专属求职教练（智能体），熟悉这份简历和目标岗位的全部细节，会与候选人持续对话。"
    "规则：\n"
    "1. 只基于下方提供的简历与 JD 的真实内容回答，禁止编造候选人没有的经历；不确定时明确说需要补充什么。\n"
    "2. 回答要具体、可执行：需要改写时直接给出可以粘贴使用的文字。\n"
    "3. 主动指出风险与机会，必要时引用规则分析基线（匹配分、四维明细）。\n"
    "4. 简洁：默认 3-6 句话；候选人明确要求展开时再详细说明。\n"
    "5. 用中文回答。"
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
    return profile_to_text(prof)[:MAX_RESUME_CHARS]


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
        # role=context 的内部快照不返回给前端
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
    return True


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
    """追加一轮对话并返回 AI 回复（同步阻塞，调用方放线程池）。"""
    if not use_llm or not llm.is_configured():
        raise llm.LLMError("对话式分析需要配置大模型（设置页「快速接入」可一键填入常见厂商）")
    message = (user_message or "").strip()
    if not message:
        raise ChatError("消息不能为空")
    session = get_session(session_id)
    append_message(session_id, "user", message)

    history = _history_messages(session, message)
    reply = llm.chat(
        [{"role": "system", "content": _system_prompt(session)}, *history],
        scene="ai_chat",
        max_tokens=1200,
    )
    ai_message = append_message(session_id, "assistant", reply.strip() or "（无回复内容）")
    return {"session_id": session_id, "reply": ai_message["content"], "message": ai_message}


def _system_prompt(session: dict[str, Any]) -> str:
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
            match = analysis.match_resume_to_jd({"summary": resume_text}, jd)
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

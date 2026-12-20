"""AI 模拟面试官（Mock Interview）：多风格追问、STAR 逐轮诊断、SSE 流式问答与面经归档。

支持双引擎运行：
- 配置 LLM 时：围绕候选人真实简历细节与岗位 JD 动态深挖，输出精细 STAR 评估、参考高分答法与追问；
- 未配置或 LLM 异常时：自动降级到确定性面试题库与 STAR 启发式评分引擎，离线依旧完整可用。
"""
from __future__ import annotations

import re
import threading
import uuid
from collections.abc import Iterator
from typing import Any

from .. import db, llm
from ..analysis import _bullet_signals, extract_keywords, match_resume_to_jd
from ..schemas import collect_bullets, normalize_profile
from ..utils import dedupe, jdumps, jloads, norm_space, now_iso
from . import repository, rewrite
from .resume_text import fit_resume_text, redact_model_text

INTERVIEW_STYLES: dict[str, dict[str, str]] = {
    "tech": {
        "label": "技术深挖与架构面",
        "persona": "资深技术面试官（Tech Lead），关注技术选型权衡、系统瓶颈排查、高并发/容错细节与个人真实贡献边界。",
    },
    "hr": {
        "label": "HR 综合与行为面",
        "persona": "资深招聘 HRBP，关注 STAR 行为事例、跨团队协作冲突处理、职业动机、稳定性与文化契合。",
    },
    "pressure": {
        "label": "薄弱项与压力质询面",
        "persona": "严格的总监级面试官，专门针对简历中缺少量化指标的表述、与岗位 JD 的技能缺口、方案局限性进行犀利追问。",
    },
}

MAX_PLANNED_QUESTIONS = 5
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

_SITUATION_WORDS = ("背景", "当时", "场景", "面临", "由于", "起因", "业务", "痛点", "阶段", "挑战", "context", "when", "facing")
_TASK_WORDS = ("目标", "需要", "任务", "要求", "负责", "指标", "期望", "为了", "goal", "target", "need to", "tasked")
_ACTION_WORDS = (
    "主导",
    "设计",
    "重构",
    "排查",
    "搭建",
    "实现",
    "拆分",
    "引入",
    "优化",
    "压测",
    "推进",
    "协调",
    "分析",
    "定位",
    "对比",
    "built",
    "designed",
    "implemented",
    "optimized",
    "led",
)
_RESULT_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:%|倍|ms|毫秒|s|秒|万|亿|k|qps|tps|人|天|小时|元))|(提升|下降|降低|缩短|增长|节省|零故障|上线)",
    re.IGNORECASE,
)


class InterviewError(RuntimeError):
    """模拟面试业务异常（如会话不存在、已结束等）。"""


def _interview_lock(session_id: str) -> threading.Lock:
    with _locks_guard:
        lk = _locks.get(session_id)
        if lk is None:
            lk = threading.Lock()
            _locks[session_id] = lk
        return lk


def _build_question_bank(prof: dict[str, Any], jd_text: str, style: str) -> list[str]:
    """根据简历真实条目与 JD 缺口生成 5 道递进式备选题。"""
    questions: list[str] = []
    bullets = collect_bullets(prof)

    if style == "hr":
        if bullets:
            top_b = bullets[0]["text"]
            questions.append(f"请结合简历中「{top_b[:42]}」这段经历，用 STAR 法则讲讲当时最大的推进阻力是什么，你是如何跨团队协调解决的？")
        questions.extend(
            [
                "回顾最近一段工作或项目经历，你做过最有成就感、超出预期交付的一件事是什么？如何衡量这个结果？",
                "当业务排期极紧且需求中途发生变更时，你通常如何排定优先级并与上下游对齐？请举一个真实案例。",
                "为什么在这个阶段考虑看新的机会？选择下一个团队时你最看重的三个因素是什么？",
                "入职后前 90 天，你计划如何快速熟悉业务并在新岗位上做出第一阶段成果？",
            ]
        )
        return dedupe(questions)[:MAX_PLANNED_QUESTIONS]

    # tech / pressure 优先抓简历具体项目要点与 JD 差距
    if jd_text.strip():
        m = match_resume_to_jd(prof, jd_text)
        missing = [x["term"] for x in (m.get("coverage", {}).get("missing") or []) if x.get("term")][:3]
        hit = [x["term"] for x in (m.get("coverage", {}).get("hit") or []) if x.get("term")][:3]
    else:
        missing, hit = [], []

    for b in bullets[:4]:
        text = norm_space(b.get("text") or "")
        if not text:
            continue
        sig = _bullet_signals(text)
        followups = rewrite.rule_followups(text, sig)
        q_tail = followups[0] if followups else "当时为什么选择这个技术方案，遇到过什么线上瓶颈？"
        questions.append(f"你在简历中提到：「{text[:50]}」。{q_tail}")

    if style == "pressure" and missing:
        questions.insert(
            1 if questions else 0,
            f"目标岗位重点要求「{'、'.join(missing[:2])}」，但你简历里体现较少。如果入职后立刻接手相关模块，你如何证明自己能顶住并快速补齐？",
        )
    elif hit:
        questions.append(
            f"这个岗位非常看重「{'、'.join(hit[:2])}」方向的实战深度。请挑一个你排查过最棘手的性能或稳定性问题，讲清楚定位过程与根因。"
        )

    questions.append("如果让你重新架构你简历里最核心的那个项目，流量扩大 10 倍，现有架构哪个环节会最先被打挂？你会怎么演进？")
    questions.append("在过往项目交付中，有没有你当时做出的某个技术或业务折中事后看并不理想？复盘后学到了什么？")
    return dedupe(questions)[:MAX_PLANNED_QUESTIONS]


def _rule_evaluate_answer(question: str, answer: str, jd_text: str = "") -> dict[str, Any]:
    """离线 STAR + 量化启发式点评。"""
    clean = norm_space(answer)
    low = clean.lower()
    char_len = len(clean)

    has_s = any(w in low for w in _SITUATION_WORDS) or char_len >= 80
    has_t = any(w in low for w in _TASK_WORDS)
    has_a = any(w in low for w in _ACTION_WORDS)
    has_r = bool(_RESULT_RE.search(clean))

    star = {
        "situation": bool(has_s),
        "task": bool(has_t),
        "action": bool(has_a),
        "result": bool(has_r),
    }
    hit_pillars = sum(1 for v in star.values() if v)
    base_score = 35 + hit_pillars * 13 + min(char_len // 18, 13)
    if char_len < 25:
        base_score = min(base_score, 42)
    score = max(20, min(95, int(base_score)))

    strengths: list[str] = []
    improvements: list[str] = []

    if has_a:
        strengths.append("明确阐述了个人采取的具体推进动作")
    else:
        improvements.append("缺少清晰的个人行动动词（如主导设计、定位根因、重构拆分），容易显得只是旁观参与")

    if has_r:
        strengths.append("包含可验证的量化结果或明确业务产出")
    else:
        improvements.append("回答末尾缺少量化结果（建议补充延迟降低 X%、吞吐提升 Y 倍、故障率或人效变化）")

    if has_s or has_t:
        strengths.append("交代了问题背景或目标约束")
    else:
        improvements.append("建议开篇用一两句话点明业务痛点、规模量级或当时的资源约束（Situation & Task）")

    if char_len < 45:
        improvements.append("回答过于简略，面试官难以判断真实深度，建议展开关键决策取舍")

    if jd_text.strip():
        kws = [x["term"] for x in extract_keywords(jd_text, limit=8)]
        hit_kws = [k for k in kws if k.lower() in low]
        if hit_kws:
            strengths.append(f"自然呼应了岗位关注点（{'、'.join(hit_kws[:3])}）")

    sample = (
        "【STAR 结构参考框架】① 背景与目标（S/T）：当时业务面临 [具体规模/瓶颈]，需要达成 [核心指标]；"
        "② 关键动作（A）：我对比了 A/B 方案后选择 [核心技术动作]，重点解决了 [最难的边界问题]；"
        "③ 量化结果（R）：上线后指标从 [旧值] 优化至 [新值]，并沉淀了 [长效机制/复盘经验]。"
    )
    return {
        "score": score,
        "star_check": star,
        "strengths": strengths or ["正面回应了面试官提问"],
        "improvements": improvements or ["可进一步补充异常分支处理与方案对比权衡"],
        "sample_answer": sample,
        "source": "rule",
    }


def _session_row_to_dict(row: Any, *, with_turns: bool = True) -> dict[str, Any]:
    style = row["style"] if row["style"] in INTERVIEW_STYLES else "tech"
    item = {
        "id": row["id"],
        "resume_id": row["resume_id"],
        "version_id": row["version_id"],
        "job_id": row["job_id"],
        "application_id": row["application_id"],
        "company": row["company"],
        "job_title": row["job_title"],
        "jd_text": row["jd_text"],
        "style": style,
        "style_label": INTERVIEW_STYLES[style]["label"],
        "status": row["status"],
        "report": jloads(row["report_json"], {}),
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if with_turns:
        turns = []
        for t in db.query("SELECT * FROM interview_turns WHERE session_id = ? ORDER BY id", (row["id"],)):
            turns.append(
                {
                    "id": int(t["id"]),
                    "role": t["role"],
                    "content": t["content"],
                    "evaluation": jloads(t["evaluation_json"], {}),
                    "created_at": t["created_at"],
                }
            )
        item["turns"] = turns
        item["answered_count"] = sum(1 for t in turns if t["role"] == "candidate")
        item["planned_total"] = len(jloads(row["question_bank"], [])) or MAX_PLANNED_QUESTIONS
    return item


def get_interview(session_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (session_id,))
    if not row:
        raise InterviewError(f"模拟面试会话 {session_id} 不存在")
    return _session_row_to_dict(row, with_turns=True)


def list_interviews(limit: int = 30) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT s.*, (SELECT COUNT(*) FROM interview_turns t WHERE t.session_id = s.id AND t.role = 'candidate') AS ans_cnt"
        " FROM interview_sessions s ORDER BY s.updated_at DESC LIMIT ?",
        (limit,),
    )
    out = []
    for r in rows:
        d = _session_row_to_dict(r, with_turns=False)
        d["answered_count"] = int(r["ans_cnt"] or 0)
        d["planned_total"] = len(jloads(r["question_bank"], [])) or MAX_PLANNED_QUESTIONS
        out.append(d)
    return out


def delete_interview(session_id: str) -> bool:
    row = db.query_one("SELECT id FROM interview_sessions WHERE id = ?", (session_id,))
    if not row:
        return False
    with db.tx():
        db.execute("DELETE FROM interview_turns WHERE session_id = ?", (session_id,))
        db.execute("DELETE FROM interview_sessions WHERE id = ?", (session_id,))
    with _locks_guard:
        _locks.pop(session_id, None)
    return True


def start_interview(
    profile: dict[str, Any],
    *,
    resume_id: int | None = None,
    version_id: int | None = None,
    job_id: int | None = None,
    application_id: int | None = None,
    company: str = "",
    job_title: str = "",
    jd_text: str = "",
    style: str = "tech",
    use_llm: bool = True,
) -> dict[str, Any]:
    """创建一场新的模拟面试并生成面试官开场第 1 问。"""
    prof = normalize_profile(profile)
    style = style if style in INTERVIEW_STYLES else "tech"
    style_meta = INTERVIEW_STYLES[style]
    bank = _build_question_bank(prof, jd_text, style)

    first_q = bank[0] if bank else "请先简单介绍一下你最近最核心的一段项目经历，以及你在其中的关键贡献。"
    role_desc = " · ".join(x for x in (company, job_title) if x) or prof["basics"].get("headline") or "目标岗位"
    opener = f"你好！我是今天负责「{role_desc}」的面试官（{style_meta['label']}）。我已经看过你的简历，接下来我们会围绕你的实战经历深入交流。\n\n**第 1 题**：{first_q}"

    if use_llm and llm.is_configured():
        sys_msg = (
            f"你正在主持一场真实的模拟面试。你的身份：{style_meta['persona']}\n"
            "请结合候选人简历与目标 JD，给出简短干练的开场白并提出第 1 道极具针对性的具体问题（每次只问 1 个核心问题，不要一次抛三四个大问题）。"
            '严格输出 JSON：{"opening_question": "包含简短问候与第1道问题的完整面试官发言"}'
        )
        user_msg = (
            f"目标公司/岗位：{role_desc}\n"
            f"岗位 JD：\n{redact_model_text(norm_space(jd_text), prof)[:1500] or '（未提供）'}\n\n"
            f"候选人简历摘要：\n{fit_resume_text(prof, 2200)}"
        )
        try:
            data = llm.chat_json(
                [{"role": "system", "content": sys_msg}, {"role": "user", "content": redact_model_text(user_msg, prof)}],
                scene="interview_start",
                max_tokens=500,
            )
            if isinstance(data, dict) and str(data.get("opening_question") or "").strip():
                opener = str(data["opening_question"]).strip()
        except Exception:  # noqa: BLE001
            pass

    sid = uuid.uuid4().hex[:12]
    ts = now_iso()
    with db.tx():
        db.insert(
            "interview_sessions",
            {
                "id": sid,
                "resume_id": resume_id,
                "version_id": version_id,
                "job_id": job_id,
                "application_id": application_id,
                "company": norm_space(company),
                "job_title": norm_space(job_title),
                "jd_text": norm_space(jd_text),
                "style": style,
                "status": "active",
                "profile_snapshot": jdumps(prof),
                "question_bank": jdumps(bank),
                "report_json": "{}",
                "archived_at": None,
                "created_at": ts,
                "updated_at": ts,
            },
        )
        db.insert(
            "interview_turns",
            {
                "session_id": sid,
                "role": "interviewer",
                "content": opener,
                "evaluation_json": "{}",
                "created_at": ts,
            },
        )
    return get_interview(sid)


EVAL_SCHEMA = """{
  "score": 78,
  "star_check": {"situation": true, "task": true, "action": true, "result": false},
  "strengths": ["回答亮点1", "回答亮点2"],
  "improvements": ["可改进点1（具体指出缺什么细节或指标）"],
  "sample_answer": "针对刚才这道题的高分回答示范（100-180字，严禁编造候选人没有的经历，缺数字用[具体指标]占位）",
  "next_reply": "作为面试官对候选人的回应与下一道追问（若已满轮次则礼貌收尾）"
}"""


def _evaluate_and_followup(
    row: Any,
    turns: list[dict[str, Any]],
    answer_text: str,
    *,
    is_final_turn: bool,
    use_llm: bool,
) -> tuple[dict[str, Any], str]:
    prof = normalize_profile(jloads(row["profile_snapshot"], {}))
    jd_text = row["jd_text"] or ""
    style = row["style"] if row["style"] in INTERVIEW_STYLES else "tech"
    style_meta = INTERVIEW_STYLES[style]
    bank: list[str] = jloads(row["question_bank"], [])
    answered_so_far = sum(1 for t in turns if t["role"] == "candidate")  # 不含本轮
    last_question = next((t["content"] for t in reversed(turns) if t["role"] == "interviewer"), "")

    next_idx = answered_so_far + 1
    fallback_next_q = bank[next_idx] if next_idx < len(bank) else "最后一个问题：你还有什么想了解我们团队或业务方向的吗？"

    if use_llm and llm.is_configured():
        history_snippet = "\n".join(
            f"{'面试官' if t['role'] == 'interviewer' else '候选人'}：{t['content'][:400]}" for t in turns[-6:]
        )
        instruction = (
            "本轮已是最后一题，next_reply 请简短回应候选人并礼貌宣布模拟面试问答环节结束，提示查看综合评估报告。"
            if is_final_turn
            else f"next_reply 请作为面试官简短回应，并顺势深挖候选人回答中的薄弱细节，或切入第 {next_idx + 1} 题（备选参考：{fallback_next_q}）。每次只问 1 个核心问题。"
        )
        sys_msg = (
            f"你是模拟面试官，身份：{style_meta['persona']}\n"
            "任务：1) 按 STAR 法则客观评估候选人刚才的回答（0-100分），指出真实优缺点并给出一版基于其真实简历的高分示范回答；"
            f"2) {instruction}\n"
            f"必须严格输出 JSON：{EVAL_SCHEMA}"
        )
        user_msg = (
            f"岗位 JD：{jd_text[:1200] or '（无）'}\n"
            f"候选人简历摘要：{fit_resume_text(prof, 1800)}\n\n"
            f"近期对话记录：\n{history_snippet}\n\n"
            f"候选人本轮回答：\n{answer_text[:2000]}"
        )
        try:
            data = llm.chat_json(
                [
                    {"role": "system", "content": redact_model_text(sys_msg, prof)},
                    {"role": "user", "content": redact_model_text(user_msg, prof)},
                ],
                scene="interview_turn",
                max_tokens=1100,
            )
            if isinstance(data, dict) and str(data.get("next_reply") or "").strip():
                raw_star = data.get("star_check") if isinstance(data.get("star_check"), dict) else {}
                eval_obj = {
                    "score": max(0, min(100, int(data.get("score") or 70))),
                    "star_check": {
                        "situation": bool(raw_star.get("situation")),
                        "task": bool(raw_star.get("task")),
                        "action": bool(raw_star.get("action")),
                        "result": bool(raw_star.get("result")),
                    },
                    "strengths": [str(x) for x in (data.get("strengths") or []) if x][:4],
                    "improvements": [str(x) for x in (data.get("improvements") or []) if x][:4],
                    "sample_answer": str(data.get("sample_answer") or "").strip(),
                    "source": "llm",
                }
                return eval_obj, str(data["next_reply"]).strip()
        except Exception:  # noqa: BLE001
            pass

    eval_obj = _rule_evaluate_answer(last_question, answer_text, jd_text)
    if is_final_turn:
        next_reply = "感谢你的详细作答！本场模拟面试的核心提问环节已经全部完成，我已经为你整理好了整场面试的综合复盘报告。"
    else:
        ack = "收到，这个思路脉络比较清晰。" if eval_obj["score"] >= 72 else "明白了，不过刚才这个点在量化结果或方案权衡上还可以再扎实一些。"
        next_reply = f"{ack}\n\n**第 {next_idx + 1} 题**：{fallback_next_q}"
    return eval_obj, next_reply


def _build_final_report(row: Any, turns: list[dict[str, Any]], *, use_llm: bool = True) -> dict[str, Any]:
    cand_turns = [t for t in turns if t["role"] == "candidate"]
    evals = [t.get("evaluation") or {} for t in cand_turns if isinstance(t.get("evaluation"), dict)]
    scores = [int(e["score"]) for e in evals if isinstance(e.get("score"), (int, float))]
    avg_score = round(sum(scores) / len(scores)) if scores else 0

    star_rates = {}
    for k in ("situation", "task", "action", "result"):
        hits = sum(1 for e in evals if (e.get("star_check") or {}).get(k))
        star_rates[k] = round((hits / max(len(evals), 1)) * 100)

    all_strengths = dedupe([s for e in evals for s in (e.get("strengths") or [])])[:5]
    all_imps = dedupe([s for e in evals for s in (e.get("improvements") or [])])[:5]
    verdict = (
        "表现稳健，具备较强竞争力"
        if avg_score >= 78
        else "基础匹配，建议重点补齐量化表达与深水区追问准备"
        if avg_score >= 60
        else "准备尚不充分，建议先按 STAR 框架梳理核心项目细节"
    )

    if use_llm and llm.is_configured() and cand_turns:
        prof = normalize_profile(jloads(row["profile_snapshot"], {}))
        transcript = "\n".join(
            f"{'面试官' if t['role'] == 'interviewer' else '候选人'}：{t['content'][:350]}" for t in turns[-12:]
        )
        prompt = (
            f"请对以下模拟面试记录输出最终复盘 JSON（综合得分固定参考均值 {avg_score}）。\n"
            f"问答记录：\n{transcript}\n\n"
            '严格输出 JSON：{"verdict": "一句话结论", "highlights": ["亮点1", "亮点2"], "weak_spots": ["暴露短板1", "暴露短板2"], "action_plan": ["复盘改进建议1", "复盘改进建议2"]}'
        )
        try:
            data = llm.chat_json(
                [
                    {"role": "system", "content": "你是客观犀利的面试复盘导师，只输出合法 JSON。"},
                    {"role": "user", "content": redact_model_text(prompt, prof)},
                ],
                scene="interview_report",
                max_tokens=800,
            )
            if isinstance(data, dict) and data.get("verdict"):
                return {
                    "overall_score": avg_score,
                    "answered_count": len(cand_turns),
                    "star_rates": star_rates,
                    "verdict": str(data.get("verdict") or verdict),
                    "highlights": [str(x) for x in (data.get("highlights") or all_strengths) if x][:5],
                    "weak_spots": [str(x) for x in (data.get("weak_spots") or all_imps) if x][:5],
                    "action_plan": [str(x) for x in (data.get("action_plan") or all_imps) if x][:5],
                    "source": "llm",
                }
        except Exception:  # noqa: BLE001
            pass

    return {
        "overall_score": avg_score,
        "answered_count": len(cand_turns),
        "star_rates": star_rates,
        "verdict": verdict,
        "highlights": all_strengths or ["完成了模拟问答演练"],
        "weak_spots": all_imps or ["部分回答可补充更具体的性能/业务指标"],
        "action_plan": [
            "针对每段核心项目准备 1 个真实故障/瓶颈排查案例，牢记前后对比指标",
            *(all_imps[:3]),
        ],
        "source": "rule",
    }


def answer_turn(session_id: str, content: str, *, use_llm: bool = True) -> dict[str, Any]:
    """提交候选人本轮回答，保存 STAR 点评并返回面试官下一问（满轮自动生成总评报告）。"""
    clean_ans = str(content or "").strip()
    if not clean_ans:
        raise InterviewError("回答内容不能为空")
    clean_ans = clean_ans[:3000]

    with _interview_lock(session_id):
        row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (session_id,))
        if not row:
            raise InterviewError(f"模拟面试会话 {session_id} 不存在")
        if row["status"] == "completed":
            raise InterviewError("本场模拟面试已结束，请开启新一场面试")

        cur_session = _session_row_to_dict(row, with_turns=True)
        turns = cur_session["turns"]
        planned_total = cur_session["planned_total"]
        answered_after = cur_session["answered_count"] + 1
        is_final = answered_after >= planned_total

        eval_obj, next_reply = _evaluate_and_followup(
            row,
            turns,
            clean_ans,
            is_final_turn=is_final,
            use_llm=use_llm,
        )

        ts = now_iso()
        with db.tx():
            cand_turn_id = db.insert(
                "interview_turns",
                {
                    "session_id": session_id,
                    "role": "candidate",
                    "content": clean_ans,
                    "evaluation_json": jdumps(eval_obj),
                    "created_at": ts,
                },
            )
            reply_turn_id = db.insert(
                "interview_turns",
                {
                    "session_id": session_id,
                    "role": "interviewer",
                    "content": next_reply,
                    "evaluation_json": "{}",
                    "created_at": ts,
                },
            )
            patch: dict[str, Any] = {"updated_at": ts}
            if is_final:
                updated_turns = [
                    *turns,
                    {"id": cand_turn_id, "role": "candidate", "content": clean_ans, "evaluation": eval_obj, "created_at": ts},
                    {"id": reply_turn_id, "role": "interviewer", "content": next_reply, "evaluation": {}, "created_at": ts},
                ]
                report = _build_final_report(row, updated_turns, use_llm=use_llm)
                patch["status"] = "completed"
                patch["report_json"] = jdumps(report)
            db.update_by_key("interview_sessions", "id", session_id, patch) if hasattr(db, "update_by_key") else db.execute(
                f"UPDATE interview_sessions SET {', '.join(f'{k} = ?' for k in patch)} WHERE id = ?",
                (*patch.values(), session_id),
            )

        updated = get_interview(session_id)
        return {
            "session": updated,
            "evaluation": eval_obj,
            "interviewer_reply": next_reply,
            "completed": updated["status"] == "completed",
        }


def stream_answer_turn(session_id: str, content: str, *, use_llm: bool = True) -> Iterator[dict[str, Any]]:
    """SSE 流式提交回答：先返回 STAR 诊断卡片事件，再流式输出面试官回应与总结。"""
    result = answer_turn(session_id, content, use_llm=use_llm)
    yield {"event": "evaluation", "evaluation": result["evaluation"]}
    reply_text = result["interviewer_reply"]
    step = 14
    for i in range(0, len(reply_text), step):
        yield {"event": "delta", "content": reply_text[i : i + step]}
    yield {
        "event": "done",
        "interviewer_reply": reply_text,
        "completed": result["completed"],
        "session": result["session"],
    }


def finish_interview(session_id: str, *, use_llm: bool = True) -> dict[str, Any]:
    """手动提前结束模拟面试并生成综合复盘报告。"""
    with _interview_lock(session_id):
        row = db.query_one("SELECT * FROM interview_sessions WHERE id = ?", (session_id,))
        if not row:
            raise InterviewError(f"模拟面试会话 {session_id} 不存在")
        cur = _session_row_to_dict(row, with_turns=True)
        report = _build_final_report(row, cur["turns"], use_llm=use_llm)
        ts = now_iso()
        db.execute(
            "UPDATE interview_sessions SET status = 'completed', report_json = ?, updated_at = ? WHERE id = ?",
            (jdumps(report), ts, session_id),
        )
        return get_interview(session_id)


def archive_to_application(
    session_id: str,
    *,
    application_id: int | None = None,
    append_note: bool = True,
) -> dict[str, Any]:
    """Attach a practice report to an existing application."""
    session = get_interview(session_id)
    target_app_id = application_id or session.get("application_id")
    if not target_app_id:
        raise InterviewError("请先选择一条已有的投递记录。模拟面试报告已保存在面试历史。")
    if session["status"] != "completed" or not session.get("report"):
        session = finish_interview(session_id, use_llm=False)

    report = session.get("report") or {}
    score = report.get("overall_score", 0)
    verdict = report.get("verdict") or ""
    weak = "；".join((report.get("weak_spots") or [])[:3])
    highlights = "；".join((report.get("highlights") or [])[:2])
    msg = (
        f"【AI 模拟面试复盘 · {session['style_label']}】综合得分 {score} 分（{verdict}）。"
        + (f" 优势：{highlights}。" if highlights else "")
        + (f" 待加强：{weak}。" if weak else "")
    )

    ts = now_iso()
    with db.tx():
        try:
            app_row = repository.get_application(int(target_app_id))
        except KeyError as exc:
            raise InterviewError(f"投递记录 {target_app_id} 不存在") from exc
        existing = db.query_one(
            "SELECT id, created_at, message FROM timeline_events WHERE application_id = ? AND kind = 'interview'"
            " AND json_valid(payload) AND json_extract(payload, '$.interview_session_id') = ?",
            (target_app_id, session_id),
        )
        if existing:
            db.execute("UPDATE interview_sessions SET application_id = ?, archived_at = ?, updated_at = ? WHERE id = ?",
                       (target_app_id, existing["created_at"], ts, session_id))
            return {
                "session_id": session_id, "application_id": int(target_app_id), "event_id": existing["id"],
                "archived_at": existing["created_at"], "message": existing["message"],
            }
        ev_id = repository.log_event(
            application_id=int(target_app_id),
            resume_id=session.get("resume_id"),
            version_id=session.get("version_id"),
            kind="interview",
            message=msg,
            payload={"interview_session_id": session_id, "overall_score": score, "style": session["style"]},
        )
        if append_note:
            cur_note = str(app_row.get("note") or "").strip()
            addition = f"[{ts[:10]} 模拟面试 {score}分] {verdict}" + (f" | 待补强：{weak}" if weak else "")
            if addition not in cur_note:
                new_note = f"{cur_note}\n{addition}".strip() if cur_note else addition
                repository.update_application(int(target_app_id), {"note": new_note})
        db.execute(
            "UPDATE interview_sessions SET application_id = ?, archived_at = ?, updated_at = ? WHERE id = ?",
            (int(target_app_id), ts, ts, session_id),
        )

    return {
        "session_id": session_id,
        "application_id": int(target_app_id),
        "event_id": ev_id,
        "archived_at": ts,
        "message": msg,
    }

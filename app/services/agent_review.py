"""AI 智能体分析（独立入口）：上传简历 → AI 点评 → 给建议 → 直接改。

与其它分析入口的区别
--------------------
- `analysis.analyze_resume`：纯规则体检（确定性、快、不用 LLM）
- `ai_analysis.analyze_for_job`：针对某个 JD 出结构化报告（LLM 写文字，分数算出来）
- **本模块**：独立工作台。用户只需要上传一份简历（不必先有岗位），
  AI 以「资深招聘顾问」身份给出整体点评、问题清单与改写方案；
  同时开一个智能体会话，可继续对话、调用工具直接改简历。

设计要点
--------
1. 点评与对话分离：`review()` 给一次性结构化点评；`open_session()` 建可续聊的智能体会话。
2. 全部基于真实简历内容：拒绝编造，每条问题都要能落到具体文字上。
3. 没有 LLM 时给出规则版点评（保证功能可用），并明确标注来源。
"""
from __future__ import annotations

import math
from typing import Any

from .. import analysis, llm
from ..schemas import normalize_profile, profile_stats
from ..utils import now_iso
from . import ai_chat
from .resume_text import fit_resume_text, redact_model_text

# 输入上限：避免超长简历把 token 打爆（裁剪逻辑见 resume_text.fit_resume_text）
MAX_RESUME_CHARS = 3200

REVIEW_SYSTEM = (
    "你是资深技术招聘顾问，有十年以上一线筛选经验。"
    "用户会给你一份完整简历（可能还没绑定具体岗位），请你做一份**整体点评**。\n"
    "要求：\n"
    "1. 只基于简历里真实存在的内容，禁止编造经历或数字。\n"
    "2. 每条结论要能落到具体文字上（引用原文片段）。\n"
    "3. 建议必须可执行：需要改写的地方，直接给出可以粘贴的最终文案。\n"
    "4. 用中文，专业但不啰嗦。"
)

REVIEW_PROMPT = """请点评这份简历，输出 JSON（不要 markdown 代码块）：

{{"score": 0-100 的整数总评分,
 "verdict": "一句话结论",
 "impression": "招聘官第一印象（2-3 句）",
 "strengths": [{{"point": "亮点", "evidence": "简历原文依据"}}],
 "issues": [{{"point": "问题", "severity": "high|medium|low", "why": "为什么是问题", "fix": "怎么改（给出可直接粘贴的文案）"}}],
 "suggestions": [{{"action": "具体动作", "impact": "high|medium|low"}}],
 "match_ready": "这份简历更适合投什么岗位（一句话）"}}

约束：strengths 2-4 条、issues 3-6 条、suggestions 2-4 条。

{extra}

简历内容：
{resume}
"""


class ReviewError(RuntimeError):
    """点评相关的可预期错误。"""


def _fit_resume_text(profile: dict[str, Any], limit: int = MAX_RESUME_CHARS) -> str:
    """按章节优先级裁剪简历文本（实现见 resume_text.fit_resume_text）。"""
    return fit_resume_text(profile, limit)


# ------------------------------------------------------------------ 规则版点评


def _rule_review(profile: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    """没有 LLM 时的兜底点评：完全基于规则诊断，结构与 LLM 版一致。"""
    diag = analysis.analyze_resume(profile)
    stats = profile_stats(profile)
    summary = diag.get("summary") or {}
    quality = float(summary.get("score") or 0)
    quant_rate = float(summary.get("quant_rate") or 0)
    completeness = float(stats.get("completeness") or 0)

    issues: list[dict[str, Any]] = []
    seen_issues: set[str] = set()
    for b in (diag.get("bullets") or [])[:12]:
        if not isinstance(b, dict):
            continue
        for problem in b.get("issues") or []:
            # 同一要点可能同时命中「无量化」「弱动词」等问题，去重后给用户一份清晰清单
            key = f"{str(b.get('text') or '')[:24]}|{problem[:16]}"
            if key in seen_issues:
                continue
            seen_issues.add(key)
            issues.append(
                {
                    "point": f"{str(b.get('text') or '')[:40]}…",
                    "severity": "high" if b.get("severity") == "high" else "medium",
                    "why": problem,
                    "fix": "把它改成「动作 + 方法 + 结果（带数字）」的句式",
                }
            )
    if not issues:
        issues.append(
            {
                "point": "未发现明显硬伤",
                "severity": "low",
                "why": "规则引擎没有检出量化缺失、弱动词或空泛词",
                "fix": "可以针对具体岗位再做措辞微调",
            }
        )

    strengths: list[dict[str, Any]] = []
    if quant_rate >= 60:
        strengths.append({"point": "要点量化充分", "evidence": f"量化率 {quant_rate}%"})
    if completeness >= 80:
        strengths.append({"point": "简历结构完整", "evidence": f"完整度 {completeness}%"})
    if summary.get("bullet_count"):
        strengths.append(
            {"point": "经历描述有实质内容", "evidence": f"共 {summary['bullet_count']} 条要点"}
        )
    if not strengths:
        strengths.append({"point": "已具备可诊断的基础结构", "evidence": "先补充量化结果提升说服力"})

    suggestions: list[dict[str, Any]] = []
    if quant_rate < 60:
        suggestions.append({"action": "给至少一半要点补上量化结果", "impact": "high"})
    if len(issues) >= 3:
        suggestions.append({"action": "优先改写问题最多的前 3 条要点", "impact": "high"})
    if completeness < 80:
        suggestions.append({"action": "补齐证书/教育/技能等板块", "impact": "medium"})
    suggestions.append({"action": "针对目标岗位做一次针对性匹配分析", "impact": "medium"})

    return {
        "source": "rule",
        "score": int(round(quality)),  # noqa: RUF046 - 保证返回整数
        "verdict": "规则引擎评估：" + ("质量不错" if quality >= 70 else "还有明显提升空间"),
        "impression": (
            f"共 {summary.get('bullet_count', 0)} 条要点，量化率 {quant_rate}%，"
            f"完整度 {completeness}%，检出 {len(issues)} 处可改进点。"
        ),
        "strengths": strengths[:4],
        "issues": issues[:6],
        "suggestions": suggestions[:4],
        "match_ready": "未配置大模型，无法给出岗位建议（规则版点评）",
        "warnings": ["未配置 LLM：当前为规则引擎点评，配置后可获得更深入的招聘官视角分析"],
        "resume": meta,
    }


# ------------------------------------------------------------------ LLM 版点评


def _build_extra(focus: str) -> str:
    """把用户提示词包装成 prompt 里的一段（为空则提示按通用标准点评）。"""
    focus = (focus or "").strip()
    if not focus:
        return "候选人没有给额外的关注点，请按通用招聘标准点评。"
    return (
        "候选人特别希望你把注意力放在下面这点上，请在 issues 与 suggestions 中优先回应"
        "（但不要因此忽略其他明显问题）：\n"
        f"「{focus[:300]}」"
    )


def _call_llm(profile: dict[str, Any], meta: dict[str, Any], focus: str = "") -> dict[str, Any]:
    resume_text = _fit_resume_text(profile)
    # 点评要产出 3-6 条「问题+为什么+怎么改」，输出量远大于普通对话。
    # 默认 60s 超时不够（实测正好在 60s 被掐断），这里显式放宽到 180s。
    data = llm.chat_json(
        [
            {"role": "system", "content": REVIEW_SYSTEM},
            {"role": "user", "content": REVIEW_PROMPT.format(resume=resume_text, extra=_build_extra(redact_model_text(focus, profile)))},
        ],
        scene="agent_review",
        # 推理型模型的思考过程也占额度，2000 会被 reasoning 吃光导致正文为空
        max_tokens=6000,
        timeout=180,
    )
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and ("score" in item or "issues" in item):
                data = item
                break
    if not isinstance(data, dict):
        raise llm.LLMError("LLM 返回的不是 JSON 对象")
    out = dict(data)
    out["source"] = "llm"
    out["resume"] = meta
    out.setdefault("warnings", [])
    # 分数兜底：LLM 没给、给 NaN/Inf 或超出 [0, 100] 时规范化或用规则分
    try:
        raw_score = float(out.get("score"))
        if not math.isfinite(raw_score):
            raise ValueError("non-finite score")
        out["score"] = max(0, min(100, int(round(raw_score))))  # noqa: RUF046
    except (TypeError, ValueError):
        out["score"] = int(round(float((analysis.analyze_resume(profile).get("summary") or {}).get("score") or 0)))  # noqa: RUF046
    for list_key in ("strengths", "issues", "suggestions"):
        if not isinstance(out.get(list_key), list):
            out[list_key] = []
    return out


# ------------------------------------------------------------------ 对外接口


def review(
    profile: dict[str, Any],
    *,
    use_llm: bool = True,
    meta: dict[str, Any] | None = None,
    focus: str = "",
) -> dict[str, Any]:
    """对一份简历做整体点评（不依赖岗位）。

    focus：用户给的关注点提示词（如「重点看技术深度」「我是应届生」），
    为空则按通用标准点评。
    """
    prof = normalize_profile(profile)
    meta = meta or {}
    if not use_llm or not llm.is_configured():
        result = _rule_review(prof, meta)
        if focus.strip():
            result["focus"] = focus.strip()[:300]
        return result
    try:
        result = _call_llm(prof, meta, focus)
        if focus.strip():
            result["focus"] = focus.strip()[:300]
        return result
    except llm.LLMError as exc:
        result = _rule_review(prof, meta)
        result["warnings"] = [f"LLM 点评失败，已降级为规则点评：{exc}"]
        if focus.strip():
            result["focus"] = focus.strip()[:300]
        return result


def open_session(
    profile: dict[str, Any],
    *,
    resume_id: int | None,
    version_id: int | None,
    title: str = "",
    jd_text: str = "",
    job_title: str = "",
    job_id: int | None = None,
) -> dict[str, Any]:
    """开一个可续聊的智能体会话（绑定这份简历），用于后续对话改简历。

    resume_id / version_id 必须至少绑定一个，否则会话内没有工具可调
    （ai_chat 只给绑定了简历的会话下发 tool_schemas）。title 仅作展示，
    会话本身以「简历 + JD」为上下文，不落库。
    """
    session = ai_chat.create_session(
        resume_id=resume_id,
        version_id=version_id,
        job_id=job_id,
        job_title=job_title,
        jd_text=jd_text,
        profile=profile,
    )
    return session


def quick_start(
    profile: dict[str, Any],
    *,
    use_llm: bool = True,
    resume_id: int | None = None,
    version_id: int | None = None,
    title: str = "",
    focus: str = "",
) -> dict[str, Any]:
    """一次调用完成：点评 + 开会话。给「上传即分析」用。

    会话沿用点评时选定的 resume_id / version_id，保证点评完右侧
    对话框里的智能体真的能调用工具改这份简历（而不是只能给建议）。
    """
    meta = {
        "resume_id": resume_id,
        "title": title or (profile.get("basics") or {}).get("name") or "未命名简历",
        "reviewed_at": now_iso(),
    }
    result = review(profile, use_llm=use_llm, meta=meta, focus=focus)
    session = open_session(profile, resume_id=resume_id, version_id=version_id, title=title)
    result["session_id"] = session["id"]
    return result

"""AI 简历分析（针对岗位的深度诊断）：LLM 优先 + 规则兜底。

与 analysis.analyze_resume（纯规则诊断）的区别：
这里把「匹配分 + 规则诊断」当基线，交给 LLM 以招聘官视角生成分析报告
（总评 / 优势 / 差距 / 优先行动 / 面试预判）；LLM 不可用时用基线拼出
同结构的规则版报告，保证没配 Key 也能用。

设计原则与 rewrite 服务一致：LLM 是增强项，任何失败都降级并写进 warnings。
"""
from __future__ import annotations

from typing import Any

from .. import analysis, llm
from ..schemas import normalize_profile
from .resume_text import fit_resume_text, redact_model_text

ANALYSIS_SYSTEM = (
    "你是资深技术招聘官，熟悉互联网岗位的简历筛选标准。"
    "你的任务是：针对目标岗位，指出这份简历的真实优势、与岗位的差距、最该先改的几件事，"
    "以及 HR 面试中大概率会追问的问题。"
    "只基于简历与 JD 的实际内容分析，禁止编造候选人没有的经历；每条结论都要能落到具体文字上。"
)

# LLM 单次分析的输入上限（按章节优先级裁剪，见 resume_text.fit_resume_text）
MAX_RESUME_CHARS = 3000
MAX_JD_CHARS = 2500


def analyze_for_job(
    profile: dict[str, Any],
    jd_text: str,
    *,
    use_llm: bool = True,
    job_title: str = "",
) -> dict[str, Any]:
    """针对岗位分析简历，返回统一结构的报告。"""
    prof = normalize_profile(profile)
    jd = (jd_text or "").strip()
    baseline = _rule_report(prof, jd, job_title=job_title)

    if not (use_llm and llm.is_configured()):
        if use_llm and not llm.is_configured():
            baseline["warnings"].append("未配置 LLM，以下为规则引擎分析（配置后可获得更深入的分析）")
        return baseline

    try:
        data = _call_llm(prof, jd, baseline, job_title)
    except llm.LLMError as exc:
        baseline["warnings"].append(f"LLM 分析失败，已降级为规则分析：{exc}")
        return baseline

    merged = _merge(baseline, data)
    merged["source"] = "llm"
    return merged


# ------------------------------------------------------------------ 规则版


def _rule_report(prof: dict[str, Any], jd: str, *, job_title: str = "") -> dict[str, Any]:
    diag = analysis.analyze_resume(prof, jd) if jd else analysis.analyze_resume(prof)
    match = (diag.get("match") or analysis.match_resume_to_jd(prof, jd)) if jd else _empty_match(prof)
    coverage = match.get("coverage") or {}
    quant = match.get("quantification") or {}
    summary_info = diag.get("summary") or {}

    strengths = _rule_strengths(match, coverage, quant, summary_info)
    gaps = _rule_gaps(coverage)
    actions = _rule_actions(diag, summary_info, coverage)
    questions = _rule_questions(diag)

    score = match.get("score", 0.0)
    verdict = match.get("verdict", "")
    cov = coverage.get("coverage")
    skill = coverage.get("skill_coverage")
    summary_parts = []
    if job_title:
        summary_parts.append(f"针对「{job_title}」岗位：")
    summary_parts.append(f"匹配分 {score}（{verdict}）")
    if cov is not None:
        summary_parts.append(f"关键词覆盖 {cov}%")
    if skill is not None:
        summary_parts.append(f"核心技能覆盖 {skill}%")
    if jd:
        summary_parts.append(f"语义相似度 {match.get('similarity', 0)}")
    if summary_info.get("quant_rate") is not None:
        summary_parts.append(
            f"要点量化率 {summary_info['quant_rate']}%（{summary_info.get('quant_count', 0)}/{summary_info.get('bullet_count', 0)} 条）"
        )
    summary = "，".join(summary_parts) + "。"

    return {
        "source": "rule",
        "score": score,
        "verdict": verdict,
        "breakdown": match.get("breakdown") or {},
        "semantic_details": match.get("semantic_details") or {},
        "summary": summary,
        "strengths": strengths,
        "gaps": gaps,
        "priority_actions": actions,
        "interview_questions": questions,
        "warnings": [],
    }


def _empty_match(prof: dict[str, Any]) -> dict[str, Any]:
    """没有 JD 时的退化匹配结果（只保留简历自身诊断，不臆造分数）。"""
    return {
        "score": 0.0,
        "verdict": "未提供岗位 JD",
        "breakdown": {},
        "semantic_details": {},
        "coverage": {},
        "similarity": 0.0,
        "quantification": {},
    }


def _rule_strengths(
    match: dict[str, Any],
    coverage: dict[str, Any],
    quant: dict[str, Any],
    summary_info: dict[str, Any],
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    hits = [h for h in (coverage.get("hit") or []) if isinstance(h, dict)]
    hot = sorted(hits, key=lambda h: -(h.get("weight") or 0))[:4]
    for h in hot:
        out.append({"point": f"覆盖 JD 关键要求「{h.get('term', '')}」", "evidence": f"权 {h.get('weight', 0)}"})
    if summary_info.get("quant_rate", 0) >= 60 and summary_info.get("bullet_count", 0) > 0:
        out.append({"point": "要点量化充分，贡献可信", "evidence": f"量化率 {summary_info['quant_rate']}%"})
    top = (match.get("top_bullets") or [])[:2]
    for b in top:
        if b.get("relevance", 0) > 0:
            out.append({"point": "有与岗位高度相关的经历", "evidence": str(b.get("text") or "")[:80]})
    if not out:
        out.append({"point": "简历结构完整，具备可诊断的基础信息", "evidence": "可先补充量化结果提升说服力"})
    return out[:6]


def _rule_gaps(coverage: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    missing = [m for m in (coverage.get("missing") or []) if isinstance(m, dict)]
    for m in sorted(missing, key=lambda x: -(x.get("weight") or 0))[:5]:
        weight = m.get("weight") or 0
        level = "high" if weight >= 1.4 else ("medium" if weight >= 1.0 else "low")
        out.append(
            {
                "point": f"JD 要求但简历未体现「{m.get('term', '')}」",
                "level": level,
                "suggestion": "若确有相关经历，补进工作要点；若没有，用相近技能的迁移经验说明可胜任",
            }
        )
    if not out:
        out.append({"point": "未发现明显的关键词硬缺口", "level": "low", "suggestion": "保持现状，重点打磨量化表达"})
    return out


def _rule_actions(
    diag: dict[str, Any],
    summary_info: dict[str, Any],
    coverage: dict[str, Any],
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    rate = summary_info.get("quant_rate", 0)
    if summary_info.get("bullet_count", 0) and rate < 60:
        out.append(
            {
                "action": "给至少一半要点补上量化结果（数字 / 比例 / 规模 / 耗时）",
                "why": f"当前量化率 {rate}%，HR 难判断贡献大小",
                "impact": "high",
            }
        )
    weak = [
        b
        for b in (diag.get("bullets") or [])
        if isinstance(b, dict) and b.get("severity") in ("high", "medium")
    ]
    for b in weak[:3]:
        issues = b.get("issues") or []
        if not issues:
            continue
        out.append(
            {
                "action": f"改写要点：{str(b.get('text') or '')[:40]}…",
                "why": "；".join(issues[:2]),
                "impact": "high" if b.get("severity") == "high" else "medium",
            }
        )
    skill = coverage.get("skill_coverage")
    if skill is not None and skill < 60:
        out.append(
            {
                "action": "补充核心技能对应的项目证据",
                "why": f"核心技能覆盖仅 {skill}%，技能栏写了但要点里没有落地证明",
                "impact": "high",
            }
        )
    if not out:
        out.append({"action": "保持当前写法，针对不同 JD 做小幅措辞微调", "why": "简历本身质量已达标", "impact": "low"})
    return out[:5]


def _rule_questions(diag: dict[str, Any]) -> list[str]:
    from .rewrite import rule_followups

    out: list[str] = []
    for b in (diag.get("bullets") or [])[:4]:
        if not isinstance(b, dict):
            continue
        text = str(b.get("text") or "")
        sig = b.get("signals") if isinstance(b.get("signals"), dict) else None
        for q in rule_followups(text, sig)[:2]:
            if q not in out:
                out.append(q)
    return out[:6]


# ------------------------------------------------------------------ LLM 版


def _call_llm(
    prof: dict[str, Any],
    jd: str,
    baseline: dict[str, Any],
    job_title: str,
) -> dict[str, Any]:
    resume_text = fit_resume_text(prof, MAX_RESUME_CHARS)
    user = (
        f"目标岗位：{redact_model_text(job_title, prof) or '（未命名）'}\n"
        f"岗位 JD：\n{redact_model_text(jd, prof)[:MAX_JD_CHARS]}\n\n"
        f"候选简历：\n{resume_text}\n\n"
        f"规则引擎基线：匹配分 {baseline.get('score')}（{baseline.get('verdict')}），"
        f"四维明细 {baseline.get('breakdown')}。\n\n"
        "请输出 JSON（不要 markdown 代码块）：\n"
        '{"summary":"2-3 句总评（中文）",'
        '"strengths":[{"point":"优势点","evidence":"简历中的原文依据"}],'
        '"gaps":[{"point":"与岗位的差距","level":"high|medium|low","suggestion":"怎么补"}],'
        '"priority_actions":[{"action":"最该先做的事","why":"为什么","impact":"high|medium|low"}],'
        '"interview_questions":["HR 大概率追问的问题"]}\n'
        "要求：strengths<=4 条、gaps<=5 条、priority_actions<=4 条、interview_questions<=6 条；"
        "只依据上面的简历与 JD，不编造；每条都要具体、可执行。"
    )
    data = llm.chat_json(
        [{"role": "system", "content": ANALYSIS_SYSTEM}, {"role": "user", "content": user}],
        scene="ai_job_analysis",
        max_tokens=1800,
    )
    # 少数模型会忽略 json_object 约束，直接返回数组或包了一层 {"result": {...}}。
    # 这里做一次形态归一，能救回来就用，实在不行才降级到规则版。
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and any(
                k in item for k in ("summary", "strengths", "gaps", "priority_actions")
            ):
                return item
        raise llm.LLMError("LLM 返回的是数组，不是分析报告对象")
    if isinstance(data, dict) and not any(
        k in data for k in ("summary", "strengths", "gaps", "priority_actions", "interview_questions")
    ):
        for value in data.values():
            if isinstance(value, dict) and any(
                k in value for k in ("summary", "strengths", "gaps", "priority_actions")
            ):
                return value
    if not isinstance(data, dict):
        raise llm.LLMError(f"LLM 返回的不是 JSON 对象（实际是 {type(data).__name__}）")
    return data


def _merge(base: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """LLM 结果覆盖文本类字段；分数 / 四维明细保留规则计算的确定性值。"""
    out = dict(base)
    for key in ("summary", "strengths", "gaps", "priority_actions", "interview_questions"):
        value = data.get(key)
        if key == "summary":
            if isinstance(value, str) and value.strip():
                out[key] = value.strip()
        elif isinstance(value, list) and value:
            out[key] = value
    return out

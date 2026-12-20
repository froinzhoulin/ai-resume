"""打招呼话术 / 内推自荐 / 求职信生成服务（LLM 优先 + 规则模板兜底）。"""
from __future__ import annotations

from typing import Any

from .. import llm
from ..analysis import _bullet_signals, extract_keywords, match_resume_to_jd
from ..schemas import collect_bullets, normalize_profile
from ..utils import dedupe, norm_space
from .resume_text import profile_for_model, redact_model_text

PITCH_STYLES = ("greeting", "referral", "cover_letter")

STYLE_META: dict[str, dict[str, str]] = {
    "greeting": {
        "label": "BOSS / 猎聘首句打招呼",
        "zh_len": "110 到 170 字，单段紧凑，适合招聘软件首句发送",
        "en_len": "70 to 110 words, single punchy paragraph for LinkedIn/recruiter DM",
    },
    "referral": {
        "label": "内推 / 邮件自荐",
        "zh_len": "200 到 280 字，分段清晰，含邮件/私信标题",
        "en_len": "140 to 200 words, concise referral/cold-email pitch with subject line",
    },
    "cover_letter": {
        "label": "正式求职信 (Cover Letter)",
        "zh_len": "320 到 460 字，标准三段式求职信，含主题行",
        "en_len": "220 to 320 words, professional 3-paragraph Cover Letter with subject line",
    },
}

PITCH_SYSTEM = (
    "你是资深招聘顾问与求职文案专家。任务：严格依据候选人真实简历与目标岗位 JD，撰写自然、真诚、高命中率的求职沟通文案。\n"
    "铁律：\n"
    "1. 严禁捏造简历中不存在的公司、学历、技术栈或业务数字；JD 中候选人未具备的要求绝不能声称「精通」。\n"
    "2. 优先引用候选人简历里与 JD 重合的核心技能，以及最有说服力的 1-2 条量化成果。\n"
    "3. 拒绝空洞套话（如「贵司平台广阔」「本人吃苦耐劳、学习能力强」），句句落到具体能力与业务价值。\n"
    "4. 必须严格输出 JSON 对象，不含 Markdown 代码块之外的多余解释。"
)

PITCH_SCHEMA = """{
  "subject": "邮件或自荐标题（greeting 模式可简短写岗位投递意向）",
  "content": "可直接复制发送的正文文案",
  "highlights_used": ["引用的候选人真实亮点1", "引用的候选人真实亮点2"],
  "tips": ["发送或沟通时的简短建议（1-2条）"]
}"""


def _pick_best_bullets(prof: dict[str, Any], jd_keywords: list[str], limit: int = 2) -> list[str]:
    bullets = collect_bullets(prof)
    if not bullets:
        return []
    kw_low = [k.lower() for k in jd_keywords if k]
    scored: list[tuple[float, str]] = []
    for item in bullets:
        text = norm_space(item.get("text") or "")
        if not text:
            continue
        sig = _bullet_signals(text)
        score = 2.5 if sig.get("quantified") else 0.0
        low = text.lower()
        score += sum(1.5 for k in kw_low if k in low)
        if not sig.get("weak_opener"):
            score += 0.4
        scored.append((score, text))
    scored.sort(key=lambda pair: -pair[0])
    return [t for _, t in scored[:limit]]


def _candidate_skills(prof: dict[str, Any], limit: int = 6) -> list[str]:
    out: list[str] = []
    for grp in prof.get("skills") or []:
        for s in grp.get("items") or []:
            if s:
                out.append(str(s).strip())
    for bucket in ("experiences", "projects"):
        for entry in prof.get(bucket) or []:
            for tag in entry.get("tags") or []:
                if tag:
                    out.append(str(tag).strip())
    return dedupe(out)[:limit]


def _rule_pitch(
    prof: dict[str, Any],
    *,
    company: str,
    job_title: str,
    matched_skills: list[str],
    best_bullets: list[str],
    style: str,
    lang: str,
) -> dict[str, Any]:
    basics = prof.get("basics") or {}
    name = basics.get("name") or ("候选人" if lang == "zh" else "Candidate")
    headline = basics.get("headline") or job_title or ("相关方向工程师" if lang == "zh" else "Software Engineer")
    skills = matched_skills[:4] or _candidate_skills(prof, limit=4)
    exps = prof.get("experiences") or []
    latest_org = exps[0].get("company") if exps else ""
    latest_role = (exps[0].get("title") if exps else "") or headline
    target_role = job_title or headline
    target_co = company or ("贵团队" if lang == "zh" else "your team")

    b1 = best_bullets[0].rstrip("。.;；") if best_bullets else ""
    b2 = best_bullets[1].rstrip("。.;；") if len(best_bullets) > 1 else ""
    highlights = [x for x in (b1, b2) if x]

    if lang == "en":
        skill_str = ", ".join(skills) if skills else "core domain engineering"
        org_phrase = f" (most recently as {latest_role} at {latest_org})" if latest_org else f" as a {latest_role}"
        impact_1 = f" In my recent work, I {b1}." if b1 else ""
        impact_2 = f" Additionally, I {b2}." if b2 else ""
        subject = f"Application for {target_role} - {name}"
        if style == "greeting":
            content = (
                f"Hi! I'm {name}, applying for the {target_role} role at {target_co}. "
                f"With hands-on experience{org_phrase} across {skill_str}, my background aligns closely with your requirements."
                f"{impact_1} I'd love to share my resume and discuss how I can contribute to {target_co}!"
            )
        elif style == "referral":
            content = (
                f"Hi,\n\nI noticed {target_co} is hiring for {target_role} and wanted to reach out for a potential referral or review. "
                f"I am {name}, working{org_phrase} with strong experience in {skill_str}.\n\n"
                f"Key highlights:{impact_1}{impact_2}\n\n"
                f"I have attached my tailored resume and would appreciate a quick chat if my background looks like a fit. Thank you!"
            )
        else:
            content = (
                f"Dear Hiring Manager at {target_co},\n\n"
                f"I am writing to express my strong interest in the {target_role} position. "
                f"With my background{org_phrase} and practical expertise in {skill_str}, I am confident in my ability to deliver immediate impact for your team.\n\n"
                f"Throughout my recent experience, I have focused on measurable execution.{impact_1}{impact_2} "
                f"These experiences have equipped me to tackle the technical and business challenges outlined in your job description.\n\n"
                f"Thank you for your time and consideration. I look forward to discussing how my experience can support {target_co}'s goals.\n\n"
                f"Best regards,\n{name}"
            )
        return {
            "subject": subject,
            "content": content.strip(),
            "highlights_used": highlights or skills[:3],
            "tips": ["Replace any Chinese project snippets if sending to an English-only recruiter."],
        }

    # 中文模板
    skill_str = "、".join(skills) if skills else "岗位核心技术栈"
    bg_phrase = f"曾任{latest_org}{latest_role}" if latest_org else f"专注{headline}方向"
    ach_1 = f"过往项目中曾「{b1}」" if b1 else f"在 {skill_str} 方向有扎实的落地经验"
    ach_2 = f"；同时「{b2}」" if b2 else ""
    subject = f"应聘 {target_role} - {name}（{skill_str[:24]}）"

    if style == "greeting":
        co_prefix = f"看到{company}在招" if company else "看到咱们团队在招"
        content = (
            f"您好！{co_prefix}「{target_role}」，非常契合我的经历。我{bg_phrase}，"
            f"熟悉 {skill_str}，{ach_1}。附上我的针对性简历，期待有机会和您进一步沟通！"
        )
    elif style == "referral":
        content = (
            f"您好！\n\n看到{target_co}正在招聘「{target_role}」，冒昧自荐。"
            f"我是{name}，{bg_phrase}，核心技术栈覆盖 {skill_str}。\n\n"
            f"与岗位最相关的实践包括：{ach_1}{ach_2}。\n\n"
            f"已附上匹配该岗位的简历版本，若背景合适非常期待能获得内推或沟通机会，感谢您的时间！"
        )
    else:
        content = (
            f"尊敬的{target_co}招聘负责人：\n\n"
            f"您好！我叫{name}，希望申请贵团队的「{target_role}」职位。"
            f"我{bg_phrase}，长期围绕 {skill_str} 开展研发与交付工作，与贵司岗位需求高度契合。\n\n"
            f"在过往工作与项目实践中，我注重以可量化的业务结果衡量产出：{ach_1}{ach_2}。"
            f"此外，{prof.get('summary') or '我具备良好的跨团队沟通与复杂问题排查能力'}。\n\n"
            f"随信附上我的个人简历，诚挚期待有机会在面试中进一步交流我能为{target_co}带来的价值。感谢审阅！\n\n"
            f"此致\n敬礼\n{name}"
        )
    return {
        "subject": subject,
        "content": content.strip(),
        "highlights_used": highlights or skills[:3],
        "tips": ["发送前可核对首句岗位名称与对方正在招的 HC 完全一致，回复率更高。"],
    }


def generate_pitch(
    profile: dict[str, Any],
    jd_text: str = "",
    *,
    company: str = "",
    job_title: str = "",
    style: str = "greeting",
    lang: str = "zh",
    use_llm: bool = True,
) -> dict[str, Any]:
    """生成针对特定岗位的打招呼话术 / 内推自荐 / 求职信。"""
    prof = normalize_profile(profile)
    style = style if style in PITCH_STYLES else "greeting"
    lang = "en" if lang == "en" else "zh"

    clean_jd = norm_space(jd_text)
    matched_skills: list[str] = []
    jd_keywords: list[str] = []
    match_score: float | None = None
    if clean_jd:
        m = match_resume_to_jd(prof, clean_jd)
        match_score = m.get("score")
        matched_skills = [x["term"] for x in (m.get("coverage", {}).get("hit") or []) if x.get("term")][:6]
        jd_keywords = [x["term"] for x in extract_keywords(clean_jd, limit=15)]

    best_bullets = _pick_best_bullets(prof, matched_skills or jd_keywords, limit=2)
    warnings: list[str] = []

    if use_llm and llm.is_configured():
        meta = STYLE_META[style]
        lang_req = meta["en_len"] if lang == "en" else meta["zh_len"]
        lang_name = "English" if lang == "en" else "中文"
        outbound = profile_for_model(prof)
        resume_brief = {
            "basics": outbound["basics"],
            "summary": outbound["summary"],
            "experiences": outbound["experiences"][:3],
            "projects": outbound["projects"][:3],
            "skills": outbound["skills"][:5],
        }
        prompt = (
            f"请生成「{meta['label']}」，输出语言：{lang_name}，篇幅要求：{lang_req}。\n"
            f"目标公司：{company or '（未指定）'}；目标岗位：{job_title or '（见 JD）'}\n"
            f"已识别与 JD 重合技能：{', '.join(matched_skills) or '（请从简历提取）'}\n"
            f"岗位 JD：\n{clean_jd[:1800] or '（未提供 JD，请基于候选人核心优势撰写通用高水准自荐）'}\n\n"
            f"候选人真实简历 JSON：\n{__import__('json').dumps(resume_brief, ensure_ascii=False)}\n\n"
            f"请严格按此 JSON 结构输出：{PITCH_SCHEMA}"
        )
        try:
            data = llm.chat_json(
                [{"role": "system", "content": PITCH_SYSTEM}, {"role": "user", "content": redact_model_text(prompt, prof)}],
                scene="pitch",
                max_tokens=1200,
            )
            if isinstance(data, dict) and str(data.get("content") or "").strip():
                content = str(data["content"]).strip()
                return {
                    "style": style,
                    "style_label": meta["label"],
                    "lang": lang,
                    "source": "llm",
                    "model": llm.llm_settings().get("model") or "",
                    "subject": str(data.get("subject") or "").strip(),
                    "content": content,
                    "char_count": len(content),
                    "highlights_used": [str(x) for x in (data.get("highlights_used") or []) if x][:5],
                    "tips": [str(x) for x in (data.get("tips") or []) if x][:3],
                    "matched_skills": matched_skills,
                    "match_score": match_score,
                    "warnings": warnings,
                }
            warnings.append("LLM 返回内容为空，已自动切换为规则模板生成。")
        except llm.LLMError as exc:
            warnings.append(f"LLM 生成失败，已回退规则模板：{exc}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"LLM 生成异常，已回退规则模板：{exc}")
    elif use_llm:
        warnings.append("未配置 LLM，当前使用本地规则模板拼装（配置大模型后可生成更自然的定制话术）。")

    fallback = _rule_pitch(
        prof,
        company=company,
        job_title=job_title,
        matched_skills=matched_skills,
        best_bullets=best_bullets,
        style=style,
        lang=lang,
    )
    content = fallback["content"]
    return {
        "style": style,
        "style_label": STYLE_META[style]["label"],
        "lang": lang,
        "source": "rule",
        "model": "",
        "subject": fallback["subject"],
        "content": content,
        "char_count": len(content),
        "highlights_used": fallback["highlights_used"],
        "tips": fallback["tips"],
        "matched_skills": matched_skills,
        "match_score": match_score,
        "warnings": warnings,
    }

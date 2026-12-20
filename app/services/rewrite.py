"""模块 2.9 改写建议 + 2.7 HR 追问：LLM 优先，规则引擎兜底。

规则兜底保证"没有 API Key 也能用"：基于内置词库给出可执行的替换与补数提示，
并在返回体中标明 source=rule，前端会提示"配置 LLM 可获得更自然的改写"。
"""
from __future__ import annotations

from typing import Any

from .. import lexicon, llm
from ..analysis import _bullet_signals, canonical_of, extract_keywords
from ..schemas import collect_bullets, normalize_profile
from ..utils import dedupe, norm_space
from .resume_text import fit_resume_text, redact_model_text

CLICHE_REPLACEMENTS = {
    "负责": "主导 / 独立承担",
    "参与": "承担其中 X 模块，独立交付",
    "协助": "配合团队完成 X，自己产出 Y",
    "跟进": "推动落地并闭环",
    "配合": "与 X 团队协作完成 Y",
    "支持": "支撑 Y 目标，产出 Z",
    "推动": "牵头推进并落地",
    "赋能": "提升团队/业务的 X 指标",
    "闭环": "从需求到上线全流程负责",
    "抓手": "具体做法",
    "对齐": "与 X 明确目标与口径",
    "全链路": "从 A 到 B 的完整流程",
    "底层逻辑": "关键原因",
    "降本增效": "成本下降 X%/效率提升 Y%",
    "优秀的": "（换成事实与数字）",
    "良好的": "（换成事实与数字）",
    "学习能力强": "在 X 周内自学 Y 并输出 Z",
    "抗压能力强": "在 X 时间/资源压力下按期交付 Y",
    "责任心强": "主动承担 X，结果 Y",
}


def _context_for(path: str, profile: dict[str, Any]) -> dict[str, str]:
    parts = (path or "").split(".")
    if len(parts) < 3:
        return {}
    section = parts[0]
    if section not in ("experiences", "projects"):
        return {}
    try:
        idx = int(parts[1])
    except ValueError:
        return {}
    items = profile.get(section) or []
    if not isinstance(items, list) or idx < 0 or idx >= len(items):
        return {}
    entry = items[idx]
    if not isinstance(entry, dict):
        return {}
    return {
        "company": entry.get("company") or "",
        "role": entry.get("title") or entry.get("role") or "",
        "period": entry.get("period") or "",
        "section": "工作经历" if section == "experiences" else "项目经历",
    }


def rule_suggestion(text: str, jd_text: str = "") -> dict[str, Any]:
    """规则改写：不改事实，只补结构与量化占位。"""
    sig = _bullet_signals(text)
    problems: list[str] = []
    hints: list[str] = []

    if sig["weak_opener"]:
        better = next((f"{k} → {v}" for k, v in CLICHE_REPLACEMENTS.items() if k == sig["weak_opener"]), None)
        problems.append(f"开头是弱动词「{sig['weak_opener']}」，无法体现你的独立贡献")
        hints.append(better or "把开头换成强动词：主导 / 搭建 / 重构 / 优化 / 上线")
    if sig["cliche_hits"]:
        words = dedupe([h["word"] for h in sig["cliche_hits"]])
        problems.append("含空泛词：" + "、".join(words[:4]))
        for word in words[:3]:
            if word in CLICHE_REPLACEMENTS:
                hints.append(f"「{word}」→ {CLICHE_REPLACEMENTS[word]}")
    if not sig["quantified"]:
        problems.append("没有任何数字，HR 无法判断成果大小")
        hints.append("补三类数字之一：规模（多少用户/QPS/数据量）、幅度（提升 X%）、效率（耗时从 A 降到 B）")
    if sig["too_short"]:
        problems.append("内容过短，信息量不足")
        hints.append("按 STAR 补一句：背景约束 + 你的动作 + 可验证结果")
    if sig["too_long"]:
        problems.append("过长，一条 bullet 建议不超过 60-80 字")
        hints.append("拆成两条：一条讲做了什么，一条讲带来什么结果")

    keywords = [k["term"] for k in extract_keywords(jd_text, limit=12)] if jd_text.strip() else []
    if keywords:
        low = text.lower()
        matched = [k for k in keywords if canonical_of(k).lower() in low or any(v in low for v in (canonical_of(k), k))]
        if len(matched) < 2:
            hints.append("嵌入 JD 原词：" + "、".join(keywords[:4]) + "（确保是真做过的）")

    improved = _mechanical_rewrite(text, sig)
    return {
        "path": "",
        "original": text,
        "improved": improved,
        "source": "rule",
        "reason": problems or ["结构基本合格，可进一步补充业务背景与结果"],
        "hints": hints,
        "quantified": sig["quantified"],
        "hr_followups": rule_followups(text, sig),
        "confidence": 0.45,
    }


def _mechanical_rewrite(text: str, sig: dict[str, Any]) -> str:
    out = norm_space(text)
    for weak, strong in CLICHE_REPLACEMENTS.items():
        if out.startswith(weak):
            out = strong + out[len(weak):]
            break
    for word in list(lexicon.CLICHES["空洞形容词"]) + list(lexicon.CLICHES["自我评价套话"]):
        out = out.replace(word, "")
    out = norm_space(out)
    # sig 可能来自外部调用者（或缺字段），用 .get 兜底而不是直接下标
    if not sig.get("quantified", False):
        out = out.rstrip("。.;；") + "，【请补量化结果：规模 / 幅度 / 效率】。"
    return out


def rule_followups(text: str, sig: dict[str, Any] | None = None) -> list[str]:
    """2.7 HR 可能追问（规则版）：按 bullet 特征生成。"""
    sig = sig or _bullet_signals(text)
    questions: list[str] = []
    if not sig["quantified"]:
        questions.append("你说「优化了性能」，具体从多少优化到多少？怎么测的？")
    if sig["weak_opener"]:
        questions.append("这条里你的个人贡献是哪一部分？如果没有你，结果会差多少？")
    if re_search_team(text):
        questions.append("「团队完成」里你负责哪块？和上下游怎么分工？")
    if sig["cliche_hits"]:
        questions.append("「" + sig["cliche_hits"][0]["word"] + "」能举个具体例子说明吗？")
    if not questions:
        questions.append("这个结果的业务价值是什么？如果重做一次你会改哪一步？")
    questions.append("为什么用这个方案而不是替代方案？当时的技术/资源约束是什么？")
    return dedupe(questions)[:4]


def re_search_team(text: str) -> bool:
    return any(w in (text or "") for w in ("团队", "我们", "共同", "team", "we "))


# ------------------------------------------------------------------ LLM 路径


REWRITE_SYSTEM = (
    "你是一名有 10 年招聘经验的 HR 与简历教练。要求：只做表达与结构优化，"
    "严禁编造候选人未提供的经历、数字、公司或技术。缺失的关键数字用【补：说明】占位。"
    "输出必须是 JSON，不要任何解释性文字。"
)

REWRITE_SCHEMA_HINT = """{
  "suggestions": [
    {
      "path": "原样返回输入的 path",
      "original": "原句",
      "improved": "改写后的中文/英文 bullet，1-2 行，动词打头，含可验证结果",
      "reason": ["为什么改这一条，最多3条"],
      "hr_followups": ["HR 可能追问的问题，2-3 条"],
      "keywords_embedded": ["嵌入的JD关键词"]
    }
  ]
}"""


def rewrite_bullets(
    profile: dict[str, Any],
    jd_text: str = "",
    *,
    paths: list[str] | None = None,
    lang: str = "zh",
    use_llm: bool = True,
) -> dict[str, Any]:
    prof = normalize_profile(profile)
    all_bullets = collect_bullets(prof)
    targets = [b for b in all_bullets if not paths or b["path"] in set(paths)]
    if not targets:
        targets = all_bullets[:6]
    if not targets:
        return {"source": "rule", "suggestions": [], "error": "简历中没有可改写的要点，请先在经历里添加 bullet。"}

    warnings: list[str] = []
    if use_llm and llm.is_configured():
        try:
            suggestions = _llm_rewrite(prof, targets, jd_text, lang)
            return {"source": "llm", "model": llm.llm_settings().get("model"), "suggestions": suggestions, "warnings": warnings}
        except llm.LLMError as exc:
            warnings.append(f"LLM 改写失败，已降级为规则建议：{exc}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"LLM 改写异常，已降级为规则建议：{exc}")
    elif use_llm:
        warnings.append("未配置 LLM，当前为规则建议（设置页填写 Base URL / Model 后可用大模型改写）。")

    suggestions = []
    for b in targets:
        item = rule_suggestion(b["text"], jd_text)
        item["path"] = b["path"]
        item["context"] = _context_for(b["path"], prof)
        suggestions.append(item)
    return {"source": "rule", "suggestions": suggestions, "warnings": warnings}


def _llm_rewrite(prof: dict[str, Any], targets: list[dict[str, Any]], jd_text: str, lang: str) -> list[dict[str, Any]]:
    bullets_payload = [
        {"path": b["path"], "context": _context_for(b["path"], prof), "text": b["text"]} for b in targets[:12]
    ]
    jd_excerpt = norm_space(jd_text)[:1500]
    user = (
        f"请优化以下简历要点。目标语言：{'中文' if lang == 'zh' else 'English'}。\n"
        f"JD（可能为空）：\n{jd_excerpt or '（无）'}\n\n"
        f"候选人简历要点 JSON：\n{__import__('json').dumps(bullets_payload, ensure_ascii=False, indent=1)}\n\n"
        f"要求：每条都要给 improved；must 保留原事实；缺数字用【补：…】占位；"
        f"如果 JD 有明确要求且候选人经历确实相关，把 JD 原词自然嵌入。\n"
        f"严格按此 JSON 结构返回：{REWRITE_SCHEMA_HINT}"
    )
    data = llm.chat_json(
        [{"role": "system", "content": REWRITE_SYSTEM}, {"role": "user", "content": redact_model_text(user, prof)}],
        scene="rewrite_bullets",
        max_tokens=2200,
    )
    raw_items = data.get("suggestions") if isinstance(data, dict) else data
    if not isinstance(raw_items, list):
        raise llm.LLMError("模型未返回 suggestions 数组")

    by_path = {b["path"]: b for b in targets}
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "")
        original = by_path.get(path, {}).get("text") or str(item.get("original") or "")
        sig = _bullet_signals(original)
        raw_reason = item.get("reason")
        if isinstance(raw_reason, list):
            reasons = [str(r) for r in raw_reason if str(r).strip()]
        elif isinstance(raw_reason, str) and raw_reason.strip():
            reasons = [raw_reason.strip()]
        else:
            reasons = []
        raw_followups = item.get("hr_followups")
        followups = [str(q) for q in raw_followups if str(q).strip()] if isinstance(raw_followups, list) else []
        raw_keywords = item.get("keywords_embedded")
        embedded = [str(k) for k in raw_keywords if str(k).strip()] if isinstance(raw_keywords, list) else []
        out.append(
            {
                "path": path,
                "context": _context_for(path, prof),
                "original": original,
                "improved": norm_space(str(item.get("improved") or original)),
                "reason": reasons or [""],
                "hints": [],
                "quantified": sig["quantified"],
                "hr_followups": followups,
                "keywords_embedded": embedded,
                "source": "llm",
                "confidence": 0.8,
            }
        )
    if not out:
        raise llm.LLMError("模型返回内容为空")
    # 补齐模型漏掉的条目
    covered = {o["path"] for o in out}
    for b in targets:
        if b["path"] not in covered:
            fallback = rule_suggestion(b["text"], jd_text)
            fallback["path"] = b["path"]
            fallback["context"] = _context_for(b["path"], prof)
            out.append(fallback)
    return out


# ------------------------------------------------------------------ 2.7 追问


FOLLOWUP_SYSTEM = (
    "你是一名严格但公正的面试官，擅长从简历表述中发现无法验证的地方。"
    "只输出 JSON，不要解释。"
)


def hr_followups(profile: dict[str, Any], jd_text: str = "", *, use_llm: bool = True, limit: int = 12) -> dict[str, Any]:
    """2.7 针对整份简历生成 HR 可能追问的问题清单。"""
    prof = normalize_profile(profile)
    bullets = collect_bullets(prof)
    warnings: list[str] = []

    if use_llm and llm.is_configured():
        try:
            payload = [
                {"path": b["path"], "entry": b["entry_title"], "text": b["text"]} for b in bullets[:16]
            ]
            import json

            user = (
                "根据以下简历要点，生成面试官最可能追问的问题，按风险从高到低排序。\n"
                f"JD（用于聚焦）：{norm_space(jd_text)[:800] or '（无）'}\n"
                f"要点：{json.dumps(payload, ensure_ascii=False, indent=1)}\n"
                '返回 JSON：{"questions":[{"question":"…","why":"为什么问","path":"对应要点path","severity":"high|medium|low"}]}'
            )
            data = llm.chat_json(
                [{"role": "system", "content": FOLLOWUP_SYSTEM}, {"role": "user", "content": redact_model_text(user, prof)}],
                scene="hr_followups",
                max_tokens=1800,
            )
            items = data.get("questions") if isinstance(data, dict) else data
            questions = [
                {
                    "question": str(q.get("question") or ""),
                    "why": str(q.get("why") or ""),
                    "path": str(q.get("path") or ""),
                    "severity": str(q.get("severity") or "medium"),
                    "source": "llm",
                }
                for q in (items or [])
                if isinstance(q, dict) and str(q.get("question") or "").strip()
            ]
            if questions:
                return {"source": "llm", "questions": questions[:limit], "warnings": warnings}
            warnings.append("LLM 未返回有效问题，已改用规则追问。")
        except llm.LLMError as exc:
            warnings.append(f"LLM 追问生成失败，已降级为规则追问：{exc}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"LLM 追问生成异常，已降级为规则追问：{exc}")
    elif use_llm:
        warnings.append("未配置 LLM，当前为规则追问清单。")

    questions = []
    for b in bullets:
        sig = _bullet_signals(b["text"])
        for q in rule_followups(b["text"], sig):
            questions.append(
                {
                    "question": q,
                    "why": "该要点缺少可验证的量化结果或个人贡献边界",
                    "path": b["path"],
                    "severity": "high" if not sig["quantified"] else "medium",
                    "source": "rule",
                }
            )
    for issue in _structure_questions(prof):
        questions.append(issue)
    # 去重 + 排序
    seen: set[str] = set()
    ordered: list[dict[str, Any]] = []
    for q in sorted(questions, key=lambda x: {"high": 0, "medium": 1, "low": 2}[x["severity"]]):
        if q["question"] in seen:
            continue
        seen.add(q["question"])
        ordered.append(q)
    return {"source": "rule", "questions": ordered[:limit], "warnings": warnings}


def _structure_questions(prof: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not prof["basics"].get("email"):
        out.append({"question": "简历上没有邮箱，投递时你打算怎么让 HR 联系你？", "why": "基础信息缺失", "path": "basics.email", "severity": "low", "source": "rule"})
    for i, exp in enumerate(prof["experiences"]):
        period = exp.get("period") or ""
        if _has_time_gap(period):
            out.append(
                {
                    "question": f"{exp.get('company') or '这段经历'}的时间衔接有空白，这段时间你在做什么？",
                    "why": "时间线存在空档，HR 一定会问",
                    "path": f"experiences.{i}",
                    "severity": "high",
                    "source": "rule",
                }
            )
        if not (exp.get("bullets") or exp.get("summary")):
            out.append(
                {
                    "question": f"你在{exp.get('company') or '这家公司'}具体做了什么？",
                    "why": "该段经历没有可读内容",
                    "path": f"experiences.{i}",
                    "severity": "high",
                    "source": "rule",
                }
            )
    return out


def _has_time_gap(period: str) -> bool:
    """粗略判断时间线是否存在空档（仅用于提示，不阻断）。

    只对文本里出现的**多段区间**（如「2020.01-2020.06、2022.01-至今」）判空档：
    相邻区间首尾间隔超过 12 个月才算。单一连续区间哪怕跨十几年也是连续履历，
    不能拿总跨度当空档（旧逻辑的误报来源）。
    """
    import re as _re

    segments = [s for s in _re.split(r"[、;；|，,]+", period or "") if _re.search(r"(?:19|20)\d{2}", s)]
    if len(segments) < 2:
        return False
    ranges: list[tuple[int, int]] = []
    for seg in segments:
        found = [(int(y), int(m) if m else 1) for y, m in _re.findall(r"((?:19|20)\d{2})(?:\s*[.\-/年]\s*(\d{1,2}))?", seg)]
        if not found:
            continue
        sy, sm = found[0]
        ey, em = found[-1]
        ranges.append((sy * 12 + sm, ey * 12 + em))
    ranges.sort()
    from itertools import pairwise

    for (_, end_prev), (start_next, _) in pairwise(ranges):
        if start_next - end_prev > 12:
            return True
    return False


def rewrite_summary(profile: dict[str, Any], jd_text: str = "", *, use_llm: bool = True) -> dict[str, Any]:
    """个人简介改写（属于 2.9 的一部分）。"""
    prof = normalize_profile(profile)
    text = prof.get("summary") or ""
    keywords = [k["term"] for k in extract_keywords(jd_text, limit=8)] if jd_text.strip() else []
    if use_llm and llm.is_configured():
        try:
            import json

            user = (
                "为候选人写一段 2-3 行的个人简介（中文）。必须基于其真实经历，不得编造。\n"
                f"现有简介：{text or '（空）'}\n"
                f"JD 关键词：{json.dumps(keywords, ensure_ascii=False)}\n"
                f"简历正文节选：\n{fit_resume_text(prof, 1200)}\n"
                '返回 JSON：{"improved":"…","reason":["…"],"hr_followups":["…"]}'
            )
            data = llm.chat_json(
                [{"role": "system", "content": REWRITE_SYSTEM}, {"role": "user", "content": redact_model_text(user, prof)}],
                scene="rewrite_summary",
                max_tokens=800,
            )
            if isinstance(data, dict) and str(data.get("improved") or "").strip():
                raw_reason = data.get("reason")
                raw_followups = data.get("hr_followups")
                return {
                    "source": "llm",
                    "original": text,
                    "improved": norm_space(str(data["improved"])),
                    "reason": [str(r) for r in raw_reason] if isinstance(raw_reason, list) else ([str(raw_reason)] if raw_reason else []),
                    "hr_followups": [str(r) for r in raw_followups] if isinstance(raw_followups, list) else [],
                    "hints": [],
                }
        except Exception as exc:  # noqa: BLE001
            warnings = [f"LLM 简介改写失败，已降级：{exc}"]
        else:
            warnings = []
    else:
        warnings = ["未配置 LLM，以下为规则模板。"]

    base = text or (prof["basics"].get("headline") or "")
    years = _estimate_years(prof)
    skills = [item for g in prof["skills"] for item in (g.get("items") or [])][:5]
    strong = _best_bullet(prof)
    improved = "".join(
        [
            f"{years}经验" if years else "",
            "｜方向：" + (prof["basics"].get("headline") or "（请补充岗位方向）"),
            ("｜核心技能：" + "、".join(skills)) if skills else "",
            ("｜代表成果：" + strong) if strong else "",
        ]
    ).lstrip("｜")
    return {
        "source": "rule",
        "original": base,
        "improved": improved or "（请填写个人简介：几年经验 + 岗位方向 + 核心技能 + 一个最强成果）",
        "reason": ["规则模板：把「年限 + 方向 + 技能 + 成果」压进 2-3 行，HR 3 秒可读。"],
        "hints": ["替换占位内容为你的真实数据", "把 JD 中的岗位名原词写进方向"],
        "hr_followups": [],
        "warnings": warnings,
    }


def _best_bullet(prof: dict[str, Any]) -> str:
    """挑一条“最能打”的要点用于简介：优先量化 + 强动词。"""
    best, best_score = "", -1.0
    for b in collect_bullets(prof):
        sig = _bullet_signals(b["text"])
        score = (2.0 if sig["quantified"] else 0.0) + len(sig["strong_verbs"]) * 0.5 - len(sig["cliche_hits"]) * 0.5
        if 20 <= len(b["text"]) <= 120 and score > best_score:
            best, best_score = b["text"], score
    return best


def _estimate_years(prof: dict[str, Any]) -> str:
    import re as _re

    total = 0
    for exp in prof["experiences"]:
        period = exp.get("period") or ""
        years = [int(y) for y in _re.findall(r"(?:19|20)\d{2}", period)]
        if len(years) >= 2:
            total += max(0, years[-1] - years[0])
        elif len(years) == 1 and ("至今" in period or "present" in period.lower()):
            import datetime

            total += max(0, datetime.date.today().year - years[0])
    if total <= 0:
        return ""
    return f"{total} 年"

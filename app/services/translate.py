"""中英文简历一键互译服务（LLM 地道职场翻译 + 离线双语词典降级兜底）。"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

from .. import llm
from ..schemas import normalize_profile

ZH_TO_EN_TERMS: tuple[tuple[str, str], ...] = (
    ("高级后端开发工程师", "Senior Backend Software Engineer"),
    ("高级后端工程师", "Senior Backend Engineer"),
    ("后端开发工程师", "Backend Software Engineer"),
    ("后端工程师", "Backend Engineer"),
    ("前端开发工程师", "Frontend Software Engineer"),
    ("前端工程师", "Frontend Engineer"),
    ("全栈工程师", "Full-Stack Engineer"),
    ("算法工程师", "Machine Learning Engineer"),
    ("数据工程师", "Data Engineer"),
    ("测试开发工程师", "SDET / QA Engineer"),
    ("运维工程师", "DevOps / SRE Engineer"),
    ("产品经理", "Product Manager"),
    ("架构师", "System Architect"),
    ("计算机科学与技术", "Computer Science and Technology"),
    ("软件工程", "Software Engineering"),
    ("电子信息工程", "Electronic Information Engineering"),
    ("人工智能", "Artificial Intelligence"),
    ("硕士", "Master's Degree"),
    ("本科", "Bachelor's Degree"),
    ("博士", "Ph.D."),
    ("学士", "B.S."),
    ("编程语言", "Programming Languages"),
    ("后端与框架", "Backend & Frameworks"),
    ("数据库与缓存", "Databases & Caching"),
    ("中间件", "Middleware"),
    ("数据库", "Databases"),
    ("云原生与工具", "Cloud Native & DevOps"),
    ("专业技能", "Technical Skills"),
    ("技能", "Skills"),
    ("北京", "Beijing"),
    ("上海", "Shanghai"),
    ("深圳", "Shenzhen"),
    ("杭州", "Hangzhou"),
    ("广州", "Guangzhou"),
    ("成都", "Chengdu"),
    ("武汉", "Wuhan"),
    ("南京", "Nanjing"),
    ("苏州", "Suzhou"),
    ("西安", "Xi'an"),
    ("至今", "Present"),
    ("现在", "Present"),
)

EN_TO_ZH_TERMS: tuple[tuple[str, str], ...] = tuple((en, zh) for zh, en in ZH_TO_EN_TERMS if en != "Present") + (
    ("Present", "至今"),
    ("Current", "至今"),
)

TRANSLATE_SYSTEM_EN = (
    "You are an executive technical resume translator and career coach.\n"
    "Translate the candidate's structured resume JSON into idiomatic, ATS-friendly English.\n"
    "Strict Rules:\n"
    "1. Preserve the EXACT JSON structure and keys (basics, summary, experiences, projects, education, skills, certificates, awards, languages, custom).\n"
    "2. Start experience/project bullets with strong English Action Verbs (e.g., Architected, Engineered, Spearheaded, Optimized, Reduced).\n"
    "3. NEVER invent, alter, or drop any metrics, percentages, latencies, QPS, dates, URLs, emails, or phone numbers.\n"
    "4. Translate '至今' to 'Present'. Output valid JSON only."
)

TRANSLATE_SYSTEM_ZH = (
    "你是资深中英双语猎头顾问与简历专家。\n"
    "请将候选人的结构化英文简历 JSON 翻译为地道、专业的中文互联网/职场简历表达。\n"
    "严格要求：\n"
    "1. 保持完全一致的 JSON 字段层级（basics, summary, experiences, projects, education, skills, certificates, awards, languages, custom）。\n"
    "2. 工作与项目要点使用专业强动词开头（如：主导、重构、搭建、设计、优化），保留 Python/Go/Redis/QPS/P99 等通用技术专有名词不强行硬译。\n"
    "3. 严禁篡改或遗漏任何数字、百分比、日期、链接、邮箱或手机号；'Present' 译为 '至今'。仅输出合法 JSON。"
)


def _replace_glossary(text: str, target_lang: str) -> str:
    if not text:
        return ""
    out = text
    pairs = ZH_TO_EN_TERMS if target_lang == "en" else EN_TO_ZH_TERMS
    for src, dst in pairs:
        if target_lang == "en":
            out = out.replace(src, dst)
        else:
            out = re.sub(re.escape(src), dst, out, flags=re.IGNORECASE)
    return out


def _rule_translate_profile(prof: dict[str, Any], target_lang: str) -> dict[str, Any]:
    """未配置 LLM 时的确定性词典转换（转换常见头衔/城市/学历/技能组/至今，保留原句不丢数据）。"""
    cloned = copy.deepcopy(prof)

    def _walk(val: Any, key_name: str = "") -> Any:
        if key_name in ("photo", "email", "phone", "url", "link"):
            return val
        if isinstance(val, str):
            return _replace_glossary(val, target_lang)
        if isinstance(val, list):
            return [_walk(x) for x in val]
        if isinstance(val, dict):
            return {k: _walk(v, k) for k, v in val.items()}
        return val

    return normalize_profile(_walk(cloned))


def translate_profile(
    profile: dict[str, Any],
    *,
    target_lang: str = "en",
    use_llm: bool = True,
) -> dict[str, Any]:
    """将整份结构化简历互译为目标语言（en / zh），自动保护头像、联系方式与外链。"""
    if target_lang not in ("en", "zh"):
        raise ValueError("target_lang 仅支持 en 或 zh")

    prof = normalize_profile(profile)
    original_photo = prof["basics"].get("photo") or ""
    original_email = prof["basics"].get("email") or ""
    original_phone = prof["basics"].get("phone") or ""
    original_links = copy.deepcopy(prof["basics"].get("links") or [])

    payload_for_llm = copy.deepcopy(prof)
    payload_for_llm["basics"]["photo"] = ""

    warnings: list[str] = []
    if use_llm and llm.is_configured():
        sys_prompt = TRANSLATE_SYSTEM_EN if target_lang == "en" else TRANSLATE_SYSTEM_ZH
        user_prompt = (
            f"Target Language: {'English (en)' if target_lang == 'en' else 'Chinese (zh)'}\n"
            f"Source Resume JSON:\n{json.dumps(payload_for_llm, ensure_ascii=False)}"
        )
        try:
            translated_raw = llm.chat_json(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
                scene="translate_resume",
                max_tokens=3200,
                timeout=120,
            )
            if isinstance(translated_raw, dict) and ("basics" in translated_raw or "experiences" in translated_raw):
                merged = normalize_profile(translated_raw)
                merged["basics"]["photo"] = original_photo
                if original_email and not merged["basics"].get("email"):
                    merged["basics"]["email"] = original_email
                if original_phone and not merged["basics"].get("phone"):
                    merged["basics"]["phone"] = original_phone
                if original_links and not merged["basics"].get("links"):
                    merged["basics"]["links"] = original_links
                return {
                    "profile": merged,
                    "target_lang": target_lang,
                    "recommended_template": "en_min" if target_lang == "en" else "cn_pro",
                    "source": "llm",
                    "model": llm.llm_settings().get("model") or "",
                    "warnings": warnings,
                }
            warnings.append("LLM 返回的翻译结构不完整，已降级为本地术语词典转换。")
        except llm.LLMError as exc:
            warnings.append(f"LLM 翻译调用失败，已降级为本地术语词典转换：{exc}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"LLM 翻译异常，已降级为本地术语词典转换：{exc}")
    elif use_llm:
        warnings.append(
            "当前未配置大模型，仅对职位、城市、学历、技能分类与日期做了双语词典转换；配置 LLM 后可一键完成整篇地道互译。"
        )

    fallback = _rule_translate_profile(prof, target_lang)
    fallback["basics"]["photo"] = original_photo
    return {
        "profile": fallback,
        "target_lang": target_lang,
        "recommended_template": "en_min" if target_lang == "en" else "cn_pro",
        "source": "rule",
        "model": "",
        "warnings": warnings,
    }

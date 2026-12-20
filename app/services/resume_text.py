"""把结构化简历展平成给 LLM 的文本，并按章节优先级裁剪到预算内。

此前三处（ai_analysis / ai_chat / agent_review）各自硬截断
``profile_to_text(profile)[:N]``，超长简历会把排在后面的教育/技能/证书
整块丢掉——AI 没看过就打分，比截断经历更伤可信度。

策略：
- basics / 经历 / 项目是核心，永远优先保留；
- 超出预算时先压缩证书/奖项/语言/自定义章节（每条截到 80 字）；
- 仍不够再从尾部整块丢弃低优先级章节，但保证教育/技能有保底摘要；
- 任何丢弃都会在文本末尾注明，避免模型把「没看到」当成「不存在」。
"""
from __future__ import annotations

import re
from typing import Any

from ..schemas import normalize_profile

PERSONAL_FIELDS = ("name", "email", "phone", "photo", "links", "extra")
MODEL_SAFE_PREFIX = "[[model-safe-v2]]\n"
_REDACTED = "[个人信息已省略]"
_PRIVATE_TEXT = re.compile(
    r"(?<![A-Z0-9._%+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![A-Z0-9.-])"
    r"|(?:https?://|www\.)[^\s<>\[\]{}()\"'，。；、]+"
    r"|(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)"
    r"|(?<!\d)(?:\+1[ .-]?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}"
    r"|(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4})(?!\d)"
    r"|(?<!\d)\d{17}[\dX](?!\d)",
    re.IGNORECASE,
)


def redact_model_text(text: str, profile: dict[str, Any] | None = None) -> str:
    """Remove common contact strings and known profile identifiers from outgoing free text."""
    basics = profile.get("basics") if isinstance(profile, dict) else None
    if not isinstance(basics, dict):
        basics = {}
    photo = str(basics.get("photo") or "")
    if photo and photo in text:
        text = text.replace(photo, _REDACTED)
    values = [str(basics.get(key) or "").strip() for key in ("name", "email", "phone")]
    links = basics.get("links")
    if isinstance(links, list):
        values.extend(str(link.get("url") or "").strip() for link in links if isinstance(link, dict))
    extra = basics.get("extra")
    for value in extra if isinstance(extra, list) else []:
        raw = str(value or "").strip()
        if not raw:
            continue
        values.append(raw)
        if ":" in raw or "：" in raw:
            suffix = re.split(r"[:：]", raw, maxsplit=1)[1].strip()
            values.append(suffix)
    for val in sorted({v for v in values if v}, key=len, reverse=True):
        pattern = re.escape(val)
        if val.isascii() and val.replace(" ", "").isalpha():
            pattern = rf"(?<![A-Za-z]){pattern}(?![A-Za-z])"
        text = re.sub(pattern, _REDACTED, text, flags=re.IGNORECASE)
    return _PRIVATE_TEXT.sub(_REDACTED, text)


def likely_legacy_name(text: str) -> str:
    """Detect the first-line name used by context snapshots created before v2 redaction."""
    for line in str(text or "").splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        if (
            2 <= len(candidate) <= 24
            and not re.search(r"[\d@/:：|]", candidate)
            and not re.search(
                r"工程师|经理|主管|总监|架构|开发|设计|分析|运营|销售|顾问|产品|"
                r"engineer|developer|manager|analyst|designer|consultant|architect|specialist|"
                r"scientist|student|intern|lead|owner|founder|director|officer|head",
                candidate,
                re.IGNORECASE,
            )
            and (
                re.fullmatch(r"[\u3400-\u9fff·]{2,6}", candidate)
                or re.fullmatch(r"[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,3}", candidate)
            )
        ):
            return candidate
        break
    return ""


def redact_legacy_model_text(text: str) -> str:
    """Best-effort redaction for context snapshots created before structured whitelisting."""
    likely_name = likely_legacy_name(text)
    return redact_model_text(text, {"basics": {"name": likely_name}} if likely_name else None)


def profile_for_model(profile: dict[str, Any]) -> dict[str, Any]:
    """Keep professional evidence and omit contact fields from the outbound profile copy."""
    if not isinstance(profile, dict):
        profile = {}
    basics = profile.get("basics")
    source = normalize_profile({**profile, "basics": dict(basics) if isinstance(basics, dict) else {}})

    def sanitize(value: Any) -> Any:
        if isinstance(value, str):
            return redact_model_text(value, source)
        if isinstance(value, list):
            return [sanitize(item) for item in value]
        if isinstance(value, dict):
            return {key: sanitize(item) for key, item in value.items()}
        return value

    outbound = dict(source)
    outbound["basics"] = {key: value for key, value in source["basics"].items() if key not in PERSONAL_FIELDS}
    outbound["projects"] = [{key: value for key, value in project.items() if key != "link"} for project in source["projects"]]
    return sanitize(outbound)


def fit_resume_text(profile: dict[str, Any], limit: int = 3200) -> str:
    prof = profile_for_model(profile)

    def flatten() -> list[list[str]]:
        # 与 schemas.profile_to_text 相同的展平顺序，按章节分组
        b = prof["basics"]
        groups = [
            [x for x in (b.get("headline"), b.get("city")) if x],
            [prof["summary"]] if prof.get("summary") else [],
            [],  # experiences
            [],  # projects
            [],  # education
            [],  # skills
            [str(x) for x in prof["certificates"]],
            [str(x) for x in prof["awards"]],
            [" ".join(x for x in (l.get("name"), l.get("level")) if x) for l in prof["languages"]],
            [],  # custom
        ]
        for exp in prof["experiences"]:
            groups[2].append(" ".join(x for x in (exp.get("company"), exp.get("title"), exp.get("period"), exp.get("location")) if x))
            if exp.get("summary"):
                groups[2].append(exp["summary"])
            groups[2] += exp.get("bullets") or []
        for proj in prof["projects"]:
            groups[3].append(" ".join(x for x in (proj.get("company"), proj.get("role") or proj.get("title"), proj.get("period")) if x))
            if proj.get("summary"):
                groups[3].append(proj["summary"])
            groups[3] += proj.get("bullets") or []
            if proj.get("tags"):
                groups[3].append(" ".join(proj["tags"]))
        for edu in prof["education"]:
            groups[4].append(" ".join(x for x in (edu.get("company"), edu.get("title"), edu.get("degree"), edu.get("period")) if x))
        for grp in prof["skills"]:
            groups[5].append(f"{grp.get('group', '')}: " + ", ".join(grp.get("items") or []))
        for block in prof["custom"]:
            groups[9].append(block.get("heading", ""))
            groups[9] += block.get("items") or []
        return groups

    groups = flatten()
    # 每组一行，组间留一个换行的余量
    overhead = len(groups) + 4
    budget = max(limit - overhead, 200)

    # 第一步：超预算时先压缩低价值章节（每条截到 80 字）
    soft = (6, 7, 8, 9)  # certificates, awards, languages, custom
    total = sum(len(line) for g in groups for line in g)
    if total > budget:
        for gi in soft:
            groups[gi] = [(line[:80] + "…") if len(line) > 80 else line for line in groups[gi]]

    # 第二步：分组为核心（点评必需）与尾部（教育/技能等，永远保底出现）。
    core = (0, 1, 2, 3)  # basics, summary, experiences, projects
    tail = (4, 5, 6, 7, 8, 9)  # education, skills, certificates, awards, languages, custom
    core_text = "\n".join(line for gi in core for line in groups[gi] if line and line.strip())
    tail_lines = [line for gi in tail for line in groups[gi] if line and line.strip()]
    tail_text = "\n".join(tail_lines)

    if len(core_text) + len(tail_text) + 2 <= limit:
        text = core_text + "\n" + tail_text
    elif len(core_text) + 2 <= limit:
        # 核心放得下：尾部按顺序尽量多带（教育/技能排前面，天然优先保留）
        room = limit - len(core_text) - 2
        kept: list[str] = []
        used = 0
        for line in tail_lines:
            if used + len(line) + 1 > room:
                break
            kept.append(line)
            used += len(line) + 1
        text = core_text + "\n" + "\n".join(kept)
        omitted = len(tail_lines) - len(kept)
        if omitted:
            text += f"\n（注：教育/证书等章节过长，仅保留前部内容，省略 {omitted} 条）"
    else:
        # 核心本身超限：尾部仍保底一段摘要，核心硬截断
        digest = "\n".join(tail_lines[:12])[:400]
        core_room = max(limit - len(digest) - 20, 200)
        text = core_text[:core_room].rstrip() + "\n" + digest
        text += "\n（注：经历过长已截断，末尾为教育/技能摘要）"
    if len(text) > limit:
        text = text[:limit]
    return text

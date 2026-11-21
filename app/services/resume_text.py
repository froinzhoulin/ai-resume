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

from typing import Any

from ..schemas import normalize_profile


def fit_resume_text(profile: dict[str, Any], limit: int = 3200) -> str:
    prof = normalize_profile(profile)

    def flatten() -> list[list[str]]:
        # 与 schemas.profile_to_text 相同的展平顺序，按章节分组
        b = prof["basics"]
        groups = [
            [x for x in (b.get("name"), b.get("headline"), b.get("city"), b.get("email"), b.get("phone")) if x],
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

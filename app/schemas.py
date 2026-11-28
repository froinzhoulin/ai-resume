"""简历结构化模型（1.1）：JSON Schema 定义、归一化、纯文本化。

结构同时服务：PDF/DOCX 渲染（1.2/1.4）、匹配打分（2.3/2.4）、全文检索（3.5）。
中英双语通过同一结构下的字段表达，模板负责排版（1.5）。
"""
from __future__ import annotations

import re
from typing import Any

from . import lexicon
from .utils import dedupe, norm_space, truncate

_QUANT_RE = re.compile("|".join(lexicon.QUANT_PATTERNS), re.IGNORECASE)

LANG_CHOICES = ("zh", "en")
TEMPLATES = ("cn_pro", "cn_modern", "cn_compact", "cn_warm", "en_min", "custom")

PHOTO_KEYS = ("photo",)


def empty_profile() -> dict[str, Any]:
    return {
        "basics": {
            "name": "",
            "headline": "",
            "email": "",
            "phone": "",
            "city": "",
            "links": [],
            "photo": "",
            "extra": [],
        },
        "summary": "",
        "experiences": [],
        "projects": [],
        "education": [],
        "certificates": [],
        "skills": [],
        "awards": [],
        "languages": [],
        "custom": [],
    }


def _s(value: Any) -> str:
    return norm_space(str(value)) if value is not None else ""


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str):
            if item.strip():
                out.append(_s(item))
        elif isinstance(item, dict):
            parts = [str(v) for v in item.values() if isinstance(v, (str, int, float))]
            line = _s(" ".join(parts))
            if line:
                out.append(line)
    return dedupe(out)


def _bullets(value: Any) -> list[str]:
    """经历要点：既接受字符串数组，也接受 {text, tags} 形式。"""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str):
            if item.strip():
                out.append(_s(item))
        elif isinstance(item, dict):
            text = _s(item.get("text") or item.get("content") or "")
            if text:
                out.append(text)
    return out


def _period(item: dict[str, Any]) -> str:
    start = _s(item.get("start"))
    end = _s(item.get("end")) or ("至今" if item.get("current") else "")
    if start and end:
        return f"{start} - {end}"
    return start or end or _s(item.get("period"))


def normalize_profile(raw: Any) -> dict[str, Any]:
    """把任意输入收敛为标准结构；缺字段补空，绝不抛异常。"""
    if isinstance(raw, str):
        import json

        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}

    out = empty_profile()
    basics_in = raw.get("basics") if isinstance(raw.get("basics"), dict) else {}
    # 兼容扁平写法：顶层直接给 name/email/phone
    for key in ("name", "headline", "email", "phone", "city", "photo", "title"):
        if not basics_in.get(key) and raw.get(key):
            basics_in[key] = raw[key]
    basics = out["basics"]
    basics["name"] = _s(basics_in.get("name"))
    basics["headline"] = _s(basics_in.get("headline") or basics_in.get("title"))
    basics["email"] = _s(basics_in.get("email"))
    basics["phone"] = _s(basics_in.get("phone"))
    basics["city"] = _s(basics_in.get("city") or basics_in.get("location"))
    basics["photo"] = _s(basics_in.get("photo"))
    links = basics_in.get("links")
    if isinstance(links, list):
        basics["links"] = [
            {"label": _s(l.get("label") or l.get("name")), "url": _s(l.get("url"))}
            if isinstance(l, dict)
            else {"label": "", "url": _s(l)}
            for l in links
            if (isinstance(l, dict) and (l.get("url") or l.get("label"))) or (isinstance(l, str) and l.strip())
        ]
    elif isinstance(links, str) and links.strip():
        basics["links"] = [{"label": "", "url": _s(u)} for u in links.replace("，", ",").split(",") if u.strip()]
    basics["extra"] = _str_list(basics_in.get("extra"))

    out["summary"] = _s(raw.get("summary"))

    for key, kind in (("experiences", "work"), ("projects", "project"), ("education", "edu")):
        items = raw.get(key)
        if not isinstance(items, list):
            continue
        norm_items = []
        for it in items:
            if not isinstance(it, dict):
                continue
            base = {
                "company": _s(it.get("company") or it.get("org") or it.get("school")),
                "title": _s(it.get("title") or it.get("role") or it.get("major")),
                "location": _s(it.get("location") or it.get("city")),
                "start": _s(it.get("start")),
                "end": _s(it.get("end")),
                "current": bool(it.get("current")),
                "period": _s(it.get("period")),
                "summary": _s(it.get("summary") or it.get("desc")),
                "bullets": _bullets(it.get("bullets") or it.get("highlights") or it.get("points")),
                "tags": _str_list(it.get("tags") or it.get("tech") or it.get("stack")),
            }
            base["period"] = _period(base)
            if kind == "edu":
                base["degree"] = _s(it.get("degree"))
                base["gpa"] = _s(it.get("gpa"))
                base["courses"] = _str_list(it.get("courses"))
            if kind == "project":
                base["role"] = _s(it.get("role") or it.get("title"))
                base["link"] = _s(it.get("link") or it.get("url"))
            if any(v for v in base.values() if v not in ("", [], False, None)):
                norm_items.append(base)
        out[key] = norm_items

    certs = raw.get("certificates")
    if isinstance(certs, list):
        out["certificates"] = _str_list(certs)
    out["skills"] = _normalize_skills(raw.get("skills"))
    out["awards"] = _str_list(raw.get("awards"))
    out["languages"] = _normalize_languages(raw.get("languages"))
    custom = raw.get("custom")
    if isinstance(custom, list):
        out["custom"] = [
            {"heading": _s(c.get("heading")), "items": _str_list(c.get("items"))}
            for c in custom
            if isinstance(c, dict) and _s(c.get("heading"))
        ]
    return out


def _normalize_skills(value: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(value, dict):
        for group, items in value.items():
            names = _str_list(items if isinstance(items, list) else [items])
            if names:
                out.append({"group": _s(group) or "技能", "items": names})
        return out
    if isinstance(value, list):
        plain: list[str] = []
        for item in value:
            if isinstance(item, dict):
                group = _s(item.get("group") or item.get("category") or item.get("name"))
                names = _str_list(item.get("items") or item.get("skills") or item.get("list"))
                if names:
                    out.append({"group": group or "技能", "items": names})
                elif group:
                    plain.append(group)
            elif isinstance(item, str) and item.strip():
                # 支持 "语言：Python / Go" 这类写法
                for sep in ("：", ":"):
                    if sep in item:
                        group, rest = item.split(sep, 1)
                        names = [p.strip() for p in rest.replace("、", ",").replace("/", ",").split(",") if p.strip()]
                        if names:
                            out.append({"group": _s(group), "items": names})
                        break
                else:
                    plain.append(_s(item))
        if plain:
            out.insert(0, {"group": "技能", "items": dedupe(plain)})
    elif isinstance(value, str) and value.strip():
        out.append({"group": "技能", "items": [value.strip()]})
    return out


def _normalize_languages(value: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                name = _s(item.get("name") or item.get("language"))
                if name:
                    out.append({"name": name, "level": _s(item.get("level"))})
            elif isinstance(item, str) and item.strip():
                out.append({"name": _s(item), "level": ""})
    elif isinstance(value, str) and value.strip():
        out.append({"name": value.strip(), "level": ""})
    return out


# ------------------------------------------------------------------ 文本视图


def profile_to_text(profile: dict[str, Any]) -> str:
    """展平为纯文本，供匹配/检测/检索使用。"""
    p = normalize_profile(profile)
    lines: list[str] = []
    b = p["basics"]
    lines += [b.get("name", ""), b.get("headline", ""), b.get("city", ""), b.get("email", ""), b.get("phone", "")]
    if p.get("summary"):
        lines.append(p["summary"])
    for exp in p["experiences"]:
        lines.append(" ".join(x for x in (exp.get("company"), exp.get("title"), exp.get("period"), exp.get("location")) if x))
        if exp.get("summary"):
            lines.append(exp["summary"])
        lines += exp.get("bullets") or []
    for proj in p["projects"]:
        lines.append(" ".join(x for x in (proj.get("company"), proj.get("role") or proj.get("title"), proj.get("period")) if x))
        if proj.get("summary"):
            lines.append(proj["summary"])
        lines += proj.get("bullets") or []
        if proj.get("tags"):
            lines.append(" ".join(proj["tags"]))
    for edu in p["education"]:
        lines.append(" ".join(x for x in (edu.get("company"), edu.get("title"), edu.get("degree"), edu.get("period")) if x))
    for grp in p["skills"]:
        lines.append(f"{grp.get('group', '')}: " + ", ".join(grp.get("items") or []))
    lines += p["certificates"]
    lines += p["awards"]
    for lang in p["languages"]:
        lines.append(" ".join(x for x in (lang.get("name"), lang.get("level")) if x))
    for block in p["custom"]:
        lines.append(block.get("heading", ""))
        lines += block.get("items") or []
    return "\n".join(x for x in lines if x and x.strip())


def collect_bullets(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """带定位信息的要点列表，供 1.3 裁剪与 2.x 诊断使用。"""
    p = normalize_profile(profile)
    items: list[dict[str, Any]] = []
    for section in ("experiences", "projects"):
        for idx, entry in enumerate(p[section]):
            for bi, text in enumerate(entry.get("bullets") or []):
                items.append(
                    {
                        "path": f"{section}.{idx}.bullets.{bi}",
                        "section": section,
                        "entry_index": idx,
                        "bullet_index": bi,
                        "entry_title": entry.get("company") or "",
                        "role": entry.get("title") or entry.get("role") or "",
                        "text": text,
                        "chars": len(text),
                    }
                )
    return items


def profile_stats(profile: dict[str, Any]) -> dict[str, Any]:
    p = normalize_profile(profile)
    bullets = collect_bullets(p)
    filled = sum(
        1
        for v in (
            p["basics"].get("name"),
            p["basics"].get("email"),
            p["basics"].get("phone"),
            p["summary"],
            p["experiences"],
            p["projects"],
            p["education"],
            p["skills"],
        )
        if v
    )
    quantified_bullets = sum(1 for b in bullets if _QUANT_RE.search(b["text"] or ""))
    quantified_rate = round(quantified_bullets / len(bullets) * 100, 1) if bullets else 0.0
    return {
        "completeness": round(filled / 8 * 100, 1),
        "experience_count": len(p["experiences"]),
        "project_count": len(p["projects"]),
        "education_count": len(p["education"]),
        "skill_count": sum(len(g.get("items") or []) for g in p["skills"]),
        "bullet_count": len(bullets),
        "quantified_bullets": quantified_bullets,
        "quantified_rate": quantified_rate,
        "char_count": len(profile_to_text(p)),
        "preview": truncate(profile_to_text(p), 120),
    }

"""模块 2 分析引擎 + 模块 4.3 匹配打分 + 模块 1.3 JD 裁剪。

全部为离线可用的确定性算法（2.3 关键词覆盖率、2.4 语义相似度、2.5 量化检测、
2.6 空泛词/AI 腔诊断、2.8 ATS 启发式、4.3 排序）。2.7/2.9 的 LLM 部分在
rewrite 服务中调用，本模块提供规则兜底与统一数据结构。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from . import lexicon
from .schemas import collect_bullets, normalize_profile, profile_to_text
from .utils import clamp, dedupe, fullwidth_to_half, norm_space

ASCII_RE = re.compile(r"[a-z][a-z0-9+#._/-]{1,29}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?86[-\s]?)?1[3-9]\d{9}|\d{3,4}[-\s]?\d{7,8}")

STOPWORDS = {
    "the", "and", "for", "with", "you", "your", "our", "are", "will", "have", "has", "that", "this",
    "from", "they", "their", "able", "about", "into", "over", "more", "than", "other", "such", "using",
    "use", "used", "work", "working", "team", "teams", "good", "well", "must", "should", "can", "nice",
    "plus", "strong", "solid", "years", "year", "experience", "experienced", "familiar", "knowledge",
    "requirements", "requirement", "responsibilities", "responsibility", "job", "description", "company",
    "candidate", "candidates", "preferred", "required", "skill", "skills", "ability", "least", "etc",
    "and/or", "well-known", "related", "based", "including", "include", "new", "all", "any", "not",
    "title", "level", "senior", "junior", "middle", "full", "time", "remote", "hybrid", "salary",
    "www", "http", "https", "com", "cn", "html", "pdf", "resume", "cv", "apply", "applying", "please",
    "we", "us", "it", "is", "be", "to", "of", "in", "on", "at", "as", "or", "an", "a", "by", "if",
}

BUILTIN_STOP_ZH = {
    "要求", "岗位", "职责", "任职", "我们", "公司", "工作", "经验", "优先", "熟悉", "熟练", "掌握", "具备",
    "负责", "能力", "相关", "以上", "本科", "硕士", "学历", "专业", "团队", "良好", "优秀", "沟通", "能够",
    "以及", "并且", "具有", "了解", "使用", "进行", "完成", "参与", "协助", "支持", "根据", "通过", "实现",
    "福利", "薪资", "待遇", "地点", "城市", "周末", "双休", "五险一金", "年终奖", "招聘", "面试", "入职",
    "加分", "考虑", "欢迎", "简历", "投递", "联系", "方式", "地址", "说明", "其他", "如下", "以下",
}


# ------------------------------------------------------------------ 同义词索引


def _build_syn_index() -> tuple[dict[str, str], dict[str, list[str]]]:
    variant_to_canonical: dict[str, str] = {}
    canonical_variants: dict[str, list[str]] = {}
    for canonical, variants in lexicon.SKILL_SYNONYMS.items():
        all_variants = dedupe([canonical.lower(), *[v.lower() for v in variants]])
        canonical_variants[canonical] = all_variants
        for variant in all_variants:
            variant_to_canonical[variant] = canonical
    return variant_to_canonical, canonical_variants


_VARIANT_TO_CANONICAL, _CANONICAL_VARIANTS = _build_syn_index()
_VARIANTS_BY_LENGTH = sorted(_VARIANT_TO_CANONICAL, key=len, reverse=True)


def canonical_of(term: str) -> str:
    low = fullwidth_to_half(term or "").strip().lower()
    if low in _VARIANT_TO_CANONICAL:
        return _VARIANT_TO_CANONICAL[low]
    # 子串包含判断（如 "熟悉react框架" 命中 react）
    for variant in _VARIANTS_BY_LENGTH:
        if len(variant) >= 4 and variant in low:
            return _VARIANT_TO_CANONICAL[variant]
    return term.strip()


def _term_in_text(term: str, low_text: str) -> bool:
    """判定术语是否出现在文本中：英文按词边界，中文按子串。"""
    t = term.lower()
    if not t:
        return False
    if re.search(r"[a-z]", t) and not re.search(r"[\u4e00-\u9fff]", t):
        pattern = r"(?<![a-z0-9])" + re.escape(t).replace(r"\ ", r"[\s\-]?") + r"(?![a-z0-9])"
        return re.search(pattern, low_text) is not None
    return t in low_text


# ------------------------------------------------------------------ 分词 / 相似度


def tokenize(text: str) -> list[str]:
    """混合分词：英文/数字成词，中文按 bigram（无第三方分词器的最优近似）。"""
    text = fullwidth_to_half(text or "").lower()
    out: list[str] = []
    for m in re.finditer(r"[a-z][a-z0-9+#._/-]*|\d+(?:\.\d+)?%?", text):
        tok = m.group(0)
        if len(tok) > 1 and tok not in STOPWORDS:
            out.append(tok)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            if run not in BUILTIN_STOP_ZH:
                out.append(run)
            continue
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg in BUILTIN_STOP_ZH:
                continue
            out.append(bg)
    return out


def _tfidf_vectors(doc_a: str, doc_b: str) -> tuple[dict[str, float], dict[str, float]]:
    ta, tb = Counter(tokenize(doc_a)), Counter(tokenize(doc_b))
    vocab = set(ta) | set(tb)
    n = 2
    vec_a: dict[str, float] = {}
    vec_b: dict[str, float] = {}
    for tok in vocab:
        df = (1 if tok in ta else 0) + (1 if tok in tb else 0)
        idf = math.log((n + 1) / (df + 0.5)) + 1
        if ta.get(tok):
            vec_a[tok] = (1 + math.log(ta[tok])) * idf
        if tb.get(tok):
            vec_b[tok] = (1 + math.log(tb[tok])) * idf
    return vec_a, vec_b


def cosine(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a) & set(vec_b)
    dot = sum(vec_a[t] * vec_b[t] for t in common)
    na = math.sqrt(sum(v * v for v in vec_a.values()))
    nb = math.sqrt(sum(v * v for v in vec_b.values()))
    if not na or not nb:
        return 0.0
    return dot / (na * nb)


def cosine_vector(v1: list[float], v2: list[float]) -> float:
    """计算稠密向量余弦；无效值和维度不一致由调用方显式处理。"""
    from . import llm

    return llm.cosine_embedding(v1, v2)


def semantic_similarity(resume_text: str, jd_text: str) -> float:
    """2.4 语义相似度：可选 Embedding，失败回退到本地 TF-IDF + 技能命中。"""
    return semantic_similarity_details(resume_text, jd_text)[0]


def semantic_similarity_details(
    resume_text: str, jd_text: str, *, profile: dict[str, Any] | None = None
) -> tuple[float, dict[str, Any]]:
    from .services.semantic import semantic_similarity_details as calculate

    return calculate(resume_text, jd_text, profile=profile)


# ------------------------------------------------------------------ 关键词提取


def extract_terms(text: str, limit: int = 40) -> list[str]:
    """从 JD/简历提取候选术语：已知技能优先，其次高频 ASCII 词。"""
    low = fullwidth_to_half(text or "").lower()
    found: list[str] = []
    for variant in _VARIANTS_BY_LENGTH:
        if len(variant) >= 2 and _term_in_text(variant, low):
            found.append(_VARIANT_TO_CANONICAL[variant])
    found = dedupe(found)

    ascii_counter: Counter[str] = Counter()
    for m in ASCII_RE.finditer(low):
        tok = m.group(0).strip("._/-")
        if len(tok) < 3 or tok in STOPWORDS or tok.isdigit():
            continue
        if any(tok in v or v in tok for v in _VARIANT_TO_CANONICAL if len(v) > 3):
            continue
        ascii_counter[tok] += 1
    extra = [tok for tok, cnt in ascii_counter.most_common(limit) if cnt >= 1]
    result = dedupe(found + extra)
    return result[:limit]


def extract_keywords(jd_text: str, limit: int = 24) -> list[dict[str, Any]]:
    """JD 关键词（含权重）：技能类权重高，普通词按频次加权。"""
    low = fullwidth_to_half(jd_text or "").lower()
    weights: dict[str, float] = {}
    kinds: dict[str, str] = {}

    for variant in _VARIANTS_BY_LENGTH:
        if len(variant) < 2 or not _term_in_text(variant, low):
            continue
        canonical = _VARIANT_TO_CANONICAL[variant]
        occurrences = low.count(variant)
        weights[canonical] = max(weights.get(canonical, 0.0), 1.0 + min(occurrences, 4) * 0.25)
        kinds.setdefault(canonical, "skill")

    for m in ASCII_RE.finditer(low):
        tok = m.group(0).strip("._/-")
        if len(tok) < 3 or tok in STOPWORDS or tok.isdigit():
            continue
        if any(tok == v or (len(v) > 3 and v in tok) for v in _VARIANT_TO_CANONICAL):
            continue
        weights[tok] = max(weights.get(tok, 0.0), 0.6 + min(low.count(tok), 4) * 0.15)
        kinds.setdefault(tok, "term")

    items = [
        {"term": term, "weight": round(w, 2), "kind": kinds.get(term, "term")}
        for term, w in weights.items()
    ]
    items.sort(key=lambda x: (-x["weight"], x["term"]))
    # 保留足够的技能词，避免被高频普通词挤掉
    skills = [i for i in items if i["kind"] == "skill"]
    terms = [i for i in items if i["kind"] != "skill"]
    keep = dedupe([i["term"] for i in (skills[: max(12, limit * 2 // 3)] + terms)])
    ordered = [i for i in items if i["term"] in keep]
    return ordered[: max(limit, min(len(skills), 20))]


def keyword_coverage(resume_text: str, jd_text: str, limit: int = 26, precomputed: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """2.3 关键词覆盖率检测。precomputed 可传入已提取的 JD 关键词（match 里复用），避免重复计算。"""
    keywords = precomputed if precomputed is not None else extract_keywords(jd_text, limit=limit)
    low_resume = fullwidth_to_half(resume_text or "").lower()
    hit: list[dict[str, Any]] = []
    miss: list[dict[str, Any]] = []
    for kw in keywords:
        variants = _CANONICAL_VARIANTS.get(kw["term"], [kw["term"]])
        matched_variant = next((v for v in variants if _term_in_text(v, low_resume)), None)
        record = {**kw, "matched_as": matched_variant or ""}
        (hit if matched_variant else miss).append(record)

    total_weight = sum(k["weight"] for k in keywords) or 1.0
    hit_weight = sum(k["weight"] for k in hit)
    skill_total = [k for k in keywords if k["kind"] == "skill"]
    skill_hit = [k for k in hit if k["kind"] == "skill"]
    return {
        "coverage": round(hit_weight / total_weight * 100, 1),
        "hit_count": len(hit),
        "total_count": len(keywords),
        "skill_total": len(skill_total),
        "skill_coverage": round(len(skill_hit) / len(skill_total) * 100, 1) if skill_total else 0.0,
        "hit": [{"term": k["term"], "matched_as": k["matched_as"], "weight": k["weight"]} for k in hit],
        "missing": [
            {"term": k["term"], "weight": k["weight"], "kind": k["kind"]} for k in sorted(miss, key=lambda x: -x["weight"])
        ],
        "suggestion": _coverage_suggestion(miss, len(keywords)),
    }


def _coverage_suggestion(missing: list[dict[str, Any]], total: int) -> str:
    if not missing:
        return "JD 关键词已全部覆盖，注意不要堆砌无关词。"
    top = "、".join(k["term"] for k in missing[:6])
    if total and len(missing) / total > 0.6:
        return f"覆盖率偏低：JD 强调的 {top} 等在简历中找不到对应证据，建议补充真实经历或调整投递方向。"
    return f"还缺 {top} 等关键词，若确有相关经验，建议在 bullet 里用原词表达以便 ATS 命中。"


# ------------------------------------------------------------------ 体验诊断


def _bullet_signals(text: str) -> dict[str, Any]:
    numbered = bool(re.search("|".join(lexicon.QUANT_PATTERNS), text or "", re.IGNORECASE))
    cliche_hits: list[dict[str, str]] = []
    for category, words in lexicon.CLICHES.items():
        for word in words:
            if word.lower() in (text or "").lower():
                cliche_hits.append({"category": category, "word": word})
    weak = next((w for w in lexicon.WEAK_OPENERS if (text or "").lower().strip().startswith(w)), "")
    strong = [v for v in lexicon.STRONG_VERBS["zh"] if v in (text or "")]
    strong += [v for v in lexicon.STRONG_VERBS["en"] if v in (text or "").lower()]
    chars = len(norm_space(text))
    return {
        "quantified": numbered,
        "cliche_hits": cliche_hits,
        "weak_opener": weak,
        "strong_verbs": dedupe(strong)[:5],
        "chars": chars,
        "too_short": chars < 18,
        "too_long": chars > 160,
    }


def analyze_resume(profile: dict[str, Any], jd_text: str = "") -> dict[str, Any]:
    """2.5/2.6/2.8 + 结构体检，返回统一诊断结构。"""
    p = normalize_profile(profile)
    resume_text = profile_to_text(p)
    bullets = collect_bullets(p)

    bullet_reports: list[dict[str, Any]] = []
    for b in bullets:
        sig = _bullet_signals(b["text"])
        issues: list[str] = []
        if not sig["quantified"]:
            issues.append("无量化结果：缺少数字/比例/规模，HR 无法判断贡献大小")
        if sig["weak_opener"]:
            issues.append(f"以弱动词「{sig['weak_opener']}」开头，看不出你独立决策了什么")
        if sig["cliche_hits"]:
            issues.append("含空泛词：" + "、".join(h["word"] for h in sig["cliche_hits"][:4]))
        if sig["too_short"]:
            issues.append("内容过短，信息量不足")
        if sig["too_long"]:
            issues.append("单条超过 160 字，HR 平均只扫 6 秒，建议拆分或压缩")
        bullet_reports.append(
            {
                **b,
                **sig,
                "issues": issues,
                "severity": "high" if len(issues) >= 2 else ("medium" if issues else "ok"),
            }
        )

    quant_count = sum(1 for b in bullet_reports if b["quantified"])
    quant_rate = round(quant_count / len(bullet_reports) * 100, 1) if bullet_reports else 0.0
    cliche_counter: Counter[str] = Counter()
    cliche_detail: list[dict[str, Any]] = []
    for b in bullet_reports:
        for hit in b["cliche_hits"]:
            cliche_counter[hit["word"]] += 1
            cliche_detail.append({"path": b["path"], "word": hit["word"], "category": hit["category"], "text": b["text"]})
    for category, words in lexicon.CLICHES.items():
        for word in words:
            if word in (p.get("summary") or ""):
                cliche_counter[word] += 1
                cliche_detail.append({"path": "summary", "word": word, "category": category, "text": p["summary"]})

    weak_bullets = [b for b in bullet_reports if b["weak_opener"]]
    structure_issues = _structure_issues(p)
    ats = ats_check_text(resume_text, p)

    score = _quality_score(quant_rate, len(cliche_detail), len(weak_bullets), len(bullet_reports), structure_issues, ats)

    result: dict[str, Any] = {
        "summary": {
            "score": score,
            "quant_rate": quant_rate,
            "quant_count": quant_count,
            "bullet_count": len(bullet_reports),
            "cliche_count": len(cliche_detail),
            "weak_bullet_count": len(weak_bullets),
            "char_count": len(resume_text),
        },
        "quantification": {
            "rate": quant_rate,
            "quantified": [{"path": b["path"], "text": b["text"]} for b in bullet_reports if b["quantified"]],
            "unquantified": [
                {"path": b["path"], "text": b["text"], "hint": "补规模/幅度/效率：服务多少用户？提升多少 %？节省多少成本？"}
                for b in bullet_reports
                if not b["quantified"]
            ],
        },
        "cliches": {
            "count": len(cliche_detail),
            "top": [{"word": w, "count": c} for w, c in cliche_counter.most_common(12)],
            "details": cliche_detail[:40],
        },
        "bullets": bullet_reports,
        "structure_issues": structure_issues,
        "ats": ats,
    }
    if jd_text.strip():
        result["match"] = match_resume_to_jd(p, jd_text)
    return result


def _structure_issues(p: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    basics = p["basics"]
    if not basics.get("email"):
        issues.append({"level": "high", "field": "basics.email", "message": "缺少邮箱，投递系统无法自动归档"})
    if not basics.get("phone"):
        issues.append({"level": "medium", "field": "basics.phone", "message": "缺少手机号"})
    if not basics.get("headline"):
        issues.append({"level": "low", "field": "basics.headline", "message": "建议补充一句话定位（如「5 年后端 · 高并发」）"})
    if not p["summary"]:
        issues.append({"level": "medium", "field": "summary", "message": "缺少个人简介，建议 2-3 行写清方向 + 最强成果"})
    elif len(p["summary"]) > 400:
        issues.append({"level": "low", "field": "summary", "message": "简介过长（>400 字），HR 不会读完"})
    if not p["experiences"]:
        issues.append({"level": "high", "field": "experiences", "message": "没有工作/实习经历"})
    for i, exp in enumerate(p["experiences"]):
        if not exp.get("period"):
            issues.append({"level": "medium", "field": f"experiences.{i}", "message": f"{exp.get('company') or '经历'} 缺少起止时间"})
        if not (exp.get("bullets") or exp.get("summary")):
            issues.append({"level": "high", "field": f"experiences.{i}", "message": f"{exp.get('company') or '经历'} 没有内容要点"})
    if not p["projects"]:
        issues.append({"level": "low", "field": "projects", "message": "建议补 1-2 个能体现技术深度的项目"})
    if not p["skills"]:
        issues.append({"level": "medium", "field": "skills", "message": "缺少技能清单，ATS 关键词命中率会下降"})
    if not p["education"]:
        issues.append({"level": "medium", "field": "education", "message": "缺少教育经历"})
    return issues


def _quality_score(
    quant_rate: float,
    cliche_count: int,
    weak_count: int,
    bullet_count: int,
    structure_issues: list[dict[str, str]],
    ats: dict[str, Any],
) -> float:
    score = 100.0
    score -= (100 - quant_rate) * 0.35
    score -= min(cliche_count, 12) * 2.2
    if bullet_count:
        score -= weak_count / bullet_count * 12
    score -= sum({"high": 6, "medium": 3, "low": 1.2}[i["level"]] for i in structure_issues)
    score -= len([r for r in ats.get("risks", []) if r.get("level") == "high"]) * 4
    score -= len([r for r in ats.get("risks", []) if r.get("level") == "medium"]) * 1.5
    return round(clamp(score, 5, 100), 1)


# ------------------------------------------------------------------ 2.8 ATS


def ats_check_text(resume_text: str, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """无 PDF 原件时的文本级 ATS 启发式检查。"""
    text = resume_text or ""
    risks: list[dict[str, str]] = []
    if not EMAIL_RE.search(text):
        risks.append({"code": "no_email", "level": "high", "message": lexicon.ATS_RISK_NOTES["no_email"]})
    if not PHONE_RE.search(text):
        risks.append({"code": "no_phone", "level": "medium", "message": lexicon.ATS_RISK_NOTES["no_phone"]})
    if text and not re.search(r"[\u4e00-\u9fff\w]", text):
        risks.append({"code": "no_text_layer", "level": "high", "message": lexicon.ATS_RISK_NOTES["no_text_layer"]})
    if len(text) > 4000:
        risks.append({"code": "overlong", "level": "low", "message": "纯文本超过 4000 字，建议控制在 2 页内（约 2500 字）"})
    if "\t" in text or "|" * 3 in text:
        risks.append({"code": "table_layout", "level": "medium", "message": lexicon.ATS_RISK_NOTES["table_layout"]})
    return {
        "score": max(0, 100 - sum({"high": 25, "medium": 12, "low": 4}[r["level"]] for r in risks)),
        "risks": risks,
        "source": "text",
        "checks": {"has_email": bool(EMAIL_RE.search(text)), "has_phone": bool(PHONE_RE.search(text)), "text_length": len(text)},
    }


def ats_check_pdf(pdf_features: dict[str, Any], resume_text: str = "") -> dict[str, Any]:
    """2.8 基于 PDF 结构特征（PyMuPDF 提取）的启发式 ATS 检查。"""
    risks: list[dict[str, str]] = list(ats_check_text(resume_text)["risks"]) if resume_text else []
    codes = {r["code"] for r in risks}

    def add(code: str, level: str) -> None:
        if code not in codes:
            risks.append({"code": code, "level": level, "message": lexicon.ATS_RISK_NOTES[code]})
            codes.add(code)

    pages = int(pdf_features.get("page_count") or 0)
    chars = int(pdf_features.get("char_count") or 0)
    if chars < 80:
        add("no_text_layer", "high")
    elif chars < 400:
        add("few_chars", "medium")
    if pages > 2:
        add("many_pages", "medium")
    if int(pdf_features.get("columns") or 1) > 1:
        add("multi_column", "high")
    if pdf_features.get("table_lines"):
        add("table_layout", "medium")
    if float(pdf_features.get("image_area_ratio") or 0) > 0.4:
        add("image_heavy", "medium")
    if int(pdf_features.get("font_count") or 0) > 6:
        add("font_mix", "low")
    if pdf_features.get("header_footer_chars"):
        add("headers_footers", "low")
    if float(pdf_features.get("min_font_size") or 12) < 9:
        add("tiny_font", "low")

    return {
        "score": max(0, 100 - sum({"high": 25, "medium": 12, "low": 4}[r["level"]] for r in risks)),
        "risks": risks,
        "source": "pdf",
        "checks": {k: pdf_features.get(k) for k in ("page_count", "char_count", "columns", "font_count", "min_font_size")},
    }


# ------------------------------------------------------------------ 迁移到 PDF 需注意
def pdf_layout_features(doc: Any) -> dict[str, Any]:
    """从 PyMuPDF Document 提取 ATS 相关版面特征。"""
    import statistics

    page_count = doc.page_count
    char_count = 0
    font_sizes: list[float] = []
    fonts: set[str] = set()
    image_area = 0.0
    page_area = 0.0
    header_footer_chars = 0
    table_lines = False
    columns = 1
    for page in doc:
        rect = page.rect
        page_area += max(1.0, rect.width * rect.height)
        text = page.get_text("text") or ""
        char_count += len(text.strip())
        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") == 1:
                bbox = block.get("bbox") or (0, 0, 0, 0)
                image_area += max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                continue
            for line in block.get("lines", []):
                y0 = (line.get("bbox") or (0, 0, 0, 0))[1]
                y1 = (line.get("bbox") or (0, 0, 0, 0))[3]
                if y1 < rect.height * 0.06 or y0 > rect.height * 0.94:
                    header_footer_chars += len("".join(s.get("text", "") for s in line.get("spans", [])))
                for span in line.get("spans", []):
                    size = round(float(span.get("size") or 0), 1)
                    if size:
                        font_sizes.append(size)
                    if span.get("font"):
                        fonts.add(span["font"])
        if page.get_drawings():
            table_lines = True
        # 多栏判断：取所有文字块中心 x，看是否呈现两簇
        centers = [
            (b.get("bbox") or (0, 0, 0, 0))[0] + ((b.get("bbox") or (0, 0, 0, 0))[2] - (b.get("bbox") or (0, 0, 0, 0))[0]) / 2
            for b in page.get_text("dict").get("blocks", [])
            if b.get("type") == 0
        ]
        if len(centers) >= 4:
            mid = rect.width / 2
            left = [c for c in centers if c < mid * 0.85]
            right = [c for c in centers if c > mid * 1.15]
            if len(left) >= 2 and len(right) >= 2:
                columns = max(columns, 2)
    return {
        "page_count": page_count,
        "char_count": char_count,
        "font_count": len(fonts),
        "min_font_size": min(font_sizes) if font_sizes else 0,
        "avg_font_size": round(statistics.fmean(font_sizes), 1) if font_sizes else 0,
        "image_area_ratio": round(image_area / page_area, 3) if page_area else 0.0,
        "header_footer_chars": header_footer_chars,
        "table_lines": table_lines,
        "columns": columns,
        "fonts": sorted(fonts)[:12],
    }


# ------------------------------------------------------------------ 4.3 匹配


def _bullet_relevance(bullet_text: str, jd_terms: list[str], jd_weight: dict[str, float]) -> float:
    low = fullwidth_to_half(bullet_text).lower()
    score = 0.0
    for term in jd_terms:
        variants = _CANONICAL_VARIANTS.get(term, [term])
        if any(_term_in_text(v, low) for v in variants):
            score += jd_weight.get(term, 1.0)
    return round(score, 2)


def match_resume_to_jd(
    profile: dict[str, Any],
    jd_text: str,
    *,
    semantic_session: Any = None,
) -> dict[str, Any]:
    """4.3 岗位-简历匹配打分；批量调用可共享语义会话与故障回退。"""
    p = normalize_profile(profile)
    resume_text = profile_to_text(p)
    jd_keywords = extract_keywords(jd_text, limit=60)
    coverage = keyword_coverage(resume_text, jd_text, precomputed=jd_keywords[:26])
    if semantic_session is None:
        similarity, semantic_details = semantic_similarity_details(resume_text, jd_text, profile=p)
    else:
        similarity, semantic_details = semantic_session.similarity(resume_text, jd_text, profile=p)
    quant = _bullet_signals_aggregate(p)

    weights = {k["term"]: k["weight"] for k in jd_keywords}
    jd_terms = list(weights)
    bullets = collect_bullets(p)
    ranked = sorted(
        (
            {
                "path": b["path"],
                "text": b["text"],
                "entry": b["entry_title"],
                "relevance": _bullet_relevance(b["text"], jd_terms, weights),
            }
            for b in bullets
        ),
        key=lambda x: -x["relevance"],
    )

    coverage_score = coverage["coverage"]
    skill_score = coverage["skill_coverage"]
    quant_score = quant["rate"]
    score = (
        coverage_score * 0.42
        + skill_score * 0.18
        + similarity * 0.25
        + min(quant_score, 100) * 0.15
    )
    # 硬门槛：仅在 JD 包含明确技能要求且核心技能覆盖不足时扣分，避免误伤非技术类岗位
    if coverage.get("skill_total", 0) > 0 and coverage["skill_coverage"] < 40:
        score *= 0.88

    return {
        "score": round(clamp(score, 0, 100), 1),
        "verdict": _verdict(score),
        "breakdown": {
            "keyword_coverage": coverage_score,
            "skill_coverage": skill_score,
            "semantic_similarity": similarity,
            "quantification": quant_score,
        },
        "coverage": coverage,
        "semantic_details": semantic_details,
        "similarity": similarity,
        "quantification": quant,
        "top_bullets": ranked[:8],
        "weak_bullets": [b for b in ranked if b["relevance"] == 0][:8],
        "advice": _match_advice(coverage, similarity, quant),
    }


def _bullet_signals_aggregate(profile: dict[str, Any]) -> dict[str, Any]:
    bullets = collect_bullets(profile)
    if not bullets:
        return {"rate": 0.0, "count": 0, "total": 0}
    quant = [b for b in bullets if _bullet_signals(b["text"])["quantified"]]
    return {"rate": round(len(quant) / len(bullets) * 100, 1), "count": len(quant), "total": len(bullets)}


def _verdict(score: float) -> str:
    if score >= 80:
        return "高度匹配，建议优先投递并微调措辞"
    if score >= 65:
        return "匹配度较好，补齐缺失关键词后可直接投"
    if score >= 50:
        return "中等匹配，需要针对 JD 重排要点与补充证据"
    if score >= 35:
        return "偏低，建议确认岗位方向或先补关键技能再投"
    return "不匹配，建议换岗位方向，避免浪费时间"


def _match_advice(coverage: dict[str, Any], similarity: float, quant: dict[str, Any]) -> list[str]:
    advice: list[str] = []
    missing = coverage.get("missing") or []
    if missing:
        advice.append("优先补齐 JD 高频词：" + "、".join(k["term"] for k in missing[:6]))
    if coverage.get("skill_coverage", 0) < 50:
        advice.append("核心技能命中不足 50%：把最相关的项目提到简历前 1/3，并在技能栏显式列出 JD 原词")
    if similarity < 45:
        advice.append("整体语义偏离 JD：检查投递方向，或把 JD 中的职责表述改写进你的经历")
    if quant.get("rate", 0) < 40:
        advice.append("量化不足：给每条 bullet 补一个数字（规模、幅度、效率、成本）")
    if not advice:
        advice.append("匹配良好，建议按 JD 顺序重排 bullet，让 HR 3 秒内看到最相关的经历")
    return advice


# ------------------------------------------------------------------ 1.3 裁剪


def tailor_profile(profile: dict[str, Any], jd_text: str, keep_ratio: float = 0.7, max_bullets: int = 3) -> dict[str, Any]:
    """按 JD 动态裁剪 bullet points：保留高相关，压缩低相关，并重排顺序。"""
    p = normalize_profile(profile)
    weights = {k["term"]: k["weight"] for k in extract_keywords(jd_text, limit=60)}
    jd_terms = list(weights)
    if not jd_terms:
        return {
            "profile": p,
            "changes": [],
            "note": "JD 为空或未识别到关键词，未做裁剪。",
            "keyword_weights": {},
        }

    changes: list[dict[str, Any]] = []
    out = {**p, "experiences": [dict(e) for e in p["experiences"]], "projects": [dict(e) for e in p["projects"]]}

    for section in ("experiences", "projects"):
        for idx, entry in enumerate(out[section]):
            bullets = entry.get("bullets") or []
            if not bullets:
                continue
            scored = [
                {"text": b, "orig_index": i, "relevance": _bullet_relevance(b, jd_terms, weights)}
                for i, b in enumerate(bullets)
            ]
            scored.sort(key=lambda x: -x["relevance"])
            keep_n = max(1, min(len(scored), round(len(scored) * clamp(keep_ratio, 0.3, 1.0))))
            kept = scored[:keep_n]
            dropped = scored[keep_n:]
            # 每条经历最多保留 max_bullets 条高相关内容（keep_n 与 max_bullets 取小），顺序按相关性
            entry["bullets"] = [k["text"] for k in kept[: min(max_bullets, keep_n)]]
            if dropped:
                changes.append(
                    {
                        "path": f"{section}.{idx}",
                        "entry": entry.get("company") or entry.get("title") or "",
                        "action": "drop",
                        "dropped": [{"text": d["text"], "relevance": d["relevance"]} for d in dropped],
                    }
                )
            if [k["orig_index"] for k in kept] != sorted(k["orig_index"] for k in kept):
                changes.append(
                    {
                        "path": f"{section}.{idx}",
                        "entry": entry.get("company") or entry.get("title") or "",
                        "action": "reorder",
                        "order": [
                            {"text": k["text"], "relevance": k["relevance"], "from": k["orig_index"]} for k in kept
                        ],
                    }
                )

    # 技能栏按 JD 命中优先排序
    if out["skills"]:
        for group in out["skills"]:
            group["items"] = sorted(
                group.get("items") or [],
                key=lambda item: -_bullet_relevance(item, jd_terms, weights),
            )
    return {
        "profile": normalize_profile(out),
        "changes": changes,
        "keyword_weights": weights,
        "note": f"按 JD 相关性保留约 {int(keep_ratio * 100)}% 的要点，并重排为「最相关在前」。",
    }


# ------------------------------------------------------------------ 组合入口


def analyze_all(profile: dict[str, Any], jd_text: str = "", pdf_features: dict[str, Any] | None = None) -> dict[str, Any]:
    p = normalize_profile(profile)
    resume_text = profile_to_text(p)
    result = analyze_resume(p, jd_text)
    if pdf_features:
        result["ats"] = ats_check_pdf(pdf_features, resume_text)
    result["signals"] = _bullet_signals_aggregate(p)
    result["terms"] = extract_terms(resume_text, limit=30)
    return result

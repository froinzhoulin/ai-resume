"""模块 1.6 / 2.1 / 2.2：PDF 反向解析与文本提取（含扫描件 OCR 兜底）。

策略：
  1) PyMuPDF 提取文本层（2.1）；
  2) 文本层过少时按配置走 OCR（2.2，需本机 tesseract + pytesseract）；
  3) 启发式规则切分板块，产出 1.1 同构 JSON，并返回置信度与未识别片段（
     明确告知用户"格式还原不完美"，提供手动修正入口）。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .. import config, llm
from ..schemas import empty_profile, normalize_profile, profile_to_text
from ..utils import dedupe, norm_space, split_sentences
from .resume_text import PERSONAL_FIELDS, redact_model_text

SUPPORTED_IMPORT_SUFFIXES = (".pdf", ".docx", ".md", ".markdown", ".txt", ".json")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?86[-\s]?)?1[3-9]\d{9}(?!\d)")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s，。；)】]+|(?:github|gitee|linkedin)\.com/[^\s，。；)】]+", re.IGNORECASE)
_YM_PART = (
    r"(?:19|20)\d{2}(?:\s*(?:[./年]\s*(?:0?[1-9]|1[0-2])(?![0-9])|-\s*(?:0?[1-9]|1[0-2])(?![0-9]))\s*月?|\s*年)?"
)
DATE_RANGE_RE = re.compile(
    rf"({_YM_PART})\s*(?:-|—|–|~|至|到|to)\s*"
    rf"(({_YM_PART})|至今|现在|present|now)",
    re.IGNORECASE,
)
SINGLE_DATE_RE = re.compile(r"(?:19|20)\d{2}(?:\s*[./年\-]\s*(?:0?[1-9]|1[0-2])(?![0-9])\s*月?|\s*年)")
SALARY_RE = re.compile(r"\d+\s*[-~至]\s*\d+\s*[kK万]|面议|\d+\s*[kK]\s*[-~]\s*\d+\s*[kK]")

SECTION_ALIASES: dict[str, list[str]] = {
    "summary": ["个人简介", "自我介绍", "个人优势", "个人总结", "职业概述", "summary", "profile", "about me", "objective", "自我评价"],
    "experiences": ["工作经历", "工作经验", "职业经历", "实习经历", "工作履历", "experience", "work experience", "employment", "professional experience"],
    "projects": ["项目经历", "项目经验", "主要项目", "projects", "project experience", "selected projects"],
    "education": ["教育背景", "教育经历", "学历", "education", "academic background"],
    "skills": ["专业技能", "技能特长", "技能清单", "掌握技能", "skills", "technical skills", "core competencies", "技能"],
    "certificates": ["证书", "资格证书", "资质", "certifications", "certificates", "licenses"],
    "awards": ["荣誉奖项", "获奖情况", "奖项", "荣誉", "awards", "honors", "achievements"],
    "languages": ["语言能力", "语言", "languages"],
}

_HEADING_LOOKUP: list[tuple[str, str]] = []
for _key, _aliases in SECTION_ALIASES.items():
    for _alias in _aliases:
        _HEADING_LOOKUP.append((_alias.lower(), _key))
_HEADING_LOOKUP.sort(key=lambda x: -len(x[0]))

# 项目符号行判定。三个坑都要避开：
#   1) 不能把 `-`/`–`/`—` 无条件当标记——日期区间 `2022.03 - 2024.05` 行首会被误判成 bullet；
#   2) 数字标记必须要求分隔符后**跟着空白**（`1. 主导重构` 是列表项；`2022.03 - 2024.05`
#      的 `2022.` 后面直接跟数字，不是列表项），否则年份会被当成编号；
#   3) 标记本身只吃到空白为止，绝不能把内容首字并进来（`- 主导…` 不能变成 `导…`）。
_BULLET_MARKER_RE = re.compile(r"^(?:[•·▪◦*]|\u2022)\s*|^(?:\d+[.、)]|[（(]\d+[)）])(?=\s)\s*")
_DASH_BULLET_RE = re.compile(r"^[-–—](?=\s)\s*")

# 标题行里常见的分隔符（`公司 | 职位`、`项目 · 角色` 等）
_TITLE_SEPARATORS = ("|", "｜", " · ")


def _marker_match(text: str):
    """返回行首项目符号的匹配对象；只覆盖符号与紧随的空白。"""
    stripped = (text or "").lstrip()
    if not stripped:
        return None
    return _BULLET_MARKER_RE.match(stripped) or _DASH_BULLET_RE.match(stripped)


def _has_date(text: str) -> bool:
    return bool(DATE_RANGE_RE.search(text) or SINGLE_DATE_RE.search(text))


# ------------------------------------------------------------------ 2.1 提取


# 单份 PDF 的页数上限：超过就拒绝，避免几千页文档把内存和 CPU 打满
# （任务队列是串行的，一个大 PDF 会阻塞后面所有任务）
MAX_PDF_PAGES = 300


def extract_pdf(path: str | Path) -> dict[str, Any]:
    """提取文本层 + 版面特征；文本过少时按配置尝试 OCR。"""
    import pymupdf

    path = Path(path)
    with pymupdf.open(str(path)) as doc:
        from ..analysis import pdf_layout_features

        page_count = doc.page_count
        if page_count > MAX_PDF_PAGES:
            raise ValueError(f"PDF 页数过多（{page_count} 页，上限 {MAX_PDF_PAGES} 页），请拆分后再导入")
        features = pdf_layout_features(doc)
        pages_text = [(page.get_text("text") or "") for page in doc]
        raw_text = "\n".join(pages_text)
        scanned = features["char_count"] < 80

        ocr_used = False
        ocr_error = ""
        if scanned and config.load_config().get("ocr", {}).get("enabled"):
            try:
                raw_text, ocr_used = _ocr_pages(doc)
            except Exception as exc:  # noqa: BLE001
                ocr_error = f"OCR 失败：{exc}"
        elif scanned:
            ocr_error = "未检测到文本层（疑似扫描件）。OCR 兜底默认关闭，可在「设置」中启用。"

    features["page_count"] = page_count
    features["ocr_used"] = ocr_used
    features["ocr_error"] = ocr_error
    features["is_scanned"] = scanned and not ocr_used
    return {
        "text": norm_space(raw_text),
        "features": features,
        "page_count": page_count,
        "source": "ocr" if ocr_used else "text_layer",
    }


def _ocr_pages(doc) -> tuple[str, bool]:
    import io

    import pytesseract  # type: ignore
    from PIL import Image  # type: ignore

    cfg = config.load_config().get("ocr", {})
    pytesseract.pytesseract.tesseract_cmd = (cfg.get("tesseract_cmd") or "").strip() or "tesseract"
    lang = cfg.get("lang") or "chi_sim+eng"
    chunks: list[str] = []
    for index, page in enumerate(doc):
        if index >= 10:
            break
        pix = page.get_pixmap(dpi=200)
        image = Image.open(io.BytesIO(pix.tobytes("png")))
        chunks.append(pytesseract.image_to_string(image, lang=lang))
    combined = "\n".join(chunks)
    return combined, bool(norm_space(combined))


def _clean_markdown_text(raw: str) -> str:
    """清理 Markdown 标题井号、加粗星号与链接语法，使章节识别与要点提取更准确。"""
    lines_out: list[str] = []
    for raw_ln in (raw or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            lines_out.append("")
            continue
        # 水平分割线跳过
        if re.fullmatch(r"[-*_]{3,}", ln):
            continue
        # 标题行 `# 工作经历` -> `工作经历`
        ln = re.sub(r"^#{1,6}\s+", "", ln)
        # `[GitHub](https://github.com/xx)` -> `GitHub https://github.com/xx`
        ln = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 \2", ln)
        # `**加粗**` / `__加粗__` -> `加粗`
        ln = re.sub(r"\*\*([^*]+)\*\*", r"\1", ln)
        ln = re.sub(r"__([^_]+)__", r"\1", ln)
        lines_out.append(ln)
    return "\n".join(lines_out)


def extract_docx(path: str | Path) -> dict[str, Any]:
    """从 Word (.docx) 文档提取段落与表格文本。"""
    from docx import Document

    doc = Document(str(path))
    chunks: list[str] = []
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t:
            chunks.append(t)
    for tbl in doc.tables:
        for row in tbl.rows:
            row_cells: list[str] = []
            for cell in row.cells:
                ct = norm_space(cell.text or "")
                if ct and (not row_cells or row_cells[-1] != ct):
                    row_cells.append(ct)
            if row_cells:
                chunks.append(" | ".join(row_cells))
    return {
        "text": norm_space("\n".join(chunks)),
        "features": {},
        "page_count": 1,
        "source": "docx",
    }


def extract_markdown_or_text(path: str | Path, *, source: str = "markdown") -> dict[str, Any]:
    raw_bytes = Path(path).read_bytes()
    decoded = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            decoded = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not decoded:
        decoded = raw_bytes.decode("utf-8", "replace")
    cleaned = _clean_markdown_text(decoded) if source == "markdown" else decoded
    return {
        "text": norm_space(cleaned),
        "features": {},
        "page_count": 1,
        "source": source,
    }


def extract_json_resume(path: str | Path) -> dict[str, Any]:
    import json

    raw_text = Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise TypeError("JSON 简历顶层必须是对象")
    # 兼容包装结构 {"profile": {...}} 或全量导出中的首份简历 {"resumes": [{"profile": ...}]}
    if isinstance(data.get("profile"), dict):
        prof_in = data["profile"]
    elif isinstance(data.get("resumes"), list) and data["resumes"] and isinstance(data["resumes"][0], dict):
        first = data["resumes"][0]
        prof_in = first.get("profile") if isinstance(first.get("profile"), dict) else first
    else:
        prof_in = dict(data)
        # 兼容 JSON Resume 国际标准 work -> experiences
        if "work" in prof_in and "experiences" not in prof_in and isinstance(prof_in["work"], list):
            prof_in["experiences"] = [
                {
                    "company": w.get("name") or w.get("company") or "",
                    "title": w.get("position") or w.get("title") or "",
                    "start": w.get("startDate") or w.get("start") or "",
                    "end": w.get("endDate") or w.get("end") or "",
                    "summary": w.get("summary") or "",
                    "bullets": w.get("highlights") or w.get("bullets") or [],
                }
                for w in prof_in["work"]
                if isinstance(w, dict)
            ]
    prof = normalize_profile(prof_in)
    return {
        "text": profile_to_text(prof),
        "direct_profile": prof,
        "features": {},
        "page_count": 1,
        "source": "json",
    }


def extract_document(path: str | Path) -> dict[str, Any]:
    """按后缀统一分派提取 PDF / DOCX / Markdown / TXT / JSON 简历。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(p)
    if ext == ".docx":
        return extract_docx(p)
    if ext in (".md", ".markdown"):
        return extract_markdown_or_text(p, source="markdown")
    if ext == ".txt":
        return extract_markdown_or_text(p, source="text")
    if ext == ".json":
        return extract_json_resume(p)
    raise ValueError(f"暂不支持的文件格式：{ext or '未知'}（支持 {', '.join(SUPPORTED_IMPORT_SUFFIXES)}）")


# ------------------------------------------------------------------ 1.6 解析


def parse_resume_text(text: str) -> dict[str, Any]:
    """把简历文本切分为结构化 profile，并给出置信度与未知片段。"""
    text = norm_space(_clean_markdown_text(text or ""))
    lines = [ln.strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if ln]
    profile = empty_profile()
    warnings: list[str] = []
    unknown: list[str] = []

    if not lines:
        return {"profile": profile, "confidence": 0, "warnings": ["未能从文件中提取到任何文字。"], "unmatched": []}

    head_lines = lines[:12]
    head_text = "\n".join(head_lines)

    email = EMAIL_RE.search(text)
    phone = PHONE_RE.search(text)
    urls = dedupe([m.group(0).rstrip(".,;") for m in URL_RE.finditer(text)])
    basics = profile["basics"]
    if email:
        basics["email"] = email.group(0)
    if phone:
        basics["phone"] = phone.group(0)
    basics["links"] = [{"label": "", "url": u} for u in urls[:4]]

    # 姓名：首个较短的非联系方式行
    for ln in head_lines[:5]:
        prefix = re.match(r"^([\u3400-\u9fff]{2,4})(?:\s+|[|：:·-]\s*)(.+)$", ln)
        if prefix and (PHONE_RE.match(prefix[2]) or EMAIL_RE.match(prefix[2])):
            basics["name"] = prefix[1]
            break
        cleaned = EMAIL_RE.sub("", PHONE_RE.sub("", ln)).strip(" |·-/")
        if 1 < len(cleaned) <= 20 and not re.search(r"\d", cleaned) and "：" not in cleaned:
            basics["name"] = re.sub(r"\s{2,}.*$", "", cleaned)
            break
    # 城市
    city_match = re.search(r"(北京|上海|广州|深圳|杭州|成都|武汉|南京|西安|苏州|天津|重庆|长沙|郑州|青岛|合肥|福州|厦门|济南|大连|东莞|宁波|无锡|珠海|佛山)", head_text)
    if city_match:
        basics["city"] = city_match.group(1)
    # 一句话定位
    for ln in head_lines[:6]:
        if basics["name"] and ln.startswith(basics["name"]):
            rest = ln[len(basics["name"]):].strip(" |·-/")
            if 2 < len(rest) <= 40:
                basics["headline"] = rest
                break
    if not basics["headline"]:
        for ln in head_lines[:6]:
            if re.search(r"(工程师|经理|主管|总监|架构师|分析师|设计师|运营|销售|顾问|助理|专员|developer|engineer|manager)", ln, re.IGNORECASE) and len(ln) <= 40:
                basics["headline"] = ln
                break

    # 板块切分
    sections, heading_index = _split_sections(lines)
    if not sections.get("experiences") and not sections.get("projects"):
        warnings.append("未识别到「工作经历 / 项目经历」小标题，已按时间行做启发式拆分，请在录入页手动修正。")

    if sections.get("summary"):
        profile["summary"] = " ".join(sections["summary"])[:600]
    if sections.get("experiences"):
        profile["experiences"] = _parse_entries(sections["experiences"], "work")
    if sections.get("projects"):
        profile["projects"] = _parse_entries(sections["projects"], "project")
    if sections.get("education"):
        profile["education"] = _parse_entries(sections["education"], "edu")
    if sections.get("skills"):
        profile["skills"] = _parse_skills(sections["skills"])
    if sections.get("certificates"):
        profile["certificates"] = _flatten_items(sections["certificates"])
    if sections.get("awards"):
        profile["awards"] = _flatten_items(sections["awards"])
    if sections.get("languages"):
        profile["languages"] = [{"name": x, "level": ""} for x in _flatten_items(sections["languages"])]

    recognized = sum(
        len(profile[k]) if isinstance(profile[k], list) else (1 if profile[k] else 0)
        for k in ("experiences", "projects", "education", "skills", "summary")
    )
    if not heading_index:
        unknown = lines[:40]

    confidence = _confidence(profile, recognized, len(lines), bool(heading_index))
    if profile["experiences"]:
        for exp in profile["experiences"]:
            if not exp.get("period"):
                warnings.append(f"「{exp.get('company') or '某段经历'}」未识别到时间，请手动补充。")
    if not basics["phone"] or not basics["email"]:
        warnings.append("未完整识别到手机号/邮箱，请手动核对。")
    warnings.append("PDF 反向解析对复杂排版（多栏、表格、图标）还原度有限，请务必核对后再使用。")

    return {
        "profile": normalize_profile(profile),
        "confidence": confidence,
        "warnings": dedupe(warnings),
        "unmatched": unknown[:20],
    }


def _split_sections(lines: list[str]) -> tuple[dict[str, list[str]], list[int]]:
    sections: dict[str, list[str]] = {}
    heading_index: list[int] = []
    current: str | None = None
    for idx, line in enumerate(lines):
        key = _match_heading(line)
        if key:
            current = key
            sections.setdefault(key, [])
            heading_index.append(idx)
            continue
        if current:
            sections[current].append(line)
    return sections, heading_index


def _match_heading(line: str) -> str | None:
    raw = line.strip().strip("【】[]|·—－-— ").strip()  # noqa: B005 -- 字符集两端剥离是有意为之
    if not raw or len(raw) > 24:
        return None
    low = raw.lower().rstrip("：:")
    for alias, key in _HEADING_LOOKUP:
        if low == alias or low.replace(" ", "") == alias.replace(" ", ""):
            return key
    # "专业技能：xxx" 同行情况
    for alias, key in _HEADING_LOOKUP:
        if low.startswith(alias) and len(low) <= len(alias) + 2:
            return key
    return None


def _parse_entries(lines: list[str], kind: str) -> list[dict[str, Any]]:
    """把经历/项目/教育板块的行解析为条目列表（公司 + 职位 + 时间 + 要点）。

    版式差异集中在「时间的相对位置」，因此**以时间行（锚点）为唯一分段依据**，
    用确定性的两遍扫描，而不是逐行猜：

      1) 找出所有锚点下标。锚点必须不含项目符号（`- 2022.03 完成…` 是要点，不是锚点）。
      2) 每个锚点消费它之前紧邻的两行标题行（公司与职位可能分行），
         属于「标题 → 时间」版式；锚点之后的标题行留给下一个锚点（`时间 → 标题` 版式）。
         其余未被认领的行按原顺序归入它前面最近的锚点，作为要点。

    于是下面四种版式都能稳定得到 公司 + 职位 + 时间：
      1) `2022.03 - 2024.05 某公司 | 高级后端工程师`
      2) `某公司 | 高级后端工程师` 换行 `2022.03 - 2024.05`
      3) `某公司` 换行 `2022.03 - 2024.05` 换行 `高级后端工程师`
      4) `2022.03 - 2024.05` 换行 `某公司 | 高级后端工程师`
    无时间行的板块会整体作为单条降级处理（置信度会相应反映出来）。
    """
    cleaned = [(raw or "").strip() for raw in lines if (raw or "").strip()]
    if not cleaned:
        return []

    # 锚点判定：不含项目符号 + 含时间。要点行（如「- 2022.03 完成…」）因带符号被排除，
    # 因此不需要额外的「整行只有时间」约束，否则会漏掉「时间 + 标题同行」的版式。
    anchors = [idx for idx, ln in enumerate(cleaned) if _marker_match(ln) is None and _has_date(ln)]
    if not anchors:
        # 没有任何时间行：整块作为一条降级解析
        entry = _parse_entry_run(list(range(len(cleaned))), kind, cleaned)
        return [entry] if entry else []

    # 标题行归属：每个锚点往上认领紧邻的标题行
    claimed: set[int] = set(anchors)
    header_of: dict[int, list[int]] = {}
    for a in anchors:
        picked: list[int] = []
        j = a - 1
        while j >= 0 and len(picked) < 2:
            if j in claimed:
                break
            if not _is_header_line(cleaned[j]):
                break
            picked.insert(0, j)
            j -= 1
        for idx in picked:
            claimed.add(idx)
        header_of[a] = picked

    entries: list[dict[str, Any]] = []
    for pos, a in enumerate(anchors):
        end = anchors[pos + 1] if pos + 1 < len(anchors) else len(cleaned)
        # 提前收编的标题行按原顺序放在锚点之前
        order = header_of[a] + [a] + [i for i in range(a + 1, end) if i not in claimed]
        claimed.update(order)
        entry = _parse_entry_run(order, kind, cleaned)
        if entry:
            entries.append(entry)
    return entries


def _parse_entry_run(order: list[int], kind: str, cleaned: list[str]) -> dict[str, Any] | None:
    """按给定行序解析单个条目。"""
    entry = _blank_entry(kind)
    bullets: list[str] = []
    for i in order:
        line = cleaned[i]
        if _marker_match(line) is not None:
            bullets += [p for p in _split_bullet_line(line) if p]
            continue
        date = DATE_RANGE_RE.search(line) or SINGLE_DATE_RE.search(line)
        if date:
            if not entry.get("period"):
                entry["period"] = date.group(0).strip()
            rest = (line[: date.start()] + " " + line[date.end():]).strip(" |·—-/")
            if rest:
                # 时间与标题同行
                _assign_titles(entry, rest, kind)
            continue
        if _is_header_line(line) and _assign_titles(entry, line, kind):
            continue
        bullets += [p for p in _split_bullet_line(line) if p]

    if bullets:
        # 首个短句若无数字且像概述，作为 summary
        if len(bullets) > 1 and len(bullets[0]) <= 40 and not re.search(r"\d", bullets[0]):
            entry["summary"] = bullets[0]
            bullets = bullets[1:]
        entry["bullets"] = bullets[:8]
    if not any(entry.get(k) for k in ("company", "title", "role", "degree", "period", "bullets", "summary")):
        return None
    return entry


def _is_header_line(text: str) -> bool:
    """判断一行是否为经历标题（公司 / 职位），而不是正文要点。"""
    stripped = (text or "").strip()
    if not stripped:
        return False
    if any(sep in stripped for sep in _TITLE_SEPARATORS):
        return True
    return len(stripped) <= 40


def _blank_entry(kind: str) -> dict[str, Any]:
    base = {
        "company": "", "title": "", "location": "", "start": "", "end": "", "current": False,
        "period": "", "summary": "", "bullets": [], "tags": [],
    }
    if kind == "project":
        base["role"] = ""
        base["link"] = ""
    if kind == "edu":
        base["degree"] = ""
        base["gpa"] = ""
        base["courses"] = []
    return base


def _title_key(kind: str) -> str:
    return {"project": "role", "edu": "degree"}.get(kind, "title")


def _assign_titles(entry: dict[str, Any], text: str, kind: str) -> bool:
    """把一行标题文本拆成 公司 / 职位，只填还空的字段。

    返回是否真的写入了内容。只填空位是为了支持三行版式：公司行先填 company，
    随后的职位行填 title，两者互不覆盖。
    """
    raw = re.sub(r"\s{2,}", " | ", (text or "").strip())
    if not raw:
        return False
    title_key = _title_key(kind)

    for sep in (" | ", "｜", " - ", " – ", " — ", "，", ","):
        if sep in raw:
            left, _, right = raw.partition(sep)
            left, right = left.strip(" |·—-/"), right.strip(" |·—-/")
            wrote = False
            if left and not entry.get("company"):
                entry["company"] = left
                wrote = True
            if right and not entry.get(title_key):
                entry[title_key] = right
                wrote = True
            if wrote:
                return True
            break

    # 单个短语：公司通常先出现，所以优先补公司，再补职位
    single = raw.strip(" |·—-/")
    if not single:
        return False
    if not entry.get("company"):
        entry["company"] = single
        return True
    if not entry.get(title_key):
        entry[title_key] = single
        return True
    return False


def _split_bullet_line(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped:
        return []
    # 与 _marker_match 同一套判定：数字/括号编号必须后跟空白，避免把
    # `2022.03 - 2024.05` 拆成 "2022." + 剩余部分
    marker = _marker_match(stripped)
    if marker:
        body = stripped.lstrip()[marker.end():].strip()
        return split_sentences(body) or ([body] if body else [])
    # 无项目符号时按句子拆分，过短的整行保留
    if len(stripped) > 60:
        return split_sentences(stripped)
    return [stripped]


def _parse_skills(lines: list[str]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for line in lines:
        for sep in ("：", ":"):
            if sep in line:
                head, _, rest = line.partition(sep)
                items = _split_skill_items(rest)
                if items:
                    groups.append({"group": head.strip() or "技能", "items": items})
                break
        else:
            items = _split_skill_items(line)
            if items:
                if groups and groups[-1]["group"] == "技能":
                    groups[-1]["items"] = dedupe(groups[-1]["items"] + items)
                else:
                    groups.append({"group": "技能", "items": items})
    return [g for g in groups if g["items"]]


_SINGLE_CHAR_SKILLS = {"c", "r"}


def _split_skill_items(text: str) -> list[str]:
    parts = re.split(r"[、,，/|；;·]+|\s{2,}", text or "")
    out: list[str] = []
    for p in parts:
        item = p.strip(" 。.")
        if (1 < len(item) <= 30) or item.lower() in _SINGLE_CHAR_SKILLS:
            out.append(item)
    return dedupe(out)


def _flatten_items(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        out += [p for p in _split_bullet_line(line) if p]
    return dedupe(out)


def _confidence(profile: dict[str, Any], recognized: int, total_lines: int, has_headings: bool) -> float:
    score = 20.0
    if profile["basics"].get("name"):
        score += 10
    if profile["basics"].get("email") or profile["basics"].get("phone"):
        score += 12
    if profile["experiences"]:
        score += 20
    if profile["projects"]:
        score += 8
    if profile["education"]:
        score += 8
    if profile["skills"]:
        score += 10
    if has_headings:
        score += 8
    if total_lines < 12:
        score -= 15
    return round(max(5.0, min(score, 96.0)), 1)


LLM_PARSE_SYSTEM = (
    "你是高精度简历结构化提取引擎。请把输入的原始简历文本还原为指定 JSON 结构。\n"
    "铁律：\n"
    "1. 只提取文本中真实存在的经历、时间、项目要点与技能，严禁凭空编造或扩写。个人联系方式由本地解析。\n"
    "2. 输出 JSON 键名固定为：basics({name,headline,email,phone,city,links:[{label,url}],extra:[]}), "
    "summary, experiences([{company,title,location,period,summary,bullets:[],tags:[]}]), "
    "projects([{company,role,period,link,summary,bullets:[],tags:[]}]), "
    "education([{company,title,degree,period,gpa,courses:[]}]), "
    "skills([{group,items:[]}]), certificates([]), awards([]), languages([{name,level}]).\n"
    "3. 仅返回合法 JSON 对象。"
)


def parse_resume_smart(
    text: str,
    *,
    use_llm: bool = False,
    direct_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """支持直接 JSON 归一化、可选 LLM 智能结构化纠偏与启发式解析自动兜底。"""
    if isinstance(direct_profile, dict):
        prof = normalize_profile(direct_profile)
        return {
            "profile": prof,
            "confidence": 99.0,
            "warnings": [],
            "unmatched": [],
            "parser": "json",
        }

    heuristic = parse_resume_text(text)
    heuristic["parser"] = "heuristic"
    if not use_llm or not (text or "").strip():
        return heuristic

    if not llm.is_configured():
        heuristic["warnings"] = dedupe(
            ["已勾选 AI 解析但尚未配置大模型，已自动回退为本地启发式解析。", *heuristic["warnings"]]
        )
        return heuristic

    try:
        h_basics = heuristic["profile"]["basics"]
        outbound_text = redact_model_text(text, heuristic["profile"])[:9000]
        raw_obj = llm.chat_json(
            [
                {"role": "system", "content": LLM_PARSE_SYSTEM},
                {"role": "user", "content": f"请提取以下简历文本为结构化 JSON：\n\n{outbound_text}"},
            ],
            scene="parse_resume",
            max_tokens=2600,
            timeout=100,
        )
        if isinstance(raw_obj, dict):
            llm_prof = normalize_profile(raw_obj)
            llm_prof["basics"].update({key: h_basics[key] for key in PERSONAL_FIELDS})
            if not llm_prof["basics"].get("city"):
                llm_prof["basics"]["city"] = h_basics["city"]
            has_content = any(
                llm_prof.get(k) for k in ("experiences", "projects", "education", "skills", "summary")
            ) or bool(llm_prof["basics"].get("name"))
            if has_content:
                return {
                    "profile": llm_prof,
                    "confidence": max(float(heuristic["confidence"]), 90.0),
                    "warnings": ["已由 AI 智能提取并结构化，仍建议保存前核对关键时间与数字。"],
                    "unmatched": [],
                    "parser": "llm",
                }
        heuristic["warnings"] = dedupe(["AI 结构化返回为空，已自动回退为本地启发式解析。", *heuristic["warnings"]])
    except Exception as exc:  # noqa: BLE001
        heuristic["warnings"] = dedupe([f"AI 解析失败，已回退本地启发式解析：{exc}", *heuristic["warnings"]])
    return heuristic

"""智能体工具集：让 AI 教练能直接动手改简历（function calling）。

每个工具都做三件事：
1. 给出给 LLM 看的 schema（description / parameters）；
2. 严格校验参数（path 格式、索引越界、文本长度、危险操作）；
3. 执行写操作后记录 timeline 事件，让用户能在简历时间线里看到 AI 改了什么。

安全约定：
- 只允许改 experiences / projects 的 bullets，以及 basics 的少量字段；
- 每次写入都落 timeline（kind=ai_edit），可追溯；
- 删除类操作要求调用方显式确认（confirm=true），防止模型误删。
"""
from __future__ import annotations

from typing import Any, Callable

from ..schemas import normalize_profile
from . import ai_changes, repository

MAX_TEXT_LEN = 600

# 会改动简历内容的工具（save_version 只存版本不改本体，get_resume_snapshot 只读）。
# 对话先在内存草稿执行工具，确认后把整轮修改一次写入。
WRITE_TOOLS = frozenset(
    {
        "update_bullet",
        "add_bullet",
        "remove_bullet",
        "update_basics",
        "update_summary",
        "update_skills",
        "reorder_bullets",
        "add_project",
    }
)

TOOL_LABELS: dict[str, str] = {
    "update_bullet": "改写要点",
    "add_bullet": "新增要点",
    "remove_bullet": "删除要点",
    "update_basics": "更新基本信息",
    "update_summary": "更新个人总结",
    "update_skills": "更新技能清单",
    "reorder_bullets": "重排要点顺序",
    "add_project": "新增项目经历",
    "save_version": "保存版本",
    "get_resume_snapshot": "读取简历",
}


def tool_label(name: str) -> str:
    """工具的中文展示名，未知工具回退原始名称。"""
    return TOOL_LABELS.get(name, name)

# 允许 AI 修改的 basics 字段（白名单，避免 AI 乱改姓名/照片）。
# 注意：必须是 schemas.normalize_profile 会保留的真实字段；
# summary 之类的章节字段不在 basics 里，不能用这个工具改。
BASICS_FIELDS = ("headline", "city")


class ToolError(RuntimeError):
    """工具调用参数非法或执行失败（会作为工具结果回传给模型）。"""


# ------------------------------------------------------------------ schema


def tool_schemas(resume_id: int) -> list[dict[str, Any]]:
    """给 LLM 的工具定义（OpenAI function calling 格式）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "update_bullet",
                "description": (
                    "改写某一条工作/项目要点的内容并直接写回简历。"
                    "path 格式为 experiences.<序号>.bullets.<序号> 或 projects.<序号>.bullets.<序号>，"
                    "序号从 0 开始。text 是可以直接放进简历的最终文案（要含量化结果）。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "如 experiences.0.bullets.1"},
                        "text": {"type": "string", "description": "改写后的要点正文"},
                    },
                    "required": ["path", "text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "add_bullet",
                "description": "给某段经历或项目追加一条要点。path 只需到 experiences.<序号> 或 projects.<序号>。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "如 experiences.0"},
                        "text": {"type": "string", "description": "要追加的要点正文"},
                    },
                    "required": ["path", "text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "remove_bullet",
                "description": "删除某条要点（不可逆，必须先取得用户确认）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "如 experiences.0.bullets.2"},
                        "confirm": {"type": "boolean", "description": "用户是否已明确同意删除；必须是 true 才执行"},
                    },
                    "required": ["path", "confirm"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_basics",
                "description": "更新简历基本信息中的职位标题或城市。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string", "enum": list(BASICS_FIELDS)},
                        "value": {"type": "string", "description": "新的字段值"},
                    },
                    "required": ["field", "value"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_summary",
                "description": "更新简历顶部的个人简介/职业优势总结（summary）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "新的个人简介正文（建议 60-200 字，突出年限、核心栈与代表成果）"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_skills",
                "description": "整体更新简历的专业技能分组列表（skills）。会替换原有技能列表，请先读取快照保留候选人原有真实技能。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skills": {
                            "type": "array",
                            "description": "技能分组数组，如 [{'group': '后端开发', 'items': ['Python', 'Redis']}]",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "group": {"type": "string"},
                                    "items": {"type": "array", "items": {"type": "string"}},
                                },
                                "required": ["group", "items"],
                            },
                        },
                    },
                    "required": ["skills"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "reorder_bullets",
                "description": "调整某段工作或项目经历下各要点的先后顺序（例如把最契合 JD 的要点排到最前）。order 必须是 0..N-1 的完整排列。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "如 experiences.0 或 projects.0"},
                        "order": {
                            "type": "array",
                            "items": {"type": "integer"},
                            "description": "新顺序对应的原要点下标完整排列，例如 [2, 0, 1]",
                        },
                    },
                    "required": ["path", "order"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "add_project",
                "description": "向简历新增一段真实的项目经历（仅在候选人提供了真实项目信息并要求添加时调用）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "项目名称"},
                        "role": {"type": "string", "description": "担任角色，如核心研发 / 负责人"},
                        "period": {"type": "string", "description": "起止时间，如 2024.03 - 2024.09"},
                        "summary": {"type": "string", "description": "一句话项目背景或简介"},
                        "bullets": {"type": "array", "items": {"type": "string"}, "description": "项目核心贡献与量化结果列表"},
                        "tags": {"type": "array", "items": {"type": "string"}, "description": "技术栈标签"},
                    },
                    "required": ["name", "bullets"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "save_version",
                "description": "把当前简历内容保存为一个新版本（便于对比与回退）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "版本名，如「AI 定制版」"},
                        "note": {"type": "string", "description": "版本备注，说明改了什么"},
                    },
                    "required": ["name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_resume_snapshot",
                "description": "读取当前简历的结构化内容（用于确认要点序号后再修改）。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
    ]


# ------------------------------------------------------------------ 工具实现


def _parse_bullet_path(path: str) -> tuple[str, int, int]:
    parts = (path or "").split(".")
    if len(parts) != 4 or parts[0] not in ("experiences", "projects") or parts[2] != "bullets":
        raise ToolError(f"path 格式应为 experiences.<i>.bullets.<j>，收到：{path}")
    try:
        idx, bidx = int(parts[1]), int(parts[3])
    except ValueError as exc:
        raise ToolError(f"path 里的序号必须是整数：{path}") from exc
    # 负数会被 Python 当成"从末尾数"，-1 能绕过越界检查改到真实的最后一条要点。
    if idx < 0 or bidx < 0:
        raise ToolError(f"path 里的序号不能为负数：{path}")
    return parts[0], idx, bidx


def _parse_entry_path(path: str) -> tuple[str, int]:
    parts = (path or "").split(".")
    if len(parts) != 2 or parts[0] not in ("experiences", "projects"):
        raise ToolError(f"path 格式应为 experiences.<i> 或 projects.<i>，收到：{path}")
    try:
        idx = int(parts[1])
    except ValueError as exc:
        raise ToolError(f"path 里的序号必须是整数：{path}") from exc
    if idx < 0:
        raise ToolError(f"path 里的序号不能为负数：{path}")
    return parts[0], idx


def _clean_text(text: Any) -> str:
    value = str(text or "").strip()
    if not value:
        raise ToolError("要点内容不能为空")
    if len(value) > MAX_TEXT_LEN:
        value = value[:MAX_TEXT_LEN]
    return value


def _save_profile(draft: ai_changes.Draft, profile: dict[str, Any], message: str) -> None:
    draft.profile = normalize_profile(profile)
    draft.messages.append(message)


def tool_update_bullet(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    text = _clean_text(args.get("text"))
    bucket, idx, bidx = _parse_bullet_path(path)
    profile = normalize_profile(draft.profile)
    try:
        old = profile[bucket][idx]["bullets"][bidx]
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的要点不存在：{path}") from exc
    profile[bucket][idx]["bullets"][bidx] = text
    _save_profile(draft, profile, f"AI 改写要点 [{path}]：{old[:30]}… → {text[:30]}…")
    return {"ok": True, "path": path, "old": old, "new": text, "message": f"已改写要点 {path}"}


def tool_add_bullet(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    text = _clean_text(args.get("text"))
    bucket, idx = _parse_entry_path(path)
    profile = normalize_profile(draft.profile)
    try:
        entry = profile[bucket][idx]
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的经历不存在：{path}") from exc
    entry.setdefault("bullets", []).append(text)
    _save_profile(draft, profile, f"AI 新增要点 [{path}]：{text[:40]}…")
    return {"ok": True, "path": path, "new": text, "message": f"已在 {path} 新增一条要点"}


def tool_remove_bullet(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    if args.get("confirm") is not True:
        raise ToolError("删除要点前必须先向用户确认，并传入 confirm=true")
    bucket, idx, bidx = _parse_bullet_path(path)
    profile = normalize_profile(draft.profile)
    try:
        old = profile[bucket][idx]["bullets"].pop(bidx)
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的要点不存在：{path}") from exc
    _save_profile(draft, profile, f"AI 删除要点 [{path}]：{old[:40]}…")
    return {"ok": True, "path": path, "removed": old, "message": f"已删除要点 {path}"}


def tool_update_basics(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    field = str(args.get("field") or "")
    if field not in BASICS_FIELDS:
        raise ToolError(f"field 只允许 {', '.join(BASICS_FIELDS)}")
    value = str(args.get("value") or "").strip()[:MAX_TEXT_LEN]
    profile = normalize_profile(draft.profile)
    old = profile["basics"].get(field) or ""
    profile["basics"][field] = value
    _save_profile(draft, profile, f"AI 更新基本信息 [{field}]：{old[:20]}… → {value[:20]}…")
    return {"ok": True, "field": field, "old": old, "new": value, "message": f"已更新 {field}"}


def tool_update_summary(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    raw = str(args.get("text") or "").strip()
    if not raw:
        raise ToolError("个人总结内容不能为空")
    text = raw[:800]
    profile = normalize_profile(draft.profile)
    old = profile.get("summary") or ""
    profile["summary"] = text
    _save_profile(draft, profile, f"AI 更新个人总结：{text[:36]}…")
    return {"ok": True, "old": old, "new": text, "message": "已更新个人总结"}


def tool_update_skills(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    raw_skills = args.get("skills")
    if not isinstance(raw_skills, list) or not raw_skills:
        raise ToolError("skills 必须是非空分组数组")
    normalized = normalize_profile({"skills": raw_skills})["skills"]
    if not normalized:
        raise ToolError("解析后的技能列表为空，请提供有效的 group 与 items")
    profile = normalize_profile(draft.profile)
    old = profile.get("skills") or []
    profile["skills"] = normalized
    total_items = sum(len(g.get("items") or []) for g in normalized)
    _save_profile(draft, profile, f"AI 更新技能清单（共 {len(normalized)} 组 / {total_items} 项）")
    return {"ok": True, "old": old, "skills": normalized, "message": f"已更新 {len(normalized)} 个技能分组"}


def tool_reorder_bullets(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    bucket, idx = _parse_entry_path(path)
    order = args.get("order")
    if not isinstance(order, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in order):
        raise ToolError("order 必须是整数下标数组")
    profile = normalize_profile(draft.profile)
    try:
        entry = profile[bucket][idx]
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的经历不存在：{path}") from exc
    bullets = list(entry.get("bullets") or [])
    if len(order) != len(bullets) or sorted(order) != list(range(len(bullets))):
        raise ToolError(f"order 必须是 0..{max(len(bullets) - 1, 0)} 的完整无重复排列，当前共 {len(bullets)} 条要点")
    reordered = [bullets[i] for i in order]
    entry["bullets"] = reordered
    _save_profile(draft, profile, f"AI 重排要点顺序 [{path}]：{order}")
    return {"ok": True, "path": path, "order": order, "bullets": reordered, "message": f"已重排 {path} 的 {len(reordered)} 条要点"}


def tool_add_project(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or args.get("company") or args.get("title") or "").strip()[:120]
    if not name:
        raise ToolError("新增项目必须提供项目名称 name")
    raw_bullets = args.get("bullets")
    if not isinstance(raw_bullets, list) or not [str(x).strip() for x in raw_bullets if str(x or "").strip()]:
        raise ToolError("新增项目至少需要提供一条非空要点 bullets")
    proj_raw = {
        "company": name,
        "role": str(args.get("role") or "").strip()[:80],
        "title": str(args.get("role") or name).strip()[:80],
        "period": str(args.get("period") or "").strip()[:60],
        "summary": str(args.get("summary") or "").strip()[:300],
        "bullets": [_clean_text(b) for b in raw_bullets if str(b or "").strip()][:10],
        "tags": [str(t).strip()[:40] for t in (args.get("tags") or []) if str(t or "").strip()][:15]
        if isinstance(args.get("tags"), list)
        else [],
    }
    normalized_proj = normalize_profile({"projects": [proj_raw]})["projects"]
    if not normalized_proj:
        raise ToolError("项目内容校验未通过")
    profile = normalize_profile(draft.profile)
    profile.setdefault("projects", []).append(normalized_proj[0])
    new_idx = len(profile["projects"]) - 1
    _save_profile(draft, profile, f"AI 新增项目经历「{name}」")
    return {
        "ok": True,
        "path": f"projects.{new_idx}",
        "project": normalized_proj[0],
        "message": f"已新增项目经历「{name}」",
    }


def tool_save_version(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()[:60] or "AI 定制版"
    note = str(args.get("note") or "").strip()[:200]
    draft.versions.append({"name": name, "note": note or "AI 智能体保存", "profile": draft.profile})
    return {"ok": True, "name": name, "message": f"待保存版本「{name}」"}


def tool_get_resume_snapshot(draft: ai_changes.Draft, args: dict[str, Any]) -> dict[str, Any]:
    profile = normalize_profile(draft.profile)
    items: list[dict[str, Any]] = []
    for bucket in ("experiences", "projects"):
        for i, entry in enumerate(profile.get(bucket) or []):
            for j, bullet in enumerate(entry.get("bullets") or []):
                items.append(
                    {
                        "path": f"{bucket}.{i}.bullets.{j}",
                        "entry": entry.get("company") or entry.get("title") or "",
                        "text": bullet,
                    }
                )
    basics = {k: v for k, v in (profile.get("basics") or {}).items() if k in BASICS_FIELDS}
    return {
        "ok": True,
        "basics": basics,
        "summary": profile.get("summary") or "",
        "skills": profile.get("skills") or [],
        "bullets": items,
        "message": f"共 {len(items)} 条要点",
    }


TOOL_IMPL: dict[str, Callable[[ai_changes.Draft, dict[str, Any]], dict[str, Any]]] = {
    "update_bullet": tool_update_bullet,
    "add_bullet": tool_add_bullet,
    "remove_bullet": tool_remove_bullet,
    "update_basics": tool_update_basics,
    "update_summary": tool_update_summary,
    "update_skills": tool_update_skills,
    "reorder_bullets": tool_reorder_bullets,
    "add_project": tool_add_project,
    "save_version": tool_save_version,
    "get_resume_snapshot": tool_get_resume_snapshot,
}


def run_tool(
    resume_id: int, name: str, args: dict[str, Any], *, draft: ai_changes.Draft | None = None
) -> dict[str, Any]:
    """执行一个工具；参数非法时返回 ok=False 而不是抛异常（结果会回传给模型）。"""
    impl = TOOL_IMPL.get(name)
    if not impl:
        return {"ok": False, "error": f"未知工具：{name}"}
    try:
        if draft is not None:
            result = impl(draft, args or {})
            if name != "get_resume_snapshot" and result.get("ok"):
                return {**result, "staged": True, "message": "已加入待确认的修改建议"}
            return result
        standalone = ai_changes.Draft(repository.get_resume(resume_id))
        result = impl(standalone, args or {})
        if standalone.changed:
            applied = ai_changes.finish(standalone, session_id=None, stage=False)
            if name == "save_version":
                result.update(version_id=applied["version_ids"][0], message=f"已保存版本「{result['name']}」")
        return result
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - 工具失败不应打断整轮对话
        return {"ok": False, "error": f"工具执行失败：{exc}"}

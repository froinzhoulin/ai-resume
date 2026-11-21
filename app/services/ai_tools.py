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

from .. import tasks
from ..schemas import normalize_profile
from . import repository

MAX_TEXT_LEN = 600

# 会改动简历内容的工具（save_version 只存版本不改本体，get_resume_snapshot 只读）。
# ai_chat 据此在每轮首次写操作前自动存快照，供「一键撤销」回退。
WRITE_TOOLS = frozenset({"update_bullet", "add_bullet", "remove_bullet", "update_basics"})

# 允许 AI 修改的 basics 字段（白名单，避免 AI 乱改姓名/照片）。
# 注意：必须是 schemas.normalize_profile 会保留的真实字段；
# summary 之类的章节字段不在 basics 里，不能用这个工具改。
BASICS_FIELDS = ("headline", "city", "email", "phone")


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
                "description": "更新简历基本信息中的某个字段（仅限 headline/city/email/phone）。",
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


def _load_profile(resume_id: int) -> dict[str, Any]:
    try:
        resume = repository.get_resume(resume_id)
    except KeyError as exc:
        raise ToolError(f"简历 {resume_id} 不存在") from exc
    return normalize_profile(resume["profile"])


def _save_profile(resume_id: int, profile: dict[str, Any], message: str) -> dict[str, Any]:
    updated = repository.update_resume(resume_id, {"profile": profile})
    repository.log_event(resume_id=resume_id, kind="ai_edit", message=message)
    # 广播给所有打开的页面：编辑页若正开着这份简历，提示用户刷新，
    # 避免用户随后点「保存」用编辑器里的旧内容覆盖掉 AI 刚写入的修改。
    tasks.emit(
        {
            "type": "resume_updated",
            "resume_id": resume_id,
            "source": "ai_edit",
            "message": message[:120],
        }
    )
    return updated


def tool_update_bullet(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    text = _clean_text(args.get("text"))
    bucket, idx, bidx = _parse_bullet_path(path)
    profile = _load_profile(resume_id)
    try:
        old = profile[bucket][idx]["bullets"][bidx]
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的要点不存在：{path}") from exc
    profile[bucket][idx]["bullets"][bidx] = text
    _save_profile(resume_id, profile, f"AI 改写要点 [{path}]：{old[:30]}… → {text[:30]}…")
    return {"ok": True, "path": path, "old": old, "new": text, "message": f"已改写要点 {path}"}


def tool_add_bullet(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    text = _clean_text(args.get("text"))
    bucket, idx = _parse_entry_path(path)
    profile = _load_profile(resume_id)
    try:
        entry = profile[bucket][idx]
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的经历不存在：{path}") from exc
    entry.setdefault("bullets", []).append(text)
    _save_profile(resume_id, profile, f"AI 新增要点 [{path}]：{text[:40]}…")
    return {"ok": True, "path": path, "new": text, "message": f"已在 {path} 新增一条要点"}


def tool_remove_bullet(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    path = str(args.get("path") or "")
    if not args.get("confirm"):
        raise ToolError("删除要点前必须先向用户确认，并传入 confirm=true")
    bucket, idx, bidx = _parse_bullet_path(path)
    profile = _load_profile(resume_id)
    try:
        old = profile[bucket][idx]["bullets"].pop(bidx)
    except (IndexError, KeyError, TypeError) as exc:
        raise ToolError(f"path 指向的要点不存在：{path}") from exc
    _save_profile(resume_id, profile, f"AI 删除要点 [{path}]：{old[:40]}…")
    return {"ok": True, "path": path, "removed": old, "message": f"已删除要点 {path}"}


def tool_update_basics(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    field = str(args.get("field") or "")
    if field not in BASICS_FIELDS:
        raise ToolError(f"field 只允许 {', '.join(BASICS_FIELDS)}")
    value = str(args.get("value") or "").strip()[:MAX_TEXT_LEN]
    profile = _load_profile(resume_id)
    old = profile["basics"].get(field) or ""
    profile["basics"][field] = value
    _save_profile(resume_id, profile, f"AI 更新基本信息 [{field}]：{old[:20]}… → {value[:20]}…")
    return {"ok": True, "field": field, "old": old, "new": value, "message": f"已更新 {field}"}


def tool_save_version(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()[:60] or "AI 定制版"
    note = str(args.get("note") or "").strip()[:200]
    try:
        version = repository.create_version(resume_id, name=name, note=note or "AI 智能体保存")
    except KeyError as exc:
        raise ToolError(f"简历 {resume_id} 不存在") from exc
    return {"ok": True, "version_id": version["id"], "name": name, "message": f"已保存版本「{name}」"}


def tool_get_resume_snapshot(resume_id: int, args: dict[str, Any]) -> dict[str, Any]:
    profile = _load_profile(resume_id)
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
    return {"ok": True, "basics": basics, "bullets": items, "message": f"共 {len(items)} 条要点"}


TOOL_IMPL: dict[str, Callable[[int, dict[str, Any]], dict[str, Any]]] = {
    "update_bullet": tool_update_bullet,
    "add_bullet": tool_add_bullet,
    "remove_bullet": tool_remove_bullet,
    "update_basics": tool_update_basics,
    "save_version": tool_save_version,
    "get_resume_snapshot": tool_get_resume_snapshot,
}


def run_tool(resume_id: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """执行一个工具；参数非法时返回 ok=False 而不是抛异常（结果会回传给模型）。"""
    impl = TOOL_IMPL.get(name)
    if not impl:
        return {"ok": False, "error": f"未知工具：{name}"}
    try:
        return impl(resume_id, args or {})
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - 工具失败不应打断整轮对话
        return {"ok": False, "error": f"工具执行失败：{exc}"}

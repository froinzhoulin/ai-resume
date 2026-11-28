"""HTTP API 路由装配入口（模块化组合简历、AI、岗位投递与系统设置四个子路由）。

所有业务实现按领域拆分在：
- `common.py`：同源 CSRF 防护、响应封装、上传与通用辅助
- `resumes_router.py`：简历 CRUD、版本、多版本对比、双语互译、导入与 PDF/Word 导出
- `ai_router.py`：规则诊断、匹配、AI 深度分析、智能体流式对话、打招呼话术、模拟面试与改写
- `jobs_apps_router.py`：岗位库、浏览器扩展联动、投递看板、时间线与全局检索
- `system_router.py`：健康检查、总览、任务队列、口令鉴权、配置与备份恢复

本模块同时导出测试套件直接引用的请求模型与处理函数符号，保持 100% 向后兼容。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from ..services import pdf_import
from . import ai_router, jobs_apps_router, resumes_router, system_router
from .ai_router import (
    AgentReviewRequest,
    AiAnalyzeRequest,
    AiChatMessageRequest,
    AiSessionCreateRequest,
    AnalyzeRequest,
    ApplyRewriteRequest,
    ArchiveInterviewRequest,
    CoverageRequest,
    InterviewAnswerRequest,
    MatchRequest,
    PitchRequest,
    RewriteRequest,
    StartInterviewRequest,
    TailorRequest,
    ValidateProfileRequest,
    agent_review_resume,
    agent_review_upload,
    ai_analyze,
    ai_session_chat,
    ai_session_chat_stream,
    analyze,
    apply_rewrite,
    coverage,
    create_ai_session,
    create_interview,
    create_pitch,
    match,
    rewrite_endpoint,
    tailor,
    validate_profile,
)
from .common import (
    MAX_UPLOAD_BYTES,
    OriginGuardRoute,
    fail,
    ok,
)
from .common import (
    LooseModel as _LooseModel,
)
from .common import (
    cleanup_upload as _cleanup_upload,
)
from .common import (
    host_port as _host_port,
)
from .common import (
    profile_for as _profile_for,
)
from .common import (
    save_upload as _save_upload,
)
from .jobs_apps_router import (
    AddApplicationEventRequest,
    CreateApplicationRequest,
    CreateJobRequest,
    ExtensionMatchRequest,
    ImportJobsRequest,
    RankJobsRequest,
    UpdateApplicationRequest,
    rank_jobs,
    rank_jobs_async,
)
from .resumes_router import (
    AutoFitRequest,
    CreateResumeRequest,
    CreateVersionRequest,
    ExportRequest,
    TranslateResumeRequest,
    UndoAiEditRequest,
    UpdateResumeRequest,
    UpdateVersionRequest,
    VersionDiffRequest,
    _do_export,
    ai_edit_diff,
    auto_fit_export,
    create_version,
    export_now,
    preview_export,
    templates,
    undo_ai_edit,
    update_version,
)
from .system_router import (
    CONFIG_ALLOWED_KEYS,
    LLM_PRESETS,
    ConfigUpdateRequest,
    ListModelsRequest,
    LoginRequest,
    put_config,
    test_embedding,
    test_llm,
)


def _parse_upload_sync(target: Path) -> dict[str, Any]:
    """解析上传文档并立即通过本模块 `_cleanup_upload` 清理原件（兼容单元测试 monkeypatch）。"""
    try:
        if target.suffix.lower() in ("", ".pdf"):
            return pdf_import.extract_pdf(target)
        return pdf_import.extract_document(target)
    finally:
        _cleanup_upload(target)


api = APIRouter(prefix="/api", route_class=OriginGuardRoute)
api.include_router(system_router.router)
api.include_router(resumes_router.router)
api.include_router(ai_router.router)
api.include_router(jobs_apps_router.router)

__all__ = [
    "CONFIG_ALLOWED_KEYS",
    "LLM_PRESETS",
    "MAX_UPLOAD_BYTES",
    "AddApplicationEventRequest",
    "AgentReviewRequest",
    "AiAnalyzeRequest",
    "AiChatMessageRequest",
    "AiSessionCreateRequest",
    "AnalyzeRequest",
    "ApplyRewriteRequest",
    "ArchiveInterviewRequest",
    "AutoFitRequest",
    "ConfigUpdateRequest",
    "CoverageRequest",
    "CreateApplicationRequest",
    "CreateJobRequest",
    "CreateResumeRequest",
    "CreateVersionRequest",
    "ExportRequest",
    "ExtensionMatchRequest",
    "ImportJobsRequest",
    "InterviewAnswerRequest",
    "ListModelsRequest",
    "LoginRequest",
    "MatchRequest",
    "OriginGuardRoute",
    "PitchRequest",
    "RankJobsRequest",
    "RewriteRequest",
    "StartInterviewRequest",
    "TailorRequest",
    "TranslateResumeRequest",
    "UndoAiEditRequest",
    "UpdateApplicationRequest",
    "UpdateResumeRequest",
    "UpdateVersionRequest",
    "ValidateProfileRequest",
    "VersionDiffRequest",
    "_LooseModel",
    "_cleanup_upload",
    "_do_export",
    "_host_port",
    "_parse_upload_sync",
    "_profile_for",
    "_save_upload",
    "agent_review_resume",
    "agent_review_upload",
    "ai_analyze",
    "ai_edit_diff",
    "ai_session_chat",
    "ai_session_chat_stream",
    "analyze",
    "api",
    "apply_rewrite",
    "auto_fit_export",
    "coverage",
    "create_ai_session",
    "create_interview",
    "create_pitch",
    "create_version",
    "export_now",
    "fail",
    "match",
    "ok",
    "pdf_import",
    "preview_export",
    "put_config",
    "rank_jobs",
    "rank_jobs_async",
    "rewrite_endpoint",
    "tailor",
    "templates",
    "test_embedding",
    "test_llm",
    "undo_ai_edit",
    "update_version",
    "validate_profile",
]

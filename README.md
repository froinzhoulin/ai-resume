# AI 求职工作台

一个本地优先的单用户求职工具。它把简历编辑、PDF/Word 导出、岗位匹配、简历分析、版本管理和投递记录放在同一处。数据默认保存在本机 SQLite；LLM 是可选增强，未配置时仍可使用规则分析、匹配和导出等核心功能。

> 本文以当前代码为准。项目尚未实现招聘网站抓取、自动投递、多端同步或多用户管理。`/api` 的交互文档端点（`/docs`、`/redoc`、`/openapi.json`）目前关闭；下文列出可用接口。

## 需求与范围

| 需求 | 当前实现 | 边界 |
|---|---|---|
| 录入、修改并管理结构化简历 | 已实现；经历、项目、教育、技能等字段统一存储 | PDF 反向解析后仍需人工校对 |
| 生成适合投递的文件 | PDF 与 DOCX；五款固定模板及一款可配置的 `custom` 模板 | DOCX 不包含照片 |
| 按岗位分析和优化简历 | 关键词覆盖、相似度、ATS 启发式检查、改写建议、JD 裁剪 | 分数是辅助判断，不代表招聘方或真实 ATS 的结果 |
| 使用 AI 辅助分析与对话 | 可选 OpenAI 兼容接口；支持 AI 分析、简历审阅和会话 | 外部模型服务需要用户自行配置；部分能力在失败时回退到规则结果 |
| 保存投递过程 | 简历版本、岗位、投递看板、状态与时间线 | 投递动作由用户手动完成 |
| 本地数据与备份 | SQLite、ZIP 备份、JSON 业务数据导出 | 不提供自动云同步或多用户隔离 |
| 岗位抓取及自动投递 | 未实现 | `JobAdapter` 仅为后续扩展预留；无人值守投递不在当前范围 |

典型流程：**创建或导入简历 → 录入岗位 JD → 分析与裁剪 → 保存版本并导出 → 手动投递 → 在看板记录结果**。

## 快速开始

要求：Python 3.11+；如需构建 Vue 前端，另需 Node.js 与 npm。以下命令以 Windows PowerShell 为例，在项目根目录执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe run.py
```

打开 <http://127.0.0.1:8765/app/>。`/` 会跳转到该 Vue 页面；旧版服务端页面仍可从 `/legacy`、`/resumes`、`/analyze` 等路径访问。如果 `frontend/dist` 尚不存在，`/app/` 会提示先构建前端。首次启动会建库并按需注入演示数据；使用 `--no-seed` 可跳过注入。

常用启动参数：`--port 8766`、`--host 0.0.0.0`、`--reload`、`--open`、`--no-seed`。默认仅监听 `127.0.0.1:8765`。如依赖安装遇到临时目录写入问题，可用 `.\.venv\Scripts\python.exe tools\pip_bootstrap.py install -r requirements.txt`。

前端开发模式另开终端运行 `cd frontend; npm run dev`，访问 <http://127.0.0.1:5173/app/>。Vite 会把 `/api`、`/ws` 和 `/static` 代理到 `127.0.0.1:8767`，因此后端开发服务需用 `--port 8767` 启动。修改 Vue 代码后，正式入口 `/app/` 需要重新运行 `npm run build`。

## 功能说明

### 简历与版本

- 编辑结构化资料，支持摘要、工作经历、项目、教育、证书、技能、奖项、语言及自定义章节。简历可复制、归档和全文检索。
- 从文字型 PDF 提取文本并尝试还原结构；扫描件可选择安装 OCR 依赖。导入结果提供置信度、警告和待人工核对内容。
- 每份简历可保存多个命名版本，并设置默认版本。投递记录可关联具体版本，方便回看当时使用的内容。
- “简历模板”模块位于 `/app/templates`：可浏览五款固定版式及一款自定义模板，选择一份简历生成真实 PDF 预览，再下载 PDF 或 Word。自定义模板提供三种布局（单栏、色块页眉、双栏）、三种字族、字号、三种颜色、章节标题样式、内容密度、标题对齐和页边距。设置自动保存在当前浏览器；点「存为版本」可把外观参数随版本落库，换设备导出也能复现。卡片缩略图仅为示意，最终效果以 PDF 为准。
- 导出 PDF、DOCX 或两者。PDF 照片为可选项；外链照片无法读取时会跳过照片。生成文件存放在 `data/exports/`。关联简历或版本导出时，默认文件名和 PDF / Word 文档标题使用简历标题；仅在直接传入原始 `profile`、没有简历记录时回退到姓名命名。

### 分析、AI 与岗位

- 基础分析包括关键词覆盖、量化表达、空泛措辞、要点诊断和 ATS 版面启发式检查。匹配与排序默认使用本地可复现的词汇及统计方法；也可在设置页显式启用 OpenAI 兼容 Embedding，长文本会分块编码并加权汇总。远端超时、认证失败或返回异常时，本次分析或排序立即整体回退本地 TF-IDF，结果中会标明实际算法与回退原因。
- 可按 JD 裁剪简历要点，生成改写建议或 HR 可能追问；可选 LLM 连接增强结果。
- AI 岗位分析、简历审阅和对话会话依赖配置的模型服务；对应页面会显示来源及错误或回退信息。
- 智能体对话中每次真正改动简历前，会自动保存「AI 修改前快照」版本（整轮对话共用一个）；对话界面提供「查看改动 / 撤销本轮修改」，撤销即恢复到快照内容。快照也保留在版本列表里，可手动导出或删除。
- 岗位通过手动录入或 JSON 批量导入，按公司、职位、城市等信息去重；不自动抓取招聘网站。

### 投递、搜索和任务

- 投递看板管理待投递、已投递、面试等状态；记录备注、后续动作、JD 快照及时间线。
- SQLite FTS5 `trigram` 用于全文检索；不可用时退回 `LIKE`。搜索范围含简历和版本。
- 长任务返回 `task_id`，可通过 `/api/tasks/{task_id}` 查询，或通过同源 WebSocket `/ws` 获取进度。

## 数据模型

`profile` 是多个接口共用的简历对象，后端会归一化缺失字段。核心形状如下：

```json
{
  "basics": {
    "name": "张三",
    "headline": "后端工程师",
    "email": "zhangsan@example.com",
    "phone": "13800000000",
    "city": "上海",
    "links": [{ "label": "GitHub", "url": "https://github.com/example" }],
    "photo": "",
    "extra": []
  },
  "summary": "五年后端开发经验",
  "experiences": [
    {
      "company": "示例公司",
      "title": "后端工程师",
      "start": "2021.01",
      "end": "2024.12",
      "summary": "负责服务端开发",
      "bullets": ["将接口 P99 延迟从 200ms 降至 80ms"],
      "tags": ["Python", "Redis"]
    }
  ],
  "projects": [],
  "education": [],
  "certificates": [],
  "skills": [{ "group": "编程语言", "items": ["Python", "Go"] }],
  "awards": [],
  "languages": [],
  "custom": []
}
```

`experiences`、`projects`、`education` 中的条目还可包含 `location`、`period`、`current` 等字段；项目可包含 `role`、`link`，教育可包含 `degree`、`gpa`、`courses`。导出模板 ID 为 `cn_pro`、`cn_modern`、`cn_compact`、`cn_warm`、`en_min` 或 `custom`，语言值为 `zh` 或 `en`；模板表示版式，语言由内容和 `lang` 决定。

## API 约定

所有 JSON 业务接口以 `/api` 开头。成功响应通常为 `{ "ok": true, "data": ... }`，失败响应为 `{ "ok": false, "error": "原因" }`；文件下载接口直接返回文件。常见状态码：`400` 业务参数错误、`401` 未登录、`403` 口令或来源校验失败、`404` 资源不存在、`413` 上传文件超限、`422` 请求模型校验失败、`500` 处理失败、`503` 访问控制配置不可读。部分错误由 FastAPI 以 `detail` 字段返回。

JSON 写入请求使用 `Content-Type: application/json`；PDF 上传接口使用 `multipart/form-data`。文件上限为 **12 MiB**，仅接受 PDF。分页参数 `limit`、`offset` 从零偏移开始；各接口的上限由对应路由校验。

### 系统、简历与版本

| 方法 | 路径 | 说明 / 主要参数 |
|---|---|---|
| GET | `/api/health`、`/api/stats`、`/api/overview` | 健康检查、统计、总览；总览可传 `days`、`log_limit` |
| GET | `/api/templates` | 模板与字体状态 |
| GET | `/api/resumes` | 列表；`q`、`include_archived`、`limit`、`offset` |
| POST | `/api/resumes` | 创建；JSON：`title`、`profile`、`lang`、`tags` |
| GET / PUT / DELETE | `/api/resumes/{resume_id}` | 读取、部分更新、删除；更新字段含 `title`、`profile`、`tags`、`is_archived` |
| POST | `/api/resumes/{resume_id}/duplicate` | 复制简历 |
| GET / POST | `/api/resumes/{resume_id}/versions` | 列出或新建版本；新建含 `name`、`profile`、`template`、`lang`、`is_default`、`custom_style` |
| GET / PUT / DELETE | `/api/versions/{version_id}` | 读取、更新、删除版本；更新支持 `custom_style` |
| POST | `/api/resumes/{resume_id}/undo-ai-edit` | `version_id`（修改前快照）；恢复简历内容、落 `ai_undo` 事件并广播 `resume_updated` |
| GET | `/api/resumes/{resume_id}/ai-edit-diff` | `version_id`；快照与当前简历内容的文本 diff（撤销确认用） |
| POST | `/api/profile/validate` | 归一化 `profile`，返回统计和文本预览 |

### 导入与导出

| 方法 | 路径 | 说明 / 主要参数 |
|---|---|---|
| POST | `/api/extract` | 表单：`file`（PDF）或 `text`；返回文本、关键词及 PDF 特征 |
| POST | `/api/resumes/import` | 表单：`file` 或 `text`、`create`、`title`；解析并可创建简历 |
| POST | `/api/resumes/import/async` | 表单：`file`、`create`、`title`；返回 `task_id` |
| POST | `/api/export/{kind}` | 同步导出；`kind=pdf|docx|both`，JSON 可传 `profile`、`resume_id` 或 `version_id` |
| POST | `/api/export/{kind}/async` | 后台导出，返回 `task_id`；`kind=pdf|docx|both` |
| GET | `/api/versions/{version_id}/export` | 下载某版本；`fmt=pdf|docx|both`；`both` 下载 PDF，两个文件仍会生成 |
| GET / DELETE | `/api/exports`、`/api/exports/{filename}` | 列出或删除生成文件 |
| GET | `/api/exports/{filename}/preview?page=1` | 将已生成 PDF 的指定页渲染为 PNG，供模板页预览 |
| GET | `/files/{filename}` | 下载已生成的 PDF/DOCX |

导出 JSON 还可传 `template`、`lang`、`page_size`、`footer`、`filename`；同步导出支持 `save_version`、`version_name`。选择 `"template": "custom"` 时可传 `custom_style`，例如：

```json
{"accent":"#476A88","text_color":"#243343","muted_color":"#586B7A","font_family":"serif","font_scale":105,"layout":"columns","density":"balanced","align":"left","section_style":"block","margin_mm":18}
```

| 自定义字段 | 可用值 |
| --- | --- |
| `accent`、`text_color`、`muted_color` | `#RRGGBB` 六位颜色 |
| `font_family` | `sans`、`serif`、`bold`（PDF 在缺少对应字体时回退到可用字体） |
| `font_scale` | 85–120，字号百分比 |
| `layout` | `single`、`banner`、`columns` |
| `density` | `compact`、`balanced`、`spacious` |
| `align` | `left`、`center` |
| `section_style` | `line`、`plain`、`block` |
| `margin_mm` | 12–24，页边距毫米数 |

自定义参数会应用于 PDF 和 DOCX。模板页「存为版本」会把 `custom_style` 随版本保存；按 `version_id` 导出且未显式指定外观时，自动沿用该版本的模板、语言与 `custom_style`，显式传参优先。未存版本时模板页设置仍只保存在当前浏览器。`/api/export/{kind}` 返回文件元数据，可使用结果中的下载路径或 `/files/{filename}` 取文件。

### 分析、改写与 AI

| 方法 | 路径 | 说明 / 主要参数 |
|---|---|---|
| POST | `/api/analyze` | `profile`/`resume_id`/`version_id` 与可选 `jd_text`；返回基础诊断 |
| POST | `/api/match` | 简历来源 + `jd_text` 或 `job_id`；返回匹配分和关键词信息 |
| POST | `/api/coverage` | 简历来源 + `jd_text`；覆盖率与相似度 |
| POST | `/api/ai/analyze` | 简历来源 + `jd_text` 或 `job_id`；可传 `job_title`、`use_llm` |
| POST | `/api/agent/review` | `resume_id`/`version_id`/`profile`/`text`；可传 `focus`、`use_llm`、`open_session` |
| POST | `/api/agent/review/upload` | 表单：`file` 或 `text`，可传 `title`、`focus`、`use_llm`、`save` |
| POST | `/api/resumes/{resume_id}/tailor` | `jd_text` 或 `job_id`；可传 `keep_ratio`、`max_bullets`、`save_version` |
| POST | `/api/rewrite` | `mode=bullets|summary|followups`；简历来源、`jd_text`、`use_llm` 等 |
| POST | `/api/resumes/{resume_id}/apply-rewrite` | 将 `text` 写回指定 `path`，如 `experiences.0.bullets.1` |
| POST / GET | `/api/ai/sessions` | 创建或列出 JD 对话会话 |
| GET / DELETE | `/api/ai/sessions/{session_id}` | 读取或删除会话 |
| POST | `/api/ai/sessions/{session_id}/messages` | 发送 `content`，可传 `use_llm` |

“简历来源”表示提供 `profile`、`resume_id` 或 `version_id`；具体接口的必填规则以表中说明和响应错误为准。`/api/ai/sessions` 创建会话还需要 `jd_text` 或 `job_id`。

### 岗位、投递与检索

| 方法 | 路径 | 说明 / 主要参数 |
|---|---|---|
| GET / POST | `/api/jobs` | 列表（`q`、`limit`、`offset`）或创建（`company`、`title`、`city`、`raw_text` 等） |
| GET / DELETE | `/api/jobs/{job_id}` | 读取或删除岗位 |
| POST | `/api/jobs/import` | `{ "items": [...], "adapter": "json" }` 批量导入并去重 |
| POST | `/api/jobs/rank` | 简历来源、`keyword`、`city`、`min_score`、`limit`；按匹配度排序并返回语义来源/回退信息 |
| POST | `/api/jobs/rank/async` | 同上，返回 `task_id`；大批量排序可从 `/api/tasks/{task_id}` 或 `/ws` 查看进度 |
| GET | `/api/jobs/adapters` | 已知适配器及待实现平台状态，不代表可直接抓取 |
| GET / POST | `/api/applications` | 列表（`status`、`q`、`limit`、`offset`）或创建投递记录 |
| GET | `/api/applications/board` | 按状态分列的看板数据 |
| GET / PUT / DELETE | `/api/applications/{app_id}` | 读取、更新、删除投递记录 |
| GET | `/api/applications/{app_id}/timeline` | 该投递的事件与详情 |
| POST | `/api/applications/{app_id}/events` | 新增事件：`message`、`kind`、`payload` |
| GET | `/api/timeline` | 全局或按 `resume_id` 过滤的时间线 |
| GET | `/api/search` | `q`、`limit`、`entity`；简历和版本全文检索 |
| POST | `/api/search/reindex` | 重建简历及版本搜索索引 |

创建投递记录可传 `company`、`role`、`status`、`resume_id`、`version_id`、`job_id`/`jd_id`、`jd_text`、`note`、`auto_match` 等。关联岗位时会保存 JD 快照，后续岗位修改不影响历史复盘。

### 任务、配置与备份

| 方法 | 路径 | 说明 / 主要参数 |
|---|---|---|
| GET | `/api/tasks`、`/api/tasks/{task_id}` | 最近任务列表或单个任务状态、进度、结果 |
| WebSocket | `/ws` | 连接后推送最近任务快照及后续更新；启用口令时需已登录，同源校验 |
| GET / POST | `/api/auth/status`、`/api/auth/login` | 查询口令状态；以 `{ "token": "..." }` 登录并设置 HttpOnly Cookie |
| GET / PUT | `/api/config` | 查看脱敏配置或更新 `llm`、`embedding`、`ocr`、`render`、`delivery`、`ui` |
| GET | `/api/llm/status`、`/api/llm/presets` | 模型连接状态、服务预设 |
| POST | `/api/llm/models`、`/api/config/test-llm` | 查询兼容服务的模型或测试当前 LLM 配置 |
| POST | `/api/config/test-embedding` | 测试已保存的 Embedding 配置；返回向量维度和前 5 个数 |
| POST / GET | `/api/backup` | 创建或列出 ZIP 备份 |
| POST | `/api/backup/export-json` | 生成业务 JSON（含简历版本），返回文件名 |
| GET | `/backups/{filename}` | 下载 ZIP 或 JSON 备份文件 |
| POST | `/api/maintenance/cleanup-exports` | 清理旧导出文件；`keep` 为保留数量 |

后台任务状态依次可能为 `queued`、`running`、`done`、`failed`；完成结果在 `result` 中。WebSocket 会先发送 `snapshot`，之后发送任务更新和心跳。

`embedding` 配置使用 `mode`（`off` 或 `api`）、`model`、可选独立 `base_url` / `api_key`，以及 `budget_seconds`（单次分析或排序的总时间预算，5–600 秒）。独立 Base URL / Key 留空时沿用 LLM 配置。匹配响应的 `semantic_details` 会返回 `semantic_mode`、`embedding_model`、`fallback`、`fallback_reason`、分块数与远端调用次数，便于复现和排查。

### 最小调用示例

```powershell
$base = 'http://127.0.0.1:8765'
$body = @{
  title = '后端工程师简历'
  profile = @{ basics = @{ name = '张三'; headline = '后端工程师' }; skills = @() }
} | ConvertTo-Json -Depth 20
$resume = Invoke-RestMethod "$base/api/resumes" -Method Post -ContentType 'application/json' -Body $body
$resume.data.id

$matchBody = @{ resume_id = $resume.data.id; jd_text = '招聘 Python 后端工程师，熟悉 Redis' } | ConvertTo-Json
Invoke-RestMethod "$base/api/match" -Method Post -ContentType 'application/json' -Body $matchBody
```

若启用了访问口令，先调用 `/api/auth/login`，或在请求中附加 `X-Access-Token`。浏览器登录后使用同源 Cookie；不要把真实口令写进脚本或仓库。

## 开发与质量检查

安装开发依赖并运行测试：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check app tests
cd frontend
npm run build
```

`tests/fixtures/matching_benchmark.json` 是匹配排序回归基准：它要求同类岗位分数高于相邻岗位、相邻岗位高于无关岗位，并检查 Embedding 故障回退后的分数与纯本地模式一致。它用于发现回归，不代表真实招聘结果。

## 配置、安全与隐私

- 数据根目录默认是 `data/`，可在启动前设置 `AI_RESUME_DATA` 指向其他目录。数据库、配置、上传临时文件、导出和备份均在该目录下。
- 可用环境变量 `AI_RESUME_ACCESS_TOKEN` 或在 `data/config.json` 设置顶层 `access_token` 来启用单用户访问口令。环境变量优先；默认未启用。配置文件损坏或不可读时，受保护请求会拒绝访问。
- 若使用 `--host 0.0.0.0` 对局域网开放，先设置访问口令，并由可信网络或反向代理控制访问。该口令机制不是多用户认证系统。
- LLM 与 Embedding 的 Key 存在本地配置中；`GET /api/config` 返回脱敏值。ZIP 备份包含数据库和配置，但会递归剔除所有配置分区里的 `api_key`；恢复后需重新填写。备份文件仍包含简历等敏感信息。
- Embedding 默认关闭。启用后简历与 JD 的分块文本会发送到所配置的第三方服务，设置页会持续显示该提示；关闭后所有匹配在本地完成。向量缓存写入本地 SQLite，按端点、模型、账户摘要与文本哈希隔离，密钥本身不会写入缓存。
- JSON 导出包含简历、版本、岗位、投递和时间线业务记录；**不包含** AI 会话、任务日志、LLM 调用记录和生成的文件。要完整保存当前数据库，请使用 ZIP 备份。
- PDF 上传原件在解析后清理。扫描件 OCR 需要额外安装 `pytesseract`、`pillow` 和系统级 Tesseract。头像远程 URL 读取会限制私网地址和重定向目标。

## 测试与项目结构

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
# 以下脚本分别覆盖核心链路、HTTP 接口、专项回归及已构建的 SPA
.\.venv\Scripts\python.exe smoke.py
.\.venv\Scripts\python.exe tools\http_check.py
.\.venv\Scripts\python.exe tools\verify_fixes.py
.\.venv\Scripts\python.exe tools\spa_check.py http://127.0.0.1:8765
```

`pytest` 使用 `tests/.tmp` 隔离测试数据，不应接触正式 `data/`。当前代码修改后已验证 **181 项 Python 测试通过**且 Ruff 检查通过。HTTP/专项检查脚本会对其目标服务执行创建、修改或删除操作，请只对测试数据目录启动的服务运行；SPA 检查需先构建前端。`spa_check.py` 不传地址时默认检查 8767，因此上例显式指定 8765。

| 目录 / 文件 | 职责 |
|---|---|
| `app/routers/api.py`、`app/routers/pages.py` | API、页面、下载和 WebSocket 路由 |
| `app/services/` | 简历仓储、导入、分析、匹配、AI 会话和导出业务逻辑 |
| `app/render/`、`app/schemas.py` | PDF/DOCX 渲染与简历结构归一化 |
| `app/db.py`、`app/config.py`、`app/security.py` | SQLite、配置和访问控制 |
| `frontend/src/`、`frontend/dist/` | Vue 源码与构建产物 |
| `app/templates/`、`app/static/` | 旧版 Jinja 页面及原生资源 |
| `tests/`、`tools/`、`smoke.py` | 单元测试与端到端自检 |

## 已知限制

- PDF 反向解析无法稳定还原多栏、表格和复杂图文排版；OCR 结果受扫描质量影响，导入后应逐项核对。
- ATS 检查是启发式规则，匹配分不是实际招聘决策。`en_min` 是版式选择，不会自动翻译中文内容。
- 岗位平台抓取、自动投递、邮件同步、多端同步、行业专用评分和多租户均未实现。
- 旧版页面仍在仓库中用于兼容，但新功能以 `/app/` 的 Vue 页面为主要入口。

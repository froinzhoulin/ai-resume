# API 接口参考手册（API Reference）

本文档列出 **AI 求职工作台** 后端提供的全部 HTTP REST 接口、SSE 流式事件协议、WebSocket 消息格式以及核心数据结构约定。

> 安全约定：生产/默认模式下交互式文档端点（`/docs`、`/redoc`、`/openapi.json`）默认关闭，请以本手册为准。

---

## 一、通用协议约定

### 1. 响应信封（JSON Envelope）
除二进制文件下载（`/files/*`、`/backups/*`、PDF 预览图、扩展 ZIP）与 SSE 流外，所有 `/api/*` 接口统一返回 JSON 信封：

- **成功响应（HTTP `200`）**：
  ```json
  { "ok": true, "data": { ... } }
  ```
- **失败响应（HTTP `4xx` / `5xx`）**：
  ```json
  { "ok": false, "error": "可读的中文错误原因" }
  ```

### 2. 常见状态码
| 状态码 | 含义 |
|---|---|
| `200` | 请求成功 |
| `400` | 业务参数校验不通过（如缺少必填的 `jd_text`、不支持的文件后缀） |
| `401` | 已启用访问口令但当前请求未携带有效凭证（附 `"need_auth": true`） |
| `403` | 跨站 `Origin` / `Referer` 校验被拒，或登录口令错误 |
| `404` | 目标简历、版本、岗位、投递记录或导出文件不存在 |
| `413` | 上传简历文件超过 `12 MiB`（备份恢复包上传上限为 `64 MiB`） |
| `422` | 请求体 JSON 字段类型不满足模型定义 |
| `500` / `502` / `503` | 内部处理异常、远端模型服务调用失败或本地数据库繁忙 |

### 3. 认证与请求头
- **JSON 写入请求**：`Content-Type: application/json`，浏览器端请求需保持同源 `Origin`。
- **文件上传请求**：`Content-Type: multipart/form-data`。
- **访问口令（启用 `AI_RESUME_ACCESS_TOKEN` 时）**：先调用 `POST /api/auth/login` 获取 `ai_resume_token` Cookie，或在脚本请求头中附加 `X-Access-Token: <你的口令>`。
- **“简历来源”通用传参约定**：下文凡标注需传“简历来源”的 JSON 接口，均可任选传入 `profile`（完整结构对象）、`version_id`（优先读取该版本快照）或 `resume_id`（读取指定主简历；均未传时部分接口回退最新主简历）。

---

## 二、核心数据结构

### 1. 结构化简历对象（`profile`）
所有缺失字段在入库或分析前都会经 `schemas.normalize_profile()` 自动补齐默认值：

```json
{
  "basics": {
    "name": "张伟",
    "headline": "高级后端开发工程师",
    "email": "zhangwei@example.com",
    "phone": "13800138000",
    "city": "上海",
    "links": [{ "label": "GitHub", "url": "https://github.com/example" }],
    "photo": "data:image/png;base64,...",
    "extra": ["5 年经验"]
  },
  "summary": "五年高并发分布式后端研发经验，主导交易核心链路重构。",
  "experiences": [
    {
      "company": "示例科技",
      "title": "高级后端工程师",
      "location": "上海",
      "start": "2022.03",
      "end": "至今",
      "period": "2022.03 - 至今",
      "summary": "负责订单与库存核心服务稳定性与性能治理",
      "bullets": [
        "主导热点库存多级缓存改造，峰值 QPS 从 3,000 提升至 18,000，P99 延迟下降 58%"
      ],
      "tags": ["Go", "Redis", "Kafka"]
    }
  ],
  "projects": [
    {
      "company": "分布式配置中心",
      "role": "核心研发",
      "link": "https://github.com/example/conf",
      "start": "2023.01",
      "end": "2023.08",
      "summary": "支持万级节点秒级配置下发",
      "bullets": ["设计长轮询增量推送协议，配置变更平均生效耗时小于 200ms"],
      "tags": ["Go", "etcd"]
    }
  ],
  "education": [
    {
      "company": "示例大学",
      "title": "计算机科学与技术",
      "degree": "本科",
      "gpa": "3.8/4.0",
      "start": "2015.09",
      "end": "2019.06",
      "courses": ["数据结构", "操作系统", "计算机网络"],
      "bullets": []
    }
  ],
  "skills": [{ "group": "后端技术", "items": ["Python", "Go", "MySQL", "Redis"] }],
  "certificates": ["软件设计师（中级）"],
  "awards": ["校级优秀毕业生"],
  "languages": [{ "name": "英语", "level": "CET-6（可流利阅读技术文档）" }],
  "custom": [{ "heading": "开源贡献", "items": ["某主流开源项目 Contributor"] }]
}
```

### 2. 自定义模板样式（`custom_style`）
当 `template="custom"` 时支持传入以下外观参数（PDF 与 DOCX 同步生效）：

| 字段 | 类型与取值范围 | 默认值 | 说明 |
|---|---|---|---|
| `layout` | `"single"` \| `"banner"` \| `"columns"` | `"single"` | 单栏经典 / 深色页眉横幅 / 左右双栏 |
| `font_family` | `"sans"` \| `"serif"` \| `"bold"` | `"sans"` | 无衬线黑体 / 衬线宋体 / 醒目粗黑 |
| `font_scale` | `85` – `120`（整数） | `100` | 全局字号缩放百分比 |
| `density` | `"compact"` \| `"balanced"` \| `"spacious"` | `"balanced"` | 段落与条目间距密度 |
| `align` | `"left"` \| `"center"` | `"left"` | 页眉姓名与联系方式对齐方式 |
| `section_style` | `"line"` \| `"plain"` \| `"block"` | `"line"` | 章节标题底部分隔线 / 纯净文字 / 色块底纹 |
| `margin_mm` | `12` – `24`（整数） | `16` | 页面四周页边距（毫米） |
| `accent` / `text_color` / `muted_color` | `#RRGGBB` | `#1F4E79` 等 | 强调主色、正文色与次要信息色 |

---

## 三、RESTful 接口速查表

### 1. 系统、配置、鉴权与备份（`system_router.py`）

| 方法 | 路径 | 主要参数 / 返回说明 |
|---|---|---|
| `GET` | `/api/health` | 返回服务状态、FTS5 可用性与本机中文字体探测结果 |
| `GET` | `/api/stats` | 返回各表计数、看板统计与最近 8 条时间线 |
| `GET` | `/api/overview` | Query：`days`（1–180，默认 30）、`log_limit`（1–200，默认 30）；单次快照返回计数、简历池健康度、投递漏斗、待办跟进、活跃趋势、日志与行动建议 |
| `GET` | `/api/tasks`、`/api/tasks/{task_id}` | 查询最近后台任务列表或指定任务的 `status` / `progress` / `result` / `error` |
| `GET` | `/api/auth/status` | 返回 `{ "enabled": bool, "authed": bool }` |
| `POST` | `/api/auth/login`、`/api/auth/logout` | 登录传入 `{ "token": "..." }` 种下 HttpOnly Cookie；登出清除 Cookie |
| `GET` / `PUT` | `/api/config` | 读取脱敏配置，或局部更新 `llm` / `embedding` / `ocr` / `render` / `delivery` / `ui` |
| `GET` | `/api/llm/status`、`/api/llm/presets` | 查看当前大模型连通配置摘要与内置服务商预设列表 |
| `POST` | `/api/llm/models` | `{ "base_url": "...", "api_key": "..." }` 拉取兼容端点模型列表 |
| `POST` | `/api/config/test-llm`、`/api/config/test-embedding` | 实测当前已配置的大模型对话或 Embedding 向量生成并返回耗时 |
| `GET` / `POST` | `/api/backup` | 列出已有备份文件，或创建新的脱敏 ZIP 完整备份 |
| `POST` | `/api/backup/export-json` | 导出业务数据为 JSON 文件并返回下载元数据 |
| `POST` | `/api/backup/restore` | `file` 用表单上传，`filename` 支持表单或 JSON。ZIP 仅允许 `mode=replace`。业务 JSON 支持 `replace` 和 `merge`，重复合并相同业务内容返回 `already_imported=true`。恢复前保存 `pre-restore` 安全备份。单份简历 JSON 新增一份简历。 |
| `POST` | `/api/maintenance/cleanup-exports` | Query：`keep`（0–1000，默认 100）；清理超出保留数目的历史导出文件与残留 `.part` |
| `GET` | `/backups/{filename}` | 下载指定备份包 |

### 2. 简历、版本、导入与导出（`resumes_router.py`）

| 方法 | 路径 | 主要参数 / 返回说明 |
|---|---|---|
| `GET` | `/api/templates` | 返回可用导出模板列表（5 款内置 + `custom`）及字体信息 |
| `GET` / `POST` | `/api/resumes` | 列表查询（`q`、`include_archived`、`limit`、`offset`）或新建简历（`title`、`profile`、`lang`、`tags`） |
| `GET` / `PUT` / `DELETE` | `/api/resumes/{resume_id}` | 读取详情（含 `revision`、`stats` 与 `versions`）、局部更新或级联删除简历。`PUT` 可传 `expected_revision`，过期时返回 `409 revision_conflict` 与 `current_revision` |
| `POST` | `/api/resumes/{resume_id}/duplicate` | 复制一份简历副本 |
| `GET` / `POST` | `/api/resumes/{resume_id}/versions` | 查询该简历全部版本或保存新版本（支持 `name`、`template`、`lang`、`profile`、`is_default`、`custom_style`） |
| `GET` / `POST` | `/api/resumes/{resume_id}/versions/diff` | 对比任意两个版本或编辑器实时草稿（`left`、`right`、`left_profile`、`right_profile`），返回模块级差异与合并数据 |
| `POST` | `/api/resumes/{resume_id}/translate` | `{ "target_lang": "en"|"zh", "save_version": true, "use_llm": true }` 双语地道互译 |
| `GET` / `PUT` / `DELETE` | `/api/versions/{version_id}` | 读取、更新（名称/备注/默认状态/`custom_style`）或删除单个版本 |
| `GET` | `/api/resumes/{resume_id}/ai-edit-diff` | Query：`version_id`；查看 AI 修改前快照与当前内容的 Unified Diff |
| `POST` | `/api/resumes/{resume_id}/undo-ai-edit` | `{ "version_id": 12 }` 撤销对应 AI 修改并广播更新；仅当当前修订仍是该次 AI 应用后的修订时允许，否则返回 `409 revision_conflict` |
| `POST` | `/api/extract` | 表单：`file`（PDF）或 `text`；提取纯文本、高频关键词、版面特征与 ATS 检查结果 |
| `POST` | `/api/resumes/import`、`/import/async` | 表单：`file`（`.pdf`/`.docx`/`.md`/`.txt`/`.json`）或 `text`、`create`、`title`、`use_llm`；同步解析入库或创建异步任务。相同输入与解析选项重复提交时复用已有简历并返回 `reused`，同时返回 `import_receipt` |
| `POST` | `/api/resumes/import/confirm` | 预览后确认创建：`{ "receipt": "...", "profile": {...}, "title": "...", "source": "...", "confidence": 88 }`；与直接导入共用幂等回执，重复确认返回 `reused=true` |
| `POST` | `/api/export/auto-fit` | 传入简历来源 + `target_pages`（1–3）+ 初始 `custom_style`，返回自适应收敛后的 `custom_style` 与页数 |
| `POST` | `/api/export/{kind}`、`/export/{kind}/async` | `kind` 取 `pdf` \| `docx` \| `both`；传入简历来源、`template`、`lang`、`custom_style`、`save_version` 等生成导出文件 |
| `GET` | `/api/versions/{version_id}/export` | Query：`fmt=pdf|docx|both`、`template`、`lang`；直接下载指定版本的导出文件 |
| `GET` / `DELETE` | `/api/exports`、`/api/exports/{filename}` | 列出或删除 `data/exports/` 下的导出产物 |
| `GET` | `/api/exports/{filename}/preview` | Query：`page`（1–100）；返回指定 PDF 页的 `image/png` 预览图 |
| `GET` | `/files/{filename}` | 下载生成的 PDF 或 DOCX 文件 |

### 3. 诊断、匹配、AI 智能体与模拟面试（`ai_router.py`）

| 方法 | 路径 | 主要参数 / 返回说明 |
|---|---|---|
| `POST` | `/api/profile/validate` | 归一化校验 `profile` 并返回完整度、量化率等统计信息 |
| `POST` | `/api/analyze` | 简历来源 + 可选 `jd_text`；返回完整度、量化明细、空泛词、逐条要点问题与 ATS 检查 |
| `POST` | `/api/match` | 简历来源 + `jd_text` 或 `job_id`（可选 `save_job=true`）；返回四维匹配总分、命中/缺失词与建议 |
| `POST` | `/api/coverage` | 简历来源 + `jd_text`；返回关键词覆盖率与语义相似度详情 |
| `POST` | `/api/resumes/{resume_id}/tailor` | 简历来源（`profile` / `version_id` / `resume_id`）+ `jd_text` 或 `job_id`、`keep_ratio`（0.2–1.0）、`max_bullets`、`save_version`；按 JD 相关性裁剪重排要点。`profile` 草稿优先于 `version_id`；另存新版本时继承来源版本的 `template / lang / custom_style`，不修改主简历 |
| `POST` | `/api/rewrite` | `mode`（`bullets` \| `summary` \| `followups`）+ 简历来源 + `jd_text` + `use_llm`；生成要点改写、简介润色或 HR 追问。基于主简历生成要点改写时会附带 `source_resume_id` 与 `resume_revision` |
| `POST` | `/api/resumes/{resume_id}/apply-rewrite` | `{ "path": "experiences.0.bullets.1", "text": "...", "expected_text": "原要点", "expected_revision": 3 }` 将单条改写写回简历；修订或原要点已变化时返回 `409 revision_conflict` |
| `POST` | `/api/ai/analyze` | 简历来源 + `jd_text` 或 `job_id` + `use_llm`；产出结构化岗位竞争力诊断报告 |
| `POST` | `/api/agent/review`、`/review/upload` | 对已有简历、粘贴文本或上传的多格式简历文件执行全面审阅，并自动开启可写智能体会话 |
| `POST` | `/api/ai/pitch` | 简历来源 + `jd_text`/`job_id` + `kind`（`greeting` \| `referral` \| `cover_letter`）+ `lang`；生成求职沟通话术 |
| `GET` / `POST` | `/api/ai/sessions` | 列出或新建绑定简历与 JD 的多轮 AI 对话会话 |
| `GET` / `DELETE` | `/api/ai/sessions/{session_id}` | 获取会话历史消息、工具执行记录、待确认 `proposals` 与当前可撤销 `snapshot_version_id`，或删除会话 |
| `POST` | `/api/ai/sessions/{session_id}/messages`、`/messages/stream` | 发送用户指令（同步或 SSE）。`stage_writes` 默认 `true`，写工具先生成待确认提案；传 `false` 时保持旧式直接落库兼容路径 |
| `POST` / `DELETE` | `/api/ai/sessions/{session_id}/proposals/{proposal_id}[/apply]` | `POST .../apply` 按基准修订确认应用提案；`DELETE` 放弃提案。过期应用返回 `409 revision_conflict` |
| `GET` / `POST` | `/api/interviews` | 列出模拟面试历史或启动新面试（`style`：`tech` \| `hr` \| `pressure`） |
| `GET` / `DELETE` | `/api/interviews/{session_id}` | 读取模拟面试详情与总评报告，或删除会话 |
| `POST` | `/api/interviews/{session_id}/answer`、`/answer/stream` | 提交本轮回答，获取 STAR 评分与下一问（同步或 SSE 流式） |
| `POST` | `/api/interviews/{session_id}/finish`、`/archive` | 提前结束生成综合复盘报告；将复盘结论归档至指定投递记录 |

### 4. 岗位库、浏览器扩展、看板与全文检索（`jobs_apps_router.py`）

| 方法 | 路径 | 主要参数 / 返回说明 |
|---|---|---|
| `GET` / `POST` | `/api/jobs` | 列表查询（`q`、`limit`、`offset`）或去重录入岗位（`company`、`title`、`city`、`salary`、`url`、`raw_text`） |
| `GET` / `DELETE` | `/api/jobs/{job_id}` | 查看或删除单个岗位 |
| `POST` | `/api/jobs/import` | `{ "items": [...], "adapter": "json" }` 批量去重导入岗位 |
| `POST` | `/api/jobs/rank`、`/rank/async` | 按指定简历对岗位库批量测算匹配度并降序排列（支持 `keyword`、`city`、`min_score` 过滤） |
| `GET` | `/api/jobs/adapters` | 查看岗位导入适配器列表 |
| `POST` | `/api/jobs/clip` | 浏览器书签跨域剪藏岗位，使用 `X-Integration-Token` 携带书签剪藏令牌 |
| `POST` / `DELETE` | `/api/extension/credentials`、`/api/extension/credentials/{client}` | 工作台签发或撤销专用令牌。`client` 为 `extension` 或 `bookmarklet`，`scopes` 可选 `match`、`clip`、`autofill`，书签只支持 `clip` |
| `POST` | `/api/extension/match-preview` | 扩展使用 `X-Integration-Token` 测算岗位匹配。`save_job` 或 `create_todo` 另要求剪藏授权 |
| `GET` | `/api/extension/resumes` | 扩展使用 `X-Integration-Token` 读取当前权限与可选择的简历 ID、标题 |
| `GET` | `/api/extension/autofill-profile` | 使用具备 `autofill` 权限的 `X-Integration-Token`，按逗号分隔的 `fields` 取已请求的字段。可指定 `resume_id` 或 `version_id` |
| `GET` | `/api/extension/package.zip` | 动态打包下载 `extension/` 目录下的 Chrome/Edge MV3 扩展 ZIP 包 |
| `GET` / `POST` | `/api/applications` | 列表支持 `status`、`q`、`resume_id`、`limit`、`offset`。创建支持 `auto_match`，优先使用显式选中的同一简历版本。 |
| `GET` | `/api/applications/board` | 返回六阶段分页首屏、匹配筛选条件的完整列计数及当前状态统计。每列继续通过投递列表接口加载。 |
| `GET` / `PUT` / `DELETE` | `/api/applications/{app_id}` | 查看、更新（状态流转、`sort_order`、跟进动作与时间等）或删除投递记录 |
| `POST` | `/api/applications/{app_id}/move` | 传目标 `status` 和可选 `before_id`。在指定卡片之前插入，省略时放到目标列末尾。 |
| `GET` | `/api/applications/{app_id}/submission/export` | 将留存的投递简历重新渲染为 `fmt=pdf` 或 `fmt=docx`，然后返回下载跳转。 |
| `GET` / `POST` | `/api/applications/{app_id}/timeline`、`/events` | 读取投递详情及时间线，或追加自定义跟进事件 |
| `GET` | `/api/timeline` | 查询全局或指定 `resume_id` 的操作时间线 |
| `GET` / `POST` | `/api/search`、`/api/search/reindex` | 全局全文检索（`q`、`entity`、`limit`）与单事务批量重建 FTS5 索引 |

投递详情中的 `submission_snapshot` 在首次登记投递时生成，包含当时的 JD、简历内容、版式和匹配依据。升级前已投出的记录可能没有这个字段的内容。

---

## 四、流式事件与 WebSocket 协议

### 1. 智能体对话流（`POST /api/ai/sessions/{id}/messages/stream`）
响应类型为 `text/event-stream`，每个事件块格式为 `event: <类型>\ndata: <JSON>\n\n`：
- `start`：`{"event": "start", "session_id": "...", "user_message_id": 1}`
- `tool`：`{"event": "tool", "tool": {"name": "update_bullet", "label": "改写要点", "ok": true, "result": {...}}}`
- `chunk`：`{"event": "chunk", "delta": "逐段生成的回复文本"}`
- `done`：`{"event": "done", "reply": "...", "message": {...}, "tools": [...], "snapshot_version_id": null, "proposal": {...}}`；直接写入模式下 `snapshot_version_id` 非空且 `proposal` 为 `null`
- `error`：`{"event": "error", "error": "错误说明", "snapshot_version_id": null}`

### 2. 模拟面试问答流（`POST /api/interviews/{id}/answer/stream`）
- `evaluation`：`{"event": "evaluation", "evaluation": {"score": 82, "star_check": {...}, "strengths": [...], "improvements": [...], "sample_answer": "..."}}`
- `delta`：`{"event": "delta", "content": "面试官回应与追问片段"}`
- `done`：`{"event": "done", "interviewer_reply": "...", "completed": false, "session": {...}}`

### 3. 任务与实时通知通道（`GET /ws`）
- 连接建立后立即推送：`{"type": "snapshot", "tasks": [...]}`
- 任务状态变更推送：`{"type": "task.update" | "task.done" | "task.failed", "task": {...}}`
- AI 后台改简历通知：`{"type": "resume_updated", "resume_id": 1, "source": "ai_edit" | "ai_undo", "message": "..."}`
- 空闲保活帧（每 25 秒）：`{"type": "ping"}`

---

## 五、脚本调用示例

### PowerShell
```powershell
$base = "http://127.0.0.1:8765"

# 1. 创建简历
$createBody = @{
  title   = "张三 - Python 后端工程师"
  lang    = "zh"
  profile = @{
    basics      = @{ name = "张三"; headline = "Python 后端"; email = "zs@example.com" }
    experiences = @(@{ company = "星云科技"; title = "后端开发"; bullets = @("重构异步导出队列，吞吐量提升 3 倍") })
    skills      = @(@{ group = "后端"; items = @("Python", "FastAPI", "Redis") })
  }
} | ConvertTo-Json -Depth 10

$res = Invoke-RestMethod "$base/api/resumes" -Method Post -ContentType "application/json; charset=utf-8" -Body $createBody
$rid = $res.data.id

# 2. 针对岗位 JD 计算匹配度
$matchBody = @{ resume_id = $rid; jd_text = "招聘 Python 后端工程师，熟悉 FastAPI、Redis 与高并发服务优化" } | ConvertTo-Json
Invoke-RestMethod "$base/api/match" -Method Post -ContentType "application/json; charset=utf-8" -Body $matchBody
```

### curl
```bash
curl -sS -X POST http://127.0.0.1:8765/api/export/pdf \
  -H "Content-Type: application/json" \
  -H "Origin: http://127.0.0.1:8765" \
  -d '{"resume_id": 1, "template": "cn_modern", "lang": "zh"}'
```

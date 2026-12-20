# 系统架构与工程设计（Architecture & Design）

本文档阐述 **AI 求职工作台** 的整体架构、模块职责划分、数据库模型、关键工程决策以及安全隐私边界。

---

## 一、系统架构总览

项目采用 **单进程本地优先（Local-First）单体架构**：后端基于 FastAPI 提供统一 JSON API、SSE 流式输出、WebSocket 进度广播与静态 SPA 托管；前端基于 Vue 3 + Element Plus 构建单页应用；持久化层采用开启 WAL 模式的本机 SQLite（含 FTS5 `trigram` 全文检索引擎）。

```mermaid
flowchart TB
    subgraph Client["客户端层"]
        SPA["Vue 3 + Element Plus SPA (/app/)"]
        EXT["Chrome/Edge MV3 扩展 & 书签小工具"]
    end

    subgraph Server["FastAPI 后端服务 (app/)"]
        SEC["安全层: AccessTokenMiddleware + OriginGuardRoute"]
        RTR["领域路由层: system / resumes / ai / jobs_apps / pages"]
        SVC["业务服务层: repository / search / version_diff / backup\npdf_import / exporting / matching / rewrite\nai_analysis / agent_review / ai_chat / ai_tools / pitch / mock_interview"]
        ENG["核心引擎层: analysis (离线算法) / render (PDF & DOCX) / tasks (异步队列)"]
        LLM["外部连接层: app/llm.py (纯标准库 HTTP/SSE 客户端)"]
    end

    subgraph Storage["本地存储目录 (data/)"]
        DB[("SQLite WAL + FTS5\n(app.db)")]
        FS["文件系统\nconfig.json / exports/ / backups/"]
    end

    subgraph Remote["可选外部服务"]
        API["OpenAI 兼容 LLM / Embedding 服务"]
        OCR["本机 Tesseract OCR (可选)"]
    end

    SPA <-->|"REST JSON / SSE / WebSocket"| SEC
    EXT <-->|"CORS + PNA 预检"| SEC
    SEC --> RTR --> SVC
    SVC --> ENG
    SVC --> LLM
    SVC <--> DB
    ENG <--> FS
    LLM -.->|"可选 HTTPS (超时/异常自动回退)"| API
    SVC -.->|"扫描件兜底"| OCR
```

---

## 二、分层模块职责

### 1. 后端模块（`app/`）
- **入口与基础设施**：
  - `cli.py` / `run.py`：命令行参数解析、数据目录与启动横幅初始化、Uvicorn 宿主启动。
  - `main.py`：应用生命周期管理（建表迁移、残留 `.part` 清理、演示数据按需注入、任务消费者启停与数据库连接关闭）及统一 `/api/*` JSON 异常信封处理。
  - `config.py`：默认配置合并、原子写盘、环境变量密钥覆盖（内存态不落盘）与公钥脱敏输出。
  - `security.py`：可选访问口令中间件（`hmac.compare_digest` 防时序侧信道）、WebSocket 同源校验及扩展接口 CORS / Private Network Access 预检处理。
  - `tasks.py`：有界内存队列（上限 50）+ 线程池执行后台导出/导入/批量匹配任务，持久化至 `tasks` 表（自动裁剪保留最近 500 条历史）并通过 `/ws` 实时广播；排队任务被拒绝或停机中断时执行文件清理回调。
- **模块化路由层（`app/routers/`）**：
  - `common.py`：`OriginGuardRoute` 同源写请求防护、跨域集成白名单、`ok()`/`fail()` 标准响应封装、上传大小流式限制（12 MiB）与解析后自动清理。
  - `system_router.py`：健康检查、单次快照总览聚合、历史投递漏斗、任务状态、口令登录登出、配置管理、模型连通性测试与备份热恢复。
  - `resumes_router.py`：简历与版本 CRUD、修订号保护、结构化版本对比、中英互译、AI 修改提案确认与撤销、多格式导入及幂等确认、一页自适应、PDF/Word 导出与带内存 LRU 缓存的页面 PNG 预览。
  - `ai_router.py`：规则诊断、匹配打分、AI 深度分析、智能体简历审阅、打招呼/求职信生成、流式 AI 对话与流式模拟面试。
  - `jobs_apps_router.py`：岗位去重入库与批量排序、最小权限浏览器集成接口、投递看板筛选分页与排序流转、投递材料重导出、时间线与全局全文检索。
  - `pages.py`：托管 `frontend/dist`（含静态资源路径穿越校验）、旧路径 `307` 兼容跳转、导出与备份文件下载及 `/ws` 端点。
  - `api.py`：组合上述四个业务子路由并导出公共请求模型与处理函数符号，保持测试与外部调用向后兼容。
- **业务服务与渲染层（`app/services/` & `app/render/`）**：
  - `repository.py` + `version_diff.py` + `search_service.py` + `backup_service.py`：按职责拆分核心数据仓储、模块级 Diff、批量关联补全检索与带预备快照的在线热恢复；恢复时校验表结构、关联关系和压缩规模，并重新映射 JSON 历史引用。
  - `resume_importing.py` + `integration_access.py` + `ai_changes.py`：分别负责跨同步/异步/预览确认共享的导入幂等回执、带 scopes 与客户端绑定的可撤销集成令牌，以及 AI 修改提案的并发校验、快照、审计与撤销。
  - `analysis.py` + `semantic.py`：纯离线可复现的技能同义词覆盖、TF-IDF 余弦相似度、量化信号与空泛词检测、ATS 检查、JD 动态裁剪，以及带会话级总时间预算与自动整体回退的 Embedding 相似度计算。
  - `render/`：基于 ReportLab Platypus 的多版式矢量 PDF 渲染（`cn_pro` / `en_min` / `custom` 样式集解耦）与基于 `python-docx` 的 Word 渲染，内置 EXIF 自动摆正、WebP 转码与公网 IP 校验的头像加载器。

### 2. 前端架构（`frontend/`）
- **组件化与按需构建**：基于 Vue 3 `<script setup>` 与 Vite 6，使用 `unplugin-vue-components` + `unplugin-auto-import` 按需引入 Element Plus 组件及样式；通过 `manualChunks` 将图标与基础工具库独立分包，表格与日期选择器随业务路由懒加载，首屏主包控制在 ~185 KB（gzip ~64 KB）。
- **设计令牌体系**：`tokens.css`（色彩、圆角、阴影、字号刻度）→ `spa.css`（版式原语与安全 Markdown 样式）→ `element-theme.css`（Element Plus 主题变量深度定制），保证桌面端、平板端（侧栏自动收起为 `68px` 图标轨）与手机端（Teleport 抽屉导航 + 自适应栅格）视觉体验一致。
- **实时状态协同**：`stores/tasks.js` 维护单条带指数退避重连的 `/ws` 连接，统一驱动右上角任务中心进度条，并在智能体后台修改简历后向打开中的编辑器推送 `resume_updated` 刷新提醒，防止旧草稿覆盖新修改。

---

## 三、数据库模型与全文检索设计

SQLite 连接采用线程本地存储（`threading.local`），开启以下性能与并发安全参数：
- `PRAGMA journal_mode = WAL`（读写并发不互锁）
- `PRAGMA synchronous = NORMAL`、`PRAGMA temp_store = MEMORY`、`PRAGMA busy_timeout = 10000`
- `db.tx()` 提供基于 `BEGIN IMMEDIATE` 与深度计数的**可重入事务上下文**，确保嵌套调用链（如创建简历自动生成默认版本并更新全文索引）原子提交或整体回滚；`db.read_snapshot()` 为总览页多表聚合提供一致读快照。

```mermaid
erDiagram
    resumes ||--o{ versions : "拥有多个快照"
    resumes ||--o{ applications : "投递使用"
    versions ||--o{ applications : "精确关联版本"
    job_descriptions ||--o{ versions : "定向定制"
    job_descriptions ||--o{ applications : "关联并快照 JD"
    applications ||--o{ timeline_events : "流转与备注日志"
    resumes ||--o{ timeline_events : "编辑与导出日志"
    resumes ||--o{ ai_sessions : "绑定智能体会话"
    ai_sessions ||--o{ ai_messages : "多轮消息与工具记录"
    resumes ||--o{ ai_resume_changes : "AI 修改提案与快照"
    versions ||--o| ai_resume_changes : "修改前快照"
    resumes ||--o{ resume_import_receipts : "导入幂等回执"
    resumes ||--o{ interview_sessions : "模拟面试简历快照"
    applications ||--o{ interview_sessions : "归档面经复盘"
    interview_sessions ||--o{ interview_turns : "逐轮问答与 STAR 评分"
```

**全文检索（FTS5 `trigram`）**：
- SQLite 默认的 `unicode61` 分词器会将连续汉字按单字或整段切分，导致「分库分表」「高并发」等中文技术词漏检。本项目统一使用 `USING fts5(..., tokenize='trigram')` 建立 `search_index` 虚表（覆盖 `resume`、`version`、`job`、`application` 四类实体）。
- 对于长度 `>= 3` 的查询走 FTS5 毫秒级索引匹配；少于 3 个字符的短词（如 `"Go"`、`"C#"`）或无 FTS5 环境自动无缝退回带通配符转义的 `LIKE` 检索。
- 搜索结果摘要生成严格遵循 **「先对原始正文与高亮词分别做 HTML 实体转义，再单趟正则插入 `<mark>` 标签」** 的顺序，从根源杜绝存储型 XSS 与实体标签破坏。

---

## 四、核心工程决策

1. **确定性算法打底，大模型只做增量表达**：匹配总分、覆盖率、量化率始终由本地确定性算法计算（权重透明：关键词 `42%` + 核心技能 `18%` + 语义相似度 `25%` + 量化程度 `15%`），杜绝大模型“每次刷新分数乱跳”。LLM 未配置或调用异常时自动降级规则引擎并在 `warnings` 中明确告知。
2. **批量语义计算的故障熔断回退**：`SemanticSession` 为单次分析或岗位批量排序设置总耗时预算；一旦某次远程 Embedding 请求超时或认证失败，立即中止后续远程重试并将整批岗位统一切回本地 TF-IDF 重算，确保排序口径一致且界面不卡死。
3. **AI 改简历的“先提案、后确认”修订协议**：对话工具先在同一份内存草稿上执行，并把待确认提案与差异展示给用户。确认应用时，系统以 `resumes.revision` 做乐观并发校验，在同一事务内保存修改前快照、更新正文并记录 `ai_resume_changes` 审计；若期间有手工保存或其他 AI 提案，过期提案会返回冲突，不会覆盖较新的修改。同一会话仍通过包装了 `WeakValueDictionary` 的会话锁串行化执行。
4. **语言与版式解耦 + 二遍矢量渲染**：模板 ID 仅决定版式结构，字体按实际文本语言自动选用系统 CJK 子集字体（微软雅黑 / 思源黑体 / 宋体等三级降级）；为支持页脚「第 X / Y 页」，ReportLab 执行两遍独立构建（每次重新实例化 Flowables），并通过 `.part` 临时文件 + `os.replace` 保证导出文件原子可见。
5. **投递证据随时间冻结**：投递从待办进入已投（或首次记录投递日期）时固化 JD、简历内容、版本、版式与匹配依据；之后修改岗位库、简历或版本都不改写历史证据，投递复盘仍按原材料重新导出。看板按列服务端分页，并用连续排序值避免大量卡片拖拽时反复重排。

---

## 五、安全与隐私边界

| 风险面 | 防护实现 |
|---|---|
| **跨站请求与浏览器集成** | 普通写请求的 `Origin` 必须与工作台同源。扩展与书签使用独立的可撤销高熵令牌，配置仅保存 SHA-256 摘要并按 `match` / `clip` / `autofill` 范围授权；填表只返回页面请求的字段。仅岗位书签剪藏与扩展匹配接口响应跨域预检。 |
| **局域网未授权访问** | `AccessTokenMiddleware` 支持环境变量或配置文件启用访问口令，覆盖 HTTP 与 `/ws` 握手，登录种下 `HttpOnly; SameSite=Lax` Cookie |
| **服务端请求伪造（SSRF）** | 简历头像外链抓取前通过 `getaddrinfo` 解析全部目标 IP，严格拦截回环、私网、链路本地、CGNAT 云元数据（`100.64.0.0/10`、`169.254.169.254`）及跨协议重定向；LLM `Base URL` 同样拦截 `file://` 与云元数据主机 |
| **任意文件读取 / 路径穿越** | `/app/assets/*`、`/files/*`、`/backups/*` 均通过 `.resolve().relative_to(...)` 严格限制在目标目录内；本地头像仅允许读取上传目录内图片格式文件 |
| **密钥泄漏防护** | 环境变量密钥不写盘；配置接口回显星号掩码；修改 `Base URL` 主机时若回传掩码自动清空旧 Key；`list_models` 跨主机探测不携带已存旧 Key；备份递归剥离 API Key、访问口令、扩展令牌及常见凭据字段，恢复时保留本机凭据 |
| **模型外发边界** | 发往对话、改写、翻译、分析、模拟面试与 Embedding 的简历采用字段白名单：结构化姓名、邮箱、手机、头像、外链和个人附加项不进入远端请求，自由文本中的已知标识与常见联系方式会脱敏；翻译后的个人信息由本地恢复。 |
| **资源耗尽防护** | 上传流式限制 `12 MiB` 且解析后即删；PDF 页数上限 `300` 页；备份上传上限 `64 MiB`，ZIP 解压前限制 1000 个条目与累计 `128 MiB` 体积并流式读取；后台队列上限 `50`；`tasks` 与 `llm_calls` 表按条数上限自动滚动清理 |

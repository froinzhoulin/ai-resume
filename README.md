# AI 求职工作台

按初始 MVP 边界实现（原始需求文档已随需求演进移除，现行设计见本文与 `docs/交付说明.md`）：**模块 1 简历生成 + 模块 2 优化分析 + 模块 3 简历管理 + 模块 4 仅做岗位匹配打分（不做投递）+ 模块 5 基础设施**。

- **本地优先**：所有数据存在 `data/` 目录的 SQLite，不上云；LLM 为可选增强，未配置时全部走内置规则引擎。
- **半自动边界**：按需求文档，平台抓取适配器与自动投递列入「待做/不做」，当前用手动投递 + 系统记录跑通闭环。

## 界面

- **可展开导航列**：6 个分组（总览 / 简历生成 / 优化分析 / 简历管理 / 岗位匹配 / 系统）各带图标与模块序号，子项用连接线体现层级；当前页所在分组自动展开，展开状态记忆在 `localStorage`。
- **整栏收起为图标列**：点侧边栏顶部箭头或按快捷键 `[` 收起，只留组图标；`/` 聚焦搜索框。窄屏（≤1080px）自动切换为抽屉式导航 + 汉堡按钮，Esc 关闭。
- **设计令牌层**：颜色 / 间距 / 字号 / 阴影集中在 `app.css` 顶部的 52 个 CSS 变量，字号收敛到 7 档（11/12/13/14/17/22/40）。
- **键盘与无障碍**：`:focus-visible` 焦点环、跳转到主内容的 skip-link、抽屉 `aria-expanded`、`prefers-reduced-motion` 与打印样式。

## 启动

```powershell
# 首次：准备依赖（已创建好的 .venv 可跳过）
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 启动
.\.venv\Scripts\python.exe run.py
# 浏览器打开 http://127.0.0.1:8765/
```

首次启动自动初始化 SQLite（含 FTS5 索引）并注入示例数据：2 份简历、3 个岗位、3 条投递记录、默认版本。

> 受限环境下 `pip` 可能因系统临时目录不可写而失败，此时用仓库自带引导脚本（它把临时目录指到 `.work/tmp`）：
> ```powershell
> .\.venv\Scripts\python.exe tools\pip_bootstrap.py install -r requirements.txt
> ```

常用参数：`--port 8766`、`--host 0.0.0.0`、`--reload`、`--open`、`--no-seed`。

## 两套前端：Vue SPA（/app）与旧版（Jinja）

| | Vue 3 SPA | 旧版 Jinja |
|---|---|---|
| 入口 | http://127.0.0.1:8765/app/ | http://127.0.0.1:8765/ |
| 技术 | Vue 3 + Vite + vue-router + Element Plus | 服务端渲染模板 + 原生 JS |
| 状态 | 两版并存，互不影响 | 同左 |

Vue 版是迁移中的新界面，**旧版保留为回退路径**——`/resumes`、`/analyze` 等原路由不受影响。

**UI 组件库**：Element Plus（按需自动引入，主题色对齐项目设计令牌 `--c-brand #1f4e79`）。
主题定制在 `frontend/src/styles/element-theme.css`；侧栏、任务抽屉、顶栏在 `frontend/src/components/`。

前端改动后需要重新构建（产物在 `frontend/dist`，已被 .gitignore 忽略）：

```powershell
cd frontend
npm install          # 首次
npm run build        # 产出 frontend/dist
cd ..
```

开发模式（热更新，代理 /api 与 /ws 到本地服务）：

```powershell
cd frontend
npm run dev          # http://127.0.0.1:5173/app/
```

> `npm install` 在受限环境下可能因临时目录不可写失败，把缓存指到工作区即可：
> `npm install --cache ..\.work\npm-cache`

## 自检

```powershell
# 0) 单元/集成测试（离线，独立临时数据目录，不碰 data/ 与 .work/）
.\.venv\Scripts\python.exe -m pytest

# 1) 核心链路（离线，不启服务）：建库→录入→导出→反向解析→匹配→版本→检索→备份
.\.venv\Scripts\python.exe smoke.py

# 2) HTTP 层（需先启动服务）：页面路由 + 全部 API + 文件下载 + WebSocket 握手
.\.venv\Scripts\python.exe tools\http_check.py

# 3) 专项回归（需先启动服务）：导出原子写 / PDF 四种版式解析 / 投递 JD 快照
.\.venv\Scripts\python.exe tools\verify_fixes.py

# 4) 静态检查（pytest/ruff 属开发依赖：pip install -r requirements-dev.txt）
.\.venv\Scripts\python.exe -m ruff check .

# 5) SPA 层（需先 npm run build 并启动服务）：Vue 产物可访问性 + 路由回落 + 依赖端点
.\.venv\Scripts\python.exe tools\spa_check.py
```

当前结果：`pytest` 46 用例、`smoke.py` 92 项、`tools/http_check.py` 83 项、`tools/verify_fixes.py` 14 项、`tools/spa_check.py` 23 项全部通过，`ruff check` 0 告警。

## 需求覆盖

| 编号 | 需求 | 实现位置 / 端点 |
|---|---|---|
| 1.1 | 结构化录入（经历/项目/技能/教育/证书 → JSON） | `/resumes/new`、`/resumes/{id}`、`GET/POST/PUT/DELETE /api/resumes`、`app/schemas.py` |
| 1.2 | 多模板渲染 → PDF | `POST /api/export/pdf`、`GET /api/versions/{id}/export?fmt=pdf`、`app/render/` |
| 1.3 | 针对岗位动态裁剪 bullet points | `POST /api/resumes/{id}/tailor`、`analysis.tailor_profile` |
| 1.4 | Word（.docx）导出 | `POST /api/export/docx`、`GET /api/versions/{id}/export?fmt=docx` |
| 1.5 | 中英文模板 | `cn_pro` / `en_min` 模板 + 中英文字段与标签 |
| 1.5+ | 简历照片（可选） | 编辑器上传（前端裁方 + 压缩为 data URL）或填图片 URL；`app/render/photo.py` 等比嵌入 PDF，留空即不显示 |
| 1.6 | 一键导入 PDF 反向解析 | `/import`、`POST /api/resumes/import`（含 `?async` 后台任务） |
| 2.1 | PDF 文本提取 | `POST /api/extract`、`services/pdf_import.py`（PyMuPDF） |
| 2.2 | 扫描件 OCR 兜底 | 设置页启用后走 `pytesseract`（可选依赖，准确率受限） |
| 2.3 | 关键词覆盖率检测 | `POST /api/match`、`POST /api/coverage`（`coverage` 字段） |
| 2.4 | 语义相似度评分 | 同上（TF-IDF 余弦 + 技能同义词命中，离线可用） |
| 2.5 | 量化影响检测 | `POST /api/analyze`（`quantification`） |
| 2.6 | 空泛词 / AI 腔 / 无数据 bullet 诊断 | 同上（`cliches`、`bullets[].issues`） |
| 2.7 | 每条问题附「HR 可能追问」 | `POST /api/rewrite`（`mode=followups`，LLM 优先 + 规则兜底） |
| 2.8 | ATS 兼容性检测 | `POST /api/analyze`（`ats`）；上传 PDF 时基于版面结构判断 |
| 2.9 | 改写建议并一键替换 | `POST /api/rewrite`、`POST /api/resumes/{id}/apply-rewrite` |
| 2.10 | 行业定制评分模型 | 待做（需标注数据） |
| 3.1 | 多版本存储与命名 | `GET/POST/PUT/DELETE /api/resumes/{id}/versions`、`/api/versions/{id}` |
| 3.2 | 版本与投递记录关联 | `applications.version_id`、详情页「使用的简历版本」 |
| 3.3 | 投递状态看板 | `/board`、`GET /api/applications/board`，拖拽即改状态 |
| 3.4 | 时间线 / 操作日志 | `GET /api/applications/{id}/timeline`、`timeline_events` 表 |
| 3.5 | 全文检索历史简历 | `/search`、`GET /api/search`（SQLite FTS5 trigram） |
| 3.6 | 多端同步 | 待做（本地优先，不做） |
| 4.1 | 岗位抓取 | 待做；现支持手动粘贴 + `POST /api/jobs/import` 批量导入 |
| 4.2 | 岗位去重与归一化 | `POST /api/jobs`（公司+岗位+城市指纹唯一） |
| 4.3 | 岗位-简历匹配打分排序 | `POST /api/jobs/rank`、`POST /api/match`（可带 `job_id`） |
| 4.4 | 站点适配器架构（可插拔） | `services/matching.py::JobAdapter`、`GET /api/jobs/adapters` |
| 4.5–4.8 | 半自动投递 / Cookie / 验证码 / 邮件兜底 | 待做（第二阶段，预留接入点） |
| 4.9 | 全自动无人值守投递 | 主动不做（封号 + 合规风险） |
| 4.10 | 每日投递上限 + 随机延迟 | 参数已在设置页预留（`delivery`） |
| 5.1 | 本地数据库（SQLite） | `app/db.py`、`data/app.db` |
| 5.2 | 任务队列 + WebSocket 进度推送 | `app/tasks.py`、`ws://…/ws`、页面右下角「任务」抽屉 |
| 5.3 | LLM 接入（OpenAI 兼容 / 本地模型） | `/settings`、`app/llm.py`（纯 urllib，无第三方依赖） |
| 5.4 | 数据导出 / 备份 | `POST /api/backup`（ZIP）、`POST /api/backup/export-json` |
| 5.5 / 5.6 | 用户认证 / 多租户 | 待做（本地单用户，超出范围） |

## 目录结构

```
app/
  main.py            FastAPI 装配（lifespan 建库 + 注入示例数据 + 启动任务队列）
  config.py          路径与配置读写（data/config.json）
  db.py              SQLite 连接、Schema、FTS5(trigram) 索引与迁移
  schemas.py         简历 JSON 结构：归一化 / 纯文本化 / 统计
  lexicon.py         技能同义词、空泛词、量化信号、ATS 风险词库
  analysis.py        2.3/2.4/2.5/2.6/2.8 + 4.3 打分 + 1.3 裁剪算法
  llm.py             5.3 OpenAI 兼容客户端（chat / chat_json / 审计）
  tasks.py           5.2 任务队列 + WebSocket 广播
  seed.py            首次启动示例数据
  render/            1.2/1.4/1.5 渲染层
    fonts.py         中文字体解析（本机 TTF/TTC → CID → Helvetica 三级降级）
    base.py          样式、语言选择、通用 flowable
    cn_pro.py        中文专业版模板
    en_min.py        English Minimal 模板
    pdf.py           PDF 入口（两遍渲染写入准确总页数）
    docx.py          Word 导出
  services/
    repository.py    简历 / 版本 / 投递 / 时间线 / 检索 / 备份 仓储
    pdf_import.py    1.6 反向解析 + 2.1 文本提取 + 2.2 OCR
    exporting.py     导出落盘与文件管理
    matching.py      4.2 去重归一化 / 4.3 排序 / 4.4 适配器
    rewrite.py       2.7 HR 追问 + 2.9 改写建议（LLM + 规则兜底）
  routers/
    api.py           HTTP API
    pages.py         页面路由 + WebSocket
  templates/         Jinja2 页面
  static/            原生 CSS / JS（无构建步骤）
frontend/
  package.json        前端依赖与脚本（Vue 3 / Vite / Element Plus）
  vite.config.js      构建配置：/app 前缀、Element Plus 按需自动引入、dev 代理
  src/
    main.js           入口：引入全局样式并挂载
    App.vue           外壳：侧栏 + 顶栏 + 内容区 + 任务抽屉
    api.js            api() 封装（JSON 信封 + 网络异常兜底）
    router.js         路由表（/app 前缀，视图懒加载）
    styles/
      element-theme.css  Element Plus 主题定制（对齐项目设计令牌）
      spa.css            布局原语（.spa-page/.spa-card/.spa-stat…）
    components/       SideNav / TaskDrawer / ToastHost
    stores/tasks.js   任务中心：WebSocket + 指数退避重连 + toast
    views/            11 个页面视图
tools/
  http_check.py      HTTP 层端到端校验
  pip_bootstrap.py   受限环境下的 pip 引导
  spa_check.py       Vue SPA 层校验（产物可访问性 + 组件库产物）
smoke.py             核心链路自检
```

## 数据与隐私

| 路径 | 内容 |
|---|---|
| `data/app.db` | SQLite 主库（含 FTS5 索引） |
| `data/config.json` | LLM / OCR / 渲染配置（API Key 仅存本机，接口返回时脱敏） |
| `data/exports/` | 导出的 PDF / DOCX |
| `data/backups/` | ZIP 备份与 JSON 全量导出 |
| `data/uploads/` | 上传的 PDF 原件 |

## 技术与实现要点

- **不引入重量级依赖**：PDF/Word 用 ReportLab + python-docx；匹配用同义词词库 + TF-IDF 余弦（离线、无 embedding 服务）；LLM 客户端仅用标准库 `urllib`。
- **中文字体**：自动探测本机 `msyh.ttc` / `simsun.ttc` / `Deng.ttf` / 思源等并嵌入，PDF 在任意阅读器显示一致；无中文字体时降级到 CID 字体。
- **PDF 可被 ATS 解析**：输出矢量文本而非图片，`/api/analyze` 会据此做 ATS 启发式检查。
- **检索**：FTS5 使用 `trigram` 分词器——`unicode61` 会把中文拆成单字导致「分库分表」查不到；少于 3 字符的查询自动退回 LIKE。
- **LLM 降级**：任何 LLM 失败都会在响应体里说明原因并改用规则结果，功能不中断；调用记录写入 `llm_calls` 表，设置页可查。
- **语言与模板解耦**：`en_min` 是版式风格而非语言开关；中文内容即使选用 `en_min` 也使用中文字体，仅小标题按英文渲染，避免汉字变豆腐块。
- **照片完全可选且不阻断导出**：`basics.photo` 支持 data URL / 图片 URL / 本地路径；渲染时按 23×29mm 框等比缩放（不变形），路径失效、格式不支持、外链不可达时**静默跳过**，绝不因为一张照片让整份简历导出失败。Word 导出不含照片。
- **排版分层**：头部（文字 + 可选照片 + 强调线）→ 章节标题（标题 + 细线，整体不可分割）→ 条目（标题行 / 概述 / 要点 / 技术栈）→ 要点悬挂缩进（换行与首行文字对齐）。
- **行内加粗用显式字体名**：中文字体以自定义名注册 TTFont，未注册 bold 家族映射，`<b>` 会被 ReportLab 静默忽略；统一通过 `base.strong()` 输出 `<font name="…">`。

## 已知限制（与需求文档的「能做但质量受限」一致）

- **PDF 反向解析**：多栏、表格、图标排版会丢失结构，扫描件需 OCR；返回置信度、未识别片段与手动修正入口。
- **OCR**：需本机安装 `tesseract` 并额外安装 `pytesseract pillow`，准确率取决于图像质量。
- **ATS 检测**：仅做启发式（分栏、表格线、字体数量、页眉页脚、图片占比、字号），不是真实 ATS 引擎。
- **语义相似度**：默认统计模型（离线可复现），未启用 Sentence-BERT / embedding；需要更强语义时可接 LLM 或向量模型。
- **岗位抓取与自动投递**：未实现，接口（`JobAdapter`）已预留。
- **照片不参与 Word 导出**：`.docx` 仅导出文字内容；若必须带照片，请用 PDF 导出。

## 不做（按需求文档）

模块 4 的自动投递（4.9 主动放弃）、多端同步、多租户、认证、行业定制评分模型。

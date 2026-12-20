# AI 求职工作台（AI Resume Workbench）

一个**本地优先（Local-First）**的单用户求职全流程工作台。将结构化简历管理、多版式 PDF/Word 导出、岗位 JD 匹配诊断、AI 智能体改简历、流式模拟面试、投递进度看板与浏览器剪藏扩展整合在同一套轻量本机服务中。

所有简历、岗位与投递数据默认保存在本地 SQLite 数据库；外部大模型（OpenAI 兼容接口）与向量 Embedding 均为**可选增强**——即使完全离线或未配置 API Key，本地规则引擎、匹配打分、全文检索与多模板文档导出依然完整可用。

---

## 核心特性

| 模块 | 核心能力 |
|---|---|
| **简历工坊与多格式导入** | 结构化双语简历编辑（基本信息、经历、项目、教育、技能、证书、奖项、语言、自定义章节）与 JSON 源码双向同步；支持 `.pdf`（含可选扫描件 OCR）、`.docx`、`.md`、`.txt`、`.json` 导入及可选大模型智能结构化还原 |
| **多版本对比与双语互译** | 单份简历可保存多个命名版本快照并绑定投递记录；支持任意两版本或编辑器实时草稿按模块可视化 Diff 与一键局部合并；支持保护隐私字段的中英文地道互译 |
| **多模板导出与一页自适应** | 内置 `cn_pro`、`cn_modern`、`cn_compact`、`cn_warm`、`en_min` 五款矢量版式与 `custom` 可视化定制模板（布局、字族、配色、间距、页边距）；支持**一页纸自动缩放（Auto-Fit）**、真实多页 PNG 预览及 PDF / Word 双格式原子导出 |
| **JD 匹配与要点诊断** | 技能同义词归一覆盖率、TF-IDF / 可选 Embedding 语义相似度、量化率检测、空泛词/弱动词识别、ATS 版面风险启发式检查、按 JD 动态裁剪要点与一键替换改写 |
| **AI 智能体与模拟面试** | 支持任意 OpenAI 兼容模型服务；提供岗位深度分析、BOSS/内推/求职信话术生成、支持 10 项工具调用的流式对话改简历（先展示差异提案，确认后原子保存快照并按修订号保护撤销），以及技术面 / HR 面 / 压力面流式模拟面试（逐轮 STAR 诊断 + 关联已有投递归档） |
| **投递看板与跟进提醒** | 六阶段拖拽看板（待投 / 已投 / 已读 / 面试 / Offer / 已拒，支持服务端筛选分页、跨列流转与同列拖拽排序）、首次登记投递时固化 JD / 简历内容 / 版式快照并支持复盘重导出、时间线记录、历史转化统计、逾期/今日跟进提醒及标准 `.ics` 日历事件导出 |
| **全局检索与浏览器扩展** | 基于 SQLite FTS5 `trigram` 的毫秒级中文全文检索（`Ctrl+K` 全局唤起，覆盖简历、版本、岗位与投递备注）；内置书签小工具与 Chrome/Edge MV3 扩展（`extension/`），按最小权限范围授权网页 JD 剪藏、侧栏实时算分与网申表单半自动填充 |

> **合规与定位边界**：本项目不内置招聘平台爬虫、不做无人值守全自动海投，也不提供多租户云同步；所有最终投递动作均由用户本人确认完成。

---

## 快速开始

### 1. 环境要求
- **Python**：`3.11+`
- **Node.js**：`22.12+`（仅在修改或首次构建 `frontend/` 时需要；当前构建依赖声明要求 Node 22）

### 2. 安装与启动（Windows PowerShell）

```powershell
# 1) 创建虚拟环境并安装后端依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 构建前端单页应用产物（生成至 frontend/dist）
cd frontend
npm install
npm run build
cd ..

# 3) 启动本地工作台服务
.\.venv\Scripts\python.exe run.py
```

启动后浏览器访问 **<http://127.0.0.1:8765/app/>**（根路径 `/` 及旧路径会自动重定向至 `/app/`）。首次启动会自动初始化 SQLite 数据库并注入演示数据；如需空白库启动可加 `--no-seed`。

> 若受限环境下 `pip` 无法写入系统临时目录，可使用仓库内置引导脚本安装依赖：
> `.\.venv\Scripts\python.exe tools\pip_bootstrap.py install -r requirements.txt`

<details>
<summary>macOS / Linux 启动命令</summary>

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm install && npm run build)
./.venv/bin/python run.py
```
</details>

### 3. CLI 参数与开发模式

项目亦可通过 `pip install -e .` 安装后直接使用 `ai-resume` 命令启动：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--host` | `AI_RESUME_HOST` 或 `127.0.0.1` | 监听地址（设为 `0.0.0.0` 对局域网开放前请务必配置访问口令） |
| `--port` | `AI_RESUME_PORT` / `PORT` 或 `8765` | 监听端口 |
| `--reload` | 关闭 | 代码变更自动重载（仅供开发调试） |
| `--open` | 关闭 | 启动后自动在默认浏览器打开工作台 |
| `--no-seed` | 关闭 | 空库启动时不自动注入演示数据 |

**前端热更新开发模式**：后端保持运行在 `8765` 端口，另开终端执行 `cd frontend && npm run dev`，访问 <http://127.0.0.1:5173/app/>（Vite 自动将 `/api`、`/ws`、`/files`、`/backups` 代理至 `127.0.0.1:8765`，可通过 `VITE_API_TARGET` 自定义）。开发完成后运行 `npm run build` 更新正式静态产物。

---

## 配置、隐私与安全

| 配置项 / 环境变量 | 作用说明 |
|---|---|
| `AI_RESUME_HOST` / `AI_RESUME_PORT` | 自定义默认监听地址与端口（容器平台常用 `PORT` 亦自动兼容；命令行显式传参优先级更高） |
| `AI_RESUME_DATA` | 自定义本地数据根目录（默认项目下 `data/`，存放 `app.db`、`config.json`、`exports/`、`backups/`） |
| `AI_RESUME_ACCESS_TOKEN` | 启用单用户访问口令（高于 `data/config.json` 中的 `access_token`）；启用后未登录请求将被拦截 |
| `AI_RESUME_LLM_API_KEY` | 通过环境变量注入大模型密钥（仅驻留内存，绝不落盘写入 `config.json`） |

- **数据不出本机**：默认不发起任何外网请求；仅在用户主动配置 LLM 或启用远程 Embedding 时向指定兼容端点发送必要文本片段。
- **密钥脱敏与备份安全**：`GET /api/config` 对密钥脱敏返回；切换服务商域名时若未重新填写密钥会自动清空旧密钥防泄漏；备份递归剥离 API Key、访问口令、扩展令牌等敏感配置，恢复时保留本机凭据。
- **上传即焚与原子写入**：导入上传的临时文档在解析完成后立即删除；PDF/Word 导出先写入 `.part` 临时文件再原子替换，杜绝半成品损坏文件。

---

## 测试与质量检查

```powershell
# 安装开发与测试依赖
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 1) 单元测试（使用 tests/.tmp 隔离目录，不触碰正式 data/）
.\.venv\Scripts\python.exe -m pytest -q

# 2) Python 静态代码规范检查与 Vue 组件编译检查
.\.venv\Scripts\ruff.exe check .
$vueFiles = (Get-ChildItem -Path frontend\src -Recurse -Filter *.vue).FullName
node frontend\check-sfc.mjs @vueFiles

# 3) 离线核心业务链路冒烟自检
.\.venv\Scripts\python.exe smoke.py

# 4) HTTP / SPA / 专项端到端回归自检（请指向隔离测试数据目录启动的服务实例）
.\.venv\Scripts\python.exe tools\spa_check.py http://127.0.0.1:8765
.\.venv\Scripts\python.exe tools\verify_fixes.py http://127.0.0.1:8765
.\.venv\Scripts\python.exe tools\http_check.py http://127.0.0.1:8765
```

---

## 项目目录结构

```text
ai-resume/
├── app/
│   ├── cli.py                 # CLI 参数解析与服务启动入口
│   ├── main.py                # FastAPI 应用装配、生命周期与统一异常处理
│   ├── config.py              # 数据目录、配置读写、环境变量覆盖与密钥脱敏
│   ├── db.py                  # SQLite WAL 连接管理、可重入事务与 FTS5 trigram 索引
│   ├── security.py            # 可选访问口令中间件（HMAC 比对）与同源校验
│   ├── schemas.py             # 简历结构归一化、要点提取与完整度/量化率统计
│   ├── analysis.py            # 离线分析引擎：关键词覆盖、TF-IDF、量化/空泛词、ATS 与裁剪
│   ├── lexicon.py             # 技能同义词库、量化正则、空泛词表与看板状态常量
│   ├── llm.py                 # 纯标准库 OpenAI 兼容客户端（同步/流式/Function Calling/Embedding）
│   ├── tasks.py               # 异步后台任务队列、历史自动裁剪与 WebSocket 广播
│   ├── render/                # ReportLab 多模板 PDF 渲染、python-docx 导出、字体降级与头像安全处理
│   ├── routers/               # 模块化路由（system / resumes / ai / jobs_apps / pages / api 兼容门面）
│   └── services/              # 仓储、版本对比、全文检索、备份恢复、文档解析、匹配、改写、AI 对话与模拟面试
├── frontend/                  # Vue 3 + Vite + Element Plus 单页应用源码与构建配置
├── extension/                 # Chrome / Edge Manifest V3 求职助手浏览器扩展源码
├── docs/                      # 详细使用手册、系统架构设计与 API 接口参考文档
├── tests/                     # pytest 自动化单元测试与匹配基准测试集
├── tools/                     # 端到端 HTTP/SPA 校验脚本与受限环境 pip 引导工具
├── run.py                     # 根目录快捷启动脚本
├── smoke.py                   # 92 项核心业务链路离线自检脚本
└── pyproject.toml             # Python 包元数据、脚本入口与 Ruff / Pytest 配置
```

---

## 进阶文档索引

- **[使用与运维手册（docs/USER_GUIDE.md）](docs/USER_GUIDE.md)**：完整求职操作流程、多模板与一页自适应技巧、浏览器扩展安装、备份热恢复与常见问题排查。
- **[系统架构与工程设计（docs/ARCHITECTURE.md）](docs/ARCHITECTURE.md)**：前后端分层架构、数据库表关系、全文检索、AI 降级与安全快照机制详解。
- **[API 接口参考手册（docs/API.md）](docs/API.md)**：全部 RESTful 接口、SSE 流式事件、WebSocket 消息格式、`profile` 数据模型与调用示例。

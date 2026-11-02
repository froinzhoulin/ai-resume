"""首次启动注入示例数据：2 份简历 + 3 个岗位 + 投递记录 + 默认版本。

仅在数据库为空时执行，方便新用户打开即有可操作内容（README 承诺的"自检可用"）。
"""
from __future__ import annotations

from typing import Any

from . import db
from .analysis import match_resume_to_jd
from .services import matching, repository

BACKEND_RESUME: dict[str, Any] = {
    "basics": {
        "name": "张伟",
        "headline": "5 年后端开发 · 高并发与分布式系统",
        "email": "zhangwei.demo@example.com",
        "phone": "13800000001",
        "city": "杭州",
        "links": [{"label": "GitHub", "url": "github.com/zhangwei-demo"}],
        "extra": ["求职状态：在职看机会"],
    },
    "summary": "5 年服务端研发经验，主导过日活 200 万的订单系统重构，QPS 从 800 提升到 6000，P99 从 320ms 降到 85ms。熟悉 Java / Go 双栈与云原生部署。",
    "experiences": [
        {
            "company": "某电商科技有限公司",
            "title": "高级后端工程师",
            "location": "杭州",
            "start": "2022.03",
            "end": "至今",
            "current": True,
            "bullets": [
                "主导订单核心链路重构，引入本地缓存 + Redis 多级缓存，QPS 从 800 提升到 6000，P99 延迟从 320ms 降至 85ms。",
                "负责支付对账系统的幂等与补偿设计，接入 Kafka 削峰，日均处理 1200 万笔交易，资损事件从每月 3 起降为 0。",
                "负责团队 CI/CD 流程建设，用 Jenkins + Docker 把发布耗时从 40 分钟压缩到 6 分钟，回滚时间小于 1 分钟。",
                "参与稳定性值班体系，推动 Prometheus + Grafana 监控告警落地，线上故障平均恢复时间（MTTR）从 45 分钟降到 12 分钟。",
            ],
            "summary": "订单与交易方向，负责核心链路性能与稳定性。",
            "tags": ["Java", "Go", "Redis", "Kafka", "Kubernetes", "MySQL"],
        },
        {
            "company": "某互联网信息服务公司",
            "title": "后端开发工程师",
            "location": "杭州",
            "start": "2020.07",
            "end": "2022.02",
            "current": False,
            "bullets": [
                "负责用户中心微服务拆分，把单体应用按领域拆为 6 个服务，接口平均响应时间下降 42%。",
                "搭建数据同步链路（Canal + Kafka），支撑 30 个下游消费方，数据一致性问题下降 90%。",
                "协助排查线上慢查询，优化 50 条 SQL 与索引，数据库 CPU 峰值从 85% 降到 40%。",
            ],
            "summary": "",
            "tags": ["Spring Boot", "MySQL", "Canal", "微服务"],
        },
    ],
    "projects": [
        {
            "company": "订单中台性能治理",
            "role": "技术负责人",
            "period": "2023.02 - 2023.09",
            "link": "",
            "summary": "面向大促场景的订单中台性能专项，目标是大促零故障。",
            "bullets": [
                "设计分库分表 + 异步化方案，单表数据量从 4 亿降至 2000 万，大促峰值承载能力提升 5 倍。",
                "主导全链路压测，定位 12 个性能瓶颈，大促当天零故障，峰值订单 3.2 万/秒。",
            ],
            "tags": ["分库分表", "全链路压测", "ShardingSphere"],
        }
    ],
    "education": [
        {
            "company": "某 211 大学",
            "title": "计算机科学与技术",
            "degree": "本科",
            "period": "2016.09 - 2020.06",
            "gpa": "3.6/4.0",
            "courses": ["数据结构", "操作系统", "计算机网络", "数据库系统"],
            "bullets": [],
            "tags": [],
        }
    ],
    "certificates": ["阿里云 ACP 云计算工程师（2023）"],
    "skills": [
        {"group": "编程语言", "items": ["Java", "Go", "Python", "Shell"]},
        {"group": "框架 / 中间件", "items": ["Spring Boot", "Spring Cloud", "MyBatis", "Redis", "Kafka", "Elasticsearch"]},
        {"group": "数据存储", "items": ["MySQL", "MongoDB", "ShardingSphere"]},
        {"group": "云原生 / 运维", "items": ["Docker", "Kubernetes", "Jenkins", "Prometheus", "Grafana", "Linux"]},
    ],
    "awards": ["2023 年度公司技术创新奖（订单中台性能治理）"],
    "languages": [{"name": "英语", "level": "CET-6，可读写技术文档"}],
    "custom": [],
}

PRODUCT_RESUME: dict[str, Any] = {
    "basics": {
        "name": "李娜",
        "headline": "4 年 B 端产品经理 · 供应链与数据产品",
        "email": "lina.demo@example.com",
        "phone": "13800000002",
        "city": "上海",
        "links": [],
        "extra": [],
    },
    "summary": "4 年 B 端产品经验，从 0 到 1 搭建供应链协同平台，服务 300+ 供应商，采购履约周期缩短 28%。擅长需求分析与数据驱动的迭代决策。",
    "experiences": [
        {
            "company": "某供应链科技公司",
            "title": "产品经理",
            "location": "上海",
            "start": "2022.05",
            "end": "至今",
            "current": True,
            "bullets": [
                "从 0 到 1 设计供应商协同平台，覆盖寻源、报价、对账 3 大模块，上线 6 个月接入 312 家供应商，采购履约周期缩短 28%。",
                "主导对账自动化改造，把人工核对工时从每月 160 小时降到 20 小时，差错率从 1.2% 降到 0.05%。",
                "负责需求分析与优先级排序，用 A/B 测试验证 3 个关键改动，报价转化率提升 11 个百分点。",
            ],
            "summary": "",
            "tags": ["供应链", "PRD", "Axure", "SQL"],
        },
        {
            "company": "某企业服务公司",
            "title": "产品助理 → 产品经理",
            "location": "上海",
            "start": "2021.03",
            "end": "2022.04",
            "current": False,
            "bullets": [
                "负责 12 个迭代的需求管理与上线验证，需求按期交付率从 65% 提升到 92%。",
                "搭建用户反馈看板（SQL + Tableau），把高频问题定位时间从 3 天缩短到 4 小时。",
            ],
            "summary": "",
            "tags": ["需求管理", "Tableau"],
        },
    ],
    "projects": [],
    "education": [
        {
            "company": "某财经大学",
            "title": "信息管理与信息系统",
            "degree": "本科",
            "period": "2017.09 - 2021.06",
            "gpa": "",
            "courses": [],
            "bullets": [],
            "tags": [],
        }
    ],
    "certificates": ["PMP（2023）"],
    "skills": [
        {"group": "产品技能", "items": ["需求分析", "PRD", "原型设计", "Axure", "Figma", "竞品分析"]},
        {"group": "数据能力", "items": ["SQL", "Tableau", "Excel", "A/B 测试"]},
        {"group": "协作", "items": ["项目管理", "敏捷 Scrum", "跨部门推动"]},
    ],
    "awards": [],
    "languages": [{"name": "英语", "level": "CET-6"}],
    "custom": [],
}

SAMPLE_JOBS: list[dict[str, Any]] = [
    {
        "company": "某头部电商平台",
        "title": "高级后端开发工程师（交易方向）",
        "city": "杭州",
        "salary": "40-60K·16薪",
        "url": "https://example.com/job/backend-1",
        "raw_text": (
            "岗位职责：\n"
            "1. 负责交易核心链路的设计与开发，保障大促期间的高并发与高可用；\n"
            "2. 负责订单、支付、履约等服务的性能优化，持续降低 P99 延迟；\n"
            "3. 参与微服务架构演进、分库分表与容量规划。\n"
            "任职要求：\n"
            "1. 本科及以上学历，3 年以上 Java 或 Go 服务端开发经验；\n"
            "2. 精通 Spring Boot、MySQL，熟悉 Redis、Kafka 等中间件；\n"
            "3. 熟悉 Docker、Kubernetes，有云原生部署经验优先；\n"
            "4. 有高并发系统（QPS 万级以上）与全链路压测经验优先；\n"
            "5. 具备良好的沟通协作能力与 Owner 意识。"
        ),
    },
    {
        "company": "某 AI 创业公司",
        "title": "Python 后端 / AI 应用工程师",
        "city": "深圳",
        "salary": "30-50K",
        "url": "https://example.com/job/ai-backend",
        "raw_text": (
            "工作内容：\n"
            "1. 使用 Python / FastAPI 开发大模型应用后端服务；\n"
            "2. 负责 RAG 检索增强链路，优化向量检索与召回效果；\n"
            "3. 与算法团队协作完成 LLM 应用落地与效果评估。\n"
            "要求：\n"
            "1. 熟悉 Python，了解 FastAPI / Django 任一框架；\n"
            "2. 熟悉 Docker、Linux，了解 CI/CD；\n"
            "3. 有大模型（LLM）、NLP、向量数据库相关经验优先；\n"
            "4. 熟悉 Redis、PostgreSQL，具备基本的性能调优能力。"
        ),
    },
    {
        "company": "某供应链 SaaS 公司",
        "title": "B 端产品经理（供应链方向）",
        "city": "上海",
        "salary": "25-40K",
        "url": "https://example.com/job/pm-supply",
        "raw_text": (
            "岗位职责：\n"
            "1. 负责供应链协同产品的需求分析与产品设计，输出 PRD 与原型；\n"
            "2. 推动研发、测试、运营跨部门协作，保障版本按期交付；\n"
            "3. 通过数据分析与 A/B 测试持续优化核心流程转化率。\n"
            "任职要求：\n"
            "1. 3 年以上 B 端产品经验，有供应链 / 采购 / 对账领域经验优先；\n"
            "2. 熟练使用 Axure / Figma，具备较强的需求分析能力；\n"
            "3. 熟练使用 SQL，能独立完成数据验证；\n"
            "4. 具备良好的沟通协作与项目管理能力，有 PMP 证书优先。"
        ),
    },
]

SAMPLE_APPLICATIONS: list[dict[str, Any]] = [
    {
        "company": "某头部电商平台",
        "role": "高级后端开发工程师（交易方向）",
        "channel": "官网",
        "status": "interview",
        "city": "杭州",
        "salary": "40-60K·16薪",
        "url": "https://example.com/job/backend-1",
        "contact": "HR 王女士（电话）",
        "note": "一面已过，等二面通知。重点准备：分库分表扩容方案、大促容量规划。",
        "next_action": "准备二面项目复盘",
    },
    {
        "company": "某 AI 创业公司",
        "role": "Python 后端 / AI 应用工程师",
        "channel": "Boss 直聘（手动）",
        "status": "applied",
        "city": "深圳",
        "salary": "30-50K",
        "url": "https://example.com/job/ai-backend",
        "note": "岗位要求 FastAPI + RAG，需要补一段向量检索的项目描述。",
        "next_action": "3 天后跟进 HR",
    },
    {
        "company": "某供应链 SaaS 公司",
        "role": "B 端产品经理（供应链方向）",
        "channel": "内推",
        "status": "todo",
        "city": "上海",
        "salary": "25-40K",
        "url": "https://example.com/job/pm-supply",
        "note": "更适合李娜那份简历，先用产品版投递试试。",
        "next_action": "今晚投递",
    },
]


def ensure_seed() -> dict[str, Any]:
    import os

    if os.environ.get("AI_RESUME_NO_SEED"):
        return {"seeded": False, "reason": "AI_RESUME_NO_SEED"}
    existing = db.query_one("SELECT COUNT(*) c FROM resumes")["c"]
    if existing:
        return {"seeded": False, "resumes": existing}

    backend = repository.create_resume("张伟 - 后端工程师（主简历）", BACKEND_RESUME, tags=["后端", "主简历"])
    product = repository.create_resume("李娜 - 产品经理（主简历）", PRODUCT_RESUME, tags=["产品", "B端"])

    jobs: list[dict[str, Any]] = []
    for raw in SAMPLE_JOBS:
        jobs.append(matching.upsert_job(raw))

    # 为后端简历生成中文专业版与 English Minimal 两个版本
    repository.create_version(
        backend["id"],
        name="中文专业版 · 交易方向",
        template="cn_pro",
        lang="zh",
        profile=BACKEND_RESUME,
        note="面向国内电商后端岗位的默认版本",
        is_default=True,
    )
    repository.create_version(
        backend["id"],
        name="English Minimal · Backend",
        template="en_min",
        lang="en",
        profile=BACKEND_RESUME,
        note="海外投递用英文版",
    )
    repository.create_version(
        product["id"],
        name="中文专业版 · 供应链产品",
        template="cn_pro",
        lang="zh",
        profile=PRODUCT_RESUME,
        note="B 端产品岗位默认版本",
        is_default=True,
    )
    product_versions = repository.list_versions(product["id"])

    for index, raw in enumerate(SAMPLE_APPLICATIONS):
        job = jobs[index] if index < len(jobs) else None
        resume_id = product["id"] if index == 2 else backend["id"]
        version_id = (
            product_versions[0]["id"]
            if resume_id == product["id"] and product_versions
            else _pick_version(backend["id"], "English Minimal" if index == 1 else "中文专业版")
        )
        prof = repository.get_version(version_id)["profile"] if version_id else repository.get_resume(resume_id)["profile"]
        jd_text = job["raw_text"] if job else ""
        match = match_resume_to_jd(prof, jd_text) if jd_text else {}
        app = repository.create_application(
            {
                **raw,
                "resume_id": resume_id,
                "version_id": version_id,
                "jd_id": job["id"] if job else None,
                "match_score": match.get("score"),
                "match_detail": match,
            }
        )
        if app["status"] != "todo":
            repository.log_event(
                application_id=app["id"],
                kind="status",
                from_status="todo",
                to_status=app["status"],
                message=f"状态更新为「{app['status']}」",
            )
        repository.log_event(
            application_id=app["id"],
            kind="note",
            message=str(raw.get("note") or "手动记录"),
        )

    repository.log_event(kind="system", message="首次启动：已注入示例简历、岗位与投递记录")
    return {
        "seeded": True,
        "resumes": 2,
        "jobs": len(jobs),
        "applications": len(SAMPLE_APPLICATIONS),
        "backend_resume_id": backend["id"],
        "product_resume_id": product["id"],
    }


def _pick_version(resume_id: int, keyword: str) -> int | None:
    for version in repository.list_versions(resume_id):
        if keyword in version["name"]:
            return int(version["id"])
    return None

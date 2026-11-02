"""内置词库：技能同义词、空泛词/AI 腔、弱动词、量化信号、ATS 风险特征。

不依赖任何第三方 NLP 包，保证离线可用；后续可直接替换为词向量或模型。
"""

# 2.3/2.4 关键词：标准词 -> 同义写法（用于中英混合简历的归一化匹配）
SKILL_SYNONYMS: dict[str, list[str]] = {
    # 编程语言
    "Python": ["python", "py"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js", "es6", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "Go": ["golang", "go语言", "go"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "csharp", ".net"],
    "Rust": ["rust"],
    "PHP": ["php"],
    "Ruby": ["ruby"],
    "Kotlin": ["kotlin"],
    "Swift": ["swift"],
    "Scala": ["scala"],
    "SQL": ["sql", "mysql", "postgresql", "postgres", "oracle", "sqlserver"],
    "Shell": ["shell", "bash", "linux脚本"],
    "R": ["r语言"],
    "MATLAB": ["matlab"],
    # 前端
    "React": ["react", "react.js", "reactjs"],
    "Vue": ["vue", "vue.js", "vuejs", "vue3", "vue2"],
    "Angular": ["angular"],
    "Next.js": ["next.js", "nextjs"],
    "HTML/CSS": ["html", "css", "html5", "css3", "sass", "scss", "less"],
    "Webpack/Vite": ["webpack", "vite", "rollup", "esbuild"],
    "小程序": ["小程序", "miniprogram", "微信小程序"],
    # 后端 / 架构
    "Spring": ["spring", "spring boot", "springboot", "spring cloud"],
    "Django": ["django"],
    "Flask": ["flask"],
    "FastAPI": ["fastapi"],
    "Node.js": ["node.js", "nodejs", "node", "express", "koa", "nestjs"],
    "微服务": ["微服务", "microservice", "microservices", "服务拆分"],
    "分布式": ["分布式", "distributed", "集群", "高可用"],
    "高并发": ["高并发", "并发", "qps", "tps", "高性能"],
    "RESTful API": ["restful", "rest api", "api设计", "接口设计"],
    "gRPC": ["grpc", "thrift", "dubbo"],
    "消息队列": ["消息队列", "kafka", "rabbitmq", "rocketmq", "mq", "pulsar"],
    "缓存": ["缓存", "redis", "memcached", "cache"],
    "Elasticsearch": ["elasticsearch", "es", "opensearch", "lucene"],
    # 数据 / AI
    "机器学习": ["机器学习", "machine learning", "ml", "sklearn", "scikit-learn"],
    "深度学习": ["深度学习", "deep learning", "dl", "神经网络", "neural network"],
    "PyTorch": ["pytorch", "torch"],
    "TensorFlow": ["tensorflow", "tf", "keras"],
    "NLP": ["nlp", "自然语言处理", "大模型", "llm", "transformer", "bert", "gpt"],
    "计算机视觉": ["计算机视觉", "cv", "opencv", "图像识别", "目标检测"],
    "推荐系统": ["推荐系统", "推荐算法", "recommendation", "召回", "排序模型"],
    "数据分析": ["数据分析", "data analysis", "pandas", "numpy", "bi", "报表"],
    "数据仓库": ["数据仓库", "数仓", "etl", "hive", "spark", "flink", "dwd", "dws"],
    "A/B 测试": ["a/b测试", "abtest", "ab test", "实验平台", "灰度"],
    "SQL 调优": ["sql调优", "索引优化", "慢查询", "执行计划"],
    # 云原生 / 运维
    "Docker": ["docker", "容器化", "container"],
    "Kubernetes": ["kubernetes", "k8s", "容器编排"],
    "CI/CD": ["ci/cd", "cicd", "jenkins", "gitlab ci", "github actions", "持续集成", "持续交付"],
    "Linux": ["linux", "unix", "centos", "ubuntu"],
    "Nginx": ["nginx", "负载均衡", "load balance"],
    "监控告警": ["prometheus", "grafana", "监控", "告警", "elk", "skywalking", "链路追踪"],
    "云平台": ["aws", "阿里云", "腾讯云", "华为云", "azure", "gcp", "ec2", "s3"],
    "测试": ["单元测试", "自动化测试", "pytest", "junit", "selenium", "testng", "接口测试"],
    # 产品 / 项目 / 通用
    "项目管理": ["项目管理", "project management", "pmp", "进度管理", "敏捷", "scrum", "看板"],
    "需求分析": ["需求分析", "需求调研", "prd", "用户调研", "竞品分析"],
    "产品设计": ["产品设计", "原型", "axure", "figma", "交互设计", "ui设计"],
    "运营增长": ["运营", "用户增长", "增长黑客", "拉新", "留存", "转化率", "活动策划"],
    "市场营销": ["市场营销", "品牌", "投放", "sem", "seo", "广告", "新媒体"],
    "销售": ["销售", "客户开发", "渠道", "大客户", "bd", "商务谈判"],
    "财务": ["财务", "会计", "预算", "成本核算", "税务", "审计", "cpa"],
    "人力资源": ["人力资源", "招聘", "绩效", "薪酬", "hrbp", "员工关系"],
    "供应链": ["供应链", "采购", "物流", "仓储", "库存管理"],
    "客服": ["客服", "客户服务", "售后", "客诉"],
    "英语": ["英语", "english", "cet-6", "cet6", "六级", "雅思", "托福"],
    "沟通协作": ["沟通", "协作", "跨部门", "团队合作", "推动"],
    "领导力": ["领导", "带团队", "团队管理", "mentor", "培养"],
    "文档能力": ["文档", "技术方案", "专利", "论文", "白皮书"],
    "Office": ["excel", "ppt", "word", "office", "vlookup", "数据透视表"],
}

# 2.6 空泛词 / AI 腔：命中即提示“不可验证、无信息量”
CLICHES: dict[str, list[str]] = {
    "空洞形容词": ["优秀的", "良好的", "出色的", "卓越的", "杰出的", "丰富的", "扎实的", "较强的", "极强的", "全面的", "深入的", "深刻的"],
    "自我评价套话": ["学习能力强", "抗压能力强", "责任心强", "团队精神", "吃苦耐劳", "积极主动", "踏实肯干", "认真负责", "性格开朗", "善于沟通", "有较强的"],
    "AI 腔连接词": ["赋能", "抓手", "闭环", "打法", "颗粒度", "对齐", "拉通", "沉淀", "复用", "耦合", "生态位", "组合拳", "方法论", "全链路", "底层逻辑", "顶层设计", "护城河", "降本增效", "提质增效"],
    "万能动词": ["负责", "参与", "协助", "跟进", "配合", "支持", "推进", "推动", "主导完成", "深度参与", "全程参与", "独立完成"],
    "无主语结论": ["取得良好效果", "获得一致好评", "得到领导认可", "圆满完成", "顺利交付", "效果显著", "大幅提升", "显著提高"],
}

WEAK_OPENERS = (
    "负责", "参与", "协助", "配合", "支持", "按要求", "根据安排", "完成上级",
    "responsible for", "participated", "assisted", "helped", "involved in", "worked on",
)

STRONG_VERBS = {
    "zh": ["主导", "搭建", "设计", "重构", "优化", "落地", "从0到1", "从 0 到 1", "牵头", "推动", "实现", "上线", "治理", "迁移", "提效", "降低成本", "增长"],
    "en": ["led", "built", "designed", "architected", "refactored", "optimized", "launched", "shipped", "drove", "reduced", "increased", "automated", "scaled", "migrated", "delivered", "owned"],
}

# 2.5 量化信号：数字、百分比、金额、规模、时长、倍数、排名
QUANT_PATTERNS = [
    r"\d+(?:\.\d+)?\s*%",
    r"\d+(?:\.\d+)?\s*(?:倍|w|万|亿|k|m|b|人|个|次|天|周|月|年|小时|分钟|ms|秒|s|qps|tps|pv|uv|dau|mau|g|tb|gb|mb|条|家|款|台|笔|单)",
    r"[¥$￥]\s*\d+",
    r"\d+\s*(?:万|亿|k|m)\s*(?:元|美元|收入|营收|gmv|流水)",
    r"(?:top|rank|排名|第)\s*\d+",
    r"\d+\s*(?:vs|比|对比)\s*\d+",
    r"(?:0|零)\s*(?:到|至|-|→|to)\s*1",
    r"\d{2,}",
]

# 2.8 ATS 兼容性启发式
ATS_RISK_NOTES = {
    "no_text_layer": "PDF 无文本层（疑似扫描件/图片导出），ATS 无法解析，必须改用文本型 PDF。",
    "few_chars": "可提取文字过少，可能存在大段图片或矢量文字，ATS 解析会丢内容。",
    "multi_column": "检测到多栏排版，多数 ATS 按行读取会把栏位文字串行混排。",
    "table_layout": "检测到表格/分栏线框结构，ATS 常丢弃表格内文字或读取顺序错乱。",
    "many_pages": "页数超过 2 页，校招/社招初筛中 HR 平均阅读时间不足。",
    "headers_footers": "页眉页脚含文字，ATS 可能重复插入到正文中间。",
    "image_heavy": "页面图片面积占比过高，正文可能以图片承载。",
    "font_mix": "使用字体过多，转换到 ATS 或旧版 Word 时易出现乱码/替换。",
    "no_email": "未检出邮箱，简历筛选系统无法自动归档。",
    "no_phone": "未检出手机号，HR 无法快速联系。",
    "tiny_font": "存在小于 9pt 的文字，打印与解析质量差。",
}

STATUS_LABELS = {
    "todo": "待投",
    "applied": "已投",
    "read": "已读",
    "interview": "面试",
    "offer": "Offer",
    "rejected": "已拒",
}

STATUS_ORDER = ("todo", "applied", "read", "interview", "offer", "rejected")

# 常见职位关键词（用于从 JD 标题推断岗位方向，做加权）
ROLE_HINTS = {
    "backend": ["后端", "服务端", "java", "golang", "python 后端", "架构师", "backend"],
    "frontend": ["前端", "web", "h5", "小程序", "frontend", "react", "vue"],
    "fullstack": ["全栈", "fullstack", "full-stack"],
    "data": ["数据分析", "数据开发", "数仓", "bi", "算法", "机器学习", "ai", "算法工程师"],
    "product": ["产品经理", "产品助理", "pm", "product manager"],
    "ops": ["运维", "sre", "devops", "测试", "qa"],
    "design": ["设计", "ui", "ux", "视觉"],
    "sales": ["销售", "商务", "bd", "客户经理"],
    "finance": ["财务", "会计", "审计", "税务"],
    "hr": ["hr", "人力资源", "招聘"],
    "market": ["市场", "运营", "品牌", "新媒体", "增长"],
}

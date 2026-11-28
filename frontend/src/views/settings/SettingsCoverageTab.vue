<script setup>
// 系统设置 · 需求覆盖自检标签页。
import { computed } from 'vue'
import { Checked } from '@element-plus/icons-vue'

const COVERAGE_ROWS = [
  ['1.1 结构化录入 / 1.2 多模板 PDF / 1.3 JD 裁剪 / 1.4 Word（含证件照嵌入）/ 1.5 中英双语互译', 'ok', '已实现', '支持一页纸自适应字号压缩与中英一键互译存版本'],
  ['1.6 多格式简历反向解析（PDF / Word / Markdown / JSON）', 'ok', '已实现', '支持规则解析 + 可选大模型增强解析；扫描件 PDF 可启用本地 OCR'],
  ['2.1–2.9 诊断分析 / 覆盖率 / 语义相似度 / 量化 / HR 追问 / 改写 / 模拟面试官', 'ok', '已实现', '含多轮 AI 模拟面试官、STAR 评分复盘、打招呼话术与推荐信生成'],
  ['2.2 扫描件 OCR', 'warn', '部分实现', '需本机安装 tesseract，准确率受扫描图像清晰度限制'],
  ['2.8 ATS 兼容性检测', 'warn', '启发式', '基于 PDF 版面结构（分栏/表格/字体/页眉页脚）做静态评估'],
  ['3.1 多版本对比与合并 / 3.2 版本-投递关联 / 3.3 看板 / 3.4 时间线 / 3.5 全域检索', 'ok', '已实现', '支持任意两版本模块级 Diff 对比与一键合并、简历/版本/岗位/投递全域 FTS5 检索'],
  ['4.1–4.5 岗位抓取与半自动网申填表（MV3 浏览器扩展 + 书签小工具）', 'ok', '已实现', '支持 Chrome/Edge MV3 扩展突破 CSP 抓 JD、侧边匹配度打分与网申页面半自动填表'],
  ['4.2 去重归一化 / 4.3 匹配打分排序 / 4.4 适配器架构', 'ok', '已实现', '支持后台任务队列异步批量排序与 Embedding 预算熔断回退'],
  ['4.9 全自动无人值守投递', 'danger', '主动不做', '存在账号风控封禁与合规风险，坚持人工核对后提交'],
  ['5.1 SQLite / 5.2 任务队列+WebSocket / 5.3 LLM+Agent 工具 / 5.4 在线备份与恢复', 'ok', '已实现', '支持 ZIP/JSON 在线恢复、pre-restore 安全快照与本机 API Key 自动保留'],
]

const COVERAGE_TAG_TYPE = { ok: 'success', warn: 'warning', ghost: 'info', danger: 'danger' }

const coverageRows = computed(() =>
  COVERAGE_ROWS.map((row) => ({
    need: row[0],
    status: row[2],
    type: COVERAGE_TAG_TYPE[row[1]] || 'info',
    note: row[3],
  })),
)
</script>

<template>
  <el-card class="block-card" shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon class="card-head-icon"><Checked /></el-icon>
        <span>需求覆盖自检</span>
      </div>
    </template>

    <el-table :data="coverageRows" size="small" border stripe>
      <el-table-column label="能力模块" min-width="300">
        <template #default="{ row }">{{ row.need }}</template>
      </el-table-column>
      <el-table-column label="状态" width="130">
        <template #default="{ row }">
          <el-tag size="small" effect="light" :type="row.type">{{ row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="实现说明" min-width="320">
        <template #default="{ row }">
          <span class="small muted">{{ row.note }}</span>
        </template>
      </el-table-column>
    </el-table>
  </el-card>
</template>

<style scoped>
.block-card {
  margin-bottom: 12px;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card-head-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 15px;
}
</style>

<script setup>
// /settings：模块 5.3 LLM / 2.2 OCR / 渲染与投递参数 / 5.4 备份 + 运行环境。
// Element Plus 组件化改版：接口、字段名、行为与改版前 1:1 对应，只换皮。
// api_key 脱敏语义（关键，不可改）：
//   - 后端 GET /api/config 返回 llm.api_key 已打码 + llm.api_key_set 标记；
//   - api_key_set 为 true 时提示「已配置，输入新值以更换」；
//   - 输入框留空则**不提交** api_key 字段（后端「脱敏值回传保留旧 key」的等价做法）；
//   - 脱敏值永远不回填到输入框。
import { computed, onMounted, reactive, ref } from 'vue'
import {
  Box,
  Coin,
  Delete,
  Document,
  Download,
  Histogram,
  Monitor,
  Refresh,
  Setting,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const activeTab = ref('llm')

const config = ref(null)
const llmStatus = ref(null)
const health = ref(null)
const templates = ref([])
const backups = ref([])
const exports = ref([])
const backupResult = ref('')
const llmState = ref('')
const testing = ref(false)
const embeddingState = ref('')
const testingEmbedding = ref(false)

// LLM 快速接入预设（GET /api/llm/presets）：选厂商自动填 Base URL / 模型名
const presets = ref([])
const presetId = ref('')
// 自动获取的模型列表（POST /api/llm/models）
const modelOptions = ref([])
const fetchingModels = ref(false)
const modelHint = ref('')

const llmForm = reactive({ base_url: '', model: '', api_key: '', temperature: 0.3, timeout: 60 })
const embeddingForm = reactive({ mode: 'off', base_url: '', model: 'text-embedding-3-small', api_key: '', budget_seconds: 90 })
const embeddingUsesLlm = computed(() => !embeddingForm.base_url.trim() && !!llmForm.base_url.trim())
const embeddingKeySet = computed(() => !!(config.value && config.value.embedding && config.value.embedding.api_key_set))
const ocrForm = reactive({ enabled: false, lang: 'chi_sim+eng', tesseract_cmd: '' })
const renderForm = reactive({ default_template: 'cn_pro', page_size: 'A4', daily_limit: 10 })

async function loadAll() {
  const [cfg, llm, hl, tpl, bk, ex, ps] = await Promise.all([
    api('/api/config'),
    api('/api/llm/status'),
    api('/api/health'),
    api('/api/templates'),
    api('/api/backup'),
    api('/api/exports'),
    api('/api/llm/presets'),
  ])
  if (cfg.ok && cfg.data) {
    config.value = cfg.data
    const llmCfg = cfg.data.llm || {}
    llmForm.base_url = llmCfg.base_url || ''
    llmForm.model = llmCfg.model || ''
    // 数字型字段统一成 Number（el-input-number 的 v-model 要求数值；提交值不变）
    llmForm.temperature = Number(llmCfg.temperature ?? 0.3)
    llmForm.timeout = Number(llmCfg.timeout ?? 60)
    llmForm.api_key = '' // 脱敏值不回填输入框
    const emb = cfg.data.embedding || {}
    embeddingForm.mode = ['api', 'openai', 'on'].includes(String(emb.mode || '').toLowerCase()) ? 'api' : 'off'
    embeddingForm.base_url = emb.base_url || ''
    embeddingForm.model = emb.model || 'text-embedding-3-small'
    embeddingForm.api_key = ''
    embeddingForm.budget_seconds = Number(emb.budget_seconds ?? 90)
    embeddingState.value = embeddingForm.mode === 'api' ? '已启用：匹配时使用 Embedding，失败自动回退本地 TF-IDF' : '未启用：使用本地 TF-IDF'
    const ocr = cfg.data.ocr || {}
    ocrForm.enabled = !!ocr.enabled
    ocrForm.lang = ocr.lang || 'chi_sim+eng'
    ocrForm.tesseract_cmd = ocr.tesseract_cmd || ''
    const render = cfg.data.render || {}
    renderForm.default_template = render.default_template || 'cn_pro'
    renderForm.page_size = render.page_size || 'A4'
    renderForm.daily_limit = Number((cfg.data.delivery || {}).daily_limit ?? 10)
  } else {
    toast(cfg.error || '配置加载失败', 'err')
  }
  if (llm.ok) {
    llmStatus.value = llm.data
    llmState.value = llm.data.configured ? '已配置（改写建议 / HR 追问 使用 LLM）' : '未配置（使用规则引擎）'
  }
  if (hl.ok) health.value = hl.data
  if (tpl.ok) templates.value = (tpl.data && tpl.data.templates) || []
  if (bk.ok) backups.value = Array.isArray(bk.data) ? bk.data : []
  if (ex.ok) exports.value = Array.isArray(ex.data) ? ex.data : []
  if (ps.ok && Array.isArray(ps.data)) {
    presets.value = ps.data
    // 根据当前 base_url 猜一个选中项（方便看出现在用的是哪家）
    const cur = (llmForm.base_url || '').replace(/\/+$/, '')
    const hit = ps.data.find((p) => p.base_url && cur && p.base_url.replace(/\/+$/, '') === cur)
    if (hit) presetId.value = hit.id
  }
}

// 只发白名单配置键，绝不整包回传脱敏配置。
async function putConfig(patch, label) {
  const res = await api('/api/config', { method: 'PUT', body: patch })
  if (!res.ok) {
    toast(res.error || (label || '设置') + '保存失败', 'err')
    return false
  }
  toast((label || '设置') + '已保存', 'ok')
  return true
}

// 快速接入：选厂商后填充 Base URL / 模型名，用户只需补 API Key
const activePreset = computed(() => presets.value.find((p) => p.id === presetId.value) || null)

function applyPreset() {
  const p = activePreset.value
  if (!p) return
  if (p.base_url) llmForm.base_url = p.base_url
  if (p.model) llmForm.model = p.model
  if (p.hint) toast(p.hint, 'info')
  // 切换厂商后旧列表失效，下次点「获取模型」重新拉
  modelOptions.value = []
  modelHint.value = ''
}

// 用当前填的 Base URL 与 API Key 拉取可用模型列表
// Key 留空时后端会用已保存的 Key（不用重敲）
async function fetchModels() {
  if (!llmForm.base_url.trim()) {
    toast('请先填写 Base URL', 'err')
    return
  }
  fetchingModels.value = true
  modelHint.value = ''
  const res = await api('/api/llm/models', {
    method: 'POST',
    body: { base_url: llmForm.base_url.trim(), api_key: llmForm.api_key.trim() },
  })
  fetchingModels.value = false
  if (!res.ok) {
    modelHint.value = res.error || '获取失败'
    toast(res.error || '获取模型列表失败', 'err')
    return
  }
  modelOptions.value = res.data.models || []
  modelHint.value = `已获取 ${res.data.count} 个模型` + (res.data.endpoint ? `（${res.data.endpoint}）` : '')
  // 当前模型不在列表里时，自动选第一个可用模型，省一次点击
  const ids = modelOptions.value.map((m) => m.id)
  if (!ids.includes(llmForm.model) && ids.length) {
    llmForm.model = ids[0]
    modelHint.value += `，已自动选中 ${ids[0]}`
  }
  toast(`获取到 ${res.data.count} 个可用模型`, 'ok')
}

async function saveLlm() {
  const patch = {
    llm: {
      base_url: llmForm.base_url.trim(),
      model: llmForm.model.trim(),
      temperature: Number(llmForm.temperature),
      timeout: Number(llmForm.timeout),
    },
  }
  // 留空 = 不修改既有 key（后端 api_key 为空字符串时会保留旧值）
  const key = llmForm.api_key.trim()
  if (key) patch.llm.api_key = key
  if (await putConfig(patch, 'LLM 设置')) {
    llmForm.api_key = ''
    loadAll()
  }
}

async function testLlm() {
  testing.value = true
  llmState.value = '测试中…'
  const res = await api('/api/config/test-llm', { method: 'POST' })
  testing.value = false
  if (res.ok) {
    llmState.value = '可用，模型回复：' + res.data.reply
    toast('LLM 连通', 'ok')
  } else {
    llmState.value = '不可用：' + res.error
    toast(res.error, 'err')
  }
}

async function saveEmbedding() {
  const patch = {
    embedding: {
      mode: embeddingForm.mode,
      base_url: embeddingForm.base_url.trim(),
      model: embeddingForm.model.trim() || 'text-embedding-3-small',
      budget_seconds: Number(embeddingForm.budget_seconds),
    },
  }
  if (embeddingForm.api_key.trim()) patch.embedding.api_key = embeddingForm.api_key.trim()
  if (await putConfig(patch, '语义匹配设置')) {
    embeddingForm.api_key = ''
    await loadAll()
  }
}

async function testEmbedding() {
  testingEmbedding.value = true
  embeddingState.value = '正在测试已保存的 Embedding 配置…'
  const res = await api('/api/config/test-embedding', { method: 'POST' })
  testingEmbedding.value = false
  if (res.ok) {
    embeddingState.value = `连接成功：${res.data.model}，${res.data.dimensions} 维向量`
    toast('Embedding 服务连通', 'ok')
  } else {
    embeddingState.value = '不可用：' + (res.error || '未知错误')
    toast(res.error || 'Embedding 测试失败', 'err')
  }
}

async function saveOcr() {
  if (
    await putConfig(
      {
        ocr: {
          enabled: !!ocrForm.enabled,
          lang: ocrForm.lang.trim() || 'chi_sim+eng',
          tesseract_cmd: ocrForm.tesseract_cmd.trim(),
        },
      },
      'OCR 设置',
    )
  ) {
    loadAll()
  }
}

async function saveRender() {
  if (
    await putConfig(
      {
        render: { default_template: renderForm.default_template, page_size: renderForm.page_size },
        delivery: { daily_limit: Number(renderForm.daily_limit) },
      },
      '渲染设置',
    )
  ) {
    loadAll()
  }
}

async function backup() {
  backupResult.value = '正在备份…'
  const res = await api('/api/backup', { method: 'POST' })
  if (!res.ok) {
    backupResult.value = ''
    toast(res.error || '备份失败', 'err')
    return
  }
  backupResult.value = res.data.filename
  toast('已生成备份：' + res.data.filename, 'ok')
  loadAll()
}

async function exportJson() {
  const res = await api('/api/backup/export-json', { method: 'POST' })
  if (!res.ok) {
    toast(res.error || '导出失败', 'err')
    return
  }
  backupResult.value = res.data.filename
  toast('已导出：' + res.data.filename, 'ok')
  loadAll()
}

async function cleanup() {
  const res = await api('/api/maintenance/cleanup-exports?keep=200', { method: 'POST' })
  if (!res.ok) {
    toast(res.error || '清理失败', 'err')
    return
  }
  toast('已清理 ' + res.data.removed + ' 个旧文件', 'ok')
  loadAll()
}

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}

function kb(size) {
  return Math.round((size || 0) / 1024) + ' KB'
}

// api_key 是否已配置（后端只给脱敏值 + api_key_set 标记）
const apiKeySet = computed(() => !!(config.value && config.value.llm && config.value.llm.api_key_set))

// 运行环境里的字体信息（health 可能没带 fonts）
const fonts = computed(() => (health.value && health.value.fonts) || {})

const llmRecent = computed(() => (llmStatus.value && llmStatus.value.recent) || [])

// 需求覆盖自检：原始数组保持不动，这里只做展示层映射
const COVERAGE_ROWS = [
  ['1.1 结构化录入 / 1.2 多模板 PDF / 1.3 JD 裁剪 / 1.4 Word / 1.5 中英双语', 'ok', '已实现', ''],
  ['1.6 PDF 反向解析', 'warn', '部分实现', '文本层可解析，扫描件需 OCR，复杂排版会丢失结构（已提供手动修正入口）'],
  ['2.1 文本提取 / 2.3 覆盖率 / 2.4 语义相似度 / 2.5 量化 / 2.6 空泛词 / 2.7 HR 追问 / 2.9 改写建议', 'ok', '已实现', ''],
  ['2.2 扫描件 OCR', 'warn', '部分实现', '需本机 tesseract，准确率受图像质量限制'],
  ['2.8 ATS 兼容性检测', 'warn', '启发式', '基于 PDF 版面结构（分栏/表格/字体/页眉页脚）做有限判断'],
  ['2.10 行业定制评分模型', 'ghost', '待做', ''],
  ['3.1 多版本 / 3.2 版本-投递关联 / 3.3 看板 / 3.4 时间线 / 3.5 全文检索', 'ok', '已实现', ''],
  ['3.6 多端同步', 'ghost', '待做（本地优先不做）', ''],
  ['4.1 岗位抓取', 'ghost', '待做', '依赖平台、反爬强；当前支持手动粘贴与批量导入'],
  ['4.2 去重归一化 / 4.3 匹配打分排序 / 4.4 适配器架构', 'ok', '已实现', ''],
  ['4.5–4.8 半自动投递 / Cookie / 验证码 / 邮件兜底', 'ghost', '待做（第二阶段）', ''],
  ['4.9 全自动投递', 'danger', '主动不做', '封号与合规风险'],
  ['5.1 SQLite / 5.2 任务队列+WebSocket / 5.3 LLM / 5.4 备份', 'ok', '已实现', ''],
  ['5.5 认证 / 5.6 多租户', 'ghost', '待做（超出范围）', ''],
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

onMounted(loadAll)
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><Setting /></el-icon>设置
        </div>
        <div class="small muted">
          数据保存在 data/ 目录；仅在启用 LLM 或 Embedding 时把所需文本发送给你配置的服务
        </div>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="settings-tabs">
      <!-- LLM 接入 -->
      <el-tab-pane name="llm">
        <template #label>
          <span class="tab-label"><el-icon><Coin /></el-icon>LLM 接入</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Coin /></el-icon>
              <span>LLM 接入</span>
              <span class="small muted head-note">5.3</span>
            </div>
          </template>

          <p class="hint mt-0">
            支持任意 OpenAI 兼容接口（OpenAI / DeepSeek / 通义 / 本地 Ollama、vLLM 等）。留空则全部功能走内置规则引擎，依旧可用。
          </p>

          <el-alert
            class="mt-3"
            :type="llmStatus && llmStatus.configured ? 'success' : 'info'"
            show-icon
            :closable="false"
            :title="llmState"
          />

          <!-- 快速接入：选厂商自动填 Base URL / 模型名 -->
          <div class="quick-connect">
            <div class="section-title">快速接入</div>
            <div class="quick-row">
              <el-select
                v-model="presetId"
                placeholder="选择大模型服务（自动填 Base URL 与模型名）"
                class="quick-select"
                @change="applyPreset"
              >
                <el-option v-for="p in presets" :key="p.id" :label="p.label" :value="p.id">
                  <span>{{ p.label }}</span>
                  <span class="small muted quick-opt-hint">{{ p.model || '自定义' }}</span>
                </el-option>
              </el-select>
              <a
                v-if="activePreset && activePreset.key_url"
                :href="activePreset.key_url"
                target="_blank"
                rel="noopener"
                class="key-link"
              >
                去申请 Key
              </a>
            </div>
            <div v-if="activePreset" class="small muted quick-hint">
              {{ activePreset.hint }}
              <span v-if="activePreset.model"> · 默认模型 {{ activePreset.model }}</span>
            </div>
          </div>

          <el-form label-position="top" class="mt-3" @submit.prevent="saveLlm">
            <el-row :gutter="16">
              <el-col :xs="24" :md="12">
                <el-form-item label="Base URL">
                  <el-input v-model="llmForm.base_url" placeholder="https://api.openai.com/v1" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="Model">
                  <div class="model-row">
                    <el-select
                      v-model="llmForm.model"
                      class="model-select"
                      filterable
                      allow-create
                      default-first-option
                      :loading="fetchingModels"
                      :placeholder="modelOptions.length ? '选择或输入模型名' : 'gpt-4o-mini / deepseek-chat'"
                    >
                      <el-option
                        v-for="m in modelOptions"
                        :key="m.id"
                        :label="m.label === m.id ? m.id : `${m.id}`"
                        :value="m.id"
                      >
                        <span>{{ m.id }}</span>
                        <span v-if="m.label && m.label !== m.id" class="small muted model-opt-note">
                          {{ m.label }}
                        </span>
                      </el-option>
                    </el-select>
                    <el-tooltip content="用 Base URL 与 API Key 拉取服务端可用模型" placement="top">
                      <el-button :loading="fetchingModels" :icon="Refresh" @click="fetchModels">
                        {{ fetchingModels ? '获取中' : '获取模型' }}
                      </el-button>
                    </el-tooltip>
                  </div>
                  <div v-if="modelHint" class="small muted model-hint">{{ modelHint }}</div>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="API Key">
                  <el-input
                    v-model="llmForm.api_key"
                    type="password"
                    show-password
                    placeholder="留空表示不修改"
                  />
                  <div class="key-hint">
                    <template v-if="apiKeySet">
                      <el-tag size="small" type="success" effect="plain" class="key-tag">已配置</el-tag>
                      <span class="small muted">
                        已配置：{{ config.llm.api_key }} —— 输入新值可更换；留空则不提交 api_key 字段，保留原 Key
                      </span>
                    </template>
                    <template v-else>
                      <span class="small muted">尚未配置 API Key，留空不会提交 api_key 字段。</span>
                    </template>
                  </div>
                </el-form-item>
              </el-col>
              <el-col :xs="12" :md="6">
                <el-form-item label="Temperature">
                  <el-input-number
                    v-model="llmForm.temperature"
                    :min="0"
                    :max="2"
                    :step="0.1"
                    controls-position="right"
                    class="full"
                  />
                </el-form-item>
              </el-col>
              <el-col :xs="12" :md="6">
                <el-form-item label="超时（秒）">
                  <el-input-number
                    v-model="llmForm.timeout"
                    :min="5"
                    :max="300"
                    controls-position="right"
                    class="full"
                  />
                </el-form-item>
              </el-col>
            </el-row>

            <div class="form-actions">
              <el-button type="primary" @click="saveLlm">
                <el-icon><Setting /></el-icon>保存
              </el-button>
              <el-button :loading="testing" @click="testLlm">测试连通性</el-button>
            </div>
          </el-form>

          <div v-if="llmRecent.length" class="mt-3">
            <div class="section-title">最近调用记录</div>
            <el-table :data="llmRecent" size="small" border stripe>
              <el-table-column label="场景" min-width="140">
                <template #default="{ row }">{{ row.scene }}</template>
              </el-table-column>
              <el-table-column label="模型" min-width="160">
                <template #default="{ row }">
                  <span class="small">{{ row.model }}</span>
                </template>
              </el-table-column>
              <el-table-column label="结果" width="90" align="center">
                <template #default="{ row }">
                  <el-tooltip v-if="!row.ok && row.error" :content="row.error" placement="top">
                    <el-tag size="small" type="danger" effect="light">失败</el-tag>
                  </el-tooltip>
                  <el-tag v-else size="small" type="success" effect="light">成功</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="耗时" width="110">
                <template #default="{ row }">
                  <span class="small num">{{ row.duration_ms }} ms</span>
                </template>
              </el-table-column>
              <el-table-column label="时间" width="150">
                <template #default="{ row }">
                  <span class="small muted">{{ fmtTime(row.created_at) }}</span>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-card>
      </el-tab-pane>

      <!-- 语义匹配 -->
      <el-tab-pane name="embedding">
        <template #label>
          <span class="tab-label"><el-icon><Histogram /></el-icon>语义匹配</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Histogram /></el-icon>
              <span>Embedding 语义增强</span>
              <span class="small muted head-note">2.4</span>
            </div>
          </template>
          <el-alert
            type="warning"
            show-icon
            :closable="false"
            title="启用后，简历和 JD 的分块文本会发送给你配置的第三方服务；默认关闭，不上传任何内容。"
          />
          <el-alert
            class="mt-3"
            :type="embeddingForm.mode === 'api' ? 'success' : 'info'"
            :title="embeddingState"
            show-icon
            :closable="false"
          />
          <el-form label-position="top" class="mt-3" @submit.prevent="saveEmbedding">
            <el-row :gutter="16">
              <el-col :xs="24" :md="12">
                <el-form-item label="语义计算方式">
                  <el-select v-model="embeddingForm.mode" style="width: 100%">
                    <el-option value="off" label="本地 TF-IDF（默认、免费、离线）" />
                    <el-option value="api" label="Embedding 向量（发送到外部服务）" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="Embedding Model">
                  <el-input v-model="embeddingForm.model" placeholder="text-embedding-3-small / bge-m3" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="独立 Base URL（可选）">
                  <el-input v-model="embeddingForm.base_url" placeholder="留空沿用 LLM Base URL" />
                  <div v-if="embeddingUsesLlm" class="small muted">当前沿用 LLM：{{ llmForm.base_url }}</div>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="独立 API Key（可选）">
                  <el-input v-model="embeddingForm.api_key" type="password" show-password placeholder="留空保留已保存配置；无独立 Key 时沿用 LLM" />
                  <div v-if="embeddingKeySet" class="small muted">已配置独立 Key：{{ config.embedding.api_key }}</div>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="单次分析 / 排序总时间预算（秒）">
                  <el-input-number v-model="embeddingForm.budget_seconds" :min="5" :max="600" :step="5" />
                  <div class="small muted">超时或服务失败后，本批任务立即整体回退 TF-IDF，不逐岗位重试。</div>
                </el-form-item>
              </el-col>
            </el-row>
            <div class="form-actions">
              <el-button type="primary" @click="saveEmbedding">保存语义设置</el-button>
              <el-button :loading="testingEmbedding" @click="testEmbedding">测试已保存配置</el-button>
            </div>
          </el-form>
          <p class="hint mt-3">
            长文本按句子分块并加权汇总。向量缓存保存在本地 SQLite，按端点、模型、账户与文本隔离；密钥仅以不可逆摘要参与缓存索引，不写入缓存。匹配结果会显示实际算法及回退原因。
          </p>
        </el-card>
      </el-tab-pane>

      <!-- OCR 兜底 -->
      <el-tab-pane name="ocr">
        <template #label>
          <span class="tab-label"><el-icon><Document /></el-icon>OCR 兜底</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Document /></el-icon>
              <span>OCR 兜底</span>
              <span class="small muted head-note">2.2</span>
            </div>
          </template>

          <p class="hint mt-0">
            扫描件 PDF 无文本层时使用。需要本机安装
            <span class="mono">tesseract</span>，并执行
            <span class="mono">.\.venv\Scripts\python.exe tools\pip_bootstrap.py install pytesseract pillow</span>。
          </p>

          <el-form label-position="top" class="mt-3" @submit.prevent="saveOcr">
            <el-row :gutter="16">
              <el-col :xs="24" :md="8">
                <el-form-item label="启用 OCR">
                  <el-switch v-model="ocrForm.enabled" active-text="开启" inactive-text="关闭" />
                  <div class="small muted">文本型 PDF 无需 OCR，建议保持关闭。</div>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="8">
                <el-form-item label="语言包">
                  <el-input v-model="ocrForm.lang" placeholder="chi_sim+eng" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="8">
                <el-form-item label="tesseract 路径（可选）">
                  <el-input
                    v-model="ocrForm.tesseract_cmd"
                    placeholder="C:\Program Files\Tesseract-OCR\tesseract.exe"
                  />
                </el-form-item>
              </el-col>
            </el-row>

            <div class="form-actions">
              <el-button type="primary" @click="saveOcr">保存 OCR 设置</el-button>
            </div>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 渲染与投递参数 -->
      <el-tab-pane name="render">
        <template #label>
          <span class="tab-label"><el-icon><Box /></el-icon>渲染与投递</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Box /></el-icon>
              <span>渲染与投递参数</span>
            </div>
          </template>

          <el-form label-position="top" @submit.prevent="saveRender">
            <el-row :gutter="16">
              <el-col :xs="24" :md="8">
                <el-form-item label="默认模板">
                  <el-select v-model="renderForm.default_template" class="full">
                    <el-option v-for="t in templates" :key="t.id" :value="t.id" :label="t.label" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="8">
                <el-form-item label="纸张">
                  <el-select v-model="renderForm.page_size" class="full">
                    <el-option value="A4" label="A4" />
                    <el-option value="LETTER" label="Letter" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="8">
                <el-form-item label="每日投递上限（4.10 预留）">
                  <el-input-number
                    v-model="renderForm.daily_limit"
                    :min="0"
                    controls-position="right"
                    class="full"
                  />
                </el-form-item>
              </el-col>
            </el-row>

            <div class="form-actions">
              <el-button type="primary" @click="saveRender">保存</el-button>
            </div>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 运行环境 -->
      <el-tab-pane name="env">
        <template #label>
          <span class="tab-label"><el-icon><Monitor /></el-icon>运行环境</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Monitor /></el-icon>
              <span>运行环境</span>
            </div>
          </template>

          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="渲染字体">
              {{ fonts.regular || '-' }} / {{ fonts.bold || '-' }}
              <div class="small muted">{{ fonts.source || '' }}</div>
            </el-descriptions-item>
            <el-descriptions-item label="中文字体">
              <el-tag size="small" :type="fonts.has_cjk ? 'success' : 'warning'" effect="light">
                {{ fonts.has_cjk ? '已嵌入' : 'CID 字体' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="数据目录">
              <span class="mono">data/</span>
            </el-descriptions-item>
            <el-descriptions-item label="全文检索">
              <el-tag size="small" :type="health && health.fts5 ? 'success' : 'warning'" effect="light">
                {{ health && health.fts5 ? 'FTS5 可用' : '退化为 LIKE' }}
              </el-tag>
            </el-descriptions-item>
          </el-descriptions>

          <p class="hint mt-1">
            PDF 使用 ReportLab 直接生成矢量文本（可被 ATS 解析）；不生成图片型 PDF。
          </p>
        </el-card>
      </el-tab-pane>

      <!-- 数据备份与导出 -->
      <el-tab-pane name="backup">
        <template #label>
          <span class="tab-label"><el-icon><Download /></el-icon>备份与导出</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Download /></el-icon>
              <span>数据备份</span>
              <span class="small muted head-note">5.4</span>
            </div>
          </template>

          <div class="form-actions-left">
            <el-button type="primary" @click="backup">
              <el-icon><Download /></el-icon>立即备份（ZIP）
            </el-button>
            <el-button @click="exportJson">
              <el-icon><Document /></el-icon>导出全部数据（JSON）
            </el-button>
          </div>

          <el-alert
            v-if="backupResult"
            class="mt-3"
            type="success"
            show-icon
            :closable="false"
            title="已生成"
          >
            <a :href="'/backups/' + backupResult" target="_blank" rel="noopener">{{ backupResult }}</a>
          </el-alert>

          <div class="section-title mt-3">备份文件</div>
          <el-table v-if="backups.length" :data="backups" size="small" border stripe>
            <el-table-column label="备份文件" min-width="220">
              <template #default="{ row }">
                <span class="small mono">{{ row.filename }}</span>
              </template>
            </el-table-column>
            <el-table-column label="大小" width="100">
              <template #default="{ row }">
                <span class="small">{{ kb(row.size) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="150">
              <template #default="{ row }">
                <span class="small muted">{{ fmtTime(row.created_at) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="right">
              <template #default="{ row }">
                <el-button
                  size="small"
                  tag="a"
                  :href="'/backups/' + row.filename"
                  target="_blank"
                  rel="noopener"
                >
                  下载
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          <p v-else class="hint">还没有备份。</p>

          <div class="section-title mt-3">导出的文件</div>
          <el-table v-if="exports.length" :data="exports" size="small" border stripe>
            <el-table-column label="文件" min-width="240">
              <template #default="{ row }">
                <span class="small">{{ row.display_name }}</span>
                <el-tag size="small" effect="plain" type="info" class="kind-tag">{{ row.kind }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="大小" width="100">
              <template #default="{ row }">
                <span class="small">{{ kb(row.size) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="right">
              <template #default="{ row }">
                <el-button size="small" tag="a" :href="row.url" target="_blank" rel="noopener">打开</el-button>
              </template>
            </el-table-column>
          </el-table>
          <p v-else class="hint">还没有导出记录。</p>

          <div class="mt-3">
            <el-popconfirm
              title="清理旧导出（保留最近 200 个）？"
              width="240"
              confirm-button-text="清理"
              cancel-button-text="取消"
              @confirm="cleanup"
            >
              <template #reference>
                <el-button size="small">
                  <el-icon><Delete /></el-icon>清理旧导出（保留最近 200 个）
                </el-button>
              </template>
            </el-popconfirm>
          </div>
        </el-card>
      </el-tab-pane>

      <!-- 需求覆盖自检 -->
      <el-tab-pane name="coverage">
        <template #label>
          <span class="tab-label"><el-icon><Document /></el-icon>需求覆盖自检</span>
        </template>
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Document /></el-icon>
              <span>需求覆盖自检</span>
            </div>
          </template>

          <el-table :data="coverageRows" size="small" border stripe>
            <el-table-column label="需求" min-width="300">
              <template #default="{ row }">{{ row.need }}</template>
            </el-table-column>
            <el-table-column label="状态" width="150">
              <template #default="{ row }">
                <el-tag size="small" effect="light" :type="row.type">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="说明" min-width="320">
              <template #default="{ row }">
                <span class="small muted">{{ row.note }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
/* 页头 */
.head-text {
  min-width: 0;
}

.spa-page-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.page-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 18px;
}

/* 标签页 */
.settings-tabs :deep(.el-tabs__header) {
  margin-bottom: 12px;
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

/* 卡片通用间距与标题行 */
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

.head-note {
  margin-left: auto;
  font-weight: 400;
}

/* 表单 */
.full {
  width: 100%;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.form-actions-left {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

/* api_key 脱敏提示 */
.key-hint {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 6px;
  line-height: 1.6;
}

.key-tag {
  flex: none;
}

/* 小节标题 */
.section-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--el-text-color-regular, #3d4a58);
  margin-bottom: 8px;
}

/* 快速接入：厂商预设 */
.quick-connect {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px dashed var(--c-line, #dde3ea);
  border-radius: 10px;
  background: var(--c-surface-2, #fafbfd);
}

.quick-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.quick-select {
  flex: 1;
  min-width: 0;
}

.quick-opt-hint {
  float: right;
  margin-left: 8px;
}

.quick-hint {
  margin-top: 6px;
  line-height: 1.6;
}

.key-link {
  flex: none;
  font-size: 12.5px;
  color: var(--c-brand, #1f4e79);
  text-decoration: none;
  white-space: nowrap;
}

.key-link:hover {
  text-decoration: underline;
}

/* 模型选择行：下拉 + 获取按钮 */
.model-row {
  display: flex;
  gap: 8px;
  width: 100%;
}

.model-select {
  flex: 1;
  min-width: 0;
}

.model-opt-note {
  float: right;
  margin-left: 10px;
}

.model-hint {
  margin-top: 4px;
  line-height: 1.5;
  word-break: break-all;
}

/* 导出文件里的类型标签 */
.kind-tag {
  margin-left: 6px;
}
</style>

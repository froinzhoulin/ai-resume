<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleCheck,
  Document,
  DocumentCopy,
  Download,
  FolderAdd,
  Plus,
  Refresh,
  Upload,
  View,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'
import TemplateCustomDesigner from './templates/TemplateCustomDesigner.vue'

const route = useRoute()
const router = useRouter()

const templates = ref([])
const resumes = ref([])
const selectedTemplate = ref('')
const selectedResume = ref(null)
const selectedLang = ref('zh')
const loading = ref(false)
const loadError = ref('')
const exporting = ref('')
const pdfResult = ref(null)
const wordResult = ref(null)
const previewPage = ref(1)
const customAccent = ref('#476A88')
const customTextColor = ref('#243343')
const customMutedColor = ref('#586B7A')
const customFont = ref('sans')
const customFontScale = ref(100)
const customLayout = ref('single')
const customDensity = ref('balanced')
const customAlign = ref('left')
const customSectionStyle = ref('line')
const customMargin = ref(16)

const customStyle = computed(() => ({
  accent: customAccent.value,
  text_color: customTextColor.value,
  muted_color: customMutedColor.value,
  font_family: customFont.value,
  font_scale: customFontScale.value,
  layout: customLayout.value,
  density: customDensity.value,
  align: customAlign.value,
  section_style: customSectionStyle.value,
  margin_mm: customMargin.value,
}))

function resetCustomDefaults() {
  customAccent.value = '#476A88'
  customTextColor.value = '#243343'
  customMutedColor.value = '#586B7A'
  customFont.value = 'sans'
  customFontScale.value = 100
  customLayout.value = 'single'
  customDensity.value = 'balanced'
  customAlign.value = 'left'
  customSectionStyle.value = 'line'
  customMargin.value = 16
}

const descriptions = {
  cn_pro: {
    eyebrow: '清晰 · 紧凑 · 中文优先',
    summary: '强调职位与经历层级，适合中文岗位和信息较完整的简历。',
    points: ['重点信息集中在页首', '章节分隔清楚', '适合较丰富的项目经历'],
  },
  cn_modern: {
    eyebrow: '蓝绿 · 现代 · 清爽',
    summary: '用蓝绿色强调姓名和章节，适合产品、技术与设计相关岗位。',
    points: ['鲜明的蓝绿识别色', '层次分明的章节', '适合现代职场岗位'],
  },
  cn_compact: {
    eyebrow: '紧凑 · 商务 · 高密度',
    summary: '缩小留白并保持清晰层级，适合经历和项目较丰富的简历。',
    points: ['更高的信息密度', '克制的深灰配色', '适合内容较多的简历'],
  },
  cn_warm: {
    eyebrow: '暖色 · 典雅 · 从容',
    summary: '居中姓名配合柔和暖色，适合咨询、教育与品牌类岗位。',
    points: ['居中的姓名区', '柔和的暖色标题', '留白舒展'],
  },
  custom: {
    eyebrow: '字体 · 布局 · 配色 · 细节',
    summary: '组合字体、页眉布局、色彩与间距，生成自己的简历版式。',
    points: ['三种布局与字族', '多色与章节样式', 'PDF / Word 同步生效'],
  },
  en_min: {
    eyebrow: '克制 · 留白 · 国际化',
    summary: '采用更轻的标题和留白，适合英文简历及偏简洁的表达。',
    points: ['减少装饰元素', '突出内容本身', '中文内容也可使用'],
  },
}

const activeTemplate = computed(() => templates.value.find((item) => item.id === selectedTemplate.value))
const activeResume = computed(() => resumes.value.find((item) => item.id === Number(selectedResume.value)))
const previewUrl = computed(() => pdfResult.value?.url || '')
const previewImageUrl = computed(() =>
  pdfResult.value?.filename
    ? '/api/exports/' + encodeURIComponent(pdfResult.value.filename) + '/preview?page=' + previewPage.value
    : '',
)

watch([selectedTemplate, selectedResume, selectedLang], () => {
  pdfResult.value = null
  wordResult.value = null
  previewPage.value = 1
})

const validColor = (value) => /^#[0-9a-fA-F]{6}$/.test(value || '')

watch(customStyle, () => {
  if (!validColor(customAccent.value)) {
    customAccent.value = '#476A88'
    return
  }
  if (!validColor(customTextColor.value)) {
    customTextColor.value = '#243343'
    return
  }
  if (!validColor(customMutedColor.value)) {
    customMutedColor.value = '#586B7A'
    return
  }
  if (selectedTemplate.value === 'custom') {
    pdfResult.value = null
    wordResult.value = null
    previewPage.value = 1
  }
  try {
    localStorage.setItem('resume-custom-template', JSON.stringify(customStyle.value))
  } catch {
    /* storage may be unavailable */
  }
})

function loadCustomStyle() {
  try {
    const saved = JSON.parse(localStorage.getItem('resume-custom-template') || '{}')
    if (validColor(saved.accent)) customAccent.value = saved.accent
    if (validColor(saved.text_color)) customTextColor.value = saved.text_color
    if (validColor(saved.muted_color)) customMutedColor.value = saved.muted_color
    if (['sans', 'serif', 'bold'].includes(saved.font_family)) customFont.value = saved.font_family
    if (Number.isInteger(saved.font_scale) && saved.font_scale >= 85 && saved.font_scale <= 120) {
      customFontScale.value = saved.font_scale
    }
    if (['single', 'banner', 'columns'].includes(saved.layout)) customLayout.value = saved.layout
    if (['compact', 'balanced', 'spacious'].includes(saved.density)) customDensity.value = saved.density
    if (['left', 'center'].includes(saved.align)) customAlign.value = saved.align
    if (['line', 'plain', 'block'].includes(saved.section_style)) customSectionStyle.value = saved.section_style
    if (Number.isInteger(saved.margin_mm) && saved.margin_mm >= 12 && saved.margin_mm <= 24) {
      customMargin.value = saved.margin_mm
    }
  } catch {
    /* use defaults */
  }
}

async function loadData({ preserveSelection = false } = {}) {
  loading.value = true
  loadError.value = ''
  if (!preserveSelection) {
    pdfResult.value = null
    wordResult.value = null
    previewPage.value = 1
  }
  const [templateResponse, resumeResponse] = await Promise.all([
    api('/api/templates'),
    api('/api/resumes?limit=1000'),
  ])
  loading.value = false
  if (!templateResponse.ok || !resumeResponse.ok) {
    loadError.value = templateResponse.error || resumeResponse.error || '加载失败'
    return
  }
  templates.value = templateResponse.data?.templates || []
  resumes.value = Array.isArray(resumeResponse.data) ? resumeResponse.data : []

  const queryTemplate = String(route.query.template || '')
  const queryResume = Number(route.query.resume_id)
  if (!(preserveSelection && templates.value.some((item) => item.id === selectedTemplate.value))) {
    selectedTemplate.value = templates.value.some((item) => item.id === queryTemplate)
      ? queryTemplate
      : (templates.value[0]?.id || '')
  }
  if (!(preserveSelection && resumes.value.some((item) => item.id === Number(selectedResume.value)))) {
    selectedResume.value = resumes.value.some((item) => item.id === queryResume)
      ? queryResume
      : (resumes.value[0]?.id ?? null)
  }
  if (!preserveSelection) {
    selectedLang.value = route.query.lang === 'en' ? 'en' : 'zh'
  }
}

async function generate(kind) {
  if (!selectedTemplate.value || !selectedResume.value || exporting.value) return
  const resumeId = Number(selectedResume.value)
  const templateId = selectedTemplate.value
  const lang = selectedLang.value
  const appearance = templateId === 'custom' ? { ...customStyle.value } : null
  exporting.value = kind
  const result = await api('/api/export/' + kind, {
    method: 'POST',
    body: { resume_id: resumeId, template: templateId, lang, custom_style: appearance },
  })
  exporting.value = ''
  if (!result.ok) {
    toast((kind === 'pdf' ? 'PDF' : 'Word') + ' 生成失败：' + (result.error || '未知错误'), 'err')
    return
  }
  if (
    resumeId !== Number(selectedResume.value) ||
    templateId !== selectedTemplate.value ||
    lang !== selectedLang.value ||
    (appearance && JSON.stringify(appearance) !== JSON.stringify(customStyle.value))
  ) {
    return
  }
  if (kind === 'pdf') {
    previewPage.value = 1
    pdfResult.value = result.data
  } else {
    wordResult.value = result.data
  }
  toast((kind === 'pdf' ? 'PDF 预览' : 'Word 文件') + '已生成', 'ok')
}

const previewImgError = ref(false)
watch(previewImageUrl, () => {
  previewImgError.value = false
})

function localDateStr() {
  const d = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

const savingVersion = ref(false)
async function saveAsVersion() {
  if (!selectedResume.value || !selectedTemplate.value || savingVersion.value) return
  savingVersion.value = true
  const label = activeTemplate.value?.label || selectedTemplate.value
  const res = await api('/api/resumes/' + Number(selectedResume.value) + '/versions', {
    method: 'POST',
    body: {
      name: `${label} · ${localDateStr()}`,
      template: selectedTemplate.value,
      lang: selectedLang.value,
      custom_style: selectedTemplate.value === 'custom' ? { ...customStyle.value } : null,
      note: '来自简历模板页',
    },
  })
  savingVersion.value = false
  if (!res.ok) {
    toast('保存版本失败：' + (res.error || '未知错误'), 'err')
    return
  }
  toast(`已保存版本「${res.data.name}」，可在编辑页版本管理里导出`, 'ok')
}

const autoFitting = ref(false)
async function autoFit(targetPages = 1) {
  if (!selectedResume.value || autoFitting.value || exporting.value) return
  const resumeId = Number(selectedResume.value)
  const templateId = selectedTemplate.value
  autoFitting.value = true
  const res = await api('/api/export/auto-fit', {
    method: 'POST',
    body: {
      resume_id: resumeId,
      target_pages: targetPages,
      custom_style: customStyle.value,
      lang: selectedLang.value,
    },
  })
  autoFitting.value = false
  if (!res.ok) {
    toast(res.error || '自动排版计算失败', 'err')
    return
  }
  if (resumeId !== Number(selectedResume.value) || templateId !== selectedTemplate.value) return
  const data = res.data
  if (data?.custom_style) {
    customFontScale.value = data.custom_style.font_scale
    customDensity.value = data.custom_style.density
    customMargin.value = data.custom_style.margin_mm
  }
  await nextTick()
  if (data?.fitted) {
    toast(`已自动适配为 ${targetPages} 页：${(data.changes || []).join('，')}`, 'ok')
  } else {
    toast(data?.changes?.[0] || '内容量过多，已缩至最紧凑参数', 'warn')
  }
  if (selectedTemplate.value === 'custom') {
    await generate('pdf')
  }
}

onMounted(() => {
  loadCustomStyle()
  loadData()
})
</script>

<template>
  <div class="spa-page templates-page">
    <PageHeader
      title="简历模板"
      subtitle="挑选专业版式或自由定制配色、字体与布局，实时生成真实 PDF 预览并导出"
      :icon="DocumentCopy"
      :badge="templates.length ? `${templates.length} 款版式` : ''"
    >
      <template #actions>
        <el-button :loading="loading" :icon="Refresh" @click="loadData({ preserveSelection: true })">
          刷新
        </el-button>
      </template>
    </PageHeader>

    <el-alert v-if="loadError" type="error" :title="loadError" show-icon :closable="false" class="mb-3" />
    <el-skeleton v-if="loading && !templates.length" :rows="8" animated />

    <template v-else-if="templates.length">
      <div class="section-heading">
        <div>
          <h2>选择版式</h2>
          <p>下方为版式结构示意，真实字体与分页效果以生成的 PDF 为准。</p>
        </div>
      </div>

      <div class="template-grid">
        <el-card
          v-for="item in templates"
          :key="item.id"
          :shadow="selectedTemplate === item.id ? 'always' : 'hover'"
          class="template-card is-clickable"
          :class="{ selected: selectedTemplate === item.id }"
          role="button"
          tabindex="0"
          :aria-pressed="selectedTemplate === item.id"
          @click="selectedTemplate = item.id"
          @keydown.enter.prevent="selectedTemplate = item.id"
        >
          <div
            class="template-paper"
            :class="[
              'paper-' + item.id,
              item.id === 'custom'
                ? [
                    'density-' + customDensity,
                    'align-' + customAlign,
                    'layout-' + customLayout,
                    'font-' + customFont,
                    'section-' + customSectionStyle,
                  ]
                : '',
            ]"
            :style="
              item.id === 'custom'
                ? {
                    '--paper-accent': customAccent,
                    '--paper-text': customTextColor,
                    '--paper-muted': customMutedColor,
                    '--paper-scale': customFontScale / 100,
                    '--paper-padding': customMargin + 6 + 'px',
                  }
                : undefined
            "
            aria-hidden="true"
          >
            <div class="paper-header">
              <span class="paper-name">张三</span>
              <span class="paper-role">后端工程师 · 上海</span>
              <span class="paper-contact">138 0000 0000 &nbsp; zhangsan@example.com</span>
            </div>
            <div class="paper-body">
              <div class="paper-section"><span>个人简介</span><i /></div>
              <div class="paper-line wide" />
              <div class="paper-line" />
              <div class="paper-section"><span>工作经历</span><i /></div>
              <div class="paper-job">
                <strong>示例公司 · 后端工程师</strong>
                <small>2021 — 2024</small>
              </div>
              <div class="paper-line wide" />
              <div class="paper-line medium" />
              <div class="paper-section"><span>项目经历</span><i /></div>
              <div class="paper-job">
                <strong>服务平台重构</strong>
                <small>Python / Redis</small>
              </div>
              <div class="paper-line wide" />
              <div class="paper-line short" />
            </div>
          </div>

          <div class="template-info">
            <div class="template-title-row">
              <strong>{{ item.label }}</strong>
              <el-tag
                size="small"
                :type="selectedTemplate === item.id ? 'primary' : 'info'"
                :effect="selectedTemplate === item.id ? 'dark' : 'plain'"
                round
              >
                <el-icon v-if="selectedTemplate === item.id"><Check /></el-icon>
                {{ selectedTemplate === item.id ? '已选择' : '选择模板' }}
              </el-tag>
            </div>
            <span class="template-eyebrow">{{ descriptions[item.id]?.eyebrow || '简历排版' }}</span>
            <p>{{ descriptions[item.id]?.summary || '选择后可用现有简历生成 PDF 预览。' }}</p>
          </div>
        </el-card>
      </div>

      <el-card shadow="never" class="export-panel mt-4" aria-label="模板预览与导出">
        <template #header>
          <div class="card-head">
            <el-icon><View /></el-icon>
            <span>用简历预览与导出</span>
            <span class="small muted">
              {{ activeTemplate?.label || '模板' }} · {{ activeResume?.title || '请选择简历' }}
            </span>
            <div class="head-spacer" />
            <el-tag size="small" effect="plain" type="info">当前内容实时渲染</el-tag>
          </div>
        </template>

        <el-empty v-if="!resumes.length" description="还没有简历，先创建或导入一份。">
          <el-button type="primary" :icon="Plus" @click="router.push('/resumes/new')">新建简历</el-button>
          <el-button :icon="Upload" @click="router.push('/import')">导入简历</el-button>
        </el-empty>

        <TemplateCustomDesigner
          v-if="selectedTemplate === 'custom'"
          v-model:accent="customAccent"
          v-model:text-color="customTextColor"
          v-model:muted-color="customMutedColor"
          v-model:font-family="customFont"
          v-model:font-scale="customFontScale"
          v-model:layout="customLayout"
          v-model:density="customDensity"
          v-model:align="customAlign"
          v-model:section-style="customSectionStyle"
          v-model:margin-mm="customMargin"
          :auto-fitting="autoFitting"
          :disabled-auto-fit="!selectedResume || !!exporting"
          @auto-fit="autoFit"
          @reset="resetCustomDefaults"
        />

        <template v-if="resumes.length">
          <el-form label-position="top" class="export-form">
            <div class="export-controls">
              <el-form-item label="选择简历" class="mb-0">
                <el-select v-model="selectedResume" placeholder="选择简历" class="control-select">
                  <el-option v-for="resume in resumes" :key="resume.id" :value="resume.id" :label="resume.title" />
                </el-select>
              </el-form-item>
              <el-form-item label="标题语言" class="mb-0">
                <el-select v-model="selectedLang" class="control-select">
                  <el-option label="中文" value="zh" />
                  <el-option label="English" value="en" />
                </el-select>
              </el-form-item>
              <div class="control-actions">
                <el-button
                  type="primary"
                  :icon="View"
                  :loading="exporting === 'pdf'"
                  :disabled="!!exporting"
                  @click="generate('pdf')"
                >
                  生成 PDF 预览
                </el-button>
                <el-button
                  :icon="Document"
                  :loading="exporting === 'docx'"
                  :disabled="!!exporting"
                  @click="generate('docx')"
                >
                  生成 Word
                </el-button>
                <el-button
                  :icon="FolderAdd"
                  :loading="savingVersion"
                  :disabled="!!exporting"
                  @click="saveAsVersion"
                >
                  存为版本
                </el-button>
              </div>
            </div>
          </el-form>

          <el-space v-if="descriptions[selectedTemplate]?.points" :size="8" wrap class="mt-3">
            <el-tag
              v-for="point in descriptions[selectedTemplate].points"
              :key="point"
              size="small"
              type="primary"
              effect="light"
              round
            >
              <el-icon><CircleCheck /></el-icon>
              {{ point }}
            </el-tag>
          </el-space>

          <el-alert v-if="wordResult?.url" type="success" show-icon :closable="false" class="mt-3">
            <template #title>
              <div class="row">
                <span>Word 文档已生成：</span>
                <el-link
                  :href="wordResult.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  type="primary"
                  :icon="Download"
                >
                  下载 {{ wordResult.display_name || wordResult.filename }}
                </el-link>
              </div>
            </template>
          </el-alert>

          <el-card v-if="previewUrl" shadow="never" class="preview-panel mt-4">
            <template #header>
              <div class="card-head">
                <el-icon><Document /></el-icon>
                <span>实际 PDF 预览</span>
                <span class="small muted">{{ pdfResult.display_name || pdfResult.filename }}</span>
                <div class="head-spacer" />
                <el-button
                  tag="a"
                  :href="previewUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  type="primary"
                  plain
                  size="small"
                  :icon="Download"
                >
                  打开 / 下载 PDF
                </el-button>
              </div>
            </template>

            <div v-if="(pdfResult.pages || 1) > 1" class="page-controls">
              <el-button-group>
                <el-button size="small" :icon="ArrowLeft" :disabled="previewPage <= 1" @click="previewPage--">
                  上一页
                </el-button>
                <el-button size="small" :disabled="previewPage >= pdfResult.pages" @click="previewPage++">
                  下一页
                  <el-icon class="el-icon--right"><ArrowRight /></el-icon>
                </el-button>
              </el-button-group>
              <el-tag size="small" type="info" effect="plain">
                第 {{ previewPage }} / {{ pdfResult.pages }} 页
              </el-tag>
            </div>

            <div class="preview-canvas">
              <el-alert
                v-if="previewImgError"
                type="warning"
                show-icon
                :closable="false"
                title="预览图加载失败，请点击右上角直接打开或下载 PDF。"
              />
              <img
                v-else
                :src="previewImageUrl"
                :alt="'简历 PDF 第 ' + previewPage + ' 页预览'"
                @error="previewImgError = true"
              />
            </div>
          </el-card>

          <el-empty
            v-else
            class="preview-placeholder mt-4"
            :image-size="76"
            description="点击「生成 PDF 预览」在这里查看真实排版效果（使用当前简历内容，不会修改原简历）"
          />
        </template>
      </el-card>
    </template>
  </div>
</template>

<style scoped>
.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin: 14px 0 12px;
}

.section-heading h2 {
  margin: 0;
  font-size: 15px;
  color: var(--c-ink);
}

.section-heading p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--c-ink-soft);
}

.template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px;
}

.template-card {
  cursor: pointer;
}

.template-card :deep(.el-card__body) {
  padding: 18px;
}

.template-card.selected {
  border: 2px solid var(--c-brand);
  box-shadow: 0 0 0 3px rgba(31, 78, 121, 0.1);
}

.template-paper {
  box-sizing: border-box;
  width: min(100%, 254px);
  height: 320px;
  margin: 0 auto;
  padding: 26px 22px;
  background: #fff;
  border: 1px solid #e2e7eb;
  box-shadow: 0 9px 22px rgba(21, 38, 56, 0.1);
  color: #223246;
  overflow: hidden;
}

.paper-header {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 2px solid #204d76;
}

.paper-name { font-size: 17px; font-weight: 750; letter-spacing: 0.04em; }
.paper-role { font-size: 7px; font-weight: 650; }
.paper-contact { font-size: 5.5px; color: #708094; }
.paper-section { display: flex; align-items: center; gap: 8px; margin: 13px 0 7px; color: #204d76; font-size: 8px; font-weight: 700; }
.paper-section i { height: 1px; background: #b8c9d6; flex: 1; }
.paper-line { height: 4px; width: 78%; margin: 5px 0; border-radius: 4px; background: #d8dfe5; }
.paper-line.wide { width: 96%; }
.paper-line.medium { width: 68%; }
.paper-line.short { width: 48%; }
.paper-job { display: flex; justify-content: space-between; gap: 6px; font-size: 6px; }
.paper-job small { font-size: 5.5px; color: #758394; white-space: nowrap; }

.paper-cn_modern { border-top: 7px solid #087e80; border-left: 5px solid #087e80; }
.paper-cn_modern .paper-header { border-color: #8bc7c4; }
.paper-cn_modern .paper-name, .paper-cn_modern .paper-section { color: #087e80; }
.paper-cn_modern .paper-section i { background: #a9d5d2; }

.paper-cn_compact { padding: 19px 18px; }
.paper-cn_compact .paper-header { border-color: #263746; padding-bottom: 8px; }
.paper-cn_compact .paper-name { color: #263746; font-size: 15px; }
.paper-cn_compact .paper-section { color: #263746; margin: 8px 0 5px; }
.paper-cn_compact .paper-line { margin: 3px 0; }

.paper-cn_warm { border-top: 4px solid #d7b8a5; }
.paper-cn_warm .paper-header { align-items: center; text-align: center; border-color: #d7b8a5; }
.paper-cn_warm .paper-name { color: #9a6148; font-size: 19px; }
.paper-cn_warm .paper-section { color: #9a6148; margin-top: 16px; }
.paper-cn_warm .paper-section i { background: #dbc7ba; }

.paper-custom { border-top: 5px solid var(--paper-accent); color: var(--paper-text); padding: var(--paper-padding); }
.paper-custom .paper-header { border-color: var(--paper-accent); }
.paper-custom .paper-name, .paper-custom .paper-section { color: var(--paper-accent); }
.paper-custom .paper-name { font-size: calc(17px * var(--paper-scale)); }
.paper-custom .paper-role, .paper-custom .paper-contact, .paper-custom .paper-job small { color: var(--paper-muted); }
.paper-custom .paper-section { font-size: calc(8px * var(--paper-scale)); }
.paper-custom .paper-section i { background: var(--paper-accent); opacity: 0.5; }
.paper-custom.font-serif { font-family: 'SimSun', 'Songti SC', Georgia, serif; }
.paper-custom.font-bold { font-family: 'SimHei', 'Microsoft YaHei', sans-serif; font-weight: 650; }
.paper-custom.layout-banner .paper-header { margin: -12px -12px 0; padding: 12px; background: var(--paper-accent); border: 0; }
.paper-custom.layout-banner .paper-name, .paper-custom.layout-banner .paper-role, .paper-custom.layout-banner .paper-contact { color: #fff; }
.paper-custom.layout-columns .paper-body { columns: 2; column-gap: 9px; }
.paper-custom.layout-columns .paper-section { break-inside: avoid; }
.paper-custom.section-plain .paper-section i, .paper-custom.section-block .paper-section i { display: none; }
.paper-custom.section-block .paper-section { padding: 3px 5px; background: color-mix(in srgb, var(--paper-accent) 14%, white); }
.paper-custom.align-center .paper-header { align-items: center; text-align: center; }
.paper-custom.density-compact { padding: max(12px, calc(var(--paper-padding) - 4px)); }
.paper-custom.density-compact .paper-section { margin: 8px 0 5px; }
.paper-custom.density-compact .paper-line { margin: 3px 0; }
.paper-custom.density-spacious .paper-section { margin-top: 18px; }
.paper-custom.density-spacious .paper-line { margin: 7px 0; }

.paper-en_min .paper-header { border-bottom: 1px solid #aab1b8; align-items: center; text-align: center; }
.paper-en_min .paper-name { font-family: Georgia, serif; font-weight: 500; font-size: 19px; letter-spacing: 0.09em; }
.paper-en_min .paper-section { color: #343f4a; font-family: Georgia, serif; font-weight: 500; letter-spacing: 0.06em; text-transform: uppercase; margin-top: 17px; }
.paper-en_min .paper-section i { background: #cfd4d8; }

.template-info {
  padding: 16px 2px 0;
}

.template-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.template-title-row strong {
  font-size: 15px;
  color: var(--c-ink);
}

.template-eyebrow {
  display: block;
  margin-top: 6px;
  font-size: 11.5px;
  color: var(--c-ink-faint);
}

.template-info p {
  margin: 8px 0 0;
  color: var(--c-ink-soft);
  font-size: 12.5px;
  line-height: 1.6;
}

.export-controls {
  display: grid;
  grid-template-columns: minmax(180px, 1.4fr) minmax(130px, 0.65fr) auto;
  gap: 14px;
  align-items: end;
}

.control-select {
  width: 100%;
}

.control-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}

.control-actions .el-button + .el-button {
  margin-left: 0;
}

.preview-panel :deep(.el-card__body) {
  padding: 0;
}

.page-controls {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-line-soft);
  background: var(--c-surface-2);
}

.preview-canvas {
  padding: 18px;
  background: var(--bg-subtle);
  text-align: center;
}

.preview-canvas img {
  display: block;
  width: min(100%, 780px);
  height: auto;
  margin: 0 auto;
  background: #fff;
  box-shadow: 0 8px 26px rgba(22, 39, 56, 0.16);
}

.preview-placeholder {
  border: 1px dashed var(--c-line);
  border-radius: 12px;
  background: var(--c-surface-2);
  padding: 28px 16px;
}

@media (max-width: 760px) {
  .template-grid,
  .export-controls {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

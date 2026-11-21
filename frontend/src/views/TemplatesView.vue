<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Document, Download, FolderAdd, MagicStick, Refresh, View } from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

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
const palettePresets = [
  { label: '沉稳蓝', accent: '#476A88', text_color: '#243343', muted_color: '#586B7A' },
  { label: '森林绿', accent: '#28756A', text_color: '#203A36', muted_color: '#5F7470' },
  { label: '暖棕', accent: '#9A6148', text_color: '#3F322C', muted_color: '#756760' },
  { label: '经典黑', accent: '#30343A', text_color: '#20242A', muted_color: '#697079' },
]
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

function applyPalette(palette) {
  customAccent.value = palette.accent
  customTextColor.value = palette.text_color
  customMutedColor.value = palette.muted_color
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
const previewImageUrl = computed(() => pdfResult.value?.filename
  ? '/api/exports/' + encodeURIComponent(pdfResult.value.filename) + '/preview?page=' + previewPage.value
  : '')

watch([selectedTemplate, selectedResume, selectedLang], () => {
  pdfResult.value = null
  wordResult.value = null
  previewPage.value = 1
})

const validColor = (value) => /^#[0-9a-fA-F]{6}$/.test(value || '')

watch(customStyle, () => {
  if (!validColor(customAccent.value)) { customAccent.value = '#476A88'; return }
  if (!validColor(customTextColor.value)) { customTextColor.value = '#243343'; return }
  if (!validColor(customMutedColor.value)) { customMutedColor.value = '#586B7A'; return }
  if (selectedTemplate.value === 'custom') {
    pdfResult.value = null
    wordResult.value = null
    previewPage.value = 1
  }
  try { localStorage.setItem('resume-custom-template', JSON.stringify(customStyle.value)) } catch { /* storage may be unavailable */ }
})

function loadCustomStyle() {
  try {
    const saved = JSON.parse(localStorage.getItem('resume-custom-template') || '{}')
    if (validColor(saved.accent)) customAccent.value = saved.accent
    if (validColor(saved.text_color)) customTextColor.value = saved.text_color
    if (validColor(saved.muted_color)) customMutedColor.value = saved.muted_color
    if (['sans', 'serif', 'bold'].includes(saved.font_family)) customFont.value = saved.font_family
    if (Number.isInteger(saved.font_scale) && saved.font_scale >= 85 && saved.font_scale <= 120) customFontScale.value = saved.font_scale
    if (['single', 'banner', 'columns'].includes(saved.layout)) customLayout.value = saved.layout
    if (['compact', 'balanced', 'spacious'].includes(saved.density)) customDensity.value = saved.density
    if (['left', 'center'].includes(saved.align)) customAlign.value = saved.align
    if (['line', 'plain', 'block'].includes(saved.section_style)) customSectionStyle.value = saved.section_style
    if (Number.isInteger(saved.margin_mm) && saved.margin_mm >= 12 && saved.margin_mm <= 24) customMargin.value = saved.margin_mm
  } catch { /* use defaults */ }
}

async function loadData() {
  loading.value = true
  loadError.value = ''
  pdfResult.value = null
  wordResult.value = null
  previewPage.value = 1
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
  selectedTemplate.value = templates.value.some((item) => item.id === queryTemplate)
    ? queryTemplate
    : (templates.value[0]?.id || '')
  selectedResume.value = resumes.value.some((item) => item.id === queryResume)
    ? queryResume
    : (resumes.value[0]?.id ?? null)
  selectedLang.value = route.query.lang === 'en' ? 'en' : 'zh'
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
  // A changed selection must never show a document rendered with the previous options.
  if (resumeId !== Number(selectedResume.value) || templateId !== selectedTemplate.value || lang !== selectedLang.value || (appearance && JSON.stringify(appearance) !== JSON.stringify(customStyle.value))) return
  if (kind === 'pdf') {
    previewPage.value = 1
    pdfResult.value = result.data
  }
  else wordResult.value = result.data
  toast((kind === 'pdf' ? 'PDF 预览' : 'Word 文件') + '已生成', 'ok')
}

// 把当前「模板 + 语言 + 自定义参数」存成简历版本：custom_style 随版本落库，
// 之后在任何浏览器按版本导出都能复现同样的外观（不再只依赖本机 localStorage）。
const savingVersion = ref(false)
async function saveAsVersion() {
  if (!selectedResume.value || !selectedTemplate.value || savingVersion.value) return
  savingVersion.value = true
  const label = activeTemplate.value?.label || selectedTemplate.value
  const res = await api('/api/resumes/' + Number(selectedResume.value) + '/versions', {
    method: 'POST',
    body: {
      name: `${label} · ${new Date().toISOString().slice(0, 10)}`,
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
  if (!selectedResume.value || autoFitting.value) return
  autoFitting.value = true
  const res = await api('/api/export/auto-fit', {
    method: 'POST',
    body: {
      resume_id: Number(selectedResume.value),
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
  const data = res.data
  if (data?.custom_style) {
    customFontScale.value = data.custom_style.font_scale
    customDensity.value = data.custom_style.density
    customMargin.value = data.custom_style.margin_mm
  }
  if (data?.fitted) {
    toast(`已自动适配为 ${targetPages} 页：${(data.changes || []).join('，')}`, 'ok')
    if (selectedTemplate.value === 'custom') {
      generate('pdf')
    }
  } else {
    toast(data?.changes?.[0] || '内容量过多，已缩至最紧凑参数', 'warn')
    if (selectedTemplate.value === 'custom') {
      generate('pdf')
    }
  }
}

onMounted(() => { loadCustomStyle(); loadData() })
</script>

<template>
  <div class="spa-page templates-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">简历模板</div>
        <p class="page-subtitle">先选版式，再用你的简历生成实际文件。</p>
      </div>
      <el-button :loading="loading" :icon="Refresh" @click="loadData">刷新</el-button>
    </div>

    <el-alert v-if="loadError" type="error" :title="loadError" show-icon :closable="false" class="mb-3" />
    <el-skeleton v-if="loading && !templates.length" :rows="8" animated />

    <template v-else-if="templates.length">
      <div class="section-heading">
        <div>
          <h2>选择版式</h2>
          <p>下方为版式示意。真实排版以生成的 PDF 为准。</p>
        </div>
        <span class="section-count">{{ templates.length }} 款可用</span>
      </div>

      <div class="template-grid">
        <button
          v-for="item in templates"
          :key="item.id"
          type="button"
          class="template-card"
          :class="{ selected: selectedTemplate === item.id }"
          :aria-pressed="selectedTemplate === item.id"
          @click="selectedTemplate = item.id"
        >
          <div
            class="template-paper"
            :class="['paper-' + item.id, item.id === 'custom' ? ['density-' + customDensity, 'align-' + customAlign, 'layout-' + customLayout, 'font-' + customFont, 'section-' + customSectionStyle] : '']"
            :style="item.id === 'custom' ? { '--paper-accent': customAccent, '--paper-text': customTextColor, '--paper-muted': customMutedColor, '--paper-scale': customFontScale / 100, '--paper-padding': (customMargin + 6) + 'px' } : undefined"
            aria-hidden="true"
          >
            <div class="paper-header">
              <span class="paper-name">张三</span>
              <span class="paper-role">后端工程师 · 上海</span>
              <span class="paper-contact">138 0000 0000 &nbsp; zhangsan@example.com</span>
            </div>
            <div class="paper-body">
              <div class="paper-section"><span>个人简介</span><i /></div>
              <div class="paper-line wide" /><div class="paper-line" />
              <div class="paper-section"><span>工作经历</span><i /></div>
              <div class="paper-job"><strong>示例公司 · 后端工程师</strong><small>2021 — 2024</small></div>
              <div class="paper-line wide" /><div class="paper-line medium" />
              <div class="paper-section"><span>项目经历</span><i /></div>
              <div class="paper-job"><strong>服务平台重构</strong><small>Python / Redis</small></div>
              <div class="paper-line wide" /><div class="paper-line short" />
            </div>
          </div>
          <div class="template-info">
            <div class="template-title-row">
              <strong>{{ item.label }}</strong>
              <span class="selection-indicator">{{ selectedTemplate === item.id ? '已选择' : '选择模板' }}</span>
            </div>
            <span class="template-eyebrow">{{ descriptions[item.id]?.eyebrow || '简历排版' }}</span>
            <p>{{ descriptions[item.id]?.summary || '选择后可用现有简历生成 PDF 预览。' }}</p>
          </div>
        </button>
      </div>

      <section class="export-panel" aria-label="模板预览与导出">
        <div class="section-heading panel-heading">
          <div>
            <h2>用简历预览</h2>
            <p>{{ activeTemplate?.label || '模板' }} · {{ activeResume?.title || '请选择简历' }}</p>
          </div>
          <el-tag effect="plain" type="info">当前内容</el-tag>
        </div>

        <el-empty v-if="!resumes.length" description="还没有简历，先创建或导入一份。">
          <el-button type="primary" @click="router.push('/resumes/new')">新建简历</el-button>
          <el-button @click="router.push('/import')">导入 PDF</el-button>
        </el-empty>

        <div v-if="selectedTemplate === 'custom'" class="custom-editor" aria-label="自定义模板设置">
          <div class="custom-editor-head">
            <div><strong>设计你的简历</strong><span>组合布局、字体、颜色与排版细节</span></div>
            <div class="custom-head-actions">
              <el-button type="primary" plain size="small" :loading="autoFitting" :icon="MagicStick" @click="autoFit(1)">一键自适应一页</el-button>
              <el-button text size="small" @click="applyPalette(palettePresets[0]); customFont = 'sans'; customFontScale = 100; customLayout = 'single'; customDensity = 'balanced'; customAlign = 'left'; customSectionStyle = 'line'; customMargin = 16">恢复默认</el-button>
            </div>
          </div>

          <div class="custom-group">
            <h3>布局</h3>
            <div class="layout-options">
              <button v-for="option in [{ id: 'single', label: '经典单栏', detail: '顺序阅读' }, { id: 'banner', label: '色块页眉', detail: '突出姓名' }, { id: 'columns', label: '双栏内容', detail: '分栏展示' }]"
                :key="option.id" type="button" :class="{ active: customLayout === option.id }" :aria-pressed="customLayout === option.id" @click="customLayout = option.id">
                <span class="layout-glyph" :class="'glyph-' + option.id"><i /><i /><i /></span>
                <strong>{{ option.label }}</strong><small>{{ option.detail }}</small>
              </button>
            </div>
          </div>

          <div class="custom-group">
            <h3>字体</h3>
            <div class="custom-field-grid">
              <label><span>字族</span>
                <el-select v-model="customFont" class="control-select">
                  <el-option label="现代无衬线" value="sans" />
                  <el-option label="经典宋体 / 衬线" value="serif" />
                  <el-option label="醒目黑体" value="bold" />
                </el-select>
              </label>
              <label><span>整体字号 <b>{{ customFontScale }}%</b></span>
                <el-slider v-model="customFontScale" :min="85" :max="120" :step="5" />
              </label>
            </div>
          </div>

          <div class="custom-group">
            <h3>颜色</h3>
            <div class="palette-presets">
              <button v-for="palette in palettePresets" :key="palette.label" type="button"
                :class="{ active: customAccent === palette.accent && customTextColor === palette.text_color && customMutedColor === palette.muted_color }"
                :aria-pressed="customAccent === palette.accent && customTextColor === palette.text_color && customMutedColor === palette.muted_color"
                @click="applyPalette(palette)">
                <i :style="{ background: palette.accent }" />{{ palette.label }}
              </button>
            </div>
            <div class="custom-field-grid color-fields">
              <label><span>强调色</span><div><el-color-picker v-model="customAccent" :show-alpha="false" color-format="hex" /><code>{{ customAccent }}</code></div></label>
              <label><span>正文色</span><div><el-color-picker v-model="customTextColor" :show-alpha="false" color-format="hex" /><code>{{ customTextColor }}</code></div></label>
              <label><span>辅助文字</span><div><el-color-picker v-model="customMutedColor" :show-alpha="false" color-format="hex" /><code>{{ customMutedColor }}</code></div></label>
            </div>
          </div>

          <div class="custom-group">
            <h3>排版细节</h3>
            <div class="custom-field-grid">
              <label><span>内容密度</span><el-select v-model="customDensity" class="control-select">
                <el-option label="紧凑" value="compact" /><el-option label="标准" value="balanced" /><el-option label="舒展" value="spacious" />
              </el-select></label>
              <label><span>姓名与联系方式</span><el-select v-model="customAlign" class="control-select">
                <el-option label="左对齐" value="left" /><el-option label="居中" value="center" />
              </el-select></label>
              <label><span>章节标题</span><el-select v-model="customSectionStyle" class="control-select">
                <el-option label="细线分隔" value="line" /><el-option label="纯文字" value="plain" /><el-option label="浅色底块" value="block" />
              </el-select></label>
              <label><span>页边距 <b>{{ customMargin }} mm</b></span><el-slider v-model="customMargin" :min="12" :max="24" :step="1" /></label>
            </div>
          </div>
          <p class="custom-hint">设置自动保存在此浏览器；点「存为版本」会把外观参数随版本保存，换设备导出也能复现。修改后重新生成 PDF 或 Word，即可看到实际效果。</p>
        </div>

        <template v-if="resumes.length">
          <div class="export-controls">
            <label>
              <span>简历</span>
              <el-select v-model="selectedResume" placeholder="选择简历" class="control-select">
                <el-option v-for="resume in resumes" :key="resume.id" :value="resume.id" :label="resume.title" />
              </el-select>
            </label>
            <label>
              <span>标题语言</span>
              <el-select v-model="selectedLang" class="control-select">
                <el-option label="中文" value="zh" />
                <el-option label="English" value="en" />
              </el-select>
            </label>
            <div class="control-actions">
              <el-button type="primary" :icon="View" :loading="exporting === 'pdf'" :disabled="!!exporting" @click="generate('pdf')">
                生成 PDF 预览
              </el-button>
              <el-button :icon="Document" :loading="exporting === 'docx'" :disabled="!!exporting" @click="generate('docx')">
                生成 Word
              </el-button>
              <el-button :icon="FolderAdd" :loading="savingVersion" :disabled="!!exporting" @click="saveAsVersion">
                存为版本
              </el-button>
            </div>
          </div>

          <div v-if="descriptions[selectedTemplate]?.points" class="template-points">
            <span v-for="point in descriptions[selectedTemplate].points" :key="point">{{ point }}</span>
          </div>

          <div v-if="wordResult?.url" class="download-note">
            Word 已生成：<a :href="wordResult.url" target="_blank" rel="noopener noreferrer">下载 {{ wordResult.display_name || wordResult.filename }}</a>
          </div>

          <div v-if="previewUrl" class="preview-panel">
            <div class="preview-heading">
              <div>
                <strong>实际 PDF 预览</strong>
                <span>{{ pdfResult.display_name || pdfResult.filename }}</span>
              </div>
              <a :href="previewUrl" target="_blank" rel="noopener noreferrer" class="download-link">
                <el-icon><Download /></el-icon> 打开 / 下载 PDF
              </a>
            </div>
            <div v-if="(pdfResult.pages || 1) > 1" class="page-controls">
              <el-button size="small" :disabled="previewPage <= 1" @click="previewPage--">上一页</el-button>
              <span>第 {{ previewPage }} / {{ pdfResult.pages }} 页</span>
              <el-button size="small" :disabled="previewPage >= pdfResult.pages" @click="previewPage++">下一页</el-button>
            </div>
            <div class="preview-canvas">
              <img :src="previewImageUrl" :alt="'简历 PDF 第 ' + previewPage + ' 页预览'" />
            </div>
          </div>
          <div v-else class="preview-placeholder">
            <el-icon :size="30"><Document /></el-icon>
            <strong>生成后在这里查看真实排版</strong>
            <span>使用当前简历内容，不会修改简历或自动保存新版本。</span>
          </div>
        </template>
      </section>
    </template>
  </div>
</template>

<style scoped>
.page-subtitle { margin: 4px 0 0; color: var(--c-ink-soft); font-size: 12px; }
.section-heading { display: flex; align-items: end; justify-content: space-between; gap: 16px; margin: 20px 0 12px; }
.section-heading h2 { margin: 0; font-size: 15px; color: var(--c-ink); }
.section-heading p { margin: 4px 0 0; font-size: 12px; color: var(--c-ink-soft); }
.section-count { color: var(--c-ink-faint); font-size: 12px; white-space: nowrap; }
.template-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }
.template-card { width: 100%; padding: 18px; text-align: left; border: 1px solid var(--c-line); border-radius: 14px; background: #fff; cursor: pointer; transition: border-color .18s, box-shadow .18s, transform .18s; }
.template-card:hover { transform: translateY(-2px); border-color: #9ab7ce; box-shadow: 0 12px 28px rgba(28, 61, 90, .09); }
.template-card:focus-visible { outline: 3px solid #75a8ce; outline-offset: 3px; }
.template-card.selected { border: 2px solid var(--c-brand); padding: 17px; box-shadow: 0 0 0 3px rgba(31, 78, 121, .09); }
.template-paper { box-sizing: border-box; width: min(100%, 254px); height: 320px; margin: 0 auto; padding: 26px 22px; background: #fff; border: 1px solid #e2e7eb; box-shadow: 0 9px 22px rgba(21, 38, 56, .10); color: #223246; overflow: hidden; }
.paper-header { display: flex; flex-direction: column; gap: 4px; padding-bottom: 12px; border-bottom: 2px solid #204d76; }
.paper-name { font-size: 17px; font-weight: 750; letter-spacing: .04em; }
.paper-role { font-size: 7px; font-weight: 650; }
.paper-contact { font-size: 5.5px; color: #708094; }
.paper-section { display: flex; align-items: center; gap: 8px; margin: 13px 0 7px; color: #204d76; font-size: 8px; font-weight: 700; }
.paper-section i { height: 1px; background: #b8c9d6; flex: 1; }
.paper-line { height: 4px; width: 78%; margin: 5px 0; border-radius: 4px; background: #d8dfe5; }
.paper-line.wide { width: 96%; }.paper-line.medium { width: 68%; }.paper-line.short { width: 48%; }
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
.paper-custom .paper-section i { background: var(--paper-accent); opacity: .5; }
.paper-custom.font-serif { font-family: 'SimSun', 'Songti SC', Georgia, serif; }
.paper-custom.font-bold { font-family: 'SimHei', 'Microsoft YaHei', sans-serif; font-weight: 650; }
.paper-custom.layout-banner .paper-header { margin: -12px -12px 0; padding: 12px; background: var(--paper-accent); border: 0; }
.paper-custom.layout-banner .paper-name, .paper-custom.layout-banner .paper-role, .paper-custom.layout-banner .paper-contact { color: #fff; }
.paper-custom.layout-columns .paper-body { columns: 2; column-gap: 9px; }
.paper-custom.layout-columns .paper-section { break-inside: avoid; }
.paper-custom.section-plain .paper-section i, .paper-custom.section-block .paper-section i { display: none; }
.paper-custom.section-block .paper-section { padding: 3px 5px; background: color-mix(in srgb, var(--paper-accent) 14%, white); }
.paper-custom.align-center .paper-header { align-items: center; text-align: center; }
.paper-custom.density-compact { padding: 19px 18px; }
.paper-custom.density-compact .paper-section { margin: 8px 0 5px; }
.paper-custom.density-compact .paper-line { margin: 3px 0; }
.paper-custom.density-spacious .paper-section { margin-top: 18px; }
.paper-custom.density-spacious .paper-line { margin: 7px 0; }
.paper-en_min .paper-header { border-bottom: 1px solid #aab1b8; align-items: center; text-align: center; }
.paper-en_min .paper-name { font-family: Georgia, serif; font-weight: 500; font-size: 19px; letter-spacing: .09em; }
.paper-en_min .paper-section { color: #343f4a; font-family: Georgia, serif; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; margin-top: 17px; }
.paper-en_min .paper-section i { background: #cfd4d8; }
.template-info { padding: 17px 3px 2px; }
.template-title-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.template-title-row strong { font-size: 15px; color: var(--c-ink); }
.selection-indicator { font-size: 11px; color: var(--c-brand); font-weight: 650; white-space: nowrap; }
.template-eyebrow { display: block; margin-top: 6px; font-size: 11px; color: var(--c-ink-faint); }
.template-info p { margin: 10px 0 0; color: var(--c-ink-soft); font-size: 12px; line-height: 1.6; }
.export-panel { margin-top: 22px; padding: 20px; border: 1px solid var(--c-line); border-radius: 14px; background: #fff; }
.panel-heading { margin: 0 0 18px; }
.custom-editor { margin: 0 0 22px; padding: 20px; border: 1px solid #d7e3ec; border-radius: 12px; background: #f7fafc; }
.custom-editor-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.custom-editor-head div:first-child { display: flex; flex-direction: column; gap: 4px; }
.custom-head-actions { display: flex; flex-direction: row; align-items: center; gap: 8px; }
.custom-editor-head strong { color: var(--c-ink); font-size: 15px; }
.custom-editor-head span, .custom-hint { color: var(--c-ink-faint); font-size: 11px; }
.custom-group { padding: 17px 0; border-bottom: 1px solid #e3eaf0; }
.custom-group h3 { margin: 0 0 12px; font-size: 12px; color: #416078; }
.layout-options { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.layout-options button { display: flex; align-items: center; gap: 8px; min-width: 0; padding: 10px; border: 1px solid #d6e0e8; border-radius: 8px; background: #fff; color: var(--c-ink); cursor: pointer; text-align: left; }
.layout-options button.active { border-color: var(--c-brand); box-shadow: 0 0 0 2px rgba(31, 78, 121, .10); }
.layout-options button:focus-visible, .palette-presets button:focus-visible { outline: 3px solid #75a8ce; outline-offset: 2px; }
.layout-options button strong { font-size: 12px; }.layout-options button small { font-size: 10px; color: var(--c-ink-faint); }
.layout-glyph { display: flex; flex-direction: column; gap: 2px; flex: none; width: 22px; height: 28px; padding: 4px; border: 1px solid #bfd0dd; background: #fff; }
.layout-glyph i { height: 3px; background: #98b0c2; }.glyph-banner i:first-child { height: 7px; background: #476a88; }.glyph-columns { flex-direction: row; flex-wrap: wrap; }.glyph-columns i:first-child { flex-basis: 100%; }.glyph-columns i:not(:first-child) { flex: 1; height: 13px; }
.custom-field-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 22px; }
.custom-field-grid label { display: flex; flex-direction: column; gap: 7px; min-width: 0; color: var(--c-ink-soft); font-size: 12px; }
.custom-field-grid label b { float: right; font-weight: 600; color: var(--c-ink); }
.custom-field-grid .el-slider { padding: 0 8px; }
.palette-presets { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.palette-presets button { display: inline-flex; align-items: center; gap: 6px; padding: 5px 9px; border: 1px solid #d6e0e8; border-radius: 20px; background: #fff; cursor: pointer; color: var(--c-ink-soft); font-size: 11px; }
.palette-presets button.active { border-color: var(--c-brand); color: var(--c-brand); background: #edf4f9; }
.palette-presets i { width: 13px; height: 13px; border-radius: 50%; }
.color-fields { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.color-fields label > div { display: flex; align-items: center; gap: 8px; }.color-fields code { color: var(--c-ink); font-size: 11px; }
.custom-hint { margin: 14px 0 0; }
.export-controls { display: grid; grid-template-columns: minmax(170px, 1.4fr) minmax(130px, .65fr) auto; gap: 14px; align-items: end; }
.export-controls label { display: flex; flex-direction: column; gap: 7px; color: var(--c-ink-soft); font-size: 12px; }
.control-select { width: 100%; }.control-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.control-actions .el-button + .el-button { margin-left: 0; }
.template-points { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 16px; }
.template-points span { padding: 5px 9px; border-radius: 20px; background: #eef4f8; color: #355b79; font-size: 11px; }
.download-note { margin-top: 16px; padding: 12px 14px; border-radius: 8px; background: #ecf7f1; color: #236448; font-size: 12px; }
.download-note a, .download-link { color: var(--c-brand); font-weight: 650; }
.preview-panel { margin-top: 20px; border: 1px solid var(--c-line); border-radius: 10px; overflow: hidden; }
.preview-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 14px; background: #f6f8fa; }
.preview-heading div { display: flex; flex-direction: column; gap: 2px; }.preview-heading strong { font-size: 13px; }.preview-heading span { color: var(--c-ink-faint); font-size: 11px; }
.download-link { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; text-decoration: none; }
.page-controls { display: flex; justify-content: center; align-items: center; gap: 12px; padding: 10px; border-bottom: 1px solid var(--c-line); color: var(--c-ink-soft); font-size: 12px; }
.preview-canvas { padding: 18px; background: #e8edf1; text-align: center; }
.preview-canvas img { display: block; width: min(100%, 780px); height: auto; margin: 0 auto; background: #fff; box-shadow: 0 8px 26px rgba(22, 39, 56, .16); }
.preview-placeholder { min-height: 210px; margin-top: 20px; border: 1px dashed #b9cbd9; border-radius: 10px; background: #f8fafc; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; text-align: center; color: #8195a6; }
.preview-placeholder strong { color: #52677b; font-size: 13px; }.preview-placeholder span { font-size: 11px; }
@media (max-width: 760px) { .template-grid { grid-template-columns: minmax(0, 1fr); }.export-controls, .custom-field-grid, .color-fields { grid-template-columns: minmax(0, 1fr); }.layout-options { grid-template-columns: minmax(0, 1fr); }.control-actions { margin-top: 2px; }.export-panel, .custom-editor { padding: 16px; }.template-card { padding: 14px; }.template-card.selected { padding: 13px; } }
</style>

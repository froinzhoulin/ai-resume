<script setup>
// 自定义简历模板版式设计器：页眉布局、字族、配色、字号缩放与页边距调优。
import { Brush, Check, MagicStick, RefreshLeft } from '@element-plus/icons-vue'

defineProps({
  disabledAutoFit: { type: Boolean, default: false },
  autoFitting: { type: Boolean, default: false },
})

const emit = defineEmits(['auto-fit', 'reset'])

const customAccent = defineModel('accent', { type: String, default: '#476A88' })
const customTextColor = defineModel('textColor', { type: String, default: '#243343' })
const customMutedColor = defineModel('mutedColor', { type: String, default: '#586B7A' })
const customFont = defineModel('fontFamily', { type: String, default: 'sans' })
const customFontScale = defineModel('fontScale', { type: Number, default: 100 })
const customLayout = defineModel('layout', { type: String, default: 'single' })
const customDensity = defineModel('density', { type: String, default: 'balanced' })
const customAlign = defineModel('align', { type: String, default: 'left' })
const customSectionStyle = defineModel('sectionStyle', { type: String, default: 'line' })
const customMargin = defineModel('marginMm', { type: Number, default: 16 })

const layoutOptions = [
  { id: 'single', label: '经典单栏', detail: '顺序阅读' },
  { id: 'banner', label: '色块页眉', detail: '突出姓名' },
  { id: 'columns', label: '双栏内容', detail: '分栏展示' },
]

const palettePresets = [
  { label: '沉稳蓝', accent: '#476A88', text_color: '#243343', muted_color: '#586B7A' },
  { label: '森林绿', accent: '#28756A', text_color: '#203A36', muted_color: '#5F7470' },
  { label: '暖棕', accent: '#9A6148', text_color: '#3F322C', muted_color: '#756760' },
  { label: '经典黑', accent: '#30343A', text_color: '#20242A', muted_color: '#697079' },
]

function applyPalette(palette) {
  customAccent.value = palette.accent
  customTextColor.value = palette.text_color
  customMutedColor.value = palette.muted_color
}

function isActivePalette(palette) {
  return (
    customAccent.value === palette.accent &&
    customTextColor.value === palette.text_color &&
    customMutedColor.value === palette.muted_color
  )
}
</script>

<template>
  <el-card shadow="never" class="custom-editor mb-4" aria-label="自定义模板设置">
    <template #header>
      <div class="card-head">
        <el-icon><Brush /></el-icon>
        <span>自定义版式设计器</span>
        <span class="small muted">自由组合布局、字族、配色与页边距</span>
        <div class="head-spacer" />
        <el-space :size="8" wrap>
          <el-button
            type="primary"
            plain
            size="small"
            :loading="autoFitting"
            :disabled="disabledAutoFit"
            :icon="MagicStick"
            @click="emit('auto-fit', 1)"
          >
            一键自适应一页
          </el-button>
          <el-button text size="small" :icon="RefreshLeft" @click="emit('reset')">
            恢复默认
          </el-button>
        </el-space>
      </div>
    </template>

    <div class="custom-group pt-0">
      <h3>页眉与栏目布局</h3>
      <div class="layout-options">
        <el-card
          v-for="option in layoutOptions"
          :key="option.id"
          shadow="never"
          class="layout-card is-clickable"
          :class="{ active: customLayout === option.id }"
          role="button"
          tabindex="0"
          :aria-pressed="customLayout === option.id"
          @click="customLayout = option.id"
          @keydown.enter.prevent="customLayout = option.id"
        >
          <div class="layout-card-inner">
            <span class="layout-glyph" :class="'glyph-' + option.id"><i /><i /><i /></span>
            <div class="layout-copy">
              <strong>{{ option.label }}</strong>
              <small>{{ option.detail }}</small>
            </div>
            <el-icon v-if="customLayout === option.id" class="layout-check"><Check /></el-icon>
          </div>
        </el-card>
      </div>
    </div>

    <div class="custom-group">
      <h3>字体与字号</h3>
      <el-form label-position="top">
        <el-row :gutter="20">
          <el-col :xs="24" :sm="12">
            <el-form-item label="字族" class="mb-0">
              <el-select v-model="customFont" class="control-select">
                <el-option label="现代无衬线" value="sans" />
                <el-option label="经典宋体 / 衬线" value="serif" />
                <el-option label="醒目黑体" value="bold" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item :label="`整体字号缩放（${customFontScale}%）`" class="mb-0">
              <el-slider v-model="customFontScale" :min="85" :max="120" :step="1" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </div>

    <div class="custom-group">
      <h3>主题配色</h3>
      <el-space :size="8" wrap class="mb-3">
        <el-check-tag
          v-for="palette in palettePresets"
          :key="palette.label"
          :checked="isActivePalette(palette)"
          @change="applyPalette(palette)"
        >
          <span class="palette-swatch" :style="{ background: palette.accent }" />
          {{ palette.label }}
        </el-check-tag>
      </el-space>

      <el-form label-position="top">
        <el-row :gutter="16">
          <el-col :xs="24" :sm="8">
            <el-form-item label="强调色" class="mb-0">
              <div class="color-picker-row">
                <el-color-picker v-model="customAccent" :show-alpha="false" color-format="hex" />
                <code>{{ customAccent }}</code>
              </div>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="正文色" class="mb-0">
              <div class="color-picker-row">
                <el-color-picker v-model="customTextColor" :show-alpha="false" color-format="hex" />
                <code>{{ customTextColor }}</code>
              </div>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="辅助文字" class="mb-0">
              <div class="color-picker-row">
                <el-color-picker v-model="customMutedColor" :show-alpha="false" color-format="hex" />
                <code>{{ customMutedColor }}</code>
              </div>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </div>

    <div class="custom-group border-none pb-0">
      <h3>排版细节</h3>
      <el-form label-position="top">
        <el-row :gutter="18">
          <el-col :xs="24" :sm="12">
            <el-form-item label="内容密度">
              <el-select v-model="customDensity" class="control-select">
                <el-option label="紧凑" value="compact" />
                <el-option label="标准" value="balanced" />
                <el-option label="舒展" value="spacious" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="姓名与联系方式对齐">
              <el-select v-model="customAlign" class="control-select">
                <el-option label="左对齐" value="left" />
                <el-option label="居中" value="center" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="章节标题样式" class="mb-0">
              <el-select v-model="customSectionStyle" class="control-select">
                <el-option label="细线分隔" value="line" />
                <el-option label="纯文字" value="plain" />
                <el-option label="浅色底块" value="block" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item :label="`页边距（${customMargin} mm）`" class="mb-0">
              <el-slider v-model="customMargin" :min="12" :max="24" :step="1" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </div>

    <p class="custom-hint">
      设置会自动保存在本地浏览器；点击「存为版本」可将外观参数随快照持久化保存。
    </p>
  </el-card>
</template>

<style scoped>
.custom-editor {
  background: var(--c-surface-2);
}

.custom-group {
  padding: 16px 0;
  border-bottom: 1px solid var(--c-line-soft);
}

.custom-group.pt-0 {
  padding-top: 0;
}

.custom-group.border-none {
  border-bottom: none;
}

.custom-group.pb-0 {
  padding-bottom: 0;
}

.custom-group h3 {
  margin: 0 0 12px;
  font-size: 12.5px;
  color: var(--c-brand);
  font-weight: 600;
}

.layout-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.layout-card {
  cursor: pointer;
  background: var(--bg-panel-solid);
}

.layout-card :deep(.el-card__body) {
  padding: 10px 12px;
}

.layout-card.active {
  border-color: var(--c-brand);
  box-shadow: 0 0 0 2px rgba(31, 78, 121, 0.1);
}

.layout-card-inner {
  display: flex;
  align-items: center;
  gap: 10px;
}

.layout-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.layout-copy strong {
  font-size: 12.5px;
  color: var(--c-ink);
}

.layout-copy small {
  font-size: 11px;
  color: var(--c-ink-faint);
}

.layout-check {
  color: var(--c-brand);
  font-size: 15px;
}

.layout-glyph {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: none;
  width: 22px;
  height: 28px;
  padding: 4px;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  background: var(--bg-panel-solid);
}

.layout-glyph i {
  height: 3px;
  background: var(--fg-muted);
}

.glyph-banner i:first-child {
  height: 7px;
  background: var(--accent);
}

.glyph-columns {
  flex-direction: row;
  flex-wrap: wrap;
}

.glyph-columns i:first-child {
  flex-basis: 100%;
}

.glyph-columns i:not(:first-child) {
  flex: 1;
  height: 13px;
}

.palette-swatch {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  display: inline-block;
}

.color-picker-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.color-picker-row code {
  font-family: var(--font-mono);
  color: var(--c-ink);
  font-size: 12px;
}

.control-select {
  width: 100%;
}

.custom-hint {
  margin: 14px 0 0;
  color: var(--c-ink-faint);
  font-size: 12px;
}

@media (max-width: 760px) {
  .layout-options {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

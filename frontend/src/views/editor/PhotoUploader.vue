<script setup>
/* 证件照上传组件：支持 1:1 / 5:7（一寸）裁切比例、安全 <img> 预览、SVG 零尺寸校验。 */
import { computed, ref } from 'vue'
import { Delete, Upload, User } from '@element-plus/icons-vue'

import { MAX_UPLOAD_BYTES, MAX_UPLOAD_MB } from '../../constants'
import { toast } from '../../stores/tasks'

const props = defineProps({
  modelValue: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const PHOTO_MAX = 420
const PHOTO_QUALITY = 0.92

const fileInput = ref(null)
const ratioMode = ref('square') // square (1:1) | portrait (5:7)
const imgError = ref(false)

const safePhotoSrc = computed(() => {
  const s = String(props.modelValue || '').trim()
  if (!s) return ''
  if (/^data:image\/(jpeg|jpg|png|webp);base64,/i.test(s) || /^https?:\/\//i.test(s) || s.startsWith('/')) {
    return s
  }
  return ''
})

function pickFile() {
  if (fileInput.value) fileInput.value.click()
}

function cropImage(img) {
  const nw = img.naturalWidth || 0
  const nh = img.naturalHeight || 0
  if (nw <= 0 || nh <= 0) {
    throw new Error('图片缺少有效像素尺寸（不支持无尺寸矢量图）')
  }
  const targetRatio = ratioMode.value === 'portrait' ? 5 / 7 : 1
  let sw = nw
  let sh = nh
  if (nw / nh > targetRatio) {
    sw = Math.round(nh * targetRatio)
  } else {
    sh = Math.round(nw / targetRatio)
  }
  const sx = Math.round((nw - sw) / 2)
  const sy = Math.round((nh - sh) * 0.12)

  const scale = Math.min(1, PHOTO_MAX / Math.max(sw, sh))
  const outW = Math.max(1, Math.round(sw * scale))
  const outH = Math.max(1, Math.round(sh * scale))

  const canvas = document.createElement('canvas')
  canvas.width = outW
  canvas.height = outH
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, outW, outH)
  ctx.drawImage(img, sx, sy, sw, sh, 0, 0, outW, outH)
  const dataUrl = canvas.toDataURL('image/jpeg', PHOTO_QUALITY)
  if (!dataUrl || dataUrl === 'data:,') {
    throw new Error('图片压缩失败')
  }
  return dataUrl
}

function onFileChange(ev) {
  const file = ev.target.files && ev.target.files[0]
  ev.target.value = ''
  if (!file) return
  if (!/^image\/(jpeg|jpg|png|webp|bmp|gif)$/i.test(file.type)) {
    toast('请选择 JPG / PNG / WebP 格式的照片', 'err')
    return
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    toast(`图片过大（上限 ${MAX_UPLOAD_MB}MB）`, 'err')
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    const img = new Image()
    img.onload = () => {
      try {
        const out = cropImage(img)
        imgError.value = false
        emit('update:modelValue', out)
        toast(`照片已就绪（约 ${Math.round(out.length / 1024)}KB），保存简历后生效`, 'ok')
      } catch (e) {
        toast('处理图片失败：' + (e && e.message ? e.message : e), 'err')
      }
    }
    img.onerror = () => toast('无法读取该图片', 'err')
    img.src = reader.result
  }
  reader.onerror = () => toast('读取文件失败', 'err')
  reader.readAsDataURL(file)
}

function removePhoto() {
  if (!props.modelValue) return
  imgError.value = false
  emit('update:modelValue', '')
  toast('已移除照片（记得保存）', 'ok')
}
</script>

<template>
  <div class="photo-uploader">
    <div class="photo-frame" :class="{ 'is-portrait': ratioMode === 'portrait' }">
      <img
        v-if="safePhotoSrc && !imgError"
        :src="safePhotoSrc"
        alt="简历头像预览"
        class="photo-img"
        @error="imgError = true"
      />
      <div v-else class="photo-placeholder">
        <el-icon :size="24"><User /></el-icon>
        <span>无照片</span>
      </div>
    </div>

    <div class="photo-controls">
      <div class="row">
        <el-segmented
          v-model="ratioMode"
          size="small"
          :options="[
            { label: '方形 1:1', value: 'square' },
            { label: '一寸 5:7', value: 'portrait' },
          ]"
        />
      </div>
      <div class="row mt-2">
        <el-button size="small" type="primary" plain :icon="Upload" @click="pickFile">
          {{ safePhotoSrc ? '更换照片' : '上传照片' }}
        </el-button>
        <el-button
          size="small"
          type="danger"
          plain
          :icon="Delete"
          :disabled="!modelValue"
          @click="removePhoto"
        >
          移除
        </el-button>
      </div>
      <div class="small muted mt-1">自动压缩至 420px JPEG 并随简历本地保存（仅用于 PDF 导出，Word 不含照片）</div>
      <input
        ref="fileInput"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        style="display: none"
        @change="onFileChange"
      />
    </div>
  </div>
</template>

<style scoped>
.photo-uploader {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--c-surface-2);
  border: 1px solid var(--c-line-soft);
}

.photo-frame {
  width: 78px;
  height: 78px;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--c-line);
  background: var(--c-surface);
  display: grid;
  place-items: center;
  flex: none;
  transition: height 0.18s ease;
}

.photo-frame.is-portrait {
  height: 108px;
}

.photo-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.photo-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  font-size: 11px;
  color: var(--c-ink-faint);
}

.photo-controls {
  flex: 1;
  min-width: 200px;
}
</style>

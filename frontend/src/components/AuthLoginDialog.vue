<script setup>
/* 全局访问口令登录弹窗：检测 /api/auth/status 或在 401 / WS 1008 时弹出，
 * 填入口令后写入 HttpOnly Cookie 并恢复实时推送连接。 */
import { onMounted, onUnmounted, ref } from 'vue'
import { Key, Lock, Unlock } from '@element-plus/icons-vue'

import { api, setAuthRequiredHandler } from '../api'
import { reconnectTaskCenter, setTaskAuthHandler, startTaskCenter, toast } from '../stores/tasks'

const emit = defineEmits(['authenticated'])

const visible = ref(false)
const token = ref('')
const submitting = ref(false)
const error = ref('')

function openAuthDialog() {
  if (!visible.value) {
    error.value = ''
    visible.value = true
  }
}

async function checkAuthStatus() {
  const res = await api('/api/auth/status')
  const authed = res.data?.authed ?? res.data?.authorized
  if (res.ok && res.data && res.data.enabled && !authed) {
    openAuthDialog()
    return false
  }
  startTaskCenter()
  return true
}

async function submitLogin() {
  const val = token.value.trim()
  if (!val) {
    error.value = '请输入访问口令'
    return
  }
  submitting.value = true
  error.value = ''
  const res = await api('/api/auth/login', {
    method: 'POST',
    body: { token: val },
  })
  submitting.value = false
  if (!res.ok) {
    error.value = res.error || '口令不正确'
    return
  }
  token.value = ''
  visible.value = false
  toast('访问口令验证通过', 'ok')
  reconnectTaskCenter()
  emit('authenticated')
}

onMounted(() => {
  setAuthRequiredHandler(openAuthDialog)
  setTaskAuthHandler(openAuthDialog)
  checkAuthStatus()
})

onUnmounted(() => {
  setAuthRequiredHandler(null)
  setTaskAuthHandler(null)
})
</script>

<template>
  <el-dialog
    v-model="visible"
    title="需要访问口令"
    width="min(420px, 92vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    align-center
  >
    <div class="auth-body">
      <div class="auth-lead">
        <div class="auth-badge"><el-icon :size="20"><Lock /></el-icon></div>
        <p class="auth-desc">
          当前工作台已启用单用户访问口令（<code>AI_RESUME_ACCESS_TOKEN</code> 或 <code>config.json</code>），请验证后继续使用。
        </p>
      </div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="mb-3" />
      <el-form @submit.prevent="submitLogin">
        <el-input
          v-model="token"
          type="password"
          show-password
          size="large"
          :prefix-icon="Key"
          placeholder="请输入访问口令"
        />
      </el-form>
    </div>
    <template #footer>
      <el-button type="primary" :icon="Unlock" :loading="submitting" style="width: 100%" @click="submitLogin">
        验证并进入工作台
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.auth-lead {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}

.auth-badge {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  background: var(--c-brand-soft);
  color: var(--c-brand);
}

.auth-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-ink-soft);
}

.auth-desc code {
  font-family: var(--font-mono);
  font-size: 11.5px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--c-surface-3);
  color: var(--c-ink);
}
</style>

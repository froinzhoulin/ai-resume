<script setup>
// 全局提示宿主：同步注册 ElMessage 处理器，支持 ok / warn / err / info 四种语义。
import { onUnmounted } from 'vue'
import { ElMessage } from 'element-plus/es/components/message/index'

import { setToastHandler } from '../stores/tasks'

const handler = (message, kind) => {
  if (kind === 'err' || kind === 'error') ElMessage.error(message)
  else if (kind === 'ok' || kind === 'success') ElMessage.success(message)
  else if (kind === 'warn' || kind === 'warning') ElMessage.warning(message)
  else ElMessage.info(message)
}

setToastHandler(handler)
onUnmounted(() => setToastHandler(null))
</script>

<template>
  <span class="toast-host" aria-hidden="true" />
</template>

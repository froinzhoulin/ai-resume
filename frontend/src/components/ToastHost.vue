<script setup>
// 全局提示宿主：把 toast() 的调用接到 Element Plus 的 ElMessage 上，
// 全站提示视觉统一（视图里的 toast(...) 调用无需改动）。
import { onMounted } from 'vue'
import { ElMessage } from 'element-plus'

import { setToastHandler } from '../stores/tasks'

onMounted(() => {
  setToastHandler((message, kind) => {
    if (kind === 'err') ElMessage.error(message)
    else if (kind === 'ok') ElMessage.success(message)
    else ElMessage.info(message)
  })
})
</script>

<template>
  <div />
</template>

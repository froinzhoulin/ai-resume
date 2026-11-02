<script setup>
// 全局 Toast 宿主：注册到任务中心（stores/tasks）的 toastHandler 上，
// 任何模块 import { toast } 即可弹提示，无需层层传参。
import { onMounted, ref } from 'vue'

import { setToastHandler } from '../stores/tasks'

const items = ref([])
let seq = 0

onMounted(() => {
  setToastHandler((message, kind) => {
    const id = ++seq
    items.value.push({ id, message, kind: kind || '' })
    setTimeout(() => {
      items.value = items.value.filter((t) => t.id !== id)
    }, kind === 'err' ? 7000 : 3200)
  })
})
</script>

<template>
  <div class="toast-wrap spa-toast-host">
    <div v-for="t in items" :key="t.id" class="toast" :class="t.kind">{{ t.message }}</div>
  </div>
</template>

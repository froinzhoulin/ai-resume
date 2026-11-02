<script setup>
import SideNav from './components/SideNav.vue'
import TaskDrawer from './components/TaskDrawer.vue'
import ToastHost from './components/ToastHost.vue'
import { startTaskCenter } from './stores/tasks'

startTaskCenter()
</script>

<template>
  <div class="spa-layout">
    <SideNav />
    <main class="spa-main">
      <router-view />
    </main>
    <TaskDrawer />
    <ToastHost />
  </div>
</template>

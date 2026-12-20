<script setup>
// 浏览器求职助手弹窗：MV3 扩展包下载 + Bookmarklet 书签小工具生成与复制。
import { computed, ref } from 'vue'
import {
  Aim,
  CircleCheckFilled,
  CollectionTag,
  Compass,
  CopyDocument,
  Download,
  Key,
  Lock,
  Opportunity,
} from '@element-plus/icons-vue'

import { toast } from '../../stores/tasks'
import { api } from '../../api'

const visible = defineModel({ type: Boolean, default: false })

const copied = ref(false)
const clipToken = ref('')
const extensionToken = ref('')
const extensionScopes = ref(['match', 'clip'])

async function issueCredential(client) {
  const target = client === 'extension' ? extensionToken : clipToken
  const scopes = client === 'extension' ? extensionScopes.value : ['clip']
  const result = await api('/api/extension/credentials', { method: 'POST', body: { client, scopes } })
  if (!result.ok) {
    toast(result.error || '生成授权失败', 'err')
    return
  }
  target.value = result.data.token
}

async function revokeCredential(client) {
  const result = await api(`/api/extension/credentials/${client}`, { method: 'DELETE' })
  if (!result.ok) {
    toast(result.error || '撤销授权失败', 'err')
    return
  }
  const target = client === 'extension' ? extensionToken : clipToken
  target.value = ''
  toast('授权已撤销', 'ok')
}

const bookmarkletCode = computed(() => {
  const origin = (typeof window !== 'undefined' && window.location && window.location.origin) || 'http://127.0.0.1:8765'
  const endpoint = `${origin.replace(/\/$/, '')}/api/jobs/clip`
  const token = clipToken.value.trim()
  const headersExpr = token
    ? `{'Content-Type':'application/json','X-Integration-Token':${JSON.stringify(token)}}`
    : `{'Content-Type':'application/json'}`
  return `javascript:(function(){try{function esc(v){return String(v==null?'':v).replace(/[&<>"']/g,function(ch){return({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch];});}var s=window.getSelection().toString().trim(),h=window.location.hostname,t='',c='',sa='',ci='',r='';if(h.indexOf('zhipin.com')!==-1){t=(document.querySelector('.name h1')||document.querySelector('.job-name')||document.querySelector('.name')||{}).innerText||'';c=(document.querySelector('.company-info a')||document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.text-desc')||document.querySelector('.job-city')||{}).innerText||'';r=(document.querySelector('.job-sec-text')||document.querySelector('.job-detail-section')||{}).innerText||'';}else if(h.indexOf('liepin.com')!==-1){t=(document.querySelector('.name-box .name')||document.querySelector('.job-title')||{}).innerText||'';c=(document.querySelector('.company-info-box .name')||document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.city')||{}).innerText||'';r=(document.querySelector('.job-intro-container')||document.querySelector('.paragraph')||{}).innerText||'';}else if(h.indexOf('lagou.com')!==-1){t=(document.querySelector('.job-name .name')||{}).innerText||'';c=(document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.job-address')||{}).innerText||'';r=(document.querySelector('.job-detail')||{}).innerText||'';}else if(h.indexOf('zhaopin.com')!==-1){t=(document.querySelector('.summary-plane__title')||{}).innerText||'';c=(document.querySelector('.company__title')||{}).innerText||'';sa=(document.querySelector('.summary-plane__salary')||{}).innerText||'';ci=(document.querySelector('.summary-plane__city')||{}).innerText||'';r=(document.querySelector('.describtion__detail-content')||{}).innerText||'';}if(!t){var h1=document.querySelector('h1');t=h1?h1.innerText.trim():document.title.split(/[-_|]/)[0].trim();}if(s&&s.length>20){r=s;}else if(!r){var m=document.querySelector('article')||document.querySelector('main')||document.body;r=m?m.innerText.slice(0,4000):'';}t=t.replace(/\\s+/g,' ').trim().slice(0,100);c=c.replace(/\\s+/g,' ').trim().slice(0,100);sa=sa.replace(/\\s+/g,' ').trim().slice(0,50);ci=ci.replace(/\\s+/g,' ').trim().slice(0,50);var box=document.createElement('div');box.style.cssText='position:fixed;top:24px;right:24px;z-index:999999;background:#1e293b;color:#f8fafc;padding:16px 20px;border-radius:12px;box-shadow:0 10px 25px -5px rgba(0,0,0,0.3);font-family:system-ui,-apple-system,sans-serif;font-size:14px;max-width:360px;line-height:1.5;transition:opacity 0.3s;border:1px solid rgba(255,255,255,0.1);';box.innerHTML='<div style="font-weight:600;margin-bottom:6px;">🚀 正在抓取至 AI 工作台...</div>';document.body.appendChild(box);fetch(${JSON.stringify(endpoint)},{method:'POST',headers:${headersExpr},body:JSON.stringify({title:t||'未命名职位',company:c||'未知公司',salary:sa,city:ci,url:window.location.href,raw_text:r,adapter:'bookmarklet'})}).then(function(res){return res.json();}).then(function(data){if(data&&data.ok){var j=data.data||{};var sc=j.match_score!==undefined?'<div style="margin-top:8px;padding-top:8px;border-top:1px solid rgba(255,255,255,0.15);color:#38bdf8;">🎯 简历匹配度：<strong>'+esc(j.match_score)+' 分</strong></div>':'';box.innerHTML='<div style="color:#4ade80;font-weight:600;">✅ 岗位已抓取！</div><div style="font-size:13px;color:#e2e8f0;margin-top:4px;">'+esc(j.company)+' · '+esc(j.title)+'</div>'+sc;setTimeout(function(){box.style.opacity='0';setTimeout(function(){box.remove();},300);},4500);}else{box.innerHTML='<div style="color:#f87171;font-weight:600;">❌ 抓取失败：'+esc((data&&data.error)||'未知错误')+'</div>';setTimeout(function(){box.remove();},4000);}}).catch(function(){box.innerHTML='<div style="color:#f87171;font-weight:600;">❌ 无法连接 AI 求职工作台</div><div style="font-size:12px;color:#cbd5e1;margin-top:4px;">请确保本地后端服务运行中 ('+esc(${JSON.stringify(origin)})+')</div>';setTimeout(function(){box.remove();},5000);});}catch(e){alert('小书签错误: '+e.message);}})();`
})

async function copyBookmarklet() {
  try {
    if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(bookmarkletCode.value)
    } else {
      const ta = document.createElement('textarea')
      ta.value = bookmarkletCode.value
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (!ok) throw new Error('复制被浏览器拦截')
    }
    copied.value = true
    toast('已复制小书签代码到剪贴板', 'ok')
    setTimeout(() => {
      copied.value = false
    }, 3000)
  } catch {
    toast('当前页面无法自动访问剪贴板，请直接拖动按钮到书签栏', 'warn')
  }
}

function showDragTip() {
  toast('请直接拖拽此按钮至浏览器书签栏（或点击右侧复制脚本手动添加）', 'info')
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="浏览器求职助手（MV3 扩展 & 书签抓取）"
    width="min(720px, 94vw)"
    :close-on-click-modal="false"
    append-to-body
  >
    <el-card shadow="never" class="clipper-drag-area mb-3">
      <div class="drag-title">Chrome / Edge 浏览器扩展</div>
      <div class="small muted mb-2">
        勾选扩展需要的权限并生成令牌，再粘贴到浏览器扩展面板。网申填表只会读取当前页面识别到的空白字段。
      </div>
      <div class="drag-action-row">
        <el-button
          tag="a"
          type="success"
          :icon="Download"
          href="/api/extension/package.zip"
          target="_blank"
          rel="noopener noreferrer"
        >
          下载 MV3 浏览器扩展包 (.zip)
        </el-button>
      </div>
      <div class="small muted">
        安装步骤：下载解压后 → 打开浏览器 <code>chrome://extensions</code> 或 <code>edge://extensions</code> → 开启右上角「开发者模式」→ 点击「加载已解压的扩展程序」选择解压后的文件夹即可（仓库内源码路径：<code>extension/</code>）。
      </div>
      <el-checkbox-group v-model="extensionScopes" aria-label="扩展权限" class="mt-2">
        <el-checkbox value="match">简历匹配</el-checkbox>
        <el-checkbox value="clip">剪藏岗位</el-checkbox>
        <el-checkbox value="autofill">网申填表</el-checkbox>
      </el-checkbox-group>
      <div class="drag-action-row">
        <el-button :icon="Key" :disabled="!extensionScopes.length" @click="issueCredential('extension')">生成扩展令牌</el-button>
        <el-button @click="revokeCredential('extension')">撤销扩展令牌</el-button>
      </div>
      <el-input v-if="extensionToken" v-model="extensionToken" readonly show-password type="password" aria-label="扩展专用令牌" />
    </el-card>

    <el-alert
      type="info"
      show-icon
      :closable="false"
      class="mb-3"
      title="免安装备选方案：将下方小书签拖入书签栏，在未限制跨域脚本的招聘页也可一键录入 JD。"
    />

    <el-card shadow="never" class="clipper-drag-area">
      <div class="drag-title">生成剪藏授权，再把按钮拖到浏览器书签栏</div>
      <div class="drag-action-row">
        <el-button :icon="Key" @click="issueCredential('bookmarklet')">生成剪藏授权</el-button>
        <el-button @click="revokeCredential('bookmarklet')">撤销剪藏授权</el-button>
      </div>
      <div class="drag-action-row">
        <el-button
          tag="a"
          type="primary"
          :href="clipToken ? bookmarkletCode : undefined"
          :disabled="!clipToken"
          :icon="CollectionTag"
          class="bookmarklet-btn"
          title="把此按钮拖拽到浏览器书签栏"
          @click.prevent="showDragTip"
        >
          抓取到 AI 工作台
        </el-button>
        <el-button :icon="CopyDocument" :disabled="!clipToken" @click="copyBookmarklet">
          {{ copied ? '已复制！' : '复制小书签代码' }}
        </el-button>
      </div>
      <div class="drag-hint muted small mt-2">
        <el-icon><Opportunity /></el-icon>
        如果书签栏未显示，可在 Chrome / Edge 中按 <kbd>Ctrl+Shift+B</kbd>（Mac: <kbd>Cmd+Shift+B</kbd>）显示书签栏。
      </div>
    </el-card>

    <div class="clipper-steps">
      <div class="drag-title">步骤 2：在任意招聘网站点击书签即可录入</div>
      <div class="feature-grid">
        <el-card shadow="never" class="feature-box">
          <div class="fb-title">
            <el-icon class="fb-icon is-ok"><CircleCheckFilled /></el-icon>
            <span>BOSS直聘 / 猎聘 / 智联 / 拉勾</span>
          </div>
          <div class="fb-desc">在职位详情页点击书签，秒级自动解析公司、职位名称、薪资、城市与 JD 描述。</div>
        </el-card>
        <el-card shadow="never" class="feature-box">
          <div class="fb-title">
            <el-icon class="fb-icon is-brand"><Compass /></el-icon>
            <span>任意网页 / 公众号文章</span>
          </div>
          <div class="fb-desc">遇到非标准招聘页面，先用鼠标选中职位描述文本再点击书签，选中文本直接作为 JD 录入。</div>
        </el-card>
        <el-card shadow="never" class="feature-box">
          <div class="fb-title">
            <el-icon class="fb-icon is-brand"><Aim /></el-icon>
            <span>最小权限即时入库</span>
          </div>
          <div class="fb-desc">剪藏书签只使用独立剪藏权限，抓取成功后即时反馈岗位是否已写入本地岗位库。</div>
        </el-card>
        <el-card shadow="never" class="feature-box">
          <div class="fb-title">
            <el-icon class="fb-icon is-ok"><Lock /></el-icon>
            <span>本地安全与自动去重</span>
          </div>
          <div class="fb-desc">数据仅保存在本机 SQLite 数据库中；重复抓取相同公司与岗位会自动更新去重。</div>
        </el-card>
      </div>
    </div>

    <template #footer>
      <el-button type="primary" @click="visible = false">我知道了</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.clipper-drag-area {
  background: var(--el-fill-color-light, #f8fafc);
  border: 1px dashed var(--el-border-color, #cbd5e1);
  border-radius: 12px;
  padding: 16px 20px;
  text-align: center;
  margin-bottom: 18px;
}

.drag-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--el-text-color-primary, #16202b);
  margin-bottom: 12px;
}

.drag-action-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.bookmarklet-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 18px;
  background: linear-gradient(135deg, #2563eb, #1d4ed8);
  color: #fff;
  border-radius: 8px;
  font-weight: 600;
  font-size: 14px;
  text-decoration: none;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.25);
  cursor: grab;
  user-select: none;
  transition: transform 0.15s, box-shadow 0.15s;
}

.bookmarklet-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.35);
  color: #fff;
}

.bookmarklet-btn:active {
  cursor: grabbing;
}

.drag-hint {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  flex-wrap: wrap;
}

.drag-hint .el-icon {
  color: var(--c-warn);
}

.drag-hint kbd {
  background: var(--el-fill-color, #e2e8f0);
  border-radius: 4px;
  padding: 2px 6px;
  font-family: monospace;
  font-size: 11px;
}

.feature-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 8px;
}

@media (max-width: 640px) {
  .feature-grid {
    grid-template-columns: 1fr;
  }
}

.feature-box {
  background: var(--el-fill-color-lighter, #fafafa);
}

.feature-box :deep(.el-card__body) {
  padding: 12px 14px;
}

.fb-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary, #1e293b);
  margin-bottom: 5px;
}

.fb-icon.is-ok {
  color: var(--c-ok);
}

.fb-icon.is-brand {
  color: var(--c-brand);
}

.fb-desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary, #64748b);
}
</style>

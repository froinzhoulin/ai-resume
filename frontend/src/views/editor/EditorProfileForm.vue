<script setup>
// 简历结构化表单面板：基本信息、工作经历、项目经历、教育/证书、技能/语言/自定义板块。
import {
  ArrowDown,
  ArrowUp,
  Delete,
  FolderOpened,
  Medal,
  Plus,
  Reading,
  Suitcase,
  User,
} from '@element-plus/icons-vue'

import PhotoUploader from './PhotoUploader.vue'

const props = defineProps({
  profile: { type: Object, required: true },
  nextUid: { type: Function, required: true },
  draftText: { type: Function, required: true },
  setDraftText: { type: Function, required: true },
  commitDraftText: { type: Function, required: true },
})

const activeTab = defineModel('activeTab', { type: String, default: 'basics' })
const certsText = defineModel('certsText', { type: String, default: '' })
const awardsText = defineModel('awardsText', { type: String, default: '' })
const langsText = defineModel('langsText', { type: String, default: '' })

const ENTRY_FIELDS = {
  experiences: [
    { k: 'company', l: '公司 / 组织' },
    { k: 'title', l: '职位' },
    { k: 'location', l: '城市' },
    { k: 'start', l: '开始（如 2022.03）' },
    { k: 'end', l: '结束（留空为至今）' },
  ],
  projects: [
    { k: 'company', l: '项目名称' },
    { k: 'role', l: '担任角色' },
    { k: 'link', l: '项目链接' },
    { k: 'start', l: '开始' },
    { k: 'end', l: '结束' },
  ],
  education: [
    { k: 'company', l: '学校' },
    { k: 'title', l: '专业' },
    { k: 'degree', l: '学历' },
    { k: 'start', l: '开始' },
    { k: 'end', l: '结束' },
    { k: 'gpa', l: 'GPA' },
  ],
}

const ENTRY_SECTIONS = [
  { id: 'exp', kind: 'experiences', add: '添加工作经历', empty: '还没有工作经历' },
  { id: 'proj', kind: 'projects', add: '添加项目经历', empty: '还没有项目经历' },
  { id: 'edu', kind: 'education', add: '添加教育经历', empty: '还没有教育经历' },
]

const SECTIONS = [
  { id: 'basics', label: '基本信息', icon: User },
  { id: 'exp', label: '工作经历', icon: Suitcase },
  { id: 'proj', label: '项目经历', icon: FolderOpened },
  { id: 'edu', label: '教育 / 证书', icon: Reading },
  { id: 'skills', label: '技能 / 其他', icon: Medal },
]

function addLink() {
  props.profile.basics.links.push({ _uid: props.nextUid(), label: '', url: '' })
}
function removeLink(i) {
  props.profile.basics.links.splice(i, 1)
}
function addExtra() {
  props.profile.basics.extra.push('')
}
function removeExtra(i) {
  props.profile.basics.extra.splice(i, 1)
}
function addEntry(kind) {
  const base =
    kind === 'education'
      ? { company: '', title: '', degree: '', gpa: '', start: '', end: '', bullets: [], tags: [], courses: [] }
      : kind === 'projects'
        ? { company: '', role: '', link: '', start: '', end: '', bullets: [], tags: [] }
        : { company: '', title: '', location: '', start: '', end: '', bullets: [], tags: [] }
  props.profile[kind].push({ ...base, _uid: props.nextUid() })
}
function removeEntry(kind, i) {
  props.profile[kind].splice(i, 1)
}
function moveEntry(kind, i, delta) {
  const list = props.profile[kind]
  const to = i + delta
  if (to < 0 || to >= list.length) return
  const [it] = list.splice(i, 1)
  list.splice(to, 0, it)
}
function addSkill() {
  props.profile.skills.push({ _uid: props.nextUid(), group: '', items: [] })
}
function removeSkill(i) {
  props.profile.skills.splice(i, 1)
}
function addCustom() {
  props.profile.custom.push({ _uid: props.nextUid(), heading: '', items: [] })
}
function removeCustom(i) {
  props.profile.custom.splice(i, 1)
}
</script>

<template>
  <div>
    <div class="section-nav mb-4">
      <el-segmented
        v-model="activeTab"
        block
        class="desktop-seg"
        :options="SECTIONS.map((s) => ({ label: s.label, value: s.id, icon: s.icon }))"
      >
        <template #default="{ item }">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </template>
      </el-segmented>

      <div class="mobile-seg" role="tablist" aria-label="简历模块切换">
        <button
          v-for="s in SECTIONS"
          :key="s.id"
          type="button"
          role="tab"
          class="mobile-seg-btn"
          :class="{ 'is-active': activeTab === s.id }"
          :aria-selected="activeTab === s.id"
          @click="activeTab = s.id"
        >
          <el-icon><component :is="s.icon" /></el-icon>
          <span>{{ s.label }}</span>
        </button>
      </div>
    </div>

    <!-- 1. 基本信息 -->
    <div v-show="activeTab === 'basics'">
      <el-form label-position="top">
        <el-row :gutter="12">
          <el-col :xs="24" :sm="12">
            <el-form-item label="姓名">
              <el-input v-model="profile.basics.name" placeholder="你的姓名" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="一句话职业定位">
              <el-input v-model="profile.basics.headline" placeholder="如：5 年后端开发 · 高并发与分布式系统" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="手机">
              <el-input v-model="profile.basics.phone" placeholder="138-0000-0000" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="邮箱">
              <el-input v-model="profile.basics.email" placeholder="name@example.com" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="所在城市">
              <el-input v-model="profile.basics.city" placeholder="上海 / 杭州" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>

      <div class="sub-block">
        <div class="sub-head">
          <span>证件照（可选）</span>
        </div>
        <PhotoUploader v-model="profile.basics.photo" />
      </div>

      <div class="sub-block">
        <div class="sub-head">
          <span>个人简介 / 摘要</span>
        </div>
        <el-input
          v-model="profile.summary"
          type="textarea"
          :rows="3"
          placeholder="2–3 句话概括你的核心年限、技术栈与代表性业务成果…"
        />
      </div>

      <div class="sub-block">
        <div class="sub-head">
          <span>个人链接（GitHub / 作品集 / 博客）</span>
          <el-button size="small" plain :icon="Plus" @click="addLink">添加链接</el-button>
        </div>
        <div v-for="(l, i) in profile.basics.links" :key="l._uid || i" class="inline-item">
          <el-input v-model="l.label" placeholder="名称（如 GitHub）" style="max-width: 160px" />
          <el-input v-model="l.url" placeholder="https://..." style="flex: 1" />
          <el-button size="small" type="danger" plain :icon="Delete" @click="removeLink(i)" />
        </div>
      </div>

      <div class="sub-block">
        <div class="sub-head">
          <span>附加信息行（如：到岗时间、政治面貌、开源角色）</span>
          <el-button size="small" plain :icon="Plus" @click="addExtra">添加一行</el-button>
        </div>
        <div v-for="(_, i) in profile.basics.extra" :key="i" class="inline-item">
          <el-input v-model="profile.basics.extra[i]" placeholder="如：求职状态：在职看机会，2 周内可到岗" />
          <el-button size="small" type="danger" plain :icon="Delete" @click="removeExtra(i)" />
        </div>
      </div>
    </div>

    <!-- 2/3/4. 经历 / 项目 / 教育 -->
    <template v-for="sec in ENTRY_SECTIONS" :key="sec.id">
      <div v-show="activeTab === sec.id">
        <el-card
          v-for="(it, i) in profile[sec.kind]"
          :key="it._uid || i"
          shadow="never"
          class="entry-card"
        >
          <template #header>
            <div class="spread">
              <span class="entry-title">
                <span class="entry-idx">{{ i + 1 }}</span>
                {{ it.company || it.title || '未命名条目' }}
              </span>
              <div class="row">
                <el-button size="small" text :icon="ArrowUp" :disabled="i === 0" @click="moveEntry(sec.kind, i, -1)" />
                <el-button
                  size="small"
                  text
                  :icon="ArrowDown"
                  :disabled="i === profile[sec.kind].length - 1"
                  @click="moveEntry(sec.kind, i, 1)"
                />
                <el-popconfirm title="确定删除这条经历？" width="180" @confirm="removeEntry(sec.kind, i)">
                  <template #reference>
                    <el-button size="small" type="danger" text :icon="Delete">删除</el-button>
                  </template>
                </el-popconfirm>
              </div>
            </div>
          </template>

          <el-form label-position="top">
            <el-row :gutter="12">
              <el-col v-for="f in ENTRY_FIELDS[sec.kind]" :key="f.k" :xs="24" :sm="12">
                <el-form-item :label="f.l">
                  <el-input v-model="it[f.k]" />
                </el-form-item>
              </el-col>
            </el-row>

            <el-form-item label="简述（可选）">
              <el-input v-model="it.summary" placeholder="一句话说明业务背景或团队规模" />
            </el-form-item>

            <el-form-item v-if="sec.kind !== 'education'" label="核心要点（每行一条，建议写明动作 + 量化结果）">
              <el-input
                :model-value="draftText(it, 'bullets', 'lines')"
                type="textarea"
                :rows="4"
                placeholder="每行一条工作/项目成果…"
                @input="setDraftText(it, 'bullets', $event)"
                @blur="commitDraftText(it, 'bullets', 'lines')"
              />
            </el-form-item>

            <el-form-item v-if="sec.kind === 'education'" label="主修课程（顿号或逗号分隔）">
              <el-input
                :model-value="draftText(it, 'courses', 'list')"
                placeholder="数据结构、操作系统、计算机网络"
                @input="setDraftText(it, 'courses', $event)"
                @blur="commitDraftText(it, 'courses', 'list')"
              />
            </el-form-item>

            <el-form-item v-else label="技术栈 / 关键词（顿号或逗号分隔）" class="mb-0">
              <el-input
                :model-value="draftText(it, 'tags', 'list')"
                placeholder="Python、FastAPI、Redis、Docker"
                @input="setDraftText(it, 'tags', $event)"
                @blur="commitDraftText(it, 'tags', 'list')"
              />
            </el-form-item>
          </el-form>
        </el-card>

        <el-empty v-if="!profile[sec.kind].length" :description="sec.empty" :image-size="60" />
        <el-button plain type="primary" :icon="Plus" @click="addEntry(sec.kind)">{{ sec.add }}</el-button>

        <template v-if="sec.id === 'edu'">
          <div class="sub-block">
            <div class="sub-head"><span>资格证书（每行一项）</span></div>
            <el-input v-model="certsText" type="textarea" :rows="3" placeholder="如：PMP 项目管理专业人士" />
          </div>
          <div class="sub-block">
            <div class="sub-head"><span>荣誉奖项（每行一项）</span></div>
            <el-input v-model="awardsText" type="textarea" :rows="3" placeholder="如：2024 年度最佳技术突破奖" />
          </div>
        </template>
      </div>
    </template>

    <!-- 5. 技能 / 语言 / 自定义 -->
    <div v-show="activeTab === 'skills'">
      <div class="sub-head mb-2">
        <span>技能分组</span>
        <el-button size="small" plain type="primary" :icon="Plus" @click="addSkill">添加分组</el-button>
      </div>

      <el-card
        v-for="(g, i) in profile.skills"
        :key="g._uid || i"
        shadow="never"
        class="entry-card"
      >
        <template #header>
          <div class="spread">
            <span class="entry-title">
              <span class="entry-idx">{{ i + 1 }}</span>
              {{ g.group || '技能分组' }}
            </span>
            <el-popconfirm title="删除这个技能分组？" width="180" @confirm="removeSkill(i)">
              <template #reference>
                <el-button size="small" type="danger" text :icon="Delete">删除</el-button>
              </template>
            </el-popconfirm>
          </div>
        </template>
        <el-form label-position="top">
          <el-row :gutter="12">
            <el-col :xs="24" :sm="8">
              <el-form-item label="分组名称" class="mb-0">
                <el-input v-model="g.group" placeholder="如：编程语言" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="16">
              <el-form-item label="技能项（顿号或逗号分隔，失焦时自动整理）" class="mb-0">
                <el-input
                  :model-value="draftText(g, 'items', 'list')"
                  placeholder="Python、Go、Spring Boot、PostgreSQL"
                  @input="setDraftText(g, 'items', $event)"
                  @blur="commitDraftText(g, 'items', 'list')"
                />
              </el-form-item>
            </el-col>
          </el-row>
        </el-form>
      </el-card>
      <el-empty v-if="!profile.skills.length" description="暂无技能分组" :image-size="56" />

      <div class="sub-block">
        <div class="sub-head"><span>语言能力（每行「语言（熟练度）」）</span></div>
        <el-input v-model="langsText" type="textarea" :rows="3" placeholder="英语（CET-6 / 流畅读写技术文档）" />
      </div>

      <div class="sub-block">
        <div class="sub-head">
          <span>自定义板块</span>
          <el-button size="small" plain type="primary" :icon="Plus" @click="addCustom">添加板块</el-button>
        </div>
        <el-card
          v-for="(b, i) in profile.custom"
          :key="b._uid || i"
          shadow="never"
          class="entry-card"
        >
          <template #header>
            <div class="spread">
              <span class="entry-title">
                <span class="entry-idx">{{ i + 1 }}</span>
                {{ b.heading || '自定义板块' }}
              </span>
              <el-popconfirm title="删除这个自定义板块？" width="190" @confirm="removeCustom(i)">
                <template #reference>
                  <el-button size="small" type="danger" text :icon="Delete">删除</el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
          <el-form label-position="top">
            <el-form-item label="板块标题">
              <el-input v-model="b.heading" placeholder="如：开源贡献 / 专利论文" />
            </el-form-item>
            <el-form-item label="条目内容（每行一条）" class="mb-0">
              <el-input
                :model-value="draftText(b, 'items', 'lines')"
                type="textarea"
                :rows="3"
                placeholder="每行一条内容…"
                @input="setDraftText(b, 'items', $event)"
                @blur="commitDraftText(b, 'items', 'lines')"
              />
            </el-form-item>
          </el-form>
        </el-card>
      </div>
    </div>
  </div>
</template>

<style scoped>
.section-nav {
  overflow-x: auto;
  padding-bottom: 2px;
}

.sub-block {
  margin-top: 18px;
}

.sub-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink);
  margin-bottom: 8px;
}

.inline-item {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.entry-card {
  margin-bottom: 12px;
  background: var(--c-surface-2);
}

.entry-card :deep(.el-card__header) {
  padding: 10px 14px;
  background: var(--c-surface);
}

.entry-card :deep(.el-card__body) {
  padding: 14px;
}

.entry-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 13.5px;
  color: var(--c-ink);
}

.entry-idx {
  width: 22px;
  height: 22px;
  border-radius: 7px;
  display: inline-grid;
  place-items: center;
  font-size: 12px;
  font-weight: 700;
  background: var(--c-brand-soft);
  color: var(--c-brand);
}

.mobile-seg {
  display: none;
}

@media (max-width: 640px) {
  .desktop-seg {
    display: none !important;
  }
  .mobile-seg {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 5px;
    padding: 4px;
    border-radius: 10px;
    background: var(--c-surface-3);
  }
  .mobile-seg-btn {
    appearance: none;
    border: none;
    border-radius: 8px;
    padding: 7px 6px;
    background: transparent;
    color: var(--c-ink-2);
    font-family: inherit;
    font-size: 12px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    cursor: pointer;
    white-space: nowrap;
    transition: background 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
  }
  .mobile-seg-btn.is-active {
    background: var(--bg-panel-solid);
    color: var(--accent-fg);
    font-weight: 600;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.1);
  }
}
</style>

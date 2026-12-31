<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import TopBar from './components/TopBar.vue'
import Sidebar from './components/Sidebar.vue'
import EmptyState from './components/EmptyState.vue'
import AskBox from './components/AskBox.vue'
import ChatTurn from './components/ChatTurn.vue'
import type { ChatTurnData } from './components/ChatTurn.vue'
import { askStream, getDatasets, getHealth, getSamples } from './api'
import type { Dataset, HealthResponse, HistoryTurn } from './types'

const HISTORY_KEY = 'askdata.history'
const MAX_HISTORY = 8

/** 后端不可用时，示例问题用契约里的固定列表兜底，保证空状态与侧栏不空白 */
const FALLBACK_SAMPLES = [
  '上个月哪个城市单量最高？',
  '各城市平均运费对比',
  '按月份看营收趋势',
  '拼车订单占比多少？',
  '华东区 Top 5 客户是谁？',
  '发往杭州最多的货主是谁？',
]

/* ------------------------------ 顶栏：健康状态 ------------------------------ */

const health = ref<HealthResponse | null>(null)
const healthChecked = ref(false)
const llm = computed(() => health.value?.llm ?? null)

async function loadHealth() {
  try {
    health.value = await getHealth()
  } catch {
    health.value = null
  } finally {
    healthChecked.value = true
  }
}

/* ------------------------------ 侧栏：数据表 / 示例问题 ------------------------------ */

const datasets = ref<Dataset[]>([])
const datasetsState = ref<'loading' | 'ready' | 'failed'>('loading')
const samples = ref<string[]>([])
const heroSamples = computed(() => samples.value.slice(0, 6))

async function loadDatasets() {
  datasetsState.value = 'loading'
  try {
    datasets.value = await getDatasets()
    datasetsState.value = 'ready'
  } catch {
    datasets.value = []
    datasetsState.value = 'failed'
  }
}

async function loadSamples() {
  try {
    const list = await getSamples()
    samples.value = list.length ? list : FALLBACK_SAMPLES.slice()
  } catch {
    samples.value = FALLBACK_SAMPLES.slice()
  }
}

/* ------------------------------ 最近提问（localStorage） ------------------------------ */

function loadHistory(): HistoryTurn[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    const out: HistoryTurn[] = []
    for (const item of parsed) {
      if (!item || typeof item !== 'object') continue
      const r = item as Record<string, unknown>
      if (typeof r.question !== 'string' || !r.question.trim()) continue
      const turn: HistoryTurn = { question: r.question }
      if (typeof r.sql === 'string' && r.sql.trim()) turn.sql = r.sql
      if (!out.some((h) => h.question === turn.question)) out.push(turn)
      if (out.length >= MAX_HISTORY) break
    }
    return out
  } catch {
    return []
  }
}

function saveHistory(list: HistoryTurn[]) {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list))
  } catch {
    /* 隐私模式 / 配额满：忽略即可 */
  }
}

const history = ref<HistoryTurn[]>(loadHistory())
watch(history, (list) => saveHistory(list), { deep: true })

function pushHistory(q: string) {
  const prev = history.value.find((h) => h.question === q)
  const rest = history.value.filter((h) => h.question !== q)
  const first: HistoryTurn = { question: q }
  if (prev?.sql) first.sql = prev.sql
  history.value = [first, ...rest].slice(0, MAX_HISTORY)
}

function updateHistorySql(q: string, sql: string) {
  const idx = history.value.findIndex((h) => h.question === q)
  if (idx < 0 || history.value[idx].sql === sql) return
  const next = history.value.slice()
  next[idx] = { ...next[idx], sql }
  history.value = next
}

function clearHistory() {
  history.value = []
}

/* ------------------------------ 对话消息流 ------------------------------ */

let seq = 0
const turns = ref<ChatTurnData[]>([])
let controller: AbortController | null = null

const view = computed<'empty' | 'chat'>(() => (turns.value.length ? 'chat' : 'empty'))
const busy = computed(() => turns.value.some((t) => t.phase === 'loading' || t.streaming))

const threadRef = ref<HTMLElement | null>(null)
let stickToBottom = true

function onThreadScroll() {
  const el = threadRef.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 140
}

function scrollToBottom(force = false) {
  void nextTick(() => {
    const el = threadRef.value
    if (!el) return
    if (force || stickToBottom) el.scrollTop = el.scrollHeight
  })
}

// 消息列表长度 / 当前轮阶段 / 流式字数变化时，若用户停在底部则跟随滚动
watch(
  () => {
    const last = turns.value[turns.value.length - 1]
    return last
      ? `${turns.value.length}|${last.phase}|${last.summary.length}|${last.streaming}`
      : `${turns.value.length}`
  },
  () => scrollToBottom(),
)

function buildRequestHistory(): HistoryTurn[] {
  return turns.value
    .slice(0, -1)
    .filter((t) => !!t.meta?.sql)
    .slice(-2)
    .map((t) => ({ question: t.question, sql: t.meta!.sql! }))
}

function askQuestion(raw: string) {
  const q = (raw ?? '').trim()
  if (!q || busy.value) return

  const hist = buildRequestHistory()

  turns.value.push({
    id: ++seq,
    question: q,
    phase: 'loading',
    meta: null,
    summary: '',
    streaming: true,
    error: '',
  })
  // 通过数组取回响应式代理，后续回调里改它才会触发视图更新
  const turn = turns.value[turns.value.length - 1]

  const ctrl = new AbortController()
  controller = ctrl
  stickToBottom = true
  pushHistory(q)
  scrollToBottom(true)

  void askStream(
    q,
    hist,
    {
      onMeta(m) {
        if (ctrl !== controller) return
        turn.meta = m
        turn.summary = ''
        if (m.ok) {
          if (m.sql) updateHistorySql(q, m.sql)
          turn.phase = 'result'
        }
      },
      onDelta(text) {
        if (ctrl !== controller) return
        if (turn.phase !== 'result') turn.phase = 'result'
        turn.summary += text
      },
      onDone() {
        if (ctrl !== controller) return
        turn.streaming = false
        if (turn.phase !== 'error') turn.phase = 'result'
        if (turn.meta?.sql) updateHistorySql(q, turn.meta.sql)
        // 图表渲染后会撑高内容，再贴底一次
        scrollToBottom()
        // 之前没拿到健康状态（后端未启动）：这次成功了，顺手刷新顶栏
        if (health.value === null) void loadHealth()
      },
      onError(msg) {
        if (ctrl !== controller) return
        turn.streaming = false
        turn.error = msg
        turn.phase = 'error'
      },
    },
    ctrl.signal,
  ).finally(() => {
    if (ctrl === controller) turn.streaming = false
  })
}

onMounted(() => {
  void loadHealth()
  void loadDatasets()
  void loadSamples()
})
</script>

<template>
  <div class="app">
    <TopBar :llm="llm" :checked="healthChecked" />

    <div class="app-body">
      <Sidebar
        :datasets="datasets"
        :datasets-state="datasetsState"
        :samples="samples"
        :history="history"
        @ask="askQuestion"
        @clear-history="clearHistory"
      />

      <main class="main">
        <!-- 空状态：问第一句之前 -->
        <div v-if="view === 'empty'" class="empty-wrap">
          <EmptyState :samples="heroSamples" @pick="askQuestion" />
        </div>

        <!-- 对话流：用户靠右，助手靠左 -->
        <div
          v-else
          ref="threadRef"
          class="thread thin-scroll"
          role="log"
          aria-label="对话记录"
          @scroll.passive="onThreadScroll"
        >
          <div class="thread-inner">
            <ChatTurn
              v-for="(t, i) in turns"
              :key="t.id"
              :turn="t"
              :latest="i === turns.length - 1"
              @ask="askQuestion"
            />
          </div>
        </div>

        <!-- 底部输入区 -->
        <div class="composer-dock">
          <div class="composer-inner">
            <AskBox :busy="busy" @submit="askQuestion" />
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
.app {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
}

.app-body {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.main {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  min-height: 0;
}

/* 空状态在对话区垂直居中 */
.empty-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 0;
  overflow-y: auto;
  padding: 24px 32px;
}

.empty-wrap > :deep(.empty) {
  width: 100%;
  padding: 0;
}

/* 对话流 */
.thread {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.thread-inner {
  max-width: 920px;
  margin: 0 auto;
  padding: 28px 32px 20px;
  display: flex;
  flex-direction: column;
  gap: 32px;
}

/* 底部输入区 */
.composer-dock {
  position: relative;
  flex: none;
  padding: 16px 32px 14px;
  background: var(--bg);
}

/* 顶部柔和渐隐，避免消息内容被输入区硬切 */
.composer-dock::before {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  top: -30px;
  height: 30px;
  background: linear-gradient(to bottom, rgba(246, 247, 249, 0), var(--bg));
  pointer-events: none;
}

.composer-inner {
  max-width: 920px;
  margin: 0 auto;
}

@media (max-width: 1180px) {
  .thread-inner {
    padding: 24px 26px 16px;
  }
  .composer-dock {
    padding: 8px 26px 12px;
  }
}

@media (max-width: 900px) {
  .thread-inner {
    padding: 18px 16px 12px;
  }
  .composer-dock {
    padding: 6px 16px 10px;
  }
  .empty-wrap {
    padding: 16px;
  }
}
</style>

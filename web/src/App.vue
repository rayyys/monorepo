<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import TopBar from './components/TopBar.vue'
import Sidebar from './components/Sidebar.vue'
import EmptyState from './components/EmptyState.vue'
import AskBox from './components/AskBox.vue'
import ResultPanel from './components/ResultPanel.vue'
import { askStream, getDatasets, getHealth, getSamples } from './api'
import type { AskMeta, Dataset, HealthResponse, HistoryTurn } from './types'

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

/* ------------------------------ 提问与结果状态 ------------------------------ */

type Phase = 'empty' | 'loading' | 'result' | 'error'

const phase = ref<Phase>('empty')
const activeQuestion = ref('')
const meta = ref<AskMeta | null>(null)
const summary = ref('')
const streaming = ref(false)
const errorMsg = ref('')

let controller: AbortController | null = null

const view = computed<'empty' | 'conversation'>(() => (phase.value === 'empty' ? 'empty' : 'conversation'))
const panelPhase = computed<'loading' | 'result' | 'error'>(() =>
  phase.value === 'empty' ? 'loading' : phase.value,
)
const busy = computed(() => phase.value === 'loading' || streaming.value)

function askQuestion(raw: string) {
  const q = (raw ?? '').trim()
  if (!q) return

  // 上一问还在跑就直接打断（不触发它的任何回调）
  controller?.abort()
  const ctrl = new AbortController()
  controller = ctrl

  // 请求带的历史：截至上一问为止的最近 2 轮（buildHistory 里会翻转成时间正序）
  const hist = history.value.slice()

  activeQuestion.value = q
  phase.value = 'loading'
  meta.value = null
  summary.value = ''
  errorMsg.value = ''
  streaming.value = true
  pushHistory(q)

  void askStream(
    q,
    hist,
    {
      onMeta(m) {
        if (ctrl !== controller) return
        meta.value = m
        summary.value = ''
        if (m.ok) {
          if (m.sql) updateHistorySql(q, m.sql)
          phase.value = 'result'
        }
      },
      onDelta(text) {
        if (ctrl !== controller) return
        if (phase.value !== 'result') phase.value = 'result'
        summary.value += text
      },
      onDone() {
        if (ctrl !== controller) return
        streaming.value = false
        if (phase.value !== 'error') phase.value = 'result'
        if (meta.value?.sql) updateHistorySql(q, meta.value.sql)
        // 之前没拿到健康状态（后端未启动）：这次成功了，顺手刷新顶栏
        if (health.value === null) void loadHealth()
      },
      onError(msg) {
        if (ctrl !== controller) return
        streaming.value = false
        errorMsg.value = msg
        phase.value = 'error'
      },
    },
    ctrl.signal,
  ).finally(() => {
    if (ctrl === controller) streaming.value = false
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
        <div class="main-inner">
          <!-- 空状态：提问后平滑收起（高度 + 透明度过渡） -->
          <div
            class="hero-slot"
            :class="{ 'is-collapsed': view !== 'empty' }"
            :aria-hidden="view !== 'empty'"
            :inert="view !== 'empty'"
          >
            <div class="hero-clip">
              <EmptyState :samples="heroSamples" @pick="askQuestion" />
            </div>
          </div>

          <AskBox :busy="busy" @submit="askQuestion" />

          <Transition name="swap" mode="out-in">
            <ResultPanel
              v-if="view === 'conversation'"
              :phase="panelPhase"
              :meta="meta"
              :summary="summary"
              :streaming="streaming"
              :error="errorMsg"
              :question="activeQuestion"
              @ask="askQuestion"
            />
          </Transition>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
.app {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.app-body {
  display: flex;
  flex: 1;
  align-items: flex-start;
  min-height: calc(100vh - 60px);
}

.main {
  flex: 1;
  min-width: 0;
}

.main-inner {
  max-width: 1040px;
  margin: 0 auto;
  padding: 32px 40px 84px;
}

/* 空状态收起：grid-template-rows 1fr → 0fr 让高度平滑塌陷 */
.hero-slot {
  display: grid;
  grid-template-rows: 1fr;
  opacity: 1;
  transition:
    grid-template-rows 0.2s ease,
    opacity 0.16s ease;
}

.hero-slot.is-collapsed {
  grid-template-rows: 0fr;
  opacity: 0;
  pointer-events: none;
}

.hero-clip {
  overflow: hidden;
  min-height: 0;
}

@media (max-width: 1180px) {
  .main-inner {
    padding: 26px 28px 72px;
  }
}

@media (max-width: 900px) {
  .main-inner {
    padding: 20px 18px 64px;
  }
}
</style>

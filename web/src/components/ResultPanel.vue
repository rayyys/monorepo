<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { AskMeta } from '../types'
import ChartView from './ChartView.vue'
import TableView from './TableView.vue'
import SqlBlock from './SqlBlock.vue'

const props = withDefaults(
  defineProps<{
    phase: 'loading' | 'result' | 'error'
    meta: AskMeta | null
    summary: string
    streaming: boolean
    error: string
    question: string
    /** 是否最后一轮：历史轮次不再展示追问 chips */
    latest?: boolean
  }>(),
  { latest: true },
)

const emit = defineEmits<{
  (e: 'ask', question: string): void
}>()

const STAGES = ['正在理解问题…', '正在生成 SQL…', '正在执行查询…'] as const
const FOLLOW_UPS = ['按月拆开', '只看拼车'] as const
const STAGE_INTERVAL = 900

const stageIndex = ref(0)
let stageTimer: number | null = null

function stopStages() {
  if (stageTimer !== null) {
    window.clearInterval(stageTimer)
    stageTimer = null
  }
}

function startStages() {
  stopStages()
  stageIndex.value = 0
  stageTimer = window.setInterval(() => {
    if (stageIndex.value < STAGES.length - 1) {
      stageIndex.value += 1
      if (stageIndex.value === STAGES.length - 1) stopStages()
    } else {
      stopStages()
    }
  }, STAGE_INTERVAL)
}

watch(
  () => props.phase,
  (phase) => {
    if (phase === 'loading') startStages()
    else stopStages()
  },
  { immediate: true },
)

onBeforeUnmount(stopStages)

/* ------------------------------ 结果区派生数据 ------------------------------ */

const title = computed(() => {
  const t = props.meta?.title?.trim()
  if (t) return t
  const q = props.meta?.question?.trim() || props.question
  return q || '查询结果'
})

const isMock = computed(() => props.meta?.source === 'mock')

const sourceLabel = computed(() => {
  const s = props.meta?.source?.trim() ?? ''
  if (!s) return ''
  return s === 'mock' ? '本地演示' : s
})

const elapsedText = computed(() => {
  const ms = props.meta?.elapsed_ms ?? 0
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`
})

const totalRows = computed(() => {
  const m = props.meta
  if (!m) return 0
  return Math.max(m.row_count ?? 0, m.rows?.length ?? 0)
})

const showSummary = computed(() => props.streaming || props.summary.length > 0)

const showChart = computed(() => {
  const c = props.meta?.chart
  return !!c && c.type !== 'table'
})

const showFollowUps = computed(() => props.phase === 'result' && !props.streaming && props.latest)

function onFollowUp(label: string) {
  const base = (props.meta?.question?.trim() || props.question.trim())
    .replace(/[?？。.!！,，;；、\s]+$/u, '')
  emit('ask', base ? `${base}，${label}` : label)
}
</script>

<template>
  <div class="result">
    <Transition name="swap" mode="out-in">
      <!-- 1. 加载态：骨架 + 阶段文案 -->
      <section v-if="phase === 'loading'" key="loading" class="sk-card" aria-busy="true" aria-live="polite">
        <div class="sk-stage">
          <span class="sk-spinner" aria-hidden="true"></span>
          <span>{{ STAGES[stageIndex] }}</span>
        </div>
        <div class="sk shimmer sk-title"></div>
        <div class="sk-summary-card">
          <div class="sk shimmer sk-line" style="width: 94%"></div>
          <div class="sk shimmer sk-line" style="width: 78%"></div>
          <div class="sk shimmer sk-line" style="width: 46%"></div>
        </div>
        <div class="sk shimmer sk-chart"></div>
        <div class="sk-rows">
          <div class="sk shimmer sk-line" style="width: 32%"></div>
          <div class="sk shimmer sk-line" style="width: 100%"></div>
          <div class="sk shimmer sk-line" style="width: 100%"></div>
          <div class="sk shimmer sk-line" style="width: 64%"></div>
        </div>
      </section>

      <!-- 2. 错误态 -->
      <section v-else-if="phase === 'error'" key="error" class="err-card" role="alert">
        <span class="err-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 8.2v4.6" />
            <circle cx="12" cy="16.3" r="0.6" fill="currentColor" stroke="none" />
            <path d="M10.3 4.3L3.2 16.6a2 2 0 0 0 1.7 3h14.2a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0z" />
          </svg>
        </span>
        <div class="err-body">
          <h3 class="err-title">这次没查出来</h3>
          <p class="err-msg">{{ error || '暂时无法完成这次查询，请稍后再试。' }}</p>
          <p class="err-hint">换种问法，或点左侧示例试试</p>
        </div>
      </section>

      <!-- 3. 结果态 -->
      <div v-else-if="phase === 'result' && meta" key="result" class="result-body">
        <header class="res-head">
          <h2 class="res-title">{{ title }}</h2>
          <div class="res-meta">
            <span v-if="sourceLabel" class="res-tag" :class="{ 'is-mock': isMock }">{{ sourceLabel }}</span>
            <span class="res-stat">耗时 {{ elapsedText }}</span>
            <span class="res-sep" aria-hidden="true">·</span>
            <span class="res-stat">{{ totalRows }} 行</span>
          </div>
        </header>

        <!-- 结论卡：流式逐字出现 -->
        <section v-if="showSummary" class="summary-card" aria-label="结论">
          <div class="summary-label">
            <span class="summary-dot" aria-hidden="true"></span>
            <span>结论</span>
          </div>
          <p class="summary-text" aria-live="polite">{{ summary }}<span v-if="streaming" class="caret" aria-hidden="true"></span></p>
        </section>

        <!-- 图表卡 -->
        <ChartView
          v-if="showChart"
          :chart="meta.chart"
          :columns="meta.columns"
          :rows="meta.rows"
        />

        <!-- 明细表 -->
        <TableView
          v-if="meta.columns.length"
          :columns="meta.columns"
          :rows="meta.rows"
          :row-count="meta.row_count"
        />

        <!-- SQL 块 -->
        <SqlBlock v-if="meta.sql" :sql="meta.sql" />

        <!-- 追问 -->
        <div v-if="showFollowUps" class="followups">
          <span class="followups-label">继续追问</span>
          <button
            v-for="f in FOLLOW_UPS"
            :key="f"
            type="button"
            class="followup-chip"
            @click="onFollowUp(f)"
          >
            <span>{{ f }}</span>
            <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M3.5 8h9M8.5 4l4 4-4 4" />
            </svg>
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.result {
  min-width: 0;
}

.result-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* ---------- 标题行 ---------- */
.res-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 2px 2px 0;
}

.res-title {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.01em;
  color: var(--text);
}

.res-meta {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  font-size: 12.5px;
  color: var(--muted);
}

.res-tag {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid var(--teal-line);
  background: var(--teal-soft);
  color: var(--teal-hover);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}

.res-tag.is-mock {
  border-color: #e2e8f0;
  background: #f1f5f9;
  color: #475569;
}

.res-stat {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.res-sep {
  color: #cbd5e1;
}

/* ---------- 结论卡 ---------- */
.summary-card {
  padding: 17px 22px 18px;
  background: linear-gradient(180deg, #f2fbfa 0%, #ffffff 82%);
  border: 1px solid #d6eeea;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.summary-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 7px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: #0f766e;
}

.summary-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 3px rgba(13, 148, 136, 0.14);
}

.summary-text {
  min-height: 1.75em;
  font-size: 15.5px;
  line-height: 1.8;
  color: #1e293b;
  white-space: pre-wrap;
  word-break: break-word;
}

.caret {
  display: inline-block;
  width: 7px;
  height: 1.05em;
  margin-left: 3px;
  vertical-align: -0.16em;
  border-radius: 1.5px;
  background: var(--teal);
  animation: blink 1s steps(1) infinite;
}

/* ---------- 追问 ---------- */
.followups {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
  padding: 0 2px;
}

.followups-label {
  margin-right: 2px;
  font-size: 12.5px;
  color: var(--faint);
}

.followup-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: #ffffff;
  font-size: 13px;
  line-height: 1.4;
  color: #475569;
  box-shadow: var(--shadow-xs);
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease,
    color 0.15s ease;
}

.followup-chip svg {
  color: #a3aebd;
  transition: color 0.15s ease, transform 0.15s ease;
}

.followup-chip:hover {
  border-color: var(--teal-line);
  background: var(--teal-soft);
  color: var(--teal-hover);
}

.followup-chip:hover svg {
  color: var(--teal);
  transform: translateX(2px);
}

/* ---------- 错误卡 ---------- */
.err-card {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 20px 22px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.err-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: #fff7ed;
  color: #d97706;
}

.err-body {
  min-width: 0;
  padding-top: 1px;
}

.err-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
}

.err-msg {
  margin-top: 3px;
  font-size: 14px;
  line-height: 1.7;
  color: #475569;
  word-break: break-word;
}

.err-hint {
  margin-top: 8px;
  font-size: 12.5px;
  color: var(--faint);
}

/* ---------- 骨架 ---------- */
.sk-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 20px 22px 24px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.sk-stage {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  font-weight: 500;
  color: #334155;
}

.sk-spinner {
  width: 16px;
  height: 16px;
  flex: none;
  border-radius: 50%;
  border: 2px solid #dbe3ea;
  border-top-color: var(--teal);
  animation: spin 0.8s linear infinite;
}

.sk {
  background: linear-gradient(90deg, #eef1f5 25%, #f7f9fb 37%, #eef1f5 63%);
  background-size: 400% 100%;
  animation: shimmer 1.4s ease infinite;
}

.sk-title {
  width: 42%;
  height: 22px;
  border-radius: 7px;
  margin-top: 4px;
}

.sk-summary-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 18px 20px;
  border: 1px solid #edf0f4;
  border-radius: 14px;
  background: #fcfdfe;
}

.sk-line {
  height: 11px;
  border-radius: 6px;
}

.sk-chart {
  height: 190px;
  border-radius: 14px;
}

.sk-rows {
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 4px 2px 0;
}

@keyframes shimmer {
  0% {
    background-position: 100% 50%;
  }
  100% {
    background-position: 0 50%;
  }
}
</style>

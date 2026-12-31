<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'

const props = defineProps<{
  sql: string
}>()

type CopyState = 'idle' | 'copied' | 'failed'

const state = ref<CopyState>('idle')
let timer: number | null = null

const copyLabel = computed(() => {
  if (state.value === 'copied') return '已复制'
  if (state.value === 'failed') return '复制失败'
  return '复制'
})

async function writeClipboard(text: string): Promise<boolean> {
  // 优先用异步剪贴板 API（https / localhost 可用）
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    /* 非安全上下文或被拒绝：走 execCommand 兜底 */
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.top = '-1000px'
    ta.style.left = '-1000px'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.focus()
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}

function resetTimer() {
  if (timer !== null) {
    window.clearTimeout(timer)
    timer = null
  }
}

async function onCopy() {
  const ok = await writeClipboard(props.sql)
  resetTimer()
  state.value = ok ? 'copied' : 'failed'
  timer = window.setTimeout(() => {
    state.value = 'idle'
    timer = null
  }, 1500)
}

onBeforeUnmount(resetTimer)
</script>

<template>
  <section class="sql-card">
    <header class="sql-head">
      <span class="sql-title">SQL</span>
      <button
        type="button"
        class="copy-btn"
        :class="{ 'is-done': state === 'copied', 'is-failed': state === 'failed' }"
        :aria-label="state === 'copied' ? '已复制 SQL' : '复制 SQL'"
        @click="onCopy"
      >
        <svg
          v-if="state !== 'copied'"
          viewBox="0 0 16 16"
          width="13"
          height="13"
          fill="none"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <rect x="5.5" y="5.5" width="8" height="8" rx="2" />
          <path d="M10.5 5.5V4.2A1.7 1.7 0 0 0 8.8 2.5H4.2A1.7 1.7 0 0 0 2.5 4.2v4.6a1.7 1.7 0 0 0 1.7 1.7h1.3" />
        </svg>
        <svg
          v-else
          viewBox="0 0 16 16"
          width="13"
          height="13"
          fill="none"
          stroke="currentColor"
          stroke-width="1.9"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M3 8.4l3.2 3.2L13 4.8" />
        </svg>
        <span aria-live="polite">{{ copyLabel }}</span>
      </button>
    </header>
    <pre class="sql-code thin-scroll"><code>{{ sql }}</code></pre>
  </section>
</template>

<style scoped>
.sql-card {
  padding: 12px 14px 14px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.sql-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 2px 8px 4px;
}

.sql-title {
  font-size: 12.5px;
  font-weight: 650;
  letter-spacing: 0.08em;
  color: #475569;
}

.copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border: 1px solid transparent;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--muted);
  transition:
    background-color 0.15s ease,
    color 0.15s ease,
    border-color 0.15s ease;
}

.copy-btn:hover {
  background: #f1f5f9;
  color: var(--text);
}

.copy-btn.is-done {
  background: var(--teal-soft);
  border-color: var(--teal-line);
  color: var(--teal-hover);
}

.copy-btn.is-failed {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
}

.sql-code {
  margin: 0;
  padding: 13px 16px;
  background: #f8fafc;
  border: 1px solid var(--border);
  border-radius: 11px;
  overflow-x: auto;
  font-family: var(--mono);
  font-size: 12.5px;
  line-height: 1.75;
  color: #1e293b;
  tab-size: 2;
}

.sql-code code {
  font-family: inherit;
  white-space: pre;
}
</style>

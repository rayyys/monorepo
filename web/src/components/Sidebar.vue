<script setup lang="ts">
import type { Dataset, HistoryTurn } from '../types'

defineProps<{
  datasets: Dataset[]
  datasetsState: 'loading' | 'ready' | 'failed'
  samples: string[]
  history: HistoryTurn[]
}>()

const emit = defineEmits<{
  (e: 'ask', question: string): void
  (e: 'clear-history'): void
}>()
</script>

<template>
  <aside class="sidebar thin-scroll" aria-label="数据与示例">
    <!-- 数据表 -->
    <section class="section">
      <h2 class="section-title">数据表</h2>

      <ul v-if="datasets.length" class="ds-list">
        <li v-for="d in datasets" :key="d.table" class="ds-item" :title="`字段：${d.columns.join('、')}`">
          <span class="ds-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="4" width="14" height="12" rx="2.5" />
              <path d="M3 8.5h14M8.5 8.5V16" />
            </svg>
          </span>
          <span class="ds-main">
            <span class="ds-label">{{ d.label }}</span>
            <span class="ds-meta">{{ d.table }} · {{ d.rows }} 行</span>
          </span>
        </li>
      </ul>
      <p v-else-if="datasetsState === 'loading'" class="section-note">正在读取数据表…</p>
      <p v-else class="section-note">暂时读不到数据表，请确认后端服务已启动。</p>
    </section>

    <!-- 示例问题 -->
    <section class="section">
      <h2 class="section-title">示例问题</h2>
      <ul v-if="samples.length" class="sample-list">
        <li v-for="s in samples" :key="s">
          <button type="button" class="sample-btn" @click="emit('ask', s)">
            <span class="sample-text">{{ s }}</span>
            <svg class="sample-arrow" viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M5 11L11 5M6 5h5v5" />
            </svg>
          </button>
        </li>
      </ul>
      <p v-else class="section-note">暂无示例问题。</p>
    </section>

    <!-- 最近提问 -->
    <section class="section">
      <div class="section-head">
        <h2 class="section-title">最近提问</h2>
        <button v-if="history.length" type="button" class="clear-btn" @click="emit('clear-history')">清空</button>
      </div>
      <ul v-if="history.length" class="history-list">
        <li v-for="h in history" :key="h.question">
          <button type="button" class="history-btn" :title="h.question" @click="emit('ask', h.question)">
            <svg class="history-icon" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <circle cx="8" cy="8" r="5.6" />
              <path d="M8 5.2V8l1.9 1.2" />
            </svg>
            <span class="history-text">{{ h.question }}</span>
          </button>
        </li>
      </ul>
      <p v-else class="section-note">还没有提问记录，问一句试试。</p>
    </section>
  </aside>
</template>

<style scoped>
.sidebar {
  flex: 0 0 272px;
  width: 272px;
  position: sticky;
  top: 60px;
  align-self: flex-start;
  height: calc(100vh - 60px);
  overflow-y: auto;
  padding: 22px 14px 32px 16px;
  background: #ffffff;
  border-right: 1px solid var(--border);
}

.section + .section {
  margin-top: 26px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-right: 4px;
}

.section-title {
  padding: 0 6px;
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--faint);
}

.section-head .section-title {
  margin-bottom: 8px;
}

.section-note {
  padding: 0 6px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--faint);
}

/* 数据表 */
.ds-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ds-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 8px;
  border-radius: 11px;
  border: 1px solid transparent;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.ds-item:hover {
  background: #f8fafc;
  border-color: var(--border);
}

.ds-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--teal-soft);
  color: var(--teal);
}

.ds-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.35;
}

.ds-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
}

.ds-meta {
  font-size: 12px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 示例问题 */
.sample-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sample-btn {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 8px 8px;
  border-radius: 10px;
  text-align: left;
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--text-soft);
  transition: background-color 0.15s ease, color 0.15s ease;
}

.sample-text {
  min-width: 0;
  word-break: break-word;
}

.sample-arrow {
  flex: none;
  margin-top: 4px;
  color: #b6c0cd;
  transition: color 0.15s ease, transform 0.15s ease;
}

.sample-btn:hover {
  background: var(--teal-soft);
  color: var(--teal-hover);
}

.sample-btn:hover .sample-arrow {
  color: var(--teal);
  transform: translate(1px, -1px);
}

/* 最近提问 */
.clear-btn {
  padding: 2px 6px;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--faint);
  border-radius: 6px;
  transition: color 0.15s ease, background-color 0.15s ease;
}

.clear-btn:hover {
  color: #b91c1c;
  background: #fef2f2;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.history-btn {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 7px 8px;
  border-radius: 10px;
  text-align: left;
  font-size: 13px;
  line-height: 1.5;
  color: var(--text-soft);
  transition: background-color 0.15s ease, color 0.15s ease;
}

.history-icon {
  flex: none;
  margin-top: 2.5px;
  color: #b6c0cd;
}

.history-text {
  min-width: 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.history-btn:hover {
  background: #f1f5f9;
  color: var(--text);
}

.history-btn:hover .history-icon {
  color: var(--teal);
}

@media (max-width: 900px) {
  .sidebar {
    display: none;
  }
}
</style>

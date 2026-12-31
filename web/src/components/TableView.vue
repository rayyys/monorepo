<script setup lang="ts">
import { computed } from 'vue'
import type { Cell, Row } from '../types'

const MAX_ROWS = 200
const MAX_COLS = 60

const props = defineProps<{
  columns: string[]
  rows: Row[]
  rowCount: number
}>()

const columns = computed(() => (props.columns ?? []).slice(0, MAX_COLS))
const visibleRows = computed(() => (props.rows ?? []).slice(0, MAX_ROWS))

const total = computed(() => Math.max(props.rowCount ?? 0, props.rows?.length ?? 0))
const truncated = computed(() => total.value > visibleRows.value.length)

function isNumCell(v: Cell | undefined): boolean {
  return typeof v === 'number' && Number.isFinite(v)
}

/** 某列是否按数值列处理（用于表头对齐）：非空值里有数字且没有非数字文本 */
const numericColumns = computed(() =>
  columns.value.map((_, i) => {
    let hasNumber = false
    for (const row of visibleRows.value) {
      const v = row[i]
      if (v === null || v === undefined || v === '') continue
      if (typeof v === 'number' && Number.isFinite(v)) hasNumber = true
      else return false
    }
    return hasNumber
  }),
)

function formatNumber(n: number): string {
  if (Number.isInteger(n) && Math.abs(n) < 10000) return String(n)
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

function display(v: Cell | undefined): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'number') return Number.isFinite(v) ? formatNumber(v) : '—'
  return String(v)
}
</script>

<template>
  <section v-if="columns.length" class="tv-card">
    <header class="tv-head">
      <span class="tv-title">明细数据</span>
      <span class="tv-count">
        共 {{ total }} 行
        <span v-if="truncated" class="tv-trunc">· 仅展示前 {{ visibleRows.length }} 行</span>
      </span>
    </header>

    <div class="tv-scroll thin-scroll">
      <table class="tv-table">
        <thead>
          <tr>
            <th
              v-for="(col, i) in columns"
              :key="`${col}-${i}`"
              scope="col"
              :class="{ 'is-num': numericColumns[i] }"
            >
              {{ col }}
            </th>
          </tr>
        </thead>
        <tbody v-if="visibleRows.length">
          <tr v-for="(row, ri) in visibleRows" :key="ri">
            <td
              v-for="(_col, ci) in columns"
              :key="ci"
              :class="{ 'is-num': isNumCell(row[ci]), 'is-null': row[ci] === null || row[ci] === undefined || row[ci] === '' }"
            >
              {{ display(row[ci]) }}
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="!visibleRows.length" class="tv-empty">查询没有返回数据行</p>
    </div>
  </section>
</template>

<style scoped>
.tv-card {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  overflow: hidden;
}

.tv-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 20px 12px;
  border-bottom: 1px solid var(--border);
}

.tv-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
  letter-spacing: 0.01em;
}

.tv-count {
  font-size: 12.5px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.tv-trunc {
  color: var(--faint);
}

.tv-scroll {
  max-height: 320px;
  overflow: auto;
}

.tv-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13px;
  line-height: 1.55;
}

.tv-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 9px 16px;
  background: #f8fafc;
  box-shadow: inset 0 -1px 0 var(--border);
  font-weight: 600;
  font-size: 12.5px;
  color: #475569;
  text-align: left;
  white-space: nowrap;
}

.tv-table td {
  padding: 9px 16px;
  border-bottom: 1px solid #f1f3f6;
  color: var(--text-soft);
  text-align: left;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.tv-table th:first-child,
.tv-table td:first-child {
  padding-left: 20px;
}

.tv-table th:last-child,
.tv-table td:last-child {
  padding-right: 20px;
}

.tv-table tbody tr:last-child td {
  border-bottom: none;
}

.tv-table tbody tr:hover td {
  background: #fafbfc;
}

.tv-table .is-num {
  text-align: right;
}

.tv-table td.is-null {
  color: #b6c0cd;
}

.tv-empty {
  padding: 26px 20px;
  text-align: center;
  font-size: 13px;
  color: var(--faint);
}
</style>

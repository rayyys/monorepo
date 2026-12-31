<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import type { BarSeriesOption, EChartsOption, LineSeriesOption } from 'echarts'
import type { Cell, ChartSpec, Row } from '../types'

const PALETTE = ['#0d9488', '#6366f1', '#f59e0b', '#ec4899', '#0ea5e9', '#64748b']
const FONT =
  "system-ui, -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
const TOOLTIP_STYLE = {
  confine: true,
  backgroundColor: 'rgba(15, 23, 42, 0.94)',
  borderWidth: 0,
  padding: [10, 12] as [number, number],
  textStyle: { color: '#f8fafc', fontSize: 12 },
  extraCssText: 'border-radius:10px;box-shadow:0 12px 28px -12px rgba(15,23,42,.45);',
}

const props = defineProps<{
  chart: ChartSpec | null
  columns: string[]
  rows: Row[]
}>()

type PieModel = { type: 'pie'; data: { name: string; value: number }[] }
type CartesianModel = {
  type: 'cartesian'
  chartType: 'bar' | 'line'
  categories: string[]
  series: { name: string; values: (number | null)[] }[]
}
type ChartModel = PieModel | CartesianModel

/* ------------------------------ 数据整理 ------------------------------ */

function toNumber(v: Cell | undefined): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : null
}

function textOf(v: Cell | undefined): string {
  if (v === null || v === undefined || v === '') return '—'
  return String(v)
}

function isNumericCell(v: Cell | undefined): boolean {
  if (typeof v === 'number') return Number.isFinite(v)
  if (typeof v === 'string' && v.trim() !== '') return Number.isFinite(Number(v))
  return false
}

const model = computed<ChartModel | null>(() => {
  const spec = props.chart
  if (!spec) return null
  if (spec.type !== 'bar' && spec.type !== 'line' && spec.type !== 'pie') return null

  const columns = props.columns ?? []
  const rows = props.rows ?? []
  if (!rows.length || !columns.length) return null

  // 分类轴：优先用 chart.x；对不上时退回第一列
  let xi = spec.x ? columns.indexOf(spec.x) : -1
  if (xi < 0) xi = 0

  // 数值列：优先用 chart.y 指定的字段；都对不上时退化为「除 x 外的数值列」
  const yIdx: number[] = []
  for (const name of spec.y ?? []) {
    const i = columns.indexOf(name)
    if (i >= 0 && !yIdx.includes(i)) yIdx.push(i)
  }
  if (!yIdx.length) {
    columns.forEach((_, i) => {
      if (i !== xi && rows.some((r) => isNumericCell(r[i]))) yIdx.push(i)
    })
  }
  if (!yIdx.length) return null

  const categories = rows.map((r) => textOf(r[xi]))

  if (spec.type === 'pie') {
    const idx = yIdx[0]
    const data: { name: string; value: number }[] = []
    rows.forEach((r, i) => {
      const value = toNumber(r[idx])
      if (value !== null && value > 0) data.push({ name: categories[i], value })
    })
    return data.length ? { type: 'pie', data } : null
  }

  return {
    type: 'cartesian',
    chartType: spec.type,
    categories,
    series: yIdx.map((i) => ({ name: columns[i], values: rows.map((r) => toNumber(r[i])) })),
  }
})

/** 渲染形态：chart = ECharts；number = 大数字卡；empty = 空态占位；none = 不渲染任何内容 */
const kind = computed<'chart' | 'number' | 'empty' | 'none'>(() => {
  const spec = props.chart
  if (!spec) return 'none'
  if (spec.type === 'table') return 'none'
  if (spec.type === 'number') return (props.rows?.length ?? 0) > 0 ? 'number' : 'empty'
  if (spec.type === 'bar' || spec.type === 'line' || spec.type === 'pie') {
    return model.value ? 'chart' : 'empty'
  }
  return 'none'
})

/* ------------------------------ 大数字卡 ------------------------------ */

function formatNumber(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = typeof v === 'number' ? v : Number(v)
  if (!Number.isFinite(n)) return String(v)
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

function formatValue(v: unknown): string {
  if (typeof v === 'number') return formatNumber(v)
  if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) return formatNumber(v)
  if (v === null || v === undefined || v === '') return '—'
  return String(v)
}

function formatAxis(v: number): string {
  if (!Number.isFinite(v)) return ''
  const abs = Math.abs(v)
  if (abs >= 10000) {
    const n = v / 10000
    return `${Number.isInteger(n) ? n : n.toFixed(1)}万`
  }
  return Number.isInteger(v) ? String(v) : v.toFixed(2).replace(/\.?0+$/, '')
}

const numberLabel = computed(() => props.columns?.[0] || props.chart?.y?.[0] || '结果')
const numberDisplay = computed(() => formatNumber(props.rows?.[0]?.[0]))

/* ------------------------------ ECharts 配置 ------------------------------ */

function buildCartesian(m: CartesianModel): EChartsOption {
  const multi = m.series.length > 1
  const isLine = m.chartType === 'line'
  const longest = m.categories.reduce((max, c) => Math.max(max, c.length), 0)
  const rotate = longest > 6 && m.categories.length > 3 ? 26 : 0

  const series: (BarSeriesOption | LineSeriesOption)[] = m.series.map((s, i) => {
    const color = PALETTE[i % PALETTE.length]
    if (isLine) {
      return {
        name: s.name,
        type: 'line',
        data: s.values,
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        showSymbol: m.categories.length <= 31,
        connectNulls: false,
        lineStyle: { width: 2.5, color },
        itemStyle: { color, borderColor: '#ffffff', borderWidth: 1.5 },
        areaStyle:
          !multi && i === 0
            ? {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: 'rgba(13, 148, 136, 0.22)' },
                  { offset: 1, color: 'rgba(13, 148, 136, 0)' },
                ]),
              }
            : undefined,
        emphasis: { focus: 'series' },
      }
    }
    return {
      name: s.name,
      type: 'bar',
      data: s.values,
      barMaxWidth: 34,
      barGap: '18%',
      itemStyle: { color, borderRadius: [6, 6, 0, 0] },
      emphasis: { focus: 'series' },
    }
  })

  const option: EChartsOption = {
    color: PALETTE,
    animationDuration: 480,
    animationEasing: 'cubicOut',
    textStyle: { fontFamily: FONT },
    grid: { left: 6, right: 14, top: multi ? 46 : 16, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: 'rgba(15, 23, 42, 0.94)',
      borderWidth: 0,
      padding: [10, 12],
      textStyle: { color: '#f8fafc', fontSize: 12 },
      extraCssText: 'border-radius:10px;box-shadow:0 12px 28px -12px rgba(15,23,42,.45);',
      axisPointer: isLine
        ? { type: 'line', lineStyle: { color: '#cbd5e1', width: 1, type: 'dashed' } }
        : { type: 'shadow', shadowStyle: { color: 'rgba(13, 148, 136, 0.06)' } },
      valueFormatter: (value) => formatValue(value),
    },
    xAxis: {
      type: 'category',
      data: m.categories,
      boundaryGap: !isLine,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      axisLabel: {
        color: '#64748b',
        fontSize: 12,
        interval: 0,
        hideOverlap: true,
        rotate,
        margin: 12,
        formatter: (value: string) => (value.length > 10 ? `${value.slice(0, 10)}…` : value),
      },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11, formatter: (value: number) => formatAxis(value) },
      splitLine: { lineStyle: { color: '#eef1f5', type: 'dashed' } },
    },
    series,
  }

  if (multi) {
    option.legend = {
      top: 0,
      right: 0,
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 16,
      textStyle: { color: '#475569', fontSize: 12 },
    }
  }
  return option
}

function buildPie(m: PieModel): EChartsOption {
  return {
    color: PALETTE,
    animationDuration: 480,
    animationEasing: 'cubicOut',
    textStyle: { fontFamily: FONT },
    tooltip: {
      trigger: 'item',
      ...TOOLTIP_STYLE,
      formatter: '{b}<br/>{c}（{d}%）',
    },
    series: [
      {
        type: 'pie',
        radius: ['40%', '66%'],
        center: ['50%', '52%'],
        avoidLabelOverlap: true,
        itemStyle: { borderColor: '#ffffff', borderWidth: 2, borderRadius: 6 },
        label: { color: '#475569', fontSize: 12, formatter: '{b}  {d}%' },
        labelLine: { length: 10, length2: 10, lineStyle: { color: '#cbd5e1' } },
        labelLayout: { hideOverlap: true },
        emphasis: { scale: true, scaleSize: 4, label: { fontWeight: 600, color: '#0f172a' } },
        data: m.data,
      },
    ],
  }
}

/* ------------------------------ 生命周期 ------------------------------ */

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

function disposeChart() {
  if (observer) {
    observer.disconnect()
    observer = null
  }
  if (chart) {
    chart.dispose()
    chart = null
  }
}

function render() {
  if (kind.value !== 'chart') {
    disposeChart()
    return
  }
  const node = el.value
  const m = model.value
  if (!node || !m) return

  if (!chart) {
    chart = echarts.init(node)
    observer = new ResizeObserver(() => {
      // 容器被隐藏时宽高为 0，跳过以免 ECharts 报尺寸告警
      if (chart && node.clientWidth > 0 && node.clientHeight > 0) chart.resize()
    })
    observer.observe(node)
  }
  chart.setOption(m.type === 'pie' ? buildPie(m) : buildCartesian(m), true)
  // 首次 init 时容器宽度偶发滞后一帧，补一次 resize
  chart.resize()
}

watch(
  () => [props.chart, props.columns, props.rows, kind.value] as const,
  async () => {
    await nextTick()
    render()
  },
  { deep: true },
)

onMounted(() => {
  void nextTick().then(render)
})

onBeforeUnmount(() => {
  disposeChart()
})
</script>

<template>
  <div class="cv-root">
    <!-- ECharts 容器：常驻 DOM 用 v-show 控制，避免在隐藏容器上 init -->
    <div v-show="kind === 'chart'" class="chart-card" role="img" aria-label="数据图表">
      <div ref="el" class="chart-el"></div>
    </div>

    <!-- 大数字卡 -->
    <div v-if="kind === 'number'" class="number-card">
      <div class="number-label">{{ numberLabel }}</div>
      <div class="number-value">{{ numberDisplay }}</div>
    </div>

    <!-- 空态占位 -->
    <div v-else-if="kind === 'empty'" class="empty-card">
      <span class="empty-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 19V5M4 19h16" />
          <path d="M8.5 15v-3M12 15V9.5M15.5 15v-4.5" opacity="0.55" />
        </svg>
      </span>
      <div class="empty-text">
        <p class="empty-title">暂无可视化的数据</p>
        <p class="empty-sub">查询结果为空，或结果里没有可用于绘图的数值列。</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cv-root {
  min-width: 0;
}

.chart-card {
  width: 100%;
  height: 340px;
  padding: 14px 12px 10px 8px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.chart-el {
  width: 100%;
  height: 100%;
}

.number-card {
  padding: 24px 28px 26px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.number-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
  letter-spacing: 0.01em;
}

.number-value {
  margin-top: 6px;
  font-size: 40px;
  font-weight: 650;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  word-break: break-word;
}

.empty-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 24px 24px;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.empty-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: #f1f5f9;
  color: var(--muted);
}

.empty-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-soft);
}

.empty-sub {
  margin-top: 2px;
  font-size: 13px;
  color: var(--muted);
}
</style>

/**
 * AskData 前端类型定义（对应 docs/api.md 接口契约 v1）
 */

/** GET /api/health */
export interface HealthResponse {
  status: string
  /** "mock" 表示内置演示引擎，其余为真实模型名 */
  llm: string
  db: string
  version: string
}

/** GET /api/datasets */
export interface Dataset {
  table: string
  label: string
  rows: number
  columns: string[]
}

export interface DatasetsResponse {
  datasets: Dataset[]
}

/** GET /api/samples */
export interface SamplesResponse {
  samples: string[]
}

/** 单元格：契约约定 rows 里的值可直接进 ECharts（数字 / 字符串 / null） */
export type Cell = string | number | null
export type Row = Cell[]

export type ChartType = 'bar' | 'line' | 'pie' | 'table' | 'number'

export interface ChartSpec {
  type: ChartType
  /** 分类轴字段（number / table 时为 null） */
  x: string | null
  /** 数值字段（1 个或多个） */
  y: string[]
}

/** 多轮上下文的一轮：只带 question 与（可选的）sql */
export interface HistoryTurn {
  question: string
  sql?: string
}

export interface AskRequest {
  question: string
  history?: HistoryTurn[]
}

/** SSE meta 事件 / POST /api/ask 的公共部分（已在前端做归一化） */
export interface AskMeta {
  ok: boolean
  question: string
  sql: string | null
  title: string
  chart: ChartSpec | null
  columns: string[]
  rows: Row[]
  row_count: number
  source: string
  elapsed_ms: number
  error: string | null
}

/** POST /api/ask 的成功响应 */
export interface AskResponse extends AskMeta {
  summary: string
}

/** askStream 的回调集合 */
export interface StreamHandlers {
  /** 收到 meta（或回退到 /api/ask 拿到完整结果）时触发 */
  onMeta: (meta: AskMeta) => void
  /** 结论文本增量 */
  onDelta: (text: string) => void
  /** 流正常结束 */
  onDone: () => void
  /** 失败（error 事件 / 回退也失败） */
  onError: (message: string) => void
}

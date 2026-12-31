import type {
  AskMeta,
  AskRequest,
  AskResponse,
  Cell,
  ChartSpec,
  ChartType,
  Dataset,
  DatasetsResponse,
  HealthResponse,
  HistoryTurn,
  Row,
  SamplesResponse,
  StreamHandlers,
} from './types'

const JSON_HEADERS = { 'Content-Type': 'application/json' }
const NETWORK_ERROR = '连不上本地服务，请确认后端已启动后重试。'
const GENERIC_ERROR = '这次没能查出来，换种问法试试。'

/* ------------------------------------------------------------------ */
/* 基础请求                                                            */
/* ------------------------------------------------------------------ */

async function readError(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { error?: unknown; detail?: unknown }
    if (typeof data?.error === 'string' && data.error) return data.error
    if (typeof data?.detail === 'string' && data.detail) return data.detail
  } catch {
    /* 响应体不是 JSON，用状态码兜底 */
  }
  return `请求失败（HTTP ${res.status}）`
}

async function getJSON<T>(url: string): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, { headers: { Accept: 'application/json' } })
  } catch {
    throw new Error(NETWORK_ERROR)
  }
  if (!res.ok) throw new Error(await readError(res))
  try {
    return (await res.json()) as T
  } catch {
    throw new Error('服务返回的数据格式不正确。')
  }
}

/** GET /api/health */
export function getHealth(): Promise<HealthResponse> {
  return getJSON<HealthResponse>('/api/health')
}

/** GET /api/datasets */
export async function getDatasets(): Promise<Dataset[]> {
  const data = await getJSON<DatasetsResponse>('/api/datasets')
  const list = Array.isArray(data?.datasets) ? data.datasets : []
  return list
    .filter((d): d is Dataset => !!d && typeof d.table === 'string')
    .map((d) => ({
      table: d.table,
      label: typeof d.label === 'string' && d.label ? d.label : d.table,
      rows: typeof d.rows === 'number' && Number.isFinite(d.rows) ? d.rows : 0,
      columns: Array.isArray(d.columns) ? d.columns.map((c) => String(c)) : [],
    }))
}

/** GET /api/samples */
export async function getSamples(): Promise<string[]> {
  const data = await getJSON<SamplesResponse>('/api/samples')
  const list = Array.isArray(data?.samples) ? data.samples : []
  return list.filter((s): s is string => typeof s === 'string' && s.trim().length > 0)
}

/* ------------------------------------------------------------------ */
/* 响应归一化：后端在并行开发，缺字段 / 脏数据时前端兜底               */
/* ------------------------------------------------------------------ */

const CHART_TYPES: readonly string[] = ['bar', 'line', 'pie', 'table', 'number']

function normalizeChart(raw: unknown): ChartSpec | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  if (typeof r.type !== 'string' || !CHART_TYPES.includes(r.type)) return null
  const x = typeof r.x === 'string' && r.x ? r.x : null
  const y = Array.isArray(r.y) ? r.y.filter((v): v is string => typeof v === 'string' && v.length > 0) : []
  return { type: r.type as ChartType, x, y }
}

function normalizeCell(v: unknown): Cell {
  if (v === null || v === undefined) return null
  if (typeof v === 'number') return Number.isFinite(v) ? v : null
  if (typeof v === 'string') return v
  if (typeof v === 'boolean') return v ? 1 : 0
  return String(v)
}

function normalizeRows(raw: unknown): Row[] {
  if (!Array.isArray(raw)) return []
  return raw.map((row) => {
    if (Array.isArray(row)) return row.map(normalizeCell)
    // 理论上 rows 一定是二维数组；万一后端给了对象行，降级成单列
    if (row && typeof row === 'object') return Object.values(row as Record<string, unknown>).map(normalizeCell)
    return [normalizeCell(row)]
  })
}

function normalizeMeta(raw: Record<string, unknown>): AskMeta {
  const rows = normalizeRows(raw.rows)
  const columns = Array.isArray(raw.columns) ? raw.columns.map((c) => String(c)) : []
  return {
    ok: raw.ok !== false,
    question: typeof raw.question === 'string' ? raw.question : '',
    sql: typeof raw.sql === 'string' && raw.sql.trim() ? raw.sql : null,
    title: typeof raw.title === 'string' ? raw.title : '',
    chart: normalizeChart(raw.chart),
    columns,
    rows,
    row_count:
      typeof raw.row_count === 'number' && Number.isFinite(raw.row_count) ? raw.row_count : rows.length,
    source: typeof raw.source === 'string' ? raw.source : '',
    elapsed_ms:
      typeof raw.elapsed_ms === 'number' && Number.isFinite(raw.elapsed_ms) ? raw.elapsed_ms : 0,
    error: typeof raw.error === 'string' && raw.error ? raw.error : null,
  }
}

function normalizeAnswer(raw: Record<string, unknown>): AskResponse {
  const meta = normalizeMeta(raw)
  return {
    ...meta,
    summary: typeof raw.summary === 'string' ? raw.summary : '',
  }
}

/* ------------------------------------------------------------------ */
/* 请求体：取最近 2 轮 { question, sql }（SQL 有才带）                 */
/* ------------------------------------------------------------------ */

export function buildHistory(history: HistoryTurn[], maxTurns = 2): HistoryTurn[] {
  if (!Array.isArray(history)) return []
  // 入参约定：最新的在前（与侧栏展示顺序一致）；发给后端时翻转成时间正序
  return history
    .filter((h) => h && typeof h.question === 'string' && h.question.trim().length > 0)
    .slice(0, maxTurns)
    .reverse()
    .map((h) =>
      typeof h.sql === 'string' && h.sql.trim().length > 0
        ? { question: h.question, sql: h.sql }
        : { question: h.question },
    )
}

function buildAskBody(question: string, history: HistoryTurn[]): AskRequest {
  const body: AskRequest = { question }
  const turns = buildHistory(history)
  if (turns.length > 0) body.history = turns
  return body
}

/* ------------------------------------------------------------------ */
/* POST /api/ask                                                       */
/* ------------------------------------------------------------------ */

export async function ask(question: string, history: HistoryTurn[] = []): Promise<AskResponse> {
  let res: Response
  try {
    res = await fetch('/api/ask', {
      method: 'POST',
      headers: { ...JSON_HEADERS, Accept: 'application/json' },
      body: JSON.stringify(buildAskBody(question, history)),
    })
  } catch {
    throw new Error(NETWORK_ERROR)
  }
  if (!res.ok) throw new Error(await readError(res))
  let raw: unknown
  try {
    raw = await res.json()
  } catch {
    throw new Error('服务返回的数据格式不正确。')
  }
  if (!raw || typeof raw !== 'object') throw new Error('服务返回的数据格式不正确。')
  return normalizeAnswer(raw as Record<string, unknown>)
}

/* ------------------------------------------------------------------ */
/* POST /api/ask/stream（SSE）+ 自动回退 POST /api/ask                 */
/* ------------------------------------------------------------------ */

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === 'AbortError') ||
    (typeof err === 'object' && err !== null && (err as { name?: string }).name === 'AbortError')
  )
}

/** 解析一个 SSE 事件块（不含结尾空行）；返回 false 表示事件流应当终止 */
function parseEventBlock(
  block: string,
  onEvent: (event: string, data: Record<string, unknown>) => boolean,
): boolean {
  let event = 'message'
  const dataLines: string[] = []

  for (const rawLine of block.split('\n')) {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine
    if (!line || line.startsWith(':')) continue // 空行 / 注释（心跳）
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1) // 规范：冒号后最多去掉一个空格
    if (field === 'event') event = value.trim() || 'message'
    else if (field === 'data') dataLines.push(value)
  }

  // 只有 event 没有 data 的块：忽略
  if (dataLines.length === 0) {
    if (event === 'meta' || event === 'delta' || event === 'done' || event === 'error') {
      throw new Error(`SSE ${event} 事件缺少 data`)
    }
    return true
  }

  let data: Record<string, unknown>
  try {
    const parsed: unknown = JSON.parse(dataLines.join('\n'))
    data = parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {}
  } catch {
    // meta 解析失败视为整条流不可用（触发回退）；其它事件的数据坏了就跳过
    if (event === 'meta') throw new Error('SSE meta 数据解析失败')
    return true
  }

  return onEvent(event, data)
}

/**
 * 流式提问。
 * - 正常：POST /api/ask/stream，按 SSE 事件回调 onMeta / onDelta / onDone。
 * - SSE 失败（网络错误、非 2xx、流提前结束、meta 解析失败）时自动回退 POST /api/ask，
 *   拿到完整结果后回调 onMeta、一次性 onDelta(summary)、onDone。
 * - 后端通过 event: error 或 ok=false 明确告知失败时，直接 onError，不再回退。
 * - 传入的 signal 被 abort 时静默返回，不触发任何回调。
 */
export async function askStream(
  question: string,
  history: HistoryTurn[],
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const body = JSON.stringify(buildAskBody(question, history))

  let committed = false // 已收到 meta（或 error），不再需要“从头回退”
  let finished = false // 已回调 onDone / onError
  let received = '' // 已通过 onDelta 吐出的结论文本

  const isAborted = () => signal?.aborted === true

  const emitMeta = (meta: AskMeta) => {
    committed = true
    received = ''
    handlers.onMeta(meta)
  }
  const emitDelta = (text: string) => {
    if (finished || !text) return
    received += text
    handlers.onDelta(text)
  }
  const emitError = (message: string) => {
    if (finished) return
    finished = true
    handlers.onError(message || GENERIC_ERROR)
  }
  const emitDone = () => {
    if (finished) return
    finished = true
    handlers.onDone()
  }

  /** 回退：调用非流式接口拿完整结果，再按回调协议补齐 */
  const fallbackToAsk = async (): Promise<void> => {
    if (finished || isAborted()) return
    let answer: AskResponse
    try {
      answer = await ask(question, history)
    } catch (err) {
      if (isAborted() || finished) return
      const msg = err instanceof Error && err.message ? err.message : NETWORK_ERROR
      emitError(msg)
      return
    }
    if (isAborted() || finished) return

    if (!answer.ok) {
      if (committed) {
        // 之前已经发过 meta（且流断在结论中途），直接报错即可
        emitError(answer.error || GENERIC_ERROR)
      } else {
        emitMeta(answer)
        emitError(answer.error || GENERIC_ERROR)
      }
      return
    }

    if (committed) {
      // 已经发过 meta：结论若以已收到的文本开头，只补差量；否则重发 meta 重置后再整段输出
      if (answer.summary.startsWith(received)) {
        emitDelta(answer.summary.slice(received.length))
      } else {
        emitMeta(answer)
        emitDelta(answer.summary)
      }
      emitDone()
      return
    }

    // 完全回退：onMeta → 一次性 onDelta(summary) → onDone
    emitMeta(answer)
    emitDelta(answer.summary)
    emitDone()
  }

  try {
    const res = await fetch('/api/ask/stream', {
      method: 'POST',
      headers: { ...JSON_HEADERS, Accept: 'text/event-stream' },
      body,
      signal,
    })
    if (!res.ok) throw new Error(`SSE HTTP ${res.status}`)
    if (!res.body) throw new Error('SSE 响应没有 body')

    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''
    let terminated = false // 收到 done / error 事件

    const handleEvent = (event: string, data: Record<string, unknown>): boolean => {
      if (event === 'meta') {
        const meta = normalizeMeta(data)
        emitMeta(meta)
        if (!meta.ok) {
          emitError(meta.error || GENERIC_ERROR)
          return false
        }
        return true
      }
      if (event === 'delta') {
        if (typeof data.text === 'string') emitDelta(data.text)
        return true
      }
      if (event === 'done') {
        if (data.ok === false) {
          emitError(typeof data.error === 'string' && data.error ? data.error : GENERIC_ERROR)
        } else {
          emitDone()
        }
        return false
      }
      if (event === 'error') {
        emitError(typeof data.error === 'string' && data.error ? data.error : GENERIC_ERROR)
        return false
      }
      return true // 未知事件（如 ping）：忽略
    }

    const consume = (block: string): boolean => parseEventBlock(block, handleEvent)

    try {
      while (!terminated) {
        const { value, done } = await reader.read()
        if (done) break
        // stream: true —— 多字节 UTF-8 字符被拆到两个 chunk 时也能正确解码
        buffer += decoder.decode(value, { stream: true })
        buffer = buffer.replace(/\r\n/g, '\n')

        let sep = buffer.indexOf('\n\n')
        while (sep !== -1) {
          const block = buffer.slice(0, sep)
          buffer = buffer.slice(sep + 2)
          sep = buffer.indexOf('\n\n')
          if (!block.trim()) continue
          if (!consume(block)) {
            terminated = true
            break
          }
        }
      }

      if (!terminated) {
        // 流关闭：flush 解码器，并把没有以空行结尾的最后一个事件也处理掉
        buffer += decoder.decode()
        buffer = buffer.replace(/\r\n/g, '\n')
        for (const block of buffer.split('\n\n')) {
          if (!block.trim()) continue
          if (!consume(block)) {
            terminated = true
            break
          }
        }
      }
    } finally {
      // 提前终止（done / error）时主动释放连接；正常读完时 cancel 是无害的
      try {
        await reader.cancel()
      } catch {
        /* 已关闭则忽略 */
      }
    }

    if (finished || isAborted()) return

    // 情况 A：流在 meta 之后、done 之前断掉 —— 用非流式接口补全结论
    // 情况 B：流从头到尾没给出可用事件（提前结束 / 只有注释心跳）—— 整体回退
    await fallbackToAsk()
  } catch (err) {
    if (isAborted() || isAbortError(err)) return
    if (finished) return
    // 网络异常、非 2xx、body 读取失败、meta 解析失败等：一律回退到 POST /api/ask
    await fallbackToAsk()
  }
}

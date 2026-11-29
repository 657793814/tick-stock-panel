/**
 * 研究数据只读查询页: 研报 / 涨停池 / 事件驱动 / 宏观日历。
 * 端点与口径参考 a-stock-data, 实现为本仓库独立服务; 不参与行情能力路由。
 *
 * 展示约定:
 * - 列名一律走 lib/field-labels 的语义词典 (见 ./columns.ts), 不直接把上游
 *   `peTTM` / `ltsz` 这类键名打给用户看;
 * - 交易日一律用日历选日并回填 YYYYMMDD, 与东财 push2ex / datacenter 入参同格式,
 *   避免手输 `2026-11-27` 或少一位数字时静默查空。
 */
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, CalendarClock, ExternalLink, FileText, Flame, Inbox,
  Loader2, RefreshCw, Search,
} from 'lucide-react'

import { api } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { PageHeader } from '@/components/PageHeader'
import { DateField } from '@/components/DateField'
import { EmptyState } from '@/components/EmptyState'
import { alignOf, formatFieldValue, type FieldSpec } from '@/lib/field-labels'
import { priceColorClass } from '@/lib/format'
import { cn } from '@/lib/cn'

import { resolveResearchColumns, type ResearchKind } from './columns'

type Kind = ResearchKind
type Params = Record<string, string | number | undefined>

const TABS: { id: Kind; label: string; hint: string; icon: typeof FileText }[] = [
  { id: 'reports', label: '研报', hint: '东财研报列表，含评级、评级变动与三年 EPS 预测', icon: FileText },
  { id: 'limit_pool', label: '涨停池', hint: '东财涨停 / 炸板 / 跌停 / 昨涨停四池，按交易日取当日全量', icon: Flame },
  { id: 'events', label: '事件驱动', hint: '业绩预告 / 机构调研 / 增减持 / 质押 / 新股申购', icon: Activity },
  { id: 'macro_calendar', label: '宏观日历', hint: '公布值 / 预期 / 前值，按重要度筛选（单次最多 92 天）', icon: CalendarClock },
]

/** 数据源英文标识 → 中文名 (界面不直接暴露上游代号) */
const SOURCE_LABELS: Record<string, string> = {
  eastmoney: '东方财富',
  wallstreetcn: '华尔街见闻',
}

const POOLS = [
  { value: 'zt', label: '涨停' },
  { value: 'zb', label: '炸板' },
  { value: 'dt', label: '跌停' },
  { value: 'yzt', label: '昨涨停' },
]

const EVENTS = [
  { value: 'forecast', label: '业绩预告' },
  { value: 'survey', label: '机构调研' },
  { value: 'holder_trades', label: '股东增减持' },
  { value: 'pledge', label: '股权质押' },
  { value: 'ipo', label: '新股申购' },
]

/** 东八区今天, YYYYMMDD */
function todayCode(): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date())
  return parts.replace(/-/g, '')
}

/** 最近一个工作日 (不含节假日, 非交易日查询会返回空而不是报错)
 *
 * 收盘前 (15:10 之前) 当日的涨停池还没定稿, 默认退到上一个工作日,
 * 避免用户点开页面就看到「今天 0 家涨停」这种误导性的空结果。
 */
function latestTradingDay(): string {
  const today = todayCode()
  const day = new Date(`${today.slice(0, 4)}-${today.slice(4, 6)}-${today.slice(6, 8)}T12:00:00+08:00`)
  const beijingHour = Number(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Shanghai', hour: '2-digit', hour12: false,
  }).format(new Date()))
  const beforeClose = beijingHour < 15
  if (beforeClose) day.setDate(day.getDate() - 1)
  while (day.getDay() === 0 || day.getDay() === 6) day.setDate(day.getDate() - 1)
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(day)
  return parts.replace(/-/g, '')
}

function shiftDay(code: string, delta: number): string {
  if (code.length !== 8) return ''
  const day = new Date(`${code.slice(0, 4)}-${code.slice(4, 6)}-${code.slice(6, 8)}T12:00:00+08:00`)
  day.setDate(day.getDate() + delta)
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(day)
  return parts.replace(/-/g, '')
}

/** YYYYMMDD → YYYY-MM-DD (事件 / 宏观日历接口要求 ISO 日期) */
function dashOf(code: string): string {
  if (code.length !== 8) return ''
  return `${code.slice(0, 4)}-${code.slice(4, 6)}-${code.slice(6, 8)}`
}

function buildParams(kind: Kind, form: Params): Params {
  if (kind === 'reports') {
    return { symbol: String(form.symbol || '').trim(), page: Number(form.page || 1), size: Number(form.size || 50) }
  }
  if (kind === 'limit_pool') {
    return { pool: String(form.pool || 'zt'), date: String(form.date || '') }
  }
  if (kind === 'events') {
    return {
      event: String(form.event || 'forecast'),
      symbol: String(form.symbol || '').trim() || undefined,
      start: dashOf(String(form.start || '')),
      end: dashOf(String(form.end || '')),
    }
  }
  return {
    start: dashOf(String(form.start || '')),
    end: dashOf(String(form.end || '')),
    country: String(form.country || '').trim() || undefined,
    min_importance: Number(form.min_importance || 0),
  }
}

const inputCls =
  'h-8 min-w-[150px] rounded-input border border-border bg-elevated px-2 text-xs text-foreground outline-none transition-colors focus:border-accent'

function TextField({ label, value, onChange, placeholder, type = 'text', width }: {
  label: string
  value: string | number | undefined
  onChange: (value: string) => void
  placeholder?: string
  type?: string
  width?: string
}) {
  return (
    <label className="flex flex-col gap-1 text-[11px] text-muted">
      <span>{label}</span>
      <input
        className={cn(inputCls, width)}
        type={type}
        value={value ?? ''}
        placeholder={placeholder}
        onChange={event => onChange(event.target.value)}
      />
    </label>
  )
}

function SelectField({ label, value, onChange, options }: {
  label: string
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <label className="flex flex-col gap-1 text-[11px] text-muted">
      <span>{label}</span>
      <select className={inputCls} value={value} onChange={event => onChange(event.target.value)}>
        {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
  )
}

const IMPORTANCE_STARS = 4

function ImportanceCell({ value }: { value: unknown }) {
  const level = Number(value)
  if (!Number.isFinite(level)) return <span className="text-muted">—</span>
  const filled = Math.max(0, Math.min(IMPORTANCE_STARS, Math.round(level)))
  return (
    <span className="inline-flex items-center gap-0.5" title={`重要度 ${level} / ${IMPORTANCE_STARS}`}>
      {Array.from({ length: IMPORTANCE_STARS }, (_, index) => (
        <span
          key={index}
          className={index < filled ? 'text-warning' : 'text-muted/30'}
        >★</span>
      ))}
    </span>
  )
}

function Cell({ row, column }: { row: Record<string, unknown>; column: FieldSpec }) {
  const value = row[column.key]

  if (column.key === 'pdf_url') {
    const href = typeof value === 'string' ? value : ''
    if (!/^https?:\/\//i.test(href)) return <span className="text-muted">—</span>
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 text-accent transition-colors hover:underline"
        title="打开研报 PDF"
      >
        <ExternalLink className="h-3 w-3" />原文
      </a>
    )
  }

  if (column.key === 'importance') return <ImportanceCell value={value} />

  if (value == null || value === '') return <span className="text-muted">—</span>

  // 长文本 (研报标题 / 涨停统计) 交给 CSS 截断, 悬停看全文, 不在字符串里砍字
  if (column.unit === 'text' && (column.key === 'title' || column.key === 'zt_stat')) {
    const text = String(value)
    return <span className="block max-w-[320px] truncate" title={text}>{text}</span>
  }

  const numeric = typeof value === 'number' ? value : Number(value)
  return (
    <span className={cn(column.colored && Number.isFinite(numeric) ? priceColorClass(numeric) : undefined)}>
      {formatFieldValue(value, column)}
    </span>
  )
}

function ResultTable({ rows, kind, event }: {
  rows: Record<string, unknown>[]
  kind: Kind
  event?: string
}) {
  const columns = useMemo(() => resolveResearchColumns(rows, kind, event), [rows, kind, event])

  if (!rows.length) {
    return (
      <EmptyState
        icon={Inbox}
        title="没有匹配的数据"
        hint={kind === 'limit_pool'
          ? '该交易日没有对应池子的记录：非交易日或当日无此类个股时会返回空。'
          : '换个条件再试，例如放宽日期区间或取消代码过滤。'}
      />
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-collapse text-left text-[11px]">
        <thead className="sticky top-0 z-10 bg-elevated/85 text-muted backdrop-blur">
          <tr>
            {columns.map(column => (
              <th
                key={column.key}
                title={column.hint}
                className={cn(
                  'whitespace-nowrap border-b border-border px-2.5 py-2 font-medium',
                  alignOf(column) === 'right' && 'text-right',
                )}
              >
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 200).map((row, index) => (
            <tr
              key={index}
              className="border-b border-border/50 text-secondary transition-colors last:border-0 hover:bg-elevated/40"
            >
              {columns.map(column => (
                <td
                  key={column.key}
                  className={cn(
                    'whitespace-nowrap px-2.5 py-1.5 tabular-nums',
                    alignOf(column) === 'right' && 'text-right',
                  )}
                >
                  <Cell row={row} column={column} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AStockResearchPage() {
  const [kind, setKind] = useState<Kind>('reports')
  const [form, setForm] = useState<Params>(() => {
    const today = todayCode()
    const tradeDay = latestTradingDay()
    return {
      symbol: '', page: 1, size: 50, pool: 'zt', date: tradeDay,
      event: 'forecast', start: shiftDay(today, -6), end: today,
      country: '', min_importance: 1,
    }
  })
  const [submitted, setSubmitted] = useState<Params | null>(null)

  const update = (key: string) => (value: string) => setForm(prev => ({ ...prev, [key]: value }))
  const active = TABS.find(tab => tab.id === kind) ?? TABS[0]
  const symbolRequired = kind === 'reports'
  const canSubmit = !symbolRequired || String(form.symbol || '').trim().length > 0

  const query = useQuery({
    queryKey: QK.astockResearchQuery({ kind, ...(submitted ?? {}) }),
    queryFn: () => api.astockResearchQuery({ kind, ...(submitted ?? {}) }),
    enabled: submitted !== null,
    placeholderData: prev => prev,
    retry: false,
  })

  const rows = query.data?.rows ?? []

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="研究数据"
        subtitle="研报 · 涨停池 · 事件驱动 · 宏观日历：只读查询，东财与华尔街见闻公开端点"
        titleExtra={(
          <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] text-secondary">只读</span>
        )}
      />

      <div className="flex flex-wrap items-center gap-1 border-b border-border px-4 py-2">
        {TABS.map(tab => {
          const Icon = tab.icon
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => { setKind(tab.id); setSubmitted(null) }}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-btn px-3 py-1.5 text-xs transition-colors',
                kind === tab.id
                  ? 'bg-accent/10 text-accent'
                  : 'text-muted hover:bg-elevated hover:text-foreground',
              )}
            >
              <Icon className="h-3.5 w-3.5" />{tab.label}
            </button>
          )
        })}
        <span className="ml-2 hidden truncate text-[11px] text-muted lg:block">{active.hint}</span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className="mx-auto flex min-h-full max-w-6xl flex-col gap-4">
          <form
            className="rounded-card border border-border bg-surface p-3.5"
            onSubmit={event => {
              event.preventDefault()
              if (canSubmit) setSubmitted(buildParams(kind, form))
            }}
          >
            <div className="flex flex-wrap items-end gap-3">
              {kind === 'reports' && (
                <>
                  <TextField
                    label="股票代码（必填）"
                    value={form.symbol}
                    onChange={update('symbol')}
                    placeholder="600519 或 600519.SH"
                  />
                  <TextField label="页码" type="number" width="min-w-[90px]" value={form.page} onChange={update('page')} />
                  <TextField
                    label="每页条数（1~100）"
                    type="number"
                    width="min-w-[120px]"
                    value={form.size}
                    onChange={update('size')}
                  />
                </>
              )}

              {kind === 'limit_pool' && (
                <>
                  <DateField label="交易日" value={String(form.date || '')} onChange={update('date')} />
                  <SelectField label="池类型" value={String(form.pool)} onChange={update('pool')} options={POOLS} />
                  <span className="pb-2 text-[11px] text-muted">非交易日会返回空列表，不会报错。</span>
                </>
              )}

              {kind === 'events' && (
                <>
                  <SelectField label="事件类型" value={String(form.event)} onChange={update('event')} options={EVENTS} />
                  <TextField
                    label="股票代码（可选）"
                    value={form.symbol}
                    onChange={update('symbol')}
                    placeholder="不填=全市场"
                  />
                  <DateField label="开始日期（可选）" value={String(form.start || '')} onChange={update('start')} />
                  <DateField label="结束日期（可选）" value={String(form.end || '')} onChange={update('end')} />
                </>
              )}

              {kind === 'macro_calendar' && (
                <>
                  <DateField label="开始日期" value={String(form.start || '')} onChange={update('start')} />
                  <DateField label="结束日期" value={String(form.end || '')} onChange={update('end')} />
                  <TextField
                    label="国家/地区（可选）"
                    value={form.country}
                    onChange={update('country')}
                    placeholder="如 中国"
                  />
                  <TextField
                    label="最低重要度 0~4"
                    type="number"
                    width="min-w-[110px]"
                    value={form.min_importance}
                    onChange={update('min_importance')}
                  />
                </>
              )}

              <div className="ml-auto flex items-center gap-2">
                <button
                  type="submit"
                  disabled={!canSubmit}
                  className="inline-flex h-8 items-center gap-1.5 rounded-btn bg-accent px-3 text-xs font-medium text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Search className="h-3.5 w-3.5" />查询
                </button>
                <button
                  type="button"
                  disabled={submitted === null || query.isFetching}
                  onClick={() => void query.refetch()}
                  title="用当前条件重新请求（绕过前端缓存）"
                  className="inline-flex h-8 items-center gap-1.5 rounded-btn border border-border px-2.5 text-xs text-secondary transition-colors hover:bg-elevated hover:text-foreground disabled:opacity-40"
                >
                  <RefreshCw className={cn('h-3.5 w-3.5', query.isFetching && 'animate-spin')} />刷新
                </button>
              </div>
            </div>
          </form>

          <section className="rounded-card border border-border bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3.5 py-2">
              <div className="flex items-center gap-2 text-[11px] text-muted">
                <span className="text-xs font-medium text-foreground">{active.label}结果</span>
                {query.data && (
                  <>
                    <span className="rounded-full bg-elevated px-2 py-0.5">{rows.length} 条</span>
                    <span className="rounded-full bg-elevated px-2 py-0.5">来源 {SOURCE_LABELS[query.data.source] ?? query.data.source}</span>
                    <span className="hidden sm:inline">抓取 {query.data.fetched_at.slice(0, 19).replace('T', ' ')}</span>
                  </>
                )}
              </div>
              {rows.length > 200 && (
                <span className="text-[11px] text-muted">仅展示前 200 条，共 {rows.length} 条</span>
              )}
            </div>

            {query.isFetching && (
              <p className="flex items-center gap-2 border-b border-border px-3.5 py-2 text-xs text-muted">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />正在请求上游数据…
              </p>
            )}

            {query.isError && (
              <div className="flex items-start gap-2 px-3.5 py-6 text-xs text-danger">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <div className="space-y-1">
                  <p>查询失败：{String(query.error?.message || query.error)}</p>
                  <p className="text-muted">
                    上游限流或网络异常时请稍后重试；若参数明显不合法（如代码位数不对）请先修正条件。
                  </p>
                </div>
              </div>
            )}

            {!query.isError && query.data && (
              <ResultTable rows={rows} kind={kind} event={String(submitted?.event || form.event)} />
            )}

            {submitted === null && !query.isFetching && (
              <div className="min-h-[420px]">
                <EmptyState
                  icon={Search}
                  title="填写条件后点击查询"
                  hint={symbolRequired ? '研报查询需要先填股票代码。' : '日期已按最近交易日/近一周预填，直接查询即可。'}
                />
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}

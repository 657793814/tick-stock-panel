/**
 * 参考数据页: 申万行业变迁 / 估值历史 / ST 名单 / 上市退市状态。
 *
 * 这些表落在 data/financials/{table}/part.parquet, 由 backtest/fundamentals 的
 * 点时机制注册为因子组 (T 日数据 T+1 生效), 页面只负责同步与查询, 不参与行情路由。
 *
 * 展示约定: 列名走 lib/field-labels 语义词典 (见 ./columns.ts); 日期字段用日历
 * 选日并回填 YYYYMMDD, 请求再转成后端要求的 ISO 日期。
 */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, CalendarRange, Database, Loader2, RefreshCw, Search, Table2,
} from 'lucide-react'

import { api } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { PageHeader } from '@/components/PageHeader'
import { DateField } from '@/components/DateField'
import { EmptyState } from '@/components/EmptyState'
import { alignOf, formatFieldValue } from '@/lib/field-labels'
import { cn } from '@/lib/cn'

import { resolveReferenceColumns } from './columns'

const TABLE_ORDER = ['valuation_metrics', 'sw_industry_metrics', 'st_metrics', 'lifecycle_metrics']

const SYNC_LABEL: Record<string, string> = {
  valuation_metrics: '同步估值（逐标的，较慢）',
  sw_industry_metrics: '同步申万分类',
  st_metrics: '同步当日 ST 名单',
  lifecycle_metrics: '同步上市退市（逐标的）',
}

const TABLE_FALLBACK: Record<string, { label: string; hint: string }> = {
  valuation_metrics: { label: '估值历史', hint: 'baostock 日频估值 (沪深, 不支持北交所)' },
  sw_industry_metrics: { label: '申万行业变迁', hint: '申万研究公开 XLS (仅行业代码)' },
  st_metrics: { label: 'ST 名单', hint: '东财风险警示板 + 北交所全表名称筛' },
  lifecycle_metrics: { label: '上市退市状态', hint: 'baostock 标的基本信息 (上市日/退市日)' },
}

const inputCls =
  'h-8 min-w-[140px] rounded-input border border-border bg-elevated px-2 text-xs text-foreground outline-none transition-colors focus:border-accent'

/** YYYYMMDD → ISO; 空串返回 undefined (接口按「取最新/今天」处理) */
function isoOf(code: string): string | undefined {
  if (code.length !== 8) return undefined
  return `${code.slice(0, 4)}-${code.slice(4, 6)}-${code.slice(6, 8)}`
}

function TextField({ label, value, onChange, placeholder, type = 'text', width }: {
  label: string
  value: string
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
        value={value}
        placeholder={placeholder}
        onChange={event => onChange(event.target.value)}
      />
    </label>
  )
}

const primaryBtn =
  'inline-flex h-8 items-center gap-1.5 rounded-btn bg-accent px-3 text-xs font-medium text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40'

function RowsTable({ rows, table }: { rows: Record<string, unknown>[]; table: string }) {
  if (!rows.length) return <EmptyState title="暂无数据" hint="先点上方「同步」拉取，或换一个日期再查。" />
  const columns = resolveReferenceColumns(rows, table)
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-left text-[11px]">
        <thead className="sticky top-0 z-10 bg-elevated/85 text-muted backdrop-blur">
          <tr>
            {columns.map(column => (
              <th
                key={column.key}
                title={column.hint}
                className={cn(
                  'whitespace-nowrap border-b border-border px-3 py-2 font-medium',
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
                    'whitespace-nowrap px-3 py-1.5 tabular-nums',
                    alignOf(column) === 'right' && 'text-right',
                  )}
                >
                  {formatFieldValue(row[column.key], column)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ResultCard({ title, icon: Icon, children }: {
  title: string
  icon: typeof Search
  children: React.ReactNode
}) {
  return (
    <section className="rounded-card border border-border bg-surface p-3.5">
      <p className="mb-3 flex items-center gap-1.5 text-xs font-medium text-foreground">
        <Icon className="h-3.5 w-3.5 text-accent" />{title}
      </p>
      {children}
    </section>
  )
}

export function ReferenceDataPage() {
  const queryClient = useQueryClient()
  const [limit, setLimit] = useState('')
  const [days, setDays] = useState('365')

  const [swSymbol, setSwSymbol] = useState('')
  const [swDate, setSwDate] = useState('')
  const [swQuery, setSwQuery] = useState<{ symbol: string; date: string } | null>(null)

  const [lifeSymbol, setLifeSymbol] = useState('')
  const [lifeQuery, setLifeQuery] = useState<string | null>(null)

  const [stDate, setStDate] = useState('')
  const [stQuery, setStQuery] = useState<string | null>(null)

  const [previewTable, setPreviewTable] = useState(TABLE_ORDER[0])

  const status = useQuery({
    queryKey: QK.referenceStatus,
    queryFn: api.referenceStatus,
    refetchInterval: query => (query.state.data?.syncing ? 3000 : false),
  })

  const sync = useMutation({
    mutationFn: (table: string) => {
      const body: Record<string, unknown> = {}
      if (limit.trim()) body.limit = Number(limit)
      if (table === 'valuation_metrics' && days.trim()) body.days = Number(days)
      return api.referenceSync(table, body)
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: QK.referenceStatus })
    },
  })

  const sw = useQuery({
    queryKey: QK.referenceSw(swQuery?.symbol ?? '', swQuery?.date ?? ''),
    queryFn: () => api.referenceSw(swQuery!.symbol, swQuery!.date || undefined),
    enabled: swQuery !== null,
    retry: false,
  })

  const life = useQuery({
    queryKey: QK.referenceLifecycle(lifeQuery ?? ''),
    queryFn: () => api.referenceLifecycle(lifeQuery!),
    enabled: lifeQuery !== null,
    retry: false,
  })

  const st = useQuery({
    queryKey: QK.referenceSt(stQuery ?? ''),
    queryFn: () => api.referenceSt(stQuery || undefined),
    enabled: stQuery !== null,
  })

  const preview = useQuery({
    queryKey: QK.referenceData(previewTable, { limit: 200 }),
    queryFn: () => api.referenceData(previewTable, { limit: 200 }),
  })

  const tables = status.data?.tables ?? {}
  const syncing = Boolean(status.data?.syncing)
  const syncError = status.data?.sync.error

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="参考数据"
        subtitle="申万行业变迁、估值历史、ST 名单与上市退市状态；落盘后进入因子库（T 日数据 T+1 生效）"
        titleExtra={(
          <span
            className={cn(
              'rounded-full px-2 py-0.5 text-[10px]',
              syncing ? 'bg-warning/10 text-warning' : 'bg-elevated text-secondary',
            )}
          >
            {syncing ? `同步中 · ${status.data?.sync.table ?? ''}` : '空闲'}
          </span>
        )}
      />

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className="mx-auto flex max-w-6xl flex-col gap-4">
          <section className="flex flex-wrap items-end gap-3 rounded-card border border-border bg-surface p-3.5">
            <TextField
              label="标的数上限（空=全市场）"
              value={limit}
              onChange={setLimit}
              placeholder="如 200"
              type="number"
            />
            <TextField
              label="估值回补天数（≤3650）"
              value={days}
              onChange={setDays}
              placeholder="365"
              type="number"
            />
            <p className="max-w-md pb-1.5 text-[11px] leading-relaxed text-muted">
              全市场估值 / 生命周期为逐标的串行请求，首次回补较慢；建议先用小批量（如 200）验证上游可用。
            </p>
          </section>

          <section className="grid gap-3 sm:grid-cols-2">
            {TABLE_ORDER.map(table => {
              const info = tables[table] ?? {
                label: TABLE_FALLBACK[table].label,
                hint: TABLE_FALLBACK[table].hint,
                rows: 0, symbols: 0, start: null, end: null,
              }
              const busy = syncing && status.data?.sync.table === table
              return (
                <div
                  key={table}
                  className={cn(
                    'rounded-card border bg-surface p-3.5 transition-colors',
                    busy ? 'border-warning/50' : 'border-border',
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                        <Database className="h-3.5 w-3.5 text-accent" />{info.label}
                      </p>
                      <p className="mt-1 text-[11px] text-muted">{info.hint}</p>
                    </div>
                    <button
                      type="button"
                      disabled={syncing}
                      onClick={() => sync.mutate(table)}
                      className="inline-flex h-7 shrink-0 items-center gap-1 rounded-btn border border-border px-2 text-[11px] text-muted transition-colors hover:bg-elevated hover:text-foreground disabled:opacity-40"
                      title={SYNC_LABEL[table]}
                    >
                      {busy
                        ? <Loader2 className="h-3 w-3 animate-spin" />
                        : <RefreshCw className="h-3 w-3" />}
                      同步
                    </button>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                    <span className="rounded-full bg-elevated px-2 py-0.5">{info.rows} 行</span>
                    <span className="rounded-full bg-elevated px-2 py-0.5">{info.symbols} 标的</span>
                    <span className="inline-flex items-center gap-1">
                      <CalendarRange className="h-3 w-3" />{info.start ?? '—'} ~ {info.end ?? '—'}
                    </span>
                  </div>
                </div>
              )
            })}
          </section>

          {(sync.isError || syncError) && (
            <p className="flex items-start gap-2 rounded-card border border-danger/40 bg-danger/5 px-3.5 py-2 text-xs text-danger">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>同步失败：{syncError || String(sync.error)}</span>
            </p>
          )}
          {sync.isSuccess && !syncing && (
            <p className="text-[11px] text-muted">同步任务已提交，完成后状态卡会自动刷新。</p>
          )}

          <section className="grid gap-3 lg:grid-cols-2">
            <ResultCard title="申万行业 as-of 查询" icon={Search}>
              <div className="mb-3 flex flex-wrap items-end gap-2">
                <TextField label="股票代码" value={swSymbol} onChange={setSwSymbol} placeholder="000001.SZ" />
                <DateField label="日期（空=今天）" value={swDate} onChange={setSwDate} />
                <button
                  type="button"
                  disabled={!swSymbol.trim()}
                  onClick={() => setSwQuery({ symbol: swSymbol.trim(), date: isoOf(swDate) ?? '' })}
                  className={primaryBtn}
                >
                  <Search className="h-3.5 w-3.5" />查询
                </button>
              </div>
              {sw.isFetching && <p className="text-xs text-muted">加载中…</p>}
              {sw.isError && <p className="text-xs text-danger">未找到该标的在该日期的申万归属</p>}
              {sw.data && (
                <p className="text-xs leading-6 text-foreground">
                  {sw.data.symbol} · {sw.data.as_of} · 一级 {sw.data.l1_code ?? '—'} / 二级 {sw.data.l2_code ?? '—'}
                  <span className="text-muted">（行业 {sw.data.industry_code ?? '—'}，自 {sw.data.since ?? '—'} 起）</span>
                </p>
              )}
            </ResultCard>

            <ResultCard title="上市 / 退市状态" icon={CalendarRange}>
              <div className="mb-3 flex flex-wrap items-end gap-2">
                <TextField label="股票代码" value={lifeSymbol} onChange={setLifeSymbol} placeholder="600519.SH" />
                <button
                  type="button"
                  disabled={!lifeSymbol.trim()}
                  onClick={() => setLifeQuery(lifeSymbol.trim())}
                  className={primaryBtn}
                >
                  <Search className="h-3.5 w-3.5" />查询
                </button>
              </div>
              {life.isFetching && <p className="text-xs text-muted">加载中…</p>}
              {life.isError && <p className="text-xs text-danger">未找到该标的的上市退市记录</p>}
              {life.data && (
                <p className="text-xs leading-6 text-foreground">
                  {life.data.symbol} · 上市 {life.data.ipo_date ?? '—'} · 退市 {life.data.out_date ?? '—'}
                  <span className={life.data.listed ? 'text-bull' : 'text-muted'}>
                    {' '}· {life.data.listed ? '在市' : '已退市'}
                  </span>
                </p>
              )}
            </ResultCard>
          </section>

          <section className="rounded-card border border-border bg-surface">
            <div className="flex flex-wrap items-end justify-between gap-2 border-b border-border px-3.5 py-2.5">
              <div className="flex items-center gap-2 text-xs font-medium text-foreground">
                <Table2 className="h-3.5 w-3.5 text-accent" />数据预览
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <DateField label="ST 名单日期（空=最新）" value={stDate} onChange={setStDate} />
                <button
                  type="button"
                  onClick={() => {
                    setPreviewTable('st_metrics')
                    setStQuery(isoOf(stDate) ?? '')
                  }}
                  className={primaryBtn}
                >
                  <Search className="h-3.5 w-3.5" />查询 ST
                </button>
              </div>
            </div>

            <div className="flex flex-wrap gap-1 border-b border-border px-3 py-2">
              {TABLE_ORDER.map(table => (
                <button
                  key={table}
                  type="button"
                  onClick={() => setPreviewTable(table)}
                  className={cn(
                    'rounded-btn px-2.5 py-1 text-[11px] transition-colors',
                    previewTable === table
                      ? 'bg-accent/10 text-accent'
                      : 'text-muted hover:bg-elevated hover:text-foreground',
                  )}
                >
                  {tables[table]?.label ?? TABLE_FALLBACK[table].label}
                </button>
              ))}
              <span className="ml-auto self-center text-[11px] text-muted">最近 200 行</span>
            </div>

            <div className="p-1">
              {stQuery !== null && previewTable === 'st_metrics' ? (
                <>
                  {st.isFetching && <p className="px-3 py-2 text-xs text-muted">加载中…</p>}
                  {st.isError && <p className="px-3 py-2 text-xs text-danger">查询失败：{String(st.error)}</p>}
                  {st.data?.date && (
                    <p className="px-3 pt-2 text-[11px] text-muted">数据日：{st.data.date}</p>
                  )}
                  {st.data && <RowsTable rows={st.data.rows} table="st_metrics" />}
                </>
              ) : (
                <>
                  {preview.isFetching && <p className="px-3 py-2 text-xs text-muted">加载中…</p>}
                  {preview.isError && (
                    <p className="px-3 py-2 text-xs text-danger">读取失败：{String(preview.error)}</p>
                  )}
                  {preview.data && <RowsTable rows={preview.data.rows} table={previewTable} />}
                </>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}

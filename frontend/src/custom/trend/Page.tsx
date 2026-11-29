/**
 * 趋势研判页 —— 多因子趋势状态 + 历史同状态概率 + AI 解读。
 *
 * 刻意不做「明天涨还是跌」的判断:
 *  - 趋势分只由当日及历史均线/MACD/RSI/量价计算, 每个分项可追溯;
 *  - 概率来自同一标的历史上处于相同状态的样本统计, 样本不足直接不给;
 *  - AI 只负责把上面两项讲清楚, 提示词里禁止给买卖建议与目标价。
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import {
  Activity, AlertTriangle, Info, Loader2, Sparkles, TrendingUp,
} from 'lucide-react'

import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { StockFinancialSearch } from '@/components/financials/StockFinancialSearch'
import { AnalysisKChart } from '@/components/stock-analysis/AnalysisKChart'
import { api, type TrendAnalysis, type TrendHorizonStat } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { useLastStock } from '@/lib/useLastStock'
import { cn } from '@/lib/cn'

const HORIZON_LABEL: Record<string, string> = { '5': '5 日', '10': '10 日', '20': '20 日' }

/** 状态配色: A 股口径, 多头红、空头绿、震荡灰 */
const STATE_STYLE: Record<string, { chip: string; text: string }> = {
  strong_bull: { chip: 'bg-bull/15 text-bull border-bull/30', text: 'text-bull' },
  weak_bull: { chip: 'bg-bull/10 text-bull border-bull/20', text: 'text-bull' },
  neutral: { chip: 'bg-elevated text-secondary border-border', text: 'text-secondary' },
  weak_bear: { chip: 'bg-bear/10 text-bear border-bear/20', text: 'text-bear' },
  strong_bear: { chip: 'bg-bear/15 text-bear border-bear/30', text: 'text-bear' },
}

function pct(value?: number | null, digits = 1): string {
  if (value == null) return '—'
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(digits)}%`
}

function signed(value?: number | null, digits = 1): string {
  if (value == null) return '—'
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`
}

function StatCard({ icon, label, value, hint, accent }: {
  icon: ReactNode
  label: string
  value: ReactNode
  hint?: ReactNode
  accent?: string
}) {
  return (
    <div className="rounded-card border border-border bg-surface p-3">
      <div className="flex items-center gap-1.5 text-[11px] text-muted">
        {icon}
        {label}
      </div>
      <div className={cn('mt-1.5 text-lg font-semibold tabular-nums', accent ?? 'text-foreground')}>{value}</div>
      {hint && <div className="mt-1 text-[11px] leading-4 text-muted">{hint}</div>}
    </div>
  )
}

function HorizonTable({ horizons }: { horizons: Record<string, TrendHorizonStat> }) {
  const keys = Object.keys(horizons).sort((a, b) => Number(a) - Number(b))
  if (!keys.length) return <div className="py-6 text-center text-xs text-muted">没有可统计的样本</div>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-[11px] text-muted">
            <th className="whitespace-nowrap py-1.5 pr-3 text-left font-medium">窗口</th>
            <th className="whitespace-nowrap px-2 py-1.5 text-right font-medium">上涨概率</th>
            <th className="whitespace-nowrap px-2 py-1.5 text-right font-medium">中位收益</th>
            <th className="whitespace-nowrap px-2 py-1.5 text-right font-medium">25%~75% 分位</th>
            <th className="whitespace-nowrap px-2 py-1.5 text-right font-medium">样本数</th>
          </tr>
        </thead>
        <tbody>
          {keys.map(key => {
            const row = horizons[key]
            return (
              <tr key={key} className="border-t border-border/60">
                <td className="whitespace-nowrap py-2 pr-3 font-medium text-foreground">{HORIZON_LABEL[key] ?? `${key} 日`}</td>
                {row.available ? (
                  <>
                    <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums text-foreground">
                      {(row.up_prob! * 100).toFixed(1)}%
                    </td>
                    <td className={cn('whitespace-nowrap px-2 py-2 text-right tabular-nums',
                      (row.median ?? 0) >= 0 ? 'text-bull' : 'text-bear')}>
                      {pct(row.median, 2)}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums text-secondary">
                      {pct(row.p25, 1)} ~ {pct(row.p75, 1)}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums text-muted">{row.samples}</td>
                  </>
                ) : (
                  <td colSpan={4} className="px-2 py-2 text-right text-muted">
                    {row.reason ?? '样本不足，未给出概率'}
                  </td>
                )}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function ComponentBars({ data }: { data: TrendAnalysis }) {
  const max = Math.max(1, ...data.components.map(c => Math.abs(c.contribution)))
  return (
    <ul className="space-y-2">
      {data.components.map(item => {
        const width = Math.round((Math.abs(item.contribution) / max) * 100)
        const positive = item.contribution >= 0
        return (
          <li key={item.key} className="grid grid-cols-[88px_minmax(0,1fr)_52px] items-center gap-2">
            <span className="truncate text-[11px] text-secondary" title={item.label}>{item.label}</span>
            <span className="flex h-2 overflow-hidden rounded-full bg-elevated">
              <span
                className={cn('h-full rounded-full', positive ? 'bg-bull/70' : 'bg-bear/70')}
                style={{ width: `${width}%` }}
              />
            </span>
            <span className={cn('text-right text-[11px] tabular-nums', positive ? 'text-bull' : 'text-bear')}>
              {signed(item.contribution)}
            </span>
          </li>
        )
      })}
      {!data.components.length && <li className="text-xs text-muted">指标不足，未生成分项</li>}
    </ul>
  )
}

export function TrendPage() {
  const { last, remember } = useLastStock('trend')
  const [searchParams] = useSearchParams()
  const paramSymbol = (searchParams.get('symbol') ?? '').trim().toUpperCase()
  const [symbol, setSymbol] = useState('')
  const [aiText, setAiText] = useState('')
  const [aiState, setAiState] = useState<'idle' | 'streaming' | 'done' | 'error'>('idle')
  const [aiError, setAiError] = useState('')

  // 支持从智能选股「看趋势」跳转: URL 带 symbol 时优先于本地记忆
  useEffect(() => {
    if (paramSymbol) {
      setSymbol(paramSymbol)
      setAiText('')
      setAiState('idle')
      return
    }
    if (!symbol && last) setSymbol(last.symbol)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paramSymbol])

  const days = 730
  const analysis = useQuery({
    queryKey: QK.trendAnalysis(symbol, days),
    queryFn: () => api.trendAnalysis(symbol, days),
    enabled: !!symbol,
    staleTime: 120_000,
    retry: false,
  })
  const kline = useQuery({
    queryKey: QK.trendKline(symbol),
    queryFn: () => api.klineDaily(symbol, 260),
    enabled: !!symbol,
    staleTime: 120_000,
  })
  const levels = useQuery({
    queryKey: QK.stockLevels(symbol, 120),
    queryFn: () => api.stockAnalysisLevels(symbol, 120),
    enabled: !!symbol,
    staleTime: 120_000,
    retry: false,
  })

  const data = analysis.data
  const rows = kline.data?.rows ?? []
  const style = data?.state ? STATE_STYLE[data.state] : undefined
  const fiveDay = data?.horizons?.['5']

  const onSelect = (sym: string, name: string) => {
    setSymbol(sym)
    setAiText('')
    setAiState('idle')
    setAiError('')
    remember(sym, name)
  }

  const runAi = async () => {
    if (!symbol || aiState === 'streaming') return
    setAiText('')
    setAiError('')
    setAiState('streaming')
    try {
      for await (const event of api.trendInterpretStream(symbol, days)) {
        if (event.type === 'delta' && event.content) setAiText(prev => prev + event.content)
        else if (event.type === 'error') { setAiError(event.message ?? 'AI 解读失败'); setAiState('error') }
        else if (event.type === 'done') setAiState('done')
      }
      setAiState(prev => (prev === 'streaming' ? 'done' : prev))
    } catch (err) {
      setAiError((err as Error).message || 'AI 解读失败')
      setAiState('error')
    }
  }

  const nameLine = useMemo(() => {
    if (!data) return ''
    return [data.name, data.symbol].filter(Boolean).join(' · ')
  }, [data])

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title="趋势研判"
        subtitle="多因子状态打分 + 历史同状态概率，不给点位预测"
      />
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        <div className="mx-auto flex max-w-6xl flex-col gap-4">
          <section className="rounded-card border border-border bg-surface p-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="min-w-[220px] flex-1">
                <StockFinancialSearch onSelect={onSelect} assetTypes="stock,etf,index" />
              </div>
              {last && (
                <button
                  type="button"
                  onClick={() => onSelect(last.symbol, last.name)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-2.5 text-xs text-secondary hover:bg-elevated hover:text-foreground"
                  title="回到上次查看的标的"
                >
                  <TrendingUp className="h-3.5 w-3.5" />
                  {last.name || last.symbol}
                </button>
              )}
              {data && (
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span>{nameLine}</span>
                  <span>·</span>
                  <span>{data.as_of ?? '—'}</span>
                </div>
              )}
            </div>
          </section>

          {!symbol && (
            <div className="rounded-card border border-border bg-surface">
              <EmptyState
                icon={TrendingUp}
                title="先选一只标的"
                hint="输入代码或名称后，会给出趋势分、五档状态与历史同类状态的上涨概率。"
              />
            </div>
          )}

          {symbol && analysis.isLoading && (
            <div className="flex items-center justify-center gap-2 rounded-card border border-border bg-surface py-16 text-xs text-muted">
              <Loader2 className="h-4 w-4 animate-spin" />正在计算趋势…
            </div>
          )}

          {symbol && analysis.isError && (
            <div className="rounded-card border border-border bg-surface">
              <ErrorState
                title="趋势计算失败"
                hint={(analysis.error as Error)?.message}
                onRetry={() => void analysis.refetch()}
                retrying={analysis.isFetching}
              />
            </div>
          )}

          {symbol && data && (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <StatCard
                  icon={<Activity className="h-3.5 w-3.5" />}
                  label="趋势分（-100 ~ +100）"
                  value={
                    <span className={cn(data.score != null && data.score >= 0 ? 'text-bull' : 'text-bear')}>
                      {signed(data.score)}
                    </span>
                  }
                  hint={data.score == null ? '指标不足，无法打分' : `由 ${data.components.length} 个分项加权得出`}
                />
                <StatCard
                  icon={<TrendingUp className="h-3.5 w-3.5" />}
                  label="当前状态"
                  value={
                    <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-sm', style?.chip)}>
                      {data.state_label ?? '数据不足'}
                    </span>
                  }
                  hint={data.state_since ? `自 ${data.state_since} 起维持` : undefined}
                />
                <StatCard
                  icon={<Sparkles className="h-3.5 w-3.5" />}
                  label="历史 5 日上涨概率"
                  value={fiveDay?.available
                    ? `${(fiveDay.up_prob! * 100).toFixed(1)}%`
                    : '样本不足'}
                  hint={fiveDay?.available ? `样本 ${fiveDay.samples} 次` : (fiveDay?.reason ?? '未统计')}
                />
                <StatCard
                  icon={<Info className="h-3.5 w-3.5" />}
                  label="置信度"
                  value={data.confidence.label}
                  hint={`分项一致度 ${Math.round((data.confidence.agreement ?? 0) * 100)}% · ${data.bars} 根 K`}
                />
              </div>

              {!!data.warnings.length && (
                <div className="rounded-card border border-warning/30 bg-warning/5 p-3">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-warning">
                    <AlertTriangle className="h-3.5 w-3.5" />需要知道的前提
                  </div>
                  <ul className="list-inside list-disc space-y-0.5 text-[11px] leading-5 text-secondary">
                    {data.warnings.map(text => <li key={text}>{text}</li>)}
                  </ul>
                </div>
              )}

              <section className="rounded-card border border-border bg-surface">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <h2 className="text-xs font-medium text-foreground">日 K 与关键价位</h2>
                  <span className="text-[11px] text-muted">
                    {rows.length} 根 · 前复权 · 点击图表右侧标签可切换价位组
                  </span>
                </div>
                <div className="p-3">
                  {rows.length ? (
                    <AnalysisKChart
                      rows={rows}
                      levels={levels.data?.levels}
                      series={levels.data?.series}
                      seriesDates={levels.data?.dates}
                      defaultLevelTypes={['sr', 'pivot', 'keltner_s']}
                      scopeKey={symbol}
                      height={420}
                    />
                  ) : (
                    <div className="py-16 text-center text-xs text-muted">没有日 K 数据，请先同步行情</div>
                  )}
                </div>
              </section>

              <div className="grid gap-4 lg:grid-cols-2">
                <section className="rounded-card border border-border bg-surface p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <h2 className="text-xs font-medium text-foreground">历史同状态之后的表现</h2>
                    <span className="text-[11px] text-muted">{data.state_label ?? '—'} 状态下</span>
                  </div>
                  <HorizonTable horizons={data.horizons} />
                  <p className="mt-2 text-[11px] leading-4 text-muted">
                    概率 = 该标的历史上处于同一状态后 N 个交易日收盘上涨的比例；样本不足 20 次时不给概率。
                  </p>
                </section>

                <section className="rounded-card border border-border bg-surface p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <h2 className="text-xs font-medium text-foreground">分项贡献</h2>
                    <span className="text-[11px] text-muted">合计 {signed(data.score)} 分</span>
                  </div>
                  <ComponentBars data={data} />
                  <p className="mt-2 text-[11px] leading-4 text-muted">
                    贡献 = 归一得分 × 权重；缺失分项按剩余权重重新归一，不按 0 计。
                  </p>
                </section>
              </div>

              <section className="rounded-card border border-border bg-surface">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <h2 className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                    <Sparkles className="h-3.5 w-3.5 text-accent" />AI 解读
                  </h2>
                  <button
                    type="button"
                    onClick={() => void runAi()}
                    disabled={aiState === 'streaming' || data.state == null}
                    className="inline-flex h-7 items-center gap-1.5 rounded-md border border-border px-2.5 text-[11px] text-secondary hover:bg-elevated hover:text-foreground disabled:opacity-50"
                  >
                    {aiState === 'streaming'
                      ? <><Loader2 className="h-3 w-3 animate-spin" />生成中…</>
                      : <>{aiText ? '重新解读' : '生成解读'}</>}
                  </button>
                </div>
                <div className="p-3">
                  {aiState === 'idle' && !aiText && (
                    <p className="text-[11px] leading-5 text-muted">
                      让 AI 把趋势状态、分项依据与概率含义讲成人话。提示词已禁止给买卖建议、目标价与收益承诺。
                    </p>
                  )}
                  {(aiText || aiState === 'streaming') && (
                    <p className="whitespace-pre-wrap text-xs leading-6 text-secondary">{aiText || '正在读取结论…'}</p>
                  )}
                  {aiState === 'error' && (
                    <p className="mt-2 text-[11px] text-warning">{aiError}</p>
                  )}
                </div>
              </section>

              <p className="pb-2 text-[11px] leading-4 text-muted">{data.disclaimer}</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/**
 * 智能选股页 —— 全市场量价趋势榜单。
 *
 * 三组口径:
 *  - 稳健: 趋势平稳 + 估值不极端 + 波动可控, 已排除 ST / 次新 / 流动性不足;
 *  - 进攻: 量能放大且短期强度高, 波动更大;
 *  - 观察: 分数达标但带连板/追高/估值等需要盯住的风险项。
 *
 * 分数是「当前状态相对其他标的的强弱」, 不是预期收益; 风险标签命中即展示。
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowUpRight, Loader2, Plus, RefreshCw, Target } from 'lucide-react'

import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { toast } from '@/components/Toast'
import { api, type RecommendItem } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { cn } from '@/lib/cn'

const GROUP_ORDER = ['stable', 'attack', 'watch'] as const
const GROUP_HINT: Record<string, string> = {
  stable: '趋势平稳、估值不极端，已排除 ST 与流动性不足',
  attack: '量能放大且短期强度高，波动与回撤通常更大',
  watch: '分数达标但存在需要盯住的风险项，只作观察线索',
}

function fmtPct(value?: number | null, digits = 2): string {
  if (value == null) return '—'
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`
}

function fmtAmount(value?: number | null): string {
  if (value == null) return '—'
  const yi = value / 1e8
  return `${yi >= 1 ? yi.toFixed(1) : yi.toFixed(2)} 亿`
}

function scoreTone(score: number): string {
  if (score >= 75) return 'text-bull'
  if (score >= 60) return 'text-accent'
  return 'text-secondary'
}

function CandidateCard({ item, rank, onOpenTrend, onAdd }: {
  item: RecommendItem
  rank: number
  onOpenTrend: (symbol: string) => void
  onAdd: (item: RecommendItem) => void
}) {
  const metrics = item.metrics ?? {}
  const pe = metrics.pe_ttm
  return (
    <article className="flex flex-col rounded-card border border-border bg-surface p-3">
      <header className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className={cn('flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[11px] font-semibold tabular-nums',
            rank <= 3 ? 'bg-accent/15 text-accent' : 'bg-elevated text-muted')}>
            {rank}
          </span>
          <div className="min-w-0">
            <div className="truncate text-sm font-medium text-foreground">{item.name}</div>
            <div className="text-[11px] text-muted">{item.symbol}</div>
          </div>
        </div>
        <div className="text-right">
          <div className={cn('text-lg font-semibold leading-6 tabular-nums', scoreTone(item.score))}>{item.score.toFixed(1)}</div>
          <div className="text-[10px] text-muted">综合分</div>
        </div>
      </header>

      <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[11px] text-muted">
        <span className="text-sm font-medium tabular-nums text-foreground">{item.close?.toFixed(2) ?? '—'}</span>
        <span className={cn('tabular-nums', (item.change_pct ?? 0) >= 0 ? 'text-bull' : 'text-bear')}>
          {fmtPct(item.change_pct)}
        </span>
        <span>量比 {metrics.vol_ratio_5d?.toFixed(2) ?? '—'}</span>
        <span>换手 {metrics.turnover_rate?.toFixed(2) ?? '—'}%</span>
        <span>成交额 {fmtAmount(metrics.amount)}</span>
        {pe != null && <span>PE {pe > 0 ? pe.toFixed(1) : '亏损'}</span>}
      </div>

      <ul className="mt-2.5 space-y-1">
        {item.reasons.slice(0, 3).map(text => (
          <li key={text} className="flex gap-1.5 text-[11px] leading-5 text-secondary">
            <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-accent/70" />
            <span className="min-w-0">{text}</span>
          </li>
        ))}
      </ul>

      {!!item.risks.length && (
        <div className="mt-2 flex flex-wrap gap-1">
          {item.risks.map(risk => (
            <span key={risk} className="inline-flex items-center gap-1 rounded border border-warning/30 bg-warning/5 px-1.5 py-0.5 text-[10px] text-warning">
              <AlertTriangle className="h-3 w-3" />{risk}
            </span>
          ))}
        </div>
      )}

      <div className="mt-auto flex items-center gap-2 pt-3">
        <button
          type="button"
          onClick={() => onAdd(item)}
          className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-[11px] text-secondary hover:bg-elevated hover:text-foreground"
        >
          <Plus className="h-3 w-3" />加自选
        </button>
        <button
          type="button"
          onClick={() => onOpenTrend(item.symbol)}
          className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-[11px] text-secondary hover:bg-elevated hover:text-foreground"
        >
          <ArrowUpRight className="h-3 w-3" />看趋势
        </button>
      </div>
    </article>
  )
}

export function RecommendPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [group, setGroup] = useState<string>('stable')
  const [adding, setAdding] = useState<string | null>(null)

  const query = useQuery({
    queryKey: QK.recommendBoard(15),
    queryFn: () => api.recommendList(15),
    staleTime: 120_000,
    retry: false,
  })

  const board = query.data
  const groups = useMemo(() => {
    if (!board) return []
    return GROUP_ORDER.filter(key => board.groups[key])
      .map(key => ({ key, ...board.groups[key] }))
  }, [board])
  const current = board?.groups[group]

  const onAdd = async (item: RecommendItem) => {
    setAdding(item.symbol)
    try {
      await api.watchlistAdd(item.symbol, '智能选股')
      toast(`已加入自选：${item.name}`, 'success')
      void qc.invalidateQueries({ queryKey: QK.watchlist })
    } catch (err) {
      toast((err as Error).message || '加入自选失败', 'error')
    } finally {
      setAdding(null)
    }
  }

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title="智能选股"
        subtitle="按当日量价与估值快照排序的技术面强弱榜单"
        right={(
          <button
            type="button"
            onClick={() => void query.refetch()}
            disabled={query.isFetching}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-2.5 text-xs text-secondary hover:bg-elevated hover:text-foreground disabled:opacity-50"
          >
            <RefreshCw className={cn('h-3.5 w-3.5', query.isFetching && 'animate-spin')} />刷新
          </button>
        )}
      />
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        <div className="mx-auto flex max-w-6xl flex-col gap-4">
          {query.isLoading && (
            <div className="flex items-center justify-center gap-2 rounded-card border border-border bg-surface py-16 text-xs text-muted">
              <Loader2 className="h-4 w-4 animate-spin" />正在计算全市场榜单…
            </div>
          )}

          {query.isError && (
            <div className="rounded-card border border-border bg-surface">
              <ErrorState
                title="榜单生成失败"
                hint={(query.error as Error)?.message}
                onRetry={() => void query.refetch()}
                retrying={query.isFetching}
              />
            </div>
          )}

          {board && (
            <>
              <section className="rounded-card border border-border bg-surface p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {groups.map(g => (
                      <button
                        key={g.key}
                        type="button"
                        onClick={() => setGroup(g.key)}
                        className={cn('inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs transition-colors',
                          group === g.key ? 'bg-accent/10 text-accent' : 'text-secondary hover:bg-elevated hover:text-foreground')}
                      >
                        <Target className="h-3.5 w-3.5" />{g.label}
                        <span className="rounded-full bg-elevated px-1.5 text-[10px] tabular-nums text-muted">{g.count}</span>
                      </button>
                    ))}
                  </div>
                  <div className="text-[11px] text-muted">
                    快照 {board.as_of} · 全市场 {board.universe} 只 · 可打分 {board.scored} 只
                  </div>
                </div>
                <p className="mt-2 text-[11px] leading-5 text-muted">{GROUP_HINT[group]}</p>
              </section>

              {!!board.warnings.length && (
                <div className="rounded-card border border-warning/30 bg-warning/5 p-3">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-warning">
                    <AlertTriangle className="h-3.5 w-3.5" />数据口径提示
                  </div>
                  <ul className="list-inside list-disc space-y-0.5 text-[11px] leading-5 text-secondary">
                    {board.warnings.map(text => <li key={text}>{text}</li>)}
                  </ul>
                </div>
              )}

              {!current?.items.length ? (
                <div className="rounded-card border border-border bg-surface">
                  <EmptyState
                    icon={Target}
                    title="当前分组没有符合条件的标的"
                    hint="换一个分组看看；若全部分组都为空，通常是当日行情快照还没同步。"
                  />
                </div>
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {current.items.map((item, index) => (
                    <CandidateCard
                      key={item.symbol}
                      item={item}
                      rank={index + 1}
                      onOpenTrend={symbol => navigate(`/trend?symbol=${encodeURIComponent(symbol)}`)}
                      onAdd={item => { if (adding !== item.symbol) void onAdd(item) }}
                    />
                  ))}
                </div>
              )}

              <p className="pb-2 text-[11px] leading-4 text-muted">{board.disclaimer}</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

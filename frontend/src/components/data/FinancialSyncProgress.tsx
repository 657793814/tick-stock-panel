/**
 * 财务同步进度条 (数据页「手动拉取」弹窗 + 财务概况页共用)。
 *
 * 进度来自服务端同步线程: 每张表内部按「补历史 → 拉最新 → 合并 → 写入」上报
 * 阶段与已处理标的数, 因此这里能显示"现在在拉利润表的最新报告期, 1200/5400 只",
 * 而不是只有一个转圈图标。done/total 为 0 时(数据源按批请求、无法细分数量或
 * 预取阶段)显示不确定态, 不假装有进度。
 */
import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { formatDuration } from '@/lib/format'
import type { FinancialSyncProgress as SyncProgress } from '@/lib/api'

export function FinancialSyncProgressCard({
  progress,
  labels,
}: {
  progress: SyncProgress
  labels: Record<string, string>
}) {
  // 耗时每秒自增: 轮询间隔 2s, 直接用它算会让秒数一格一格跳, 看起来像卡住。
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const startedMs = progress.started_at ? new Date(progress.started_at).getTime() : NaN
  const elapsed = Number.isFinite(startedMs)
    ? Math.max(0, Math.floor((now - startedMs) / 1000))
    : 0
  const tableLabel = progress.table ? (labels[progress.table] ?? progress.table) : ''
  const { pct, indeterminate } = progress

  return (
    <div className="rounded-btn border border-accent/25 bg-accent/[0.05] px-3 py-2.5">
      <div className="flex items-center gap-2 text-[11px] text-accent">
        <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
        <span className="min-w-0 flex-1 truncate" title={progress.message}>
          {tableLabel && <span className="font-medium">{tableLabel}</span>}
          {tableLabel && <span className="mx-1 text-accent/50">·</span>}
          <span className="text-secondary">{progress.message}</span>
        </span>
        <span className="shrink-0 font-mono tabular-nums text-accent">{pct}%</span>
      </div>

      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-elevated">
        <div
          className={`h-full rounded-full transition-[width] duration-500 ease-out ${
            indeterminate ? 'animate-pulse bg-accent/50' : 'bg-accent'
          }`}
          style={{ width: `${Math.max(2, pct)}%` }}
        />
      </div>

      <div className="mt-1 flex items-center justify-between text-[10px] text-muted">
        <span>
          第 {progress.table_index + 1}/{progress.table_total} 张表
          {progress.total > 0 && (
            <span className="ml-1.5 font-mono tabular-nums">
              {progress.done}/{progress.total} 只
            </span>
          )}
        </span>
        {elapsed > 0 && <span>已用 {formatDuration(elapsed)}</span>}
      </div>
    </div>
  )
}

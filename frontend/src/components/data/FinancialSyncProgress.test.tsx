// @vitest-environment jsdom
/**
 * 财务同步进度条: 服务端给什么就显示什么 ——
 * 有数量时显示「表 · 动作 x/y 只」, 数量为 0(预取/按批请求)时显示不确定态,
 * 不能凭空造进度。
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it } from 'vitest'
import type { FinancialSyncProgress } from '@/lib/api'
import { FinancialSyncProgressCard } from './FinancialSyncProgress'

const labels = { metrics: '核心指标', income: '利润表' }

let host: HTMLDivElement
let root: Root

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => root.unmount())
  host.remove()
})

function render(progress: FinancialSyncProgress) {
  act(() => {
    root.render(<FinancialSyncProgressCard progress={progress} labels={labels} />)
  })
}

const base: FinancialSyncProgress = {
  table: 'income',
  table_index: 1,
  table_total: 5,
  phase: 'fetch',
  message: '拉取最新报告期 1200/5400 只',
  done: 1200,
  total: 5400,
  pct: 42,
  indeterminate: false,
  started_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
}

it('renders the table, current action and progress', () => {
  render(base)

  const text = host.textContent ?? ''
  expect(text).toContain('利润表')
  expect(text).toContain('拉取最新报告期 1200/5400 只')
  expect(text).toContain('42%')
  expect(text).toContain('第 2/5 张表')
})

it('shows an indeterminate state when the source cannot report counts', () => {
  render({
    ...base,
    message: '预取利润表',
    done: 0,
    total: 0,
    pct: 20,
    indeterminate: true,
  })

  expect(host.textContent).toContain('预取利润表')
  // 无法细分时不要显示"0/0 只", 否则看起来像卡住
  expect(host.textContent).not.toContain('0/0 只')
})

it('falls back to the raw table key when no label is known', () => {
  render({ ...base, table: 'cash_flow' })

  expect(host.textContent).toContain('cash_flow')
})

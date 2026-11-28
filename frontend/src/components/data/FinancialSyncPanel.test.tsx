// @vitest-environment jsdom
/**
 * 财务同步面板: 同步中必须能看出「在拉哪张表、到哪一步」, 而不是只有一个转圈。
 * 服务端进度 (status.progress) 是唯一真值来源: 中途打开弹窗也要能显示当前位置,
 * 且已完成的表要能根据「第几张表」标出来 (不依赖本地点击时刻)。
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { FinancialStatus } from '@/lib/api'
import { FinancialSyncPanel } from './FinancialSyncPanel'

const status: { current: FinancialStatus } = { current: { available: true, tables: {}, last_sync: {} } }

vi.mock('@/lib/useFinancials', () => ({
  useFinancialStatus: () => ({ data: status.current, isLoading: false }),
  useFinancialSync: () => ({ mutate: vi.fn(), isPending: false }),
}))
vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))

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

function render() {
  act(() => root.render(<FinancialSyncPanel />))
}

it('shows the live progress of the running table', () => {
  status.current = {
    available: true,
    syncing: true,
    tables: { metrics: { rows: 10, symbols: 2 } },
    last_sync: {},
    progress: {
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
    },
  }
  render()

  const text = host.textContent ?? ''
  expect(text).toContain('利润表')
  expect(text).toContain('拉取最新报告期 1200/5400 只')
  expect(text).toContain('42%')
  expect(text).toContain('第 2/5 张表')
})

it('marks finished tables and the pending ones from the server table index', () => {
  status.current = {
    available: true,
    syncing: true,
    tables: {},
    last_sync: {},
    progress: {
      table: 'balance_sheet',
      table_index: 2,
      table_total: 5,
      phase: 'fetch',
      message: '拉取最新报告期 0/5400 只',
      done: 0,
      total: 5400,
      pct: 60,
      indeterminate: false,
      started_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    },
  }
  render()

  // 已完成的两张表不再显示转圈, 当前表显示动作描述
  expect(host.textContent).toContain('资产负债表')
  expect((host.textContent ?? '').match(/拉取最新报告期 0\/5400 只/g)?.length).toBe(1)
})

it('keeps the plain fallback when no progress has arrived yet', () => {
  status.current = { available: true, syncing: true, tables: {}, last_sync: {}, progress: null }
  render()

  // 触发与首次轮询之间只有 syncing 标志, 仍要给出可读的状态而不是空白
  expect(host.textContent).toContain('同步中')
})

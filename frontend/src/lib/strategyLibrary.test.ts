import { expect, it } from 'vitest'
import { paperStrategies, type StrategyChoice } from './strategyLibrary'

function make(id: string, asset_types?: string[], archived = false): StrategyChoice & { asset_types?: string[] } {
  return { id, name: id, asset_types, library: archived ? { group: 'g', group_name: '归档', archived: true, archived_at: null, added_at: null } : null }
}

it('模拟盘只保留声明股票的策略, 未声明的保持可见', () => {
  const ids = paperStrategies([
    make('stock', ['stock']),
    make('mixed', ['stock', 'etf']),
    make('etf_only', ['etf']),
    make('fx', ['fx']),
    make('futures', ['futures']),
    make('legacy'),
  ]).map(item => item.id)
  expect(ids).toEqual(['stock', 'mixed', 'legacy'])
})

it('已选中的非股票策略保留, 归档策略仍然隐藏', () => {
  const ids = paperStrategies([make('fx', ['fx']), make('archived', ['stock'], true)], ['fx']).map(item => item.id)
  expect(ids).toEqual(['fx'])
})

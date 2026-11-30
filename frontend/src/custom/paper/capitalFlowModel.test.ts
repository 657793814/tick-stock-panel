import { describe, expect, it } from 'vitest'
import { resolveFocusAccount, rotationIndex, visibleBindings } from './capitalFlowModel'

const accounts = [{ account: 'a1' }, { account: 'a2' }, { account: 'a3' }]

describe('visibleBindings', () => {
  it('过滤指向不存在账户的孤儿绑定', () => {
    const bindings = [
      { account: 'a1', name: 'ok' },
      { account: 'ghost1', name: 'orphan' },
      { account: 'a2', name: 'ok2' },
      { account: 'ghost2', name: 'orphan2' },
    ]
    expect(visibleBindings(bindings, accounts).map(b => b.account)).toEqual(['a1', 'a2'])
  })

  it('同一账户重复绑定只保留首次', () => {
    const bindings = [{ account: 'a1', n: 1 }, { account: 'a1', n: 2 }, { account: 'a2', n: 3 }]
    expect(visibleBindings(bindings, accounts).map(b => (b as { n: number }).n)).toEqual([1, 3])
  })

  it('账户集为空时全部过滤 (加载中不显示孤儿)', () => {
    expect(visibleBindings([{ account: 'a1' }], [])).toEqual([])
  })
})

describe('resolveFocusAccount', () => {
  it('显式选择在账户集中则采用', () => {
    expect(resolveFocusAccount(accounts, 'a2', 'a1')).toBe('a2')
  })

  it('显式选择是孤儿账户时回退到合法 fallback', () => {
    expect(resolveFocusAccount(accounts, 'ghost', 'a3')).toBe('a3')
  })

  it('explicit/fallback 都无效时回退到首个账户', () => {
    expect(resolveFocusAccount(accounts, 'ghost', 'ghost2')).toBe('a1')
  })

  it('无账户时返回 null', () => {
    expect(resolveFocusAccount([], 'a1', 'a2')).toBeNull()
  })
})

describe('rotationIndex', () => {
  it('目标在轮播里则返回目标下标', () => {
    expect(rotationIndex([{ account: 'a1' }, { account: 'a2' }], 'a2', 0)).toBe(1)
  })

  it('目标不在轮播里则保持当前下标 (不跳错账户)', () => {
    expect(rotationIndex([{ account: 'a1' }, { account: 'a2' }], 'ghost', 1)).toBe(1)
  })
})

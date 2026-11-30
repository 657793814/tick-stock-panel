/** 资金全景中栏 / 右轮播的纯逻辑: 绑定过滤与焦点解析。
 *
 * 单独成模块以便测试, 不依赖 React 或页面状态。
 * 账户集合以 /compare 返回的已初始化账户为准; execution 绑定里指向
 * 不存在的账户属于孤儿数据 (旧版本删账户未清理绑定文件遗留), 不应
 * 出现在中栏 —— 点击孤儿只会让焦点回退到别的账户, 表现为「跳错账户」。
 */

export interface FlowBindingLike {
  account: string
}

export interface AccountLike {
  account: string
}

/** 只保留有对应账户的绑定; 顺序稳定, 同一账户多条按首次出现去重。
 *  compare 账户集为空时全部过滤 (避免加载中把孤儿短暂显示出来)。 */
export function visibleBindings<T extends FlowBindingLike>(
  bindings: readonly T[],
  accounts: readonly AccountLike[],
): T[] {
  const known = new Set(accounts.map(a => a.account))
  if (known.size === 0) return []
  const seen = new Set<string>()
  const out: T[] = []
  for (const b of bindings) {
    if (!known.has(b.account) || seen.has(b.account)) continue
    seen.add(b.account)
    out.push(b)
  }
  return out
}

/** 焦点账户解析: 优先显式选择, 其次展开/流水首个; 若都不在账户集中,
 *  回退到首个账户而不是 null, 保证右栏始终有确定的展示对象。 */
export function resolveFocusAccount(
  accounts: readonly AccountLike[],
  explicit: string | null | undefined,
  fallback: string | null | undefined,
): string | null {
  if (accounts.length === 0) return null
  const known = new Set(accounts.map(a => a.account))
  if (explicit && known.has(explicit)) return explicit
  if (fallback && known.has(fallback)) return fallback
  return accounts[0].account
}

/** 轮播目标下标: 找不到目标时保持原下标 (不因孤儿/回退跳到错误位置)。 */
export function rotationIndex(
  rotation: readonly AccountLike[],
  target: string | null | undefined,
  current: number,
): number {
  if (!target) return current
  const i = rotation.findIndex(a => a.account === target)
  return i >= 0 ? i : current
}

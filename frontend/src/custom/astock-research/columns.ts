/**
 * 研究数据四类查询的列规范 —— 后端归一化字段 → 项目统一语义词。
 *
 * 字段来源: ``services/astock_research.py`` 的三个归一化器 (研报 / 涨停四池 /
 * 事件 / 宏观日历)。金额单位元, 涨跌幅与换手率上游已是百分数 (9.98 = 9.98%),
 * 因此用 ``percent`` 而不是 ``ratio`` —— 后者会再乘 100, 变成假数据。
 *
 * 复用 ``lib/field-labels`` 的词典与格式化, 页面只声明列顺序,
 * 未识别的上游新字段仍会追加在末尾并保留原键名, 不静默消失。
 */
import { fieldSpec, resolveColumns, type FieldSpec } from '@/lib/field-labels'

export type ResearchKind = 'reports' | 'limit_pool' | 'events' | 'macro_calendar'

const c = (key: string, extra?: Partial<Omit<FieldSpec, 'key'>>): FieldSpec => fieldSpec(key, extra)

/** 上游返回但不进表格的键: raw 是整条原始记录, report 是上游报表名 */
const HIDDEN_KEYS = new Set(['raw', 'report', 'info_code'])

/** 逐类额外的隐藏列: 涨停池的 date/pool 就是筛选条件, 再放一列只会重复 */
const KIND_HIDDEN: Partial<Record<ResearchKind, string[]>> = {
  limit_pool: ['date', 'pool'],
}

function hiddenFor(kind: ResearchKind): Set<string> {
  return new Set([...HIDDEN_KEYS, ...(KIND_HIDDEN[kind] ?? [])])
}

/** 全列皆空的字段不上屏 (e.g. 业绩预告里恒为 null 的申购日/质押日) */
function dropEmptyColumns(
  columns: FieldSpec[],
  rows: Record<string, unknown>[],
): FieldSpec[] {
  return columns.filter(column =>
    rows.some(row => row[column.key] != null && row[column.key] !== ''),
  )
}

export const RESEARCH_COLUMNS: Record<ResearchKind, FieldSpec[]> = {
  reports: [
    c('code'),
    c('date', { label: '发布日期' }),
    c('title', { label: '研报标题' }),
    c('org'),
    c('rating'),
    c('rating_change', {
      label: '评级变动',
      valueLabels: { '1': '上调', '2': '下调', '3': '维持', '4': '首次' },
      hint: '东财评级变动枚举：1 上调 / 2 下调 / 3 维持 / 4 首次覆盖',
    }),
    c('eps_current'),
    c('eps_next'),
    c('eps_next2'),
    c('industry'),
    c('pdf_url'),
  ],
  limit_pool: [
    c('code'),
    c('name'),
    c('price'),
    c('pct'),
    c('amount'),
    c('float_cap', { label: '流通市值' }),
    c('turnover', { label: '换手率', unit: 'percent' }),
    c('limit_days', { label: '连板数', unit: 'count' }),
    c('first_seal', { label: '首次封板', unit: 'text' }),
    c('last_seal', { label: '最后封板', unit: 'text' }),
    c('seal_fund', { label: '封板资金', unit: 'amount' }),
    c('break_times', { label: '炸板次数', unit: 'count' }),
    c('industry'),
    c('zt_stat', { label: '涨停统计' }),
  ],
  events: [
    c('code'),
    c('name'),
    c('notice_date'),
    c('report_date'),
    c('apply_date'),
    c('trade_date'),
  ],
  macro_calendar: [
    c('time', { label: '公布时间' }),
    c('country'),
    c('title', { label: '事件' }),
    c('kind', { valueLabels: { data: '指标', event: '事件' } }),
    c('importance', { label: '重要度', unit: 'count' }),
    c('actual'),
    c('forecast'),
    c('previous'),
    c('unit'),
  ],
}

/** 事件类型决定日期列与明细列口径: 预告看报告期/幅度, 质押看质押比例, 申购看发行价 */
export function eventColumns(event: string): FieldSpec[] {
  const dateKey: Record<string, string> = {
    forecast: 'report_date',
    pledge: 'trade_date',
    ipo: 'apply_date',
  }
  const extras: Record<string, FieldSpec[]> = {
    forecast: [c('metric'), c('predict_type'), c('yoy_mid'), c('amount_low'), c('amount_high')],
    survey: [c('receive_way'), c('receive_object'), c('receive_place'), c('org_num')],
    holder_trades: [
      c('direction'),
      c('holder', { label: '股东名称', unit: 'text' }),
      c('change_ratio'),
      c('after_ratio'),
    ],
    pledge: [c('pledge_ratio'), c('pledge_deals'), c('pledge_cap'), c('industry')],
    ipo: [c('issue_price'), c('issue_shares'), c('issue_pe'), c('industry')],
  }
  const dateField = dateKey[event]
  return [
    c('code'),
    c('name'),
    c('notice_date'),
    ...(dateField ? [c(dateField)] : []),
    ...(extras[event] ?? []),
  ]
}

export function researchColumns(kind: ResearchKind, event?: string): FieldSpec[] {
  const specs = kind === 'events' ? eventColumns(event ?? 'forecast') : RESEARCH_COLUMNS[kind]
  const hidden = hiddenFor(kind)
  return specs.filter(spec => !hidden.has(spec.key))
}

/** 页面列: 声明顺序 + 上游新增字段兜底, 再剔掉 raw / 全空这类不该上屏的列 */
export function resolveResearchColumns(
  rows: Record<string, unknown>[],
  kind: ResearchKind,
  event?: string,
): FieldSpec[] {
  const hidden = hiddenFor(kind)
  const columns = resolveColumns(rows, researchColumns(kind, event))
    .filter(column => !hidden.has(column.key))
  return dropEmptyColumns(columns, rows)
}

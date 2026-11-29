/**
 * 参考数据四张表的列规范 —— 落盘字段 → 项目统一语义词。
 *
 * 列名见 ``services/reference_sync.py`` 的 ``*_SCHEMA``。``announce_date`` 在
 * 不同表里含义不同, 因此逐表覆盖: 估值/ST 是「数据日」(T 日数据 T+1 生效),
 * 申万是「计入日期」, 上市退市是「状态生效日」。
 */
import { fieldSpec, resolveColumns, type FieldSpec } from '@/lib/field-labels'

const c = (key: string, extra?: Partial<Omit<FieldSpec, 'key'>>): FieldSpec => fieldSpec(key, extra)

export const REFERENCE_COLUMNS: Record<string, FieldSpec[]> = {
  valuation_metrics: [
    c('symbol'),
    c('announce_date', { label: '数据日' }),
    c('close'),
    c('pe_ttm'),
    c('pb_mrq'),
    c('ps_ttm'),
    c('pcf_ttm'),
    c('trade_status'),
    c('is_st'),
  ],
  sw_industry_metrics: [
    c('symbol'),
    c('announce_date', { label: '计入日期' }),
    c('industry_code'),
    c('l1_code'),
    c('l2_code'),
    c('update_date'),
  ],
  st_metrics: [
    c('symbol'),
    c('announce_date', { label: '数据日' }),
    c('name'),
    c('st_type'),
    c('is_st'),
  ],
  lifecycle_metrics: [
    c('symbol'),
    c('announce_date', { label: '状态生效日' }),
    c('ipo_date'),
    c('out_date'),
    c('is_listed'),
  ],
}

export function resolveReferenceColumns(
  rows: Record<string, unknown>[],
  table: string,
): FieldSpec[] {
  const columns = resolveColumns(rows, REFERENCE_COLUMNS[table] ?? [c('symbol'), c('announce_date')])
  // 全列皆空的字段不上屏 (如申万表里未提供的 update_date)
  return columns.filter(column =>
    rows.some(row => row[column.key] != null && row[column.key] !== ''),
  )
}

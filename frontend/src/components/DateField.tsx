import { X } from 'lucide-react'

import { DatePicker } from '@/components/DatePicker'

interface DateFieldProps {
  label: string
  /** 交易日, YYYYMMDD (与东财 push2ex / datacenter 的入参口径一致) */
  value: string
  onChange: (value: string) => void
  placeholder?: string
  min?: string
  max?: string
  /** 允许清空; 缺省允许 */
  clearable?: boolean
}

/** YYYYMMDD → YYYY-MM-DD (DatePicker 内部契约) */
function toDash(value: string): string {
  const digits = value.replace(/\D/g, '')
  if (digits.length !== 8) return ''
  return `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`
}

/**
 * 表单里的日期字段: 日历弹层选日, 回填 YYYYMMDD。
 *
 * 与纯文本输入相比, 好处是杜绝 `2026113`/`2026/11/03` 这类口径漂移 ——
 * 上游 (涨停池 push2ex、东财 datacenter) 只认 8 位数字, 手输错一位就是
 * 空结果而不是报错, 用户很难自查。这里选日即回填固定格式。
 */
export function DateField({
  label,
  value,
  onChange,
  placeholder = '选择日期',
  min,
  max,
  clearable = true,
}: DateFieldProps) {
  const dashed = toDash(value)
  return (
    <div className="flex flex-col gap-1 text-[11px] text-muted">
      <span>{label}</span>
      <div className="flex items-center gap-1">
        <DatePicker
          value={dashed}
          onChange={next => onChange(next.replace(/-/g, ''))}
          min={min}
          max={max}
          placeholder={placeholder}
          displayValue={value || undefined}
          buttonClassName="!h-8"
        />
        {clearable && value && (
          <button
            type="button"
            onClick={() => onChange('')}
            aria-label={`清空${label}`}
            className="rounded-btn p-1 text-muted transition-colors hover:bg-elevated hover:text-foreground"
          >
            <X className="h-3 w-3" />
          </button>
        )}
      </div>
    </div>
  )
}

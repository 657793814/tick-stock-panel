# 回测问题审查与修正记录（2026-11-30）

> 📦 **已归档（审查报告）**：本文记录 2026-11-30 的回测问题排查结论与修正过程，不代表未列出的问题都已处理。
> 现行能力见 [功能手册](../features.md)；回测纪律与验证矩阵见 [`CONTRIBUTING.md`](../../CONTRIBUTING.md) §5.3 / §9。

状态：审查完成，按「先口径、后边界」顺序修正中（逐项状态见 §3）。

范围：`backend/app/backtest/`、`backend/app/api/backtest.py`、回测相关测试；文档与工作日志中的回测边界声明。

## 1. 审查方法

三路交叉核对：① CHANGELOG / docs / 操作说明书 / 工作日志中的历史记录；② 回测模块代码与测试中的 TODO、skip、注释自认的遗留；③ 对关键发现逐条读取源码验算，排除误报。

## 2. 已确认的代码问题

| # | 严重度 | 问题 | 位置 | 性质 |
| :-- | :-- | :-- | :-- | :-- |
| C1 | 高 | A 股印花税回测默认不计：配置未设 `stamp_tax_pct` 时返回 0，注释却写「默认单边 0.0005」；`markets.py`、挖掘、模拟盘均为 0.0005，回测收益相对偏高 | `backtest/engine.py:172-195`、`strategy.py:648`、`markets.py:59` | 注释与实现矛盾 + 跨模块口径不一致 |
| C2 | 中 | 分钟回退参考线只修了一半：代码注释自认 #388 只覆盖 `matrix_native` 显式传参路径，polars_expr / 长表路径仍靠代数剔除 `maN` 构造 | `backtest/matrix.py:2381-2397` | 已知遗留 |
| C3 | 中 | 步进优化 `train_days/test_days/step_days` 按自然日用 `timedelta` 切，默认值 252/63 看着像交易日但实得约 170/43 个交易日；同文件另有基于真实交易日的 `FoldScheme` 未用于 preview API | `backtest/walkforward.py:47-81,588-600`、`api/backtest.py:1102-1117` | 两套切分口径并存 |
| C4 | 中 | 折窗口数据覆盖只验「区间内至少一条行情」：`bisect_left` 命中首个交易日即算有效折，区间大面积缺 K 线仍进 OOS 复利 | `backtest/walkforward.py:361-369,394-405` | 与 §5.3「矩阵覆盖每个 fold 完整窗口」不符 |
| C5 | 中 | 分钟精确成交不校验数据完整性：非空数组即按精确成交取价，不验 bar 数量与交易时段覆盖 | `backtest/engine.py:1068-1077,1844-1898` | 与 §5.3 纪律不符 |
| C6 | 低 | `order_engine.py`（未接入生产，仅测试引用）三处 bug：滑点二次缩放把整笔成交价打折；持仓上限把本次数量加两遍且在账本变更后抛错；买入不校验现金允许负余额 | `backtest/order_engine.py:607-618,641-648,688-696` | 明确 bug |
| C7 | 低 | 健壮性边界：`PanelCache` single-flight 跟随者 `wait()` 无超时；worker 无总 wall-clock 超时、无重试；optimizer 暴露 `max_workers` 但强制串行；独立候选路径固定 100 股且不走现金/持仓约束 | `engine.py:296-347`、`worker.py:331-466`、`optimizer.py:353-369`、`engine.py:1258-1261,1704-1706` | 能力边界 |

## 3. 修正计划与状态

按「先口径、后边界」顺序，每项先补复现测试再改代码：

| # | 计划 | 状态 |
| :-- | :-- | :-- |
| C1 | 补 A 股默认印花税测试，统一回测 / 挖掘 / markets 口径；保留显式配置与旧 `fees_pct` 兼容语义 | 待处理 |
| C3 | 确认自然日切分是否为有意设计；若属口径 bug，让 preview 与实际折生成统一走真实交易日方案 | 待处理 |
| C5 | 分钟数据加载时校验 bar 数与交易时段覆盖，不足则降级日 K 口径并计入统计 | 待处理 |
| C4 | fold 覆盖校验从「至少一条」改为按窗口覆盖率判定，缺失折记 skipped | 待处理 |
| C2 | 让 polars_expr / 长表路径也显式传当日已知参考线，去掉对 enriched `maN` 代数剔除的依赖 | 待处理 |
| C6 | 修三处明确 bug 并补回归测试 | 待处理 |
| C7 | 评估改动面与风险；低风险项（超时保护、参数语义澄清）优先，涉及成交约束的按 §9 验证 | 待处理 |

## 4. 排除的误报

- `signal_ma_dead_5_20` 参考线公式 **正确**：`(sum19 - 4×sum4)/3` 正是 MA5=MA20 时的交叉价 `x=(sum19−4·sum4)/3`；常数序列代入得 10（参考价本身）而非差值 0。不要改。
- A 股印花税默认 0 在 `test_cost_model.py` 中被明确锁为「向后兼容：仅传 fees_pct 时无印花税」，属于有意设计；修正目标是**注释与跨模块口径**，不是删除兼容性。

## 5. 设计上已知的边界（非 bug，不在修正范围）

- 未来函数核查不是全时点无泄漏证明；内容指纹不是全量行情备份（[backtest-evidence.md](../backtest-evidence.md)）。
- 分钟回测依赖完整本地分钟 K + Pro+ 或等效源；上游 m1/m5/m60 有固定根数上限且不接受日期范围；港美股无分时。
- 参数优化 / 步进优化为 Beta；扩展数据仅数值型时序可进回测；财务数据 T+1；单次回测不混资产类型。
- 容器 VM 3.8GiB 下回测与挖掘共享限流容量 2，重任务并发仍有 OOM 风险。
- 挖掘 V1 不做分钟级优化；long-short spread 为理论价差。

## 6. 待确认、未闭环

- OOS 权重校准结论为「不可上线」（[权重校准记录](./stock-picker-weight-calibration.md)）；当前 enriched 仅 284 交易日，前提未满足，未用真实面板重检。
- `daily_health` 打断回测矩阵预热的状态已清空，但日志标注未复验。

## 7. 修正记录（2026-11-30）

| # | 处理 | 改动文件 |
| :-- | :-- | :-- |
| C1 | 不改行为（向后兼容测试已锁定），修正注释误导并写明跨模块口径差异：回测默认 0、挖掘/模拟盘 0.0005，对比时须显式传 `stamp_tax_pct` | `backtest/engine.py` |
| C3 | 不改行为（自然日为既有语义、测试锁定），在 `generate_folds` docstring 与操作说明书 §9.3 明确「自然日」口径，补 preview 接口引导 | `backtest/walkforward.py`、`操作说明书.md` |
| C5 | 加载层新增 `_minute_day_is_complete`（≥200 bar + 早盘/尾盘覆盖）；残缺日跳过并降级日K。补 3 条测试（残缺/缺早盘/完整日保留），同步更新 2 处夹具为完整日数据 | `backtest/engine.py`、`tests/backtest/test_minute_fill.py`、`test_minute_fill_asset_routing.py` |
| C4 | 新增纯函数 `window_date_coverage`（覆盖率下限 50%，<5 工作日的窗口不做判定）。接入时先尝试替换「区间内至少一条」的跳过判定，但发现与矩阵层 `prepare_matrix_optimization` 的边界检查冲突（短窗口折被提前放行后仍在矩阵层抛错），为保证一致性改为**只在 skipped 折上附覆盖率诊断**，不改变跳过判定。补 2 条纯函数测试 | `backtest/walkforward.py`、`tests/backtest/test_walkforward.py` |
| C6 | 三处 bug 全修：① `model is MarketImpactSlippage` 身份比较永假→参与度缩放从未生效，改 `isinstance` 且只缩放滑点项；② 持仓上限校验移到改账本前且不再双计；③ 买入现金不足在改账本前拒绝。补 3 条回归测试 | `backtest/order_engine.py`、`tests/test_order_engine.py` |
| C2 | **不修改**：回退路径已用 `(window·maN − close)/(window−1)` 剔除当根收盘，无前视；`test_polars_panel_minute_reference_strips_current_close` 已锁定。原描述「只修了一半」指显式传参更精确，非缺陷 | — |
| C7 | **不修改**：PanelCache 超时、worker 重试、optimizer 并行、独立候选 100 股均属性能/能力边界，不改变结果正确性，改动面大；留待独立排期 | — |

验证：回测相关测试全绿（详见 CHANGELOG 条目），ruff 新增行无错误，`git diff --check` 通过。

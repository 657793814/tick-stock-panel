# 多市场口径（A 股 / 港股 / 美股）

> 上层使用说明见 [功能手册](./features.md)，本仓库相对上游的增量与升级复核见 [开发与升级指南 §0](./secondary-development.md#0-本仓库演进基线)。

在多市场注册表之上接入**港股、美股**，与 A 股并列为三个市场：指数池、日 K 同步、市场环境、强度梯队、AI 复盘各有独立口径。**A 股（`cn`）路径、返回、存储目录名、行为一律不变**；新增能力全部以 `market` 参数（默认 `cn`）隔离，缓存按市场分离。

## 实现清单

| 能力 | 实现 | 关键接口 / 存储 |
| :--- | :--- | :--- |
| ① 全局市场切换 | `frontend/src/lib/market.tsx`（MarketProvider/useMarket/marketLabel）+ `lib/storage.ts`（`global-market` kv）+ `Layout.tsx` 顶部切换 chip + `MarketNotSupported.tsx` | 切换后各市场页面走对应市场数据/缓存 |
| ② 市场注册表 | `backend/app/markets.py`：`MarketMeta` / `ALL_MARKETS=[cn,hk,us]`；`market_of`、`normalize_symbol`、`get_market`、`exchanges_for`、`is_trading_now`、`has_limit`、`market_limit_pct`（委托 `app.price_limits`，港美股返回 None）、`stamp_tax_for`、`lot_size_for` | 港美股 `has_limit=False`；印花税 hk 双边 0.001/us 0 |
| ③ 港美股数据同步 | `POST /api/pipeline/run-market?market=hk\|us` → `daily_pipeline.run_market_sync`；标的走 `get_instruments_market` 维表；日 K 前复权（`adjust="forward"`，港美股无独立除权因子表）；enriched 由既有 `run_pipeline` merge-upsert 只重算该市场标的 | `instruments_index_{hk,us}/instruments.parquet`；`kline_daily` / `kline_daily_enriched`（本地按现状共享目录，见下） |
| ④ 港美股指数 | `backend/app/services/index_sync_market.py` + `api/indices_market.py`（router `/api/indices/market`，`market` Query 默认 `hk`）：港股 HSI/恒生科技/恒生国企/红筹/创业板 GEM/恒生综合；美股标普 500/纳斯达克/道琼斯/纳斯达克 100/VIX；腾讯多级兜底（day/newfqkline/qt 快照）+ 东财重试 | `kline_index_daily_{hk,us}`、`instruments_index_{hk,us}` |
| ⑤ 强度梯队 | `api/screener/limit-ladder?market=hk\|us`：20 日动量档位（≥3%/8%/15%/25%）、新高/动量/放量、60 日新高/新低、板块过滤（港美股板块缺失时降级为无板块过滤） | 替代连板梯队，market 参数透传 |
| ⑥ 市场环境 Regime | `api/regime/*` 支持 `market`，动量子维度替代投机，数据 `data/regime_{hk,us}` | market 参数透传 |
| ⑦ 看板总览 | 看板总览支持 `market` 参数 | 按市场路由总览数据/缓存 |
| ⑧ 港美股 AI 复盘 | 专用 system prompt（禁用涨停/连板）、NDJSON 流式、按市场隔离 + `GET /api/market-recap/market-data` 数据版复盘 | 市场隔离数据 |
| ⑨ 港美股选股门控 | 涨停类策略（`signal_limit_up`/`signal_broken_limit_up` 等）在 hk/us 自动过滤并提示；仅在明确 market 时才影响策略运行 | `api/strategy.py` run/run-all 门控；涨停类策略标记（tags 含涨停/连板） |
| ⑩ 回测市场印花税 | `backtest/engine.py`（MatcherConfig.market、`_stamp_tax_pct`）、`backtest/factor.py`（FactorConfig.market、`_round_trip_cost`）：显式 market 时用 `markets.stamp_tax_for` 覆盖策略自定义值（hk 双边 0.001、us 0）；market=None 时 A 股单边口径不变 | 矩阵缓存 `.backtest_matrix_cache_{market}` |
| ⑪ 个股关键价位 / market 路由 | 个股关键价位支持 market 路由 | 按市场路由 enriched 目录 |

## 本地存储口径适配（现状适配，非照搬参考目录结构）

- 本地 A 股只有单一 `kline_daily` / `kline_daily_enriched`（共用 `stock` 池），**无港美股独立目录**。为保持最小改动、不破坏共享 enriched 路径，港美股日 K/enriched 写入同一目录，由既有 `run_pipeline` merge-upsert 只对指定市场标的重算。
- 港美股个股维表单独存 `instruments_index_{hk,us}/instruments.parquet`，避免污染 A 股共用 `instruments` 池；`repository.get_instruments_market` 默认 `cn`，A 股行为不变。
- 港美股无成交额、无概念/行业、无分时（`/minute` 恒空）；美股指数历史仅快照标记 `snapshot:true`；涨停/连板策略在港美股不可用（已门控）。

## 当前边界与升级复核（诚实声明）

- **页面层**：看板、策略、回测、自选、市场环境、指数、数据页及复盘/分析类扩展页已读取 `useMarket` 并传 `market`；未接入的页面仍按 A 股（`cn`）口径展示。
- **接口层**：`overview` / `screener` / `regime` / `kline` / `abnormal` / `watchlist` / `stock_analysis` 等接口已接受 `market` 查询参数；其他接口保持上游 A 股默认行为。
- **能力边界**：港美股不支持涨停/连板类策略、分时与板块/概念行业数据；美股指数历史仅以 `snapshot:true` 标记快照。A 股路径、返回与存储目录名保持不变。
- **升级复核**：本章节为增量能力，合并上游后按 [演进与升级基线](./secondary-development.md#0-本仓库演进基线) 重新核对 `market` 透传与市场隔离行为。

> 本文由多市场扩展复刻工作沉淀，随后续集成推进更新。

# 页面数据来源地图 (Data Source Map)

本文回答一个问题：**每个页面展示的数据，实际来自哪个数据源**。当你在页面上看到
「龙虎榜」「资金流」「融资融券」等字样时，不要按字面推断来源——同名数据在项目里
可能存在**两条独立链路**。改任何消费方之前，先到这里核对真实调用链。

取数约定见 `CONTRIBUTING.md` §4（数据源插件化）。本文只描述现状，不描述设计意图。

## 1. 数据接入的四种通道

| 通道 | 入口 | 路由 |
| --- | --- | --- |
| ① 能力路由 · 行情数据集 | `daily` / `adj_factor` / `realtime` / `minute` / `depth5` / `financial` / `full_minute` | `设置 → 数据源 → 能力路由`，偏好字段路由到 TickFlow 或插件/自定义源 |
| ② 能力路由 · 事件类数据集 | `moneyflow`（个股资金流）/ `lhb`（龙虎榜）/ `margin`（融资融券） | 同一矩阵，`tf_provides=false`（TickFlow 不提供），默认路由 `eastmoney` |
| ③ 扩展数据 (ext_data) | `data/ext_data/` 下用户配置的表和列 | 板块轮动「资金流」等维度按「表id.列名」引用，不写死来源 |
| ④ 专有服务 | 复盘页龙虎榜、盘前风向标（fuyao） | 不走能力路由，服务内直接调用指定 provider，源不可用时明确降级 |

## 2. 页面 × 数据来源

| 页面 / 卡片 | 后端链路 | 实际来源 | 备注 |
| --- | --- | --- | --- |
| 复盘页「龙虎榜」卡片（全部/机构/游资三榜） | `/api/market-recap/dragon-tiger` → `services/dragon_tiger.py` | **fuyao（同花顺）专有** | 未配置 fuyao 时 `state=source_unavailable`，页面降级提示。**与东方财富插件的龙虎榜是两套数据，互不相通**（见 §3） |
| 复盘页「盘前风向标」卡片 | `/api/market-recap/auction-benchmark` → `services/auction_benchmark.py` | **fuyao 专有** | 竞价筛选名单 + 当日实际表现对照 |
| AI 复盘正文中的龙虎榜摘要 / 风向标摘要 | `services/market_recap.py` | **fuyao 专有** | 复用上两条链路；失败为空串，不阻断复盘主流程 |
| 「东方财富」页（龙虎榜 / 融资融券表） | `/api/eastmoney/*` → `services/eastmoney_sync.py` → `data/financials/{lhb_metrics,margin_metrics}` | **eastmoney 插件** | 手动同步（页面按钮或 `POST /api/eastmoney/sync/{table}`）；落盘后注册为「龙虎榜」「融资融券」因子组，T 日数据 T+1 生效 |
| 个股资金流（ext 因子列） | `scripts/ingest_moneyflow_factors.py` → `provider.get_moneyflow()` → ext_data timeseries | **eastmoney 插件** | 逐标的拉取，T-1 平移防前视；供选股/回测/板块轮动引用 |
| 板块轮动卡「资金流」维度 | `services/sector_rotation.py` 读用户选择的扩展数据列 | **ext_data**（不写死来源） | 候选是全部扩展表数值列；典型填充者是上面的东财 moneyflow 因子列，但完全取决于用户选择 |
| 日 K / 分时 / 实时快照 / 五档 / 财务 | 能力路由数据集（通道①） | 见设置页能力路由矩阵 | 默认 TickFlow；路由到插件（如 fuyao 声明 realtime/daily/adj_factor/financial，腾讯声明 minute）时以路由为准 |
| 侧栏指数条 / 市场总览指数 | `services/index_const.py` 固定四只核心指数 | 当前实时路由源 | 产品级固定契约，不走路由矩阵；自定义源经 `get_realtime_indices` 补充协议拉取，失败保留上轮缓存，无数据由本地日 K 兜底 |
| 市场主线（板块/概念识别） | `services/market_mainline.py` | **本地计算**（enriched 涨停梯队 + `ext_gn_ths` 概念成分快照） | 历史回看存在概念归属漂移（MEMBERSHIP_NOTE 随 API 返回） |
| 研究数据页（研报 / 涨停池 / 事件 / 宏观日历） | `/api/astock-research/query` → `services/astock_research.py` | 东财研报/涨停池/数据中心、华尔街见闻宏观日历（专有服务） | 不进能力路由、不落用户数据目录；请求失败返回 503，空结果返回空表 |
| 参考数据页（申万 / 估值 / ST / 上市退市） | `/api/reference/*` → `services/reference_sync.py` → `data/financials/{table}` | baostock（估值/生命周期）、申万公开 XLS、东财风险警示板 | 手动同步；落盘后注册为「估值」「风险警示」「行业变迁」「上市状态」因子组，按公告日门控（见 §8） |

## 3. 两个「龙虎榜」的区别

项目里同时存在两套龙虎榜，**不要合并，也不要假设可以互相替代**：

| | 复盘页龙虎榜（fuyao） | 东方财富页龙虎榜（eastmoney） |
| --- | --- | --- |
| 粒度 | 三榜视图：全部 / 机构（含机构 4 字段）/ 游资席位表 | 按日全市场上榜明细（同一标的多条上榜原因取净额绝对值最大一条） |
| 缓存 | 按日落 JSON（`data/dragon_tiger/`） | Parquet（`data/financials/lhb_metrics/`） |
| 用途 | 复盘叙事、AI 复盘上下文 | 因子组（T+1 生效）、页面表格 |
| 取数形态 | 复盘卡片一次取齐 | 单日 1 请求，手动同步，逐日节流 1.2s |
| 未配置时 | `source_unavailable` 明确降级 | 页面提示点「同步」拉取 |

两者字段结构、榜单口径、缓存方式都不同。若未来要把 fuyao 龙虎榜接入 `lhb` 能力路由
作为候选源，需先统一数据集契约（当前 fuyao 侧是专有服务形态，未声明 `lhb` 数据集）。

## 4. 腾讯行情插件的现状

`backend/app/plugins/tencent/` 已内置，免注册免 token，路由数据集为
**minute / realtime / depth5 / daily**：

- **minute**：ifzq mkline，单标的 m1 约 482 根 ≈ 2 交易日，逐日增量落盘可累积历史；
- **realtime / depth5**：qt.gtimg.cn 批量快照（≤50 只/请求，快照自带买卖五档）。
  上游**无法枚举全市场标的**——`get_realtime()` 不带标的列表时明确抛错（fail-closed），
  全市场快照轮询请路由到可枚举的源；自选补拉（`get_realtime_symbols`）、
  指数快照（`get_realtime_indices`）与五档按需拉取正常可用；
- **daily**：ifzq fqkline 不复权（与除权因子管线口径对齐），单标的 count 模式
  （实测 ≤700 根，窗口按 450 日历日切片），全市场一轮 5600+ 请求，适合增量与小池子；
- 分时/前复权日 K 仍为 `raw()` 按需直取。
- 公开接口无 SLA，逐批/逐标的节流，失败 fail-closed 不静默跨源。

## 5. 新浪财经插件的现状

`backend/app/plugins/sina/` 已内置，免注册免 token，能力边界以**新浪财经公开 API**
为准，规划与实测见 `external-project-capability-analysis/sina-data-source-plan.md`。

路由数据集为 **realtime / depth5 / daily / minute / full_minute / financial / adj_factor**：

- **realtime**：`Market_Center.getHQNodeData` 分页枚举全市场（沪深北，80 只/页），
  原生携带换手率/PE/PB/总市值/流通市值，映射为 realtime 附加列
  `market_cap_wan_yuan` / `float_market_cap_wan_yuan` / `pe` / `pb`；
  按标的补拉与核心指数补拉走 `hq.sinajs.cn/list=`；
- **depth5**：`hq.sinajs.cn` 行情行 `[10..29]` 自带买卖五档，上游量单位为**股**，
  provider 边界 `/100` 转项目契约的手；失败 fail-closed，不跨源回退；
- **daily / minute**：`CN_MarketData.getKLineData` 单标的 count 模式，原始价、量股→手，
  分钟 `amount` 为上游元值，日线 `amount` 由股数×收盘价推算；上游不接受日期范围，
  日线按窗口切片、分钟按 1m 深度约 5 交易日保守声明；provider 给不复权原始价，
  复权由本源 `adj_factor` 或其他因子源 + enriched 管线完成；
- **full_minute**：新浪无批量端点，逐标的 1m 当日窗口（修复轮 `get_intraday_batch`
  + 增量轮 `get_intraday_latest`），全市场一轮约 10 分钟量级；个别标的失败记日志跳过，
  偶缺分钟不插值；
- **financial**：三大报表（`vDOWN_*`）、财务指标（`vFD_FinancialGuideLine`）与历史股本
  （`vCI_StockStructure`）映射为项目 canonical 列。报告期经四类财报公告页
  （`vCB_Bulletin`）建立 `announce_date` 门控，**无公告映射的报告期不产出**（防未来函数）；
- **adj_factor**：新浪 qfq（累计除数）与 hfq（累计乘数）同日乘积为全期总因子，据此反推
  项目单事件 `ex_factor`；仅沪深个股，北交所（上游 404）与基金（s/u 等差折算口径）不产出；
- **估值字段**为上游即时快照，只作展示与 `raw("valuation")` 直取；项目 `pb_latest`
  因子固定 `close / bps`，不得用上游 `pb` 替换；
- **同花顺协作**：同花顺财务路由无股本接口，其 `get_financials("shares")` 显式委托
  新浪股本历史（能力互补，非失败回退），三表与指标仍由同花顺提供；
- 上游需 `Referer: https://finance.sina.com.cn`，行情/F10 页面 GB18030 编码，公开接口无 SLA。

## 6. 事件类能力的路由注册（2026-11-28 起）

`moneyflow` / `lhb` / `margin` 已注册进能力路由矩阵（`data_providers/capabilities.py`，
声明 `tf_provides: false`）：

- 设置页「能力路由」新增三张卡片（资金流 / 龙虎榜 / 两融），默认路由 eastmoney，
  候选/置灰/门控语义与行情能力一致；
- TickFlow 不提供这三类数据，任何档位都不会出现在候选里；偏好非法值由 preferences
  getter 回退 `eastmoney`（不是 tickflow）；
- **资金流候选源**：eastmoney（provider 方法 `get_moneyflow`）；
- 取数形态差异（moneyflow 逐标的 / lhb·margin 按日全市场）见
  `docs/plugin-development.md` 事件数据集契约。

## 7. 研究数据扩展（通道④专有服务）

`backend/app/custom/astock_research.py` + `services/astock_research.py` +
`frontend/src/custom/astock-research/` 提供四类只读查询：

- **研报**：东财 reportapi，取标题/机构/评级/三年 EPS 与 PDF 链接；
- **涨停池**：东财 push2ex 四池（涨停/炸板/跌停/昨涨停），价格原始值 `/1000`，金额单位为元；
- **事件驱动**：东财 datacenter 五类报表（业绩预告/机构调研/增减持/质押/新股申购），
  复用 `fetch_datacenter` 的翻页与节流，失败返回 `None` 后由服务层转 503；
- **宏观日历**：华尔街见闻接口按 7 天切片，按 id 去重，校验返回区间与重要度。

实现口径参考 `a-stock-data`，代码为本仓库独立编写，不复制上游文件。所有查询按参数
分级缓存（涨停池 30 秒，其余 10 分钟），空结果与请求失败分开，不写用户数据目录，
不参与行情能力路由；因此不产生跨源静默回退。

## 8. 参考数据（通道④专有服务）

`backend/app/custom/reference_data.py` + `services/reference_sync.py` +
`frontend/src/custom/reference-data/` 提供四张点时因子表。落盘位置与财务/东财日频表
一致：`data/financials/{table}/part.parquet`，由 `backtest/fundamentals.py` 统一门控
（日频表 T 日数据 T+1 生效；报告期式表按公告日次日起前向填充）。

| 表 | 来源 | 字段 | 口径边界 |
| --- | --- | --- | --- |
| `valuation_metrics` | baostock `query_history_k_data_plus` | `pe_ttm` / `pb_mrq` / `ps_ttm` / `pcf_ttm` / `trade_status` / `is_st` | `adjustflag=3` 不复权，与项目日 K 原始价同口径；**不支持北交所**（服务端 10004011，登录前跳过）；负 PE 保留，不截断 |
| `sw_industry_metrics` | 申万研究 `StockClassifyUse_stock.xls` | `industry_code` / `l1_code` / `l2_code`（6 位） | `announce_date` = 计入日期；官方只发代码不发中文名，**不做名称推测**；一级 = 前 2 位 + `0000`，二级 = 前 4 位 + `00` |
| `st_metrics` | 东财风险警示板（沪深）+ 北交所全表名称筛 | `is_st` / `st_type` / `name` | 单页硬上限 100，按 `total` 翻页；风险警示板含退市整理等非 ST 名称，标为「风险警示」而非漏掉 |
| `lifecycle_metrics` | baostock `query_stock_basic` | `ipo_date` / `out_date` / `is_listed` | 上市事件 `announce_date = ipo_date - 1`（上市首日即可见 1）；退市事件 `announce_date = out_date`，次日起 `is_listed=0` |

对外端点：`GET /api/reference/status`、`GET /api/reference/data/{table}`、
`GET /api/reference/sw?symbol&date`、`GET /api/reference/st?date`、
`GET /api/reference/lifecycle?symbol`、`POST /api/reference/sync/{table}`（后台线程）。

同步为逐标的串行（估值/生命周期），`limit` 可先小批量验证；所有上游失败
fail-closed：保留旧数据并把失败计数返回，不写空表。申万站点在部分网络环境会因
本机 CA 或代理出现 SSL 握手失败，此时明确报错并提示升级 certifi / 检查代理。

## 9. 改动核对清单

新增页面或数据消费方时：

1. 在本文 §2 表格登记：页面、后端链路、实际来源、降级行为。
2. 若引用的是通道①②，必须通过能力路由矩阵（`usable`）做门控，不硬编码源名。
3. 若属于通道④专有服务，必须给出源不可用时的明确降级态（参照复盘页 `source_unavailable`）。
4. 同名数据出现多条链路时，在文中显式写清区别（参照 §3 两个龙虎榜）。

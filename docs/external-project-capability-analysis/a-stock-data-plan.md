# a-stock-data 能力分析与整合方案

> 分析对象：`/Users/liuzuodong/Documents/workspace/a-stock-data`（只读分析，未修改）。
> 目标项目：本仓库 `tick-stock-panel`。
> 状态：**方案已确认，阶段一已实施**。用户确认：先落地本文档，再按阶段实施；**只借鉴端点与口径、自行实现**，不复制上游 Apache-2.0 代码，并吸收其工程特色。
> 遵循 `AGENTS.md`、`CONTRIBUTING.md`、`docs/secondary-development.md`。

## 0. 结论摘要

| 项 | 结论 |
| :--- | :--- |
| 对象形态 | 自包含 Skill：`SKILL.md` 7,821 行 / 91 个内嵌 Python 块 / 约 187 个函数定义；5 个测试文件、227 个测试方法。**没有可 import 的包或运行时服务** |
| 规模 | 15 层、87 个端点（82 主 + 5 备胎）、34 个来源；除 iwencai 外免注册免 Key |
| 整合方式 | 按**数据源**归并到现有 `tencent` / `sina` / `eastmoney` 插件；非行情数据走已存在的后端/前端扩展注册。**不新建平行数据层、不改核心主链路** |
| 分级 | 阶段一 L2（零核心源码改动）；阶段二 L2/L3；阶段三仅工程规范 |
| 代码来源 | **自行实现**：阅读上游文档/代码确认端点、字段、单位与边界后，按本仓库风格重写；不复制代码，不引入 Apache-2.0 文件 |
| 许可证 | 上游 Apache-2.0、本仓库 MIT 且计划未来 AGPL + 商用双授权。本方案不复制上游代码，仅保留“能力来源与口径参考”的出处说明 |

## 1. a-stock-data 能力地图

### 1.1 十五层与代表端点

| 层 | 代表端点 | 主要来源 | 与本项目关系 |
| :--- | :--- | :--- | :--- |
| 1 行情 | `tencent_quote` / `tencent_kline` / `tdx_daily_package` / `tencent_ticks` / `sina_adjust_factor` / `baidu_kline_with_ma` | 腾讯、通达信官网、新浪、百度 | 部分重叠：日 K、m1、实时、五档已有；**m5~m60、全市场盘后包、逐笔、免费复权因子缺** |
| 2 研报 | `eastmoney_reports` / `download_pdf` / `eastmoney_industry_reports` / `ths_eps_forecast` / `sina_research_reports` / `iwencai_search` | 东财、同花顺、新浪 | 本项目无研报能力 |
| 3 信号 | `ths_hot_reason` / `hsgt_realtime` / `eastmoney_concept_blocks` / `eastmoney_fund_flow_minute` / `lockup_expiry` / `board_fund_flow` | 同花顺、东财 | 资金流/龙虎榜已有；题材归因、北向、解禁、板块资金流缺 |
| 4 资金/筹码 | `margin_trading` / `block_trade` / `holder_num_change` / `dividend_history` / `stock_fund_flow_120d` / `chip_distribution` / `etf_shares` | 东财、交易所、本地 | **筹码分布已在 `indicators/levels.py` 实现，禁止重复移植**；其余缺 |
| 5 新闻 | `eastmoney_stock_news` / `cls_telegraph` / `wallstreetcn_lives` / `cctv_news` | 东财、财联社、华尔街见闻、央视网 | 新闻页当前走 fuyao（需 Key）；免费来源缺 |
| 6 基础数据 | `baostock_valuation_history` / `baostock_stock_basic` / `sw_industry_history` / `st_stock_list` / `sina_financial_report` | baostock、申万、新浪、东财 | 三表/股本已有；估值历史、退市日、行业变迁、ST 名单缺 |
| 7 公告 | `cninfo_announcements` | 巨潮 | 公告全文/PDF 缺 |
| 8 打板 | `em_zt_pool` / `em_zb_pool` / `em_dt_pool` / `em_yzt_pool` / `ths_limit_up_pool` / `em_stock_monitor` / `em_price_anomaly` | 东财、同花顺 | 连板梯队由本地 enriched 计算；原始四池与题材/封板字段缺 |
| 9 ETF 期权 | `sina_option_codes` / `sina_option_tquote` / `sina_option_greeks` | 新浪 | 新资产类别，首期不做 |
| 10 舆情互动 | `cninfo_irm` / `ths_hot_list` / `em_hot_rank` / `sse_e_interaction` | 巨潮、同花顺、东财、上证e互动 | 缺 |
| 11 宏观利率 | `pboc_social_financing` / `nbs_pmi` / `chinabond_yield_curve` / `repo_fixing_rates` / `lpr_history` / `macro_calendar` | 央行、统计局、中债、货币网、东财、华尔街见闻 | 缺 |
| 12 指数日历 | `index_constituents` / `index_weights` / `index_valuation` / `trading_calendar` | 中证、国证、深交所 | 缺 |
| 13 期货大宗 | `futures_daily` / `options_daily` / `futures_position_rank` / `futures_kline` / `a50_futures` / `sge_spot` | 五家期货交易所、新浪、上金所 | 新资产类别，首期不做 |
| 14 事件驱动 | `earnings_forecast` / `institution_survey` / `holder_trades` / `share_buyback` / `equity_pledge` / `ipo_calendar` | 东财 datacenter | 缺 |
| 15 可转债 | `convertible_bonds` | 东财 | 新资产类别，首期不做 |

### 1.2 值得吸收的工程特色

1. **源优先级**：腾讯/交易所官方优先，东财只取独有数据；东财统一走限流入口，串行 + 抖动，不并发轰炸。
2. **静默失败治理**：明确区分“确实没有数据”与“接口坏了”；旧北交所代码会返回僵尸行情却 HTTP 200，因此上游加了 `is_stale` 标志和直接报错边界。
3. **口径边界**：科创板成交量单位是股不是手；基金复权要读 `s/u` 而非只看 `f`；腾讯分钟线第 7 字段是换手率基点不是成交额；分钟量次日才回填精确股数；分钟时间统一北京墙钟。
4. **防未来函数**：申万行业变迁史替代当前行业归属；报告期与公告日分离；不支持的市场直接拒绝，不用推测值填充。
5. **验证纪律**：测试从 `SKILL.md` 抽取发布代码块执行，不维护第二份实现；记录各源真实边界日期（通达信盘后包 2021-08-16 起、2022-05-06 前无北交所等）。

## 2. 与当前项目的差距和取舍

### 2.1 已具备，禁止重复建设

- 日 K / 分钟 K / 实时 / 五档 / 财务及能力路由矩阵：`backend/app/data_providers/capabilities.py`、`backend/app/plugins/{tencent,sina,eastmoney,fuyao,tdxquant}/`。
- 筹码分布：`backend/app/indicators/levels.py`（换手率衰减模型、POC/成本区），与 a-stock-data 的 CYQ 属同类能力。
- 资金流 / 龙虎榜 / 两融：`eastmoney` 插件 + `services/eastmoney_sync.py`；复盘页另有 fuyao 龙虎榜，两套口径不可合并。
- 新闻页：`backend/app/services/news.py` + `frontend/src/custom/news/`，走 fuyao。
- 连板梯队：`frontend/src/custom/limit-ladder/`，基于本地 enriched 与扩展字段。

### 2.2 首期整合目标

| 优先级 | 能力 | 接入点 | 分级 |
| :--- | :--- | :--- | :--- |
| P0 | 腾讯 m5/m15/m30/m60 多周期 K 线 | 扩展 `plugins/tencent` 的 `raw('minute_bars')`；**路由存储只有 1m 维度，多周期进路由需新增 freq 维度，属 L3 暂缓** | L2（直取） |
| P0 | 新浪 qfq/hfq → 项目 `ex_factor` | 扩展 `plugins/sina`，声明 `adj_factor` | L2 |
| P0 | 研报 / 公告 / 事件驱动 / 涨停四池 / 板块资金流 / 热榜 / 宏观日历只读查询 | 新增 `backend/app/custom/astock_research.py` + `services/astock_research.py` + `frontend/src/custom/astock-research/` | L2 |
| P1 | 通达信官网全市场盘后包 → 日 K 深回填 | 新插件声明 `daily`，实现 `iter_daily` 接现有 `kline_sync` | L2 |
| P1 | 申万行业变迁史 / 估值历史 / ST 与退市日 | 日频表 + `announce_date` 门控，进现有因子机制 | L2/L3 |
| P2 | 腾讯逐笔 `tick` 数据集 | 需新增数据集与存储契约 | L3，暂缓 |
| P2 | 期货 / ETF 期权 / 可转债 | 需扩 `market` 注册表与资产类型 | L3，暂缓 |
| P2 | iwencai 语义检索 | 需 API Key，非零鉴权 | 暂缓 |

## 3. 分阶段实施计划

### 阶段一（L2，零核心源码改动）

1. **腾讯多周期分钟 K**：按上游端点路径、字段顺序与 m5/m15/m30/m60 参数口径自行实现，通过 `raw('minute_bars')` 返回归一后的标准行；分钟时间为北京墙钟 naive，量与额按项目契约归一；科创板 688/689 的 K 线成交量由股转手。路由分钟存储目前没有 freq 维度（`kline_minute/**/*.parquet` 不按频率分区），因此**不把多周期混入 1m 路由**；`iter_minute` 收到非 1m 时明确报错。固定样本测试字段顺序、窗口、单位与失败语义。
2. **新浪复权因子**：按新浪因子端点口径自行实现 qfq/hfq 序列解析与 `ex_factor` 推导，声明 `adj_factor` 数据集；固定样本验证因子与本地日 K 复权结果一致；不得自行在 provider 内对日 K 复权。
3. **研究数据扩展**：完全复用已验证存在的扩展入口——后端 `registrar.include_router`（`backend/app/custom/eastmoney.py` 为范本）、前端路由/导航注册与 `stock-preview.tabs` 插槽（`docs/secondary-development.md` §3.2）。服务层统一参数校验、缓存 TTL、失败隔离与 fail-closed；前端不直接请求外部接口。

### 阶段二（L2/L3，按价值排序）

4. **通达信官网盘后包**：新增独立插件声明 `daily`，以 `iter_daily` 按日吐出标准帧，接现有 `kline_sync` 落盘；先验证日期覆盖（2021-08-16 起、2022-05-06 前无北交所文件）、代码格式、成交额校验与失败路径。
5. **历史与事件因子**：申万行业变迁史、估值历史、ST/退市日按日频表 + `announce_date` 门控接入 `backtest/fundamentals.py` 机制；报告期不得提前泄露。
6. **暂缓项**：逐笔、期货/期权/可转债、iwencai。

### 阶段三（工程规范，无运行时风险）

7. 在本文沉淀端点契约表、单位对照、边界日期、降级矩阵和“从文档抽取测试”的纪律，作为后续外部项目整合模板。

## 4. 数据契约红线（实施时逐条验证）

- 比例：自定义实时入口 `change_pct` / `turnover_rate` 为小数制；enriched `turnover_rate` 为百分数；禁止按数值大小启发式换算。
- 价格：provider 日 K 给**不复权原始价**；复权由 `adj_factor` + enriched 管道处理；科创板成交量单位为股，需转手。
- 时间：A 股统一北京时间；分钟 `datetime` 为北京墙钟 naive；交易日按实际交易日，不用自然日替代。
- 市场：北交所边界（腾讯 K 线不含北交所、baostock 不支持北交所）必须显式拒绝或跳过，不能用沪深数据顶替。
- 未来函数：行业分类、ST、股本、公告等历史状态按公告日生效；无公告日不产出。
- 空数据 vs 失败：接口报错、字段缺失、结构变化必须明确失败/告警，不静默返回空数据，也不跨源偷换口径。

## 5. 验收方式

- 后端：受影响模块定向 `pytest`（含固定样本数值断言、空数据、错误与边界用例）、`ruff check`。
- 前端：任何 TS/组件/API 类型变化执行 `pnpm build`；扩展页覆盖加载、空、错、无权限状态。
- 全链路：`git diff --check`；核对 `docs/data-source-map.md` 登记；不提交、不推送。
- 测试不依赖真实网络与 Key；联网探测只作为人工验证记录，不进单测。

## 6. 来源与许可说明

- 能力参考：[a-stock-data](https://github.com/simonlin1212/a-stock-data) v3.10.5（Apache-2.0），本地只读路径 `/Users/liuzuodong/Documents/workspace/a-stock-data`。
- 本方案**不复制其代码**；实现为本仓库独立编写，保留来源说明仅用于说明端点与口径参考。
- 本仓库仍按 `CONTRIBUTING.md` §14 的 DCO + 再许可授权执行；本方案不改变许可证。

## 7. 阶段一实施记录

| 项 | 落地位置 | 关键口径 |
| :--- | :--- | :--- |
| 腾讯 K 线成交量单位 | `plugins/tencent/provider.py` | 科创板 688/689 上游给股，边界 /100 转手；588 科创 ETF 不在例外 |
| 腾讯多周期直取 | `plugins/tencent/provider.py` 的 `raw('minute_bars')` | m1/m5/m15/m30/m60 归一为同形标准行；未知周期报错，不静默退回 m1；路由存储仍只支持 1m |
| 新浪复权因子 | `plugins/sina/client.py` + `provider.py` | qfq/hfq 累计因子反推单事件 `ex_factor`；北交所/基金不产出；声明 `adj_factor` 进能力矩阵 |
| 研究数据扩展 | `services/astock_research.py` + `custom/astock_research.py` + `custom/astock-research/` | 研报/涨停池/事件驱动/宏观日历只读查询；失败 503、空数据空表、分级缓存、不落用户数据目录 |

验证：`backend/tests/test_tencent.py`、`test_sina.py`、`test_astock_research.py` 定向测试全过；
`ruff check` 通过；前端 `pnpm build` 通过。未做外部接口联网验证，未提交代码。

## 8. 阶段二实施记录

| 项 | 落地位置 | 关键口径 |
| :--- | :--- | :--- |
| 通达信全市场盘后包 | `plugins/tdx_g4day/` | 官网增量包 `.cod` + `.md1` 二进制解析，按日吐出标准帧；2021-08-16 起、2022-05-06 前无北交所文件；包缺失/非交易日 fail-closed |
| 分钟仓储频率维度 | `tickflow/repository.py`、`services/kline_sync.py`、`api/kline.py` | 1m 沿用旧 `kline_minute/`（schema 不变）；m5~m60 落 `kline_minute_multi/freq=X/date=Y` 并带 `freq` 列；非法周期 400/ValueError，不静默按 1m |
| 估值历史 / ST / 上市退市 | `services/reference_sync.py` + `custom/reference_data.py` + `custom/reference-data/` | 落 `data/financials/{table}`，接 `backtest/fundamentals` 门控：估值日频 T+1、ST 覆盖后未命中填 0、申万按计入日前向填充、生命周期按上市/退市事件翻转 |
| 因子目录 | `factors/registry.py` + `backtest/fundamentals.py` | 新增 8 个点时因子（PE/PB/PS/PCF、ST、申万一二三级代码、是否在市）；目录 90 → 98，批量请求上限 96 → 128 |

联网冒烟（人工，未进单测）：baostock 估值 3 只小样本成功（北交所跳过 1 只）、生命周期
2 只成功、东财 ST 名单 378 只（沪深 375 + 北交所 3，验证了单页 100 条的翻页修复）；
申万 XLS 在本机因证书链/代理 SSL 失败，服务层给出可操作报错，未写入任何数据。

## 9. 阶段二后续修正（展示与口径）

| 项 | 落地位置 | 关键口径 |
| :--- | :--- | :--- |
| 研究数据页重做 | `frontend/src/custom/astock-research/Page.tsx` + `columns.ts` | 列名走 `lib/field-labels` 语义词典（不再直出 `peTTM`/`ltsz`）；来源显示中文（东方财富/华尔街见闻）；数值右对齐、涨跌幅红涨绿跌；空列自动隐藏 |
| 交易日日历 | `components/DateField.tsx` + `DatePicker.displayValue` | 选日回填 `YYYYMMDD`（与东财 push2ex/datacenter 入参同格式）；收盘前默认退到上一工作日，避免「今天 0 家涨停」误导 |
| 事件驱动口径修复 | `services/astock_research.py` | 业绩预告的区间过滤改按 **公告日 NOTICE_DATE**（原按报告期 REPORT_DATE，导致近一周查询恒为空）；新增各事件类型的语义明细列（预告指标/类型/幅度、接待方式、增减持比例、质押比例、发行价等） |
| 参考数据页 | `frontend/src/custom/reference-data/Page.tsx` + `columns.ts` | 表头中文化、新增四表数据预览、ST/申万日期改用日历选日 |
| baostock 部署 | `backend/pyproject.toml` / `uv.lock` | 依赖已入锁；已构建的 Docker 镜像需 `docker compose build` 重编，或在运行容器 `/app/.venv` 内补装（本次现场处理：`uv pip install --python /app/.venv/bin/python baostock`），否则估值/生命周期同步报「未安装 baostock」 |

验证：`tests/test_astock_research.py`（25 项）、`test_reference_sync.py` 全过，`ruff check` 通过，
前端 `pnpm build` 与 `field-labels.test.ts` 通过；容器内实测估值 3 只 20 行、生命周期 2 只、
ST 378 只、涨停池 417 行、业绩预告区间 6 行、宏观日历 178 条。

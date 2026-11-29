# 新浪财经数据源接入规划

> 状态：已落地。规划与实测日期 2026-11-28（含 2026-11-28 补充调研）。
> 数据源：新浪财经公开 API（免注册、免 token），覆盖行情、五档、日/分钟 K、全量分钟、财务、股本、估值。
> 目标项目：本仓库 `tick-stock-panel`（fork）。
> 本文遵循 `CONTRIBUTING.md` §4 数据源插件化、能力矩阵契约，以及 `docs/secondary-development.md` 的分级原则。
> 能力边界以**新浪财经实际提供的接口**为准，不依赖任何第三方抓取项目。

---

## 0. 结论摘要

| 项 | 结论 |
| :--- | :--- |
| 方案分级 | **L2**：新增/扩展内置插件 `backend/app/plugins/sina/`，复用既有 provider / 能力矩阵 / 偏好路由，不改核心链路 |
| 路由数据集 | `realtime`（全市场枚举 + 按标的补拉 + 指数补拉，含原生市值/PE/PB）、`depth5`、`daily`、`minute`、`full_minute`、`financial` |
| 同花顺协作 | 同花顺（`fuyao`）财务路由缺股本 → 其 `get_financials("shares")` 显式委托新浪股本历史（能力互补，非失败回退）；同花顺仍提供三表/指标 |
| 不声明路由 | 事件类（无对应能力）、`shares`（注册表无该能力槽位，作为 financial 子表落盘）；`adj_factor` 于阶段一补充后已声明（见文末更新记录） |
| 核心源码改动 | **无**（插件自动发现；偏好白名单自动包含已注册插件）；仅插件内、前端标签与文档登记 |
| 失败语义 | 路由/财务/日 K 请求失败 fail-closed（`ProviderRequestError`）；全量分钟逐标的失败隔离（记日志跳过，不让一只坏标的毁掉全市场轮次） |

---

## 1. 新浪财经 API 能力地图（真实请求实测）

所有端点均需 `Referer: https://finance.sina.com.cn`；行情/F10 页面为 GB18030，数据中心接口为 JSON。

| 端点 | 能力 | 格式 | 实测结论 |
| :--- | :--- | :--- | :--- |
| `hq.sinajs.cn/list=<code>[,<code>_i]` | 实时快照 + 买卖五档 + 时点股本/财务附行 | GB18030 JS | 通。单/批量、沪深北、指数均可用；无效代码返回空串 |
| `Market_Center.getHQNodeData` | **全市场分页行情 + 市值/PE/PB/换手率** | JSON | 通。`node=hs_a` 覆盖沪深北；`per`(PE)、`pb`、`mktcap`/`nmc`(万元)、`turnoverratio`(%)。也用于 `full_minute` 全市场股票池枚举 |
| `vDOWN_BalanceSheet / ProfitStatement / CashFlow` | 三大报表（历史各报告期） | TSV (GB18030) | 通。首行 `报表日期`(YYYYMMDD 列表)，`单位` 行标注元/万元，中文科目逐行；日 K 深度 `datalen` 1800 可用、2000 返回空 |
| `vFD_FinancialGuideLine` | 财务指标（EPS/BPS/ROE 等） | HTML | 通。每年一页，`typecode`（如 `financialratios40`=摊薄 EPS、`financialratios85`=每股净资产、`financialratios62`=加权 ROE）为稳定键 |
| `vCI_StockStructure(/History)` | 股本结构与历史变动 | HTML | 通。**同一页面多列区块**给出 `·变动日期`、`·公告日期`、`·总股本`、`流通A股` 等；单位万股 → 项目股本口径股 |
| `vCB_Bulletin` (`page_type=ndbg/yjdbg/sjdbg/zqbg`) | 财报公告日 | HTML | 通。四类分类页可稳定映射报告期→首披公告日（实测 4 只样本覆盖 2017–2026 各报告期） |
| `CN_MarketData.getKLineData` | 日 K / 分钟 K | JSON | 通。`scale=240` 日线、`scale=1/5/15/30/60` 分钟线；日线 `datalen≤1800`，1m `datalen≤1500`；1m 每日约 238 根（偶缺分钟），无日期范围参数 |

### 1.1 K 线字段与单位（关键口径）

```json
// scale=240
{"day":"2026-11-27","open":"1469.990","high":"1481.410","low":"1452.990","close":"1472.360","volume":"3980835"}
// scale=1 / 5（分钟行额外自带 amount）
{"day":"2026-11-27 14:55:00","open":"1479.000","high":"1479.850","low":"1478.470","close":"1478.900","volume":"31220","amount":"46178408.4648"}
```

- `volume` 实测为**股**（`amount/volume ≈ close`），项目契约 `手` → `/100` 转手；
- 分钟 `amount` 上游直接给**元**，优先透传；日线无 `amount`，按 `volume(股) × close` 推算并注明；
- `day` 为北京墙钟 naive，分钟帧按项目契约保持 naive（入口守卫归一到 +08:00）；
- 1m 单日实测 238/240 根，`13:00`、`14:59` 等个别分钟可能缺失 → 全量分钟按"有则落盘"处理，不做插值伪造。

### 1.2 财务/股本口径

- 股本结构页面按列区块组织：每个区块 5 列，`·变动日期`(YYYYMMDD) 与 `·公告日期`(YYYYMMDD) 提供时点门控；`总股本`/`流通A股` 单位万股 → `×10000` 转股；
- `_i` 附行股本 `(万股)` 是**时点快照**，只作诊断；历史股本用 `vCI_StockStructure` 的公告日期门控；
- 项目财务因子严格晚于 `announce_date` 生效（`fundamentals.py`），报告期冒充公告日会引入未来函数；
- 公告映射只接受四类财报标题（`YYYY年年度报告/一季度报告/中期报告/三季度报告`），同报告期取最早公告日（首披），解析失败即跳过该期，不用报告期冒充。

---

## 2. 能力映射与取舍

| 新浪能力 | 项目数据集/接口 | 本期落地 | 理由 |
| :--- | :--- | :--- | :--- |
| 实时行情 + 五档 | `realtime` / `depth5` | **路由** | Market_Center 可无参枚举；hq 按标的补拉与指数；量股→手 |
| 市值/PE/PB（`Market_Center`） | realtime 附加列 + `raw("valuation")` | **路由/直取** | 即时估值快照，仅展示层透传，不覆盖 `close/bps` 因子口径 |
| 日 K（`scale=240`） | `daily` | **路由** | 原始价、单标的 count 模式；`iter_daily` 流式；除权因子独立路由（需另配，如 fuyao） |
| 分钟 K（`scale=1`） | `minute` | **路由** | `iter_minute` 逐标的；1m 深度约 6 交易日，不声明 `minute_history_days` 超过 5 |
| 全量分钟（逐标的 1m） | `full_minute` | **路由** | 无批量端点：`get_intraday_batch` 修复轮 + `get_intraday_latest` 增量轮，逐标的 0.12s 节流；全市场一轮约 10 分钟量级 |
| 三大报表 + 财务指标 | `financial` 路由 + `raw("financial")` | **路由** | 用四类公告页建立 `period_end → announce_date`；无映射的报告期不产出（fail-closed） |
| 股本历史（变动日/公告日） | `financial` 子表 `shares` + `raw("shares")` | **路由** | `get_financials("shares")` 输出 canonical `float_shares/total_shares`；同花顺财务路由缺此表时显式委托 |
| 时点股本/财务（`_i`） | `raw("profile")` | **直取** | 无报告期，仅诊断 |
| 除权因子 | `adj_factor` | **是（阶段一补充）** | qfq/hfq 累计因子反推项目单事件 `ex_factor`；仅沪深个股，北交所/基金不产出 |

### 2.1 财务路由为何现在可做

上一版未声明 `financial` 是因为报表无公告日。现已实测四类公告分类页可稳定提供公告日期，因此 `get_financials()` 对每个报告期查映射：

- 有映射 → 写 `announce_date`，因子门控按项目既有纪律（严格晚于公告日）生效；
- 无映射 → **不产出该期**，不写 `announce_date=period_end`，不写空值冒充；
- 指标页 `typecode` → canonical 列；三表中文科目 → canonical 列；派生比率沿用同花顺六项口径（分母缺失留空）。

### 2.2 同花顺财务补股本的协作方式

同花顺财务路由仍承担三表与指标（含其派生因子），只在 `table == "shares"` 时委托新浪 `get_financials("shares")`：

- 这是**能力互补**（同花顺无股本接口），不是请求失败后的跨源回退；日志与文档明确标注；
- 股本历史含 `公告日期`，项目 `share_capital.apply_historical_float_shares` 按公告日门控，不会出现未来股本；
- 新浪自身被路由为财务源时，`shares` 由新浪直接提供，不经委托。

### 2.3 与工作区既有改动的关系

工作区已删除 `xtick` 插件、下线 `shares` 能力路由（未提交）。本方案：不恢复 `xtick`、不改 `capabilities.py` / `preferences.py` 注册表（仅插件声明数据集后自动纳入白名单与候选）、不覆盖他人并发改动。

---

## 3. 落地设计

### 3.1 文件清单

**修改**

```
backend/app/plugins/sina/client.py        # + kline() 端点与解析; 公告分类合并; 股本历史列对齐
backend/app/plugins/sina/provider.py      # + 日K/分钟K/full_minute/financial(五表) 契约方法
backend/app/plugins/sina/plugin.yaml      # datasets 扩展为六项
backend/app/plugins/fuyao/provider.py     # shares 表显式委托新浪股本
backend/tests/test_sina.py                # 新增 K 线/公告门控/财务 canonical/股本测试
backend/tests/test_sina_fuyao_shares.py   # 同花顺股本委托契约测试
frontend/src/lib/source-labels.ts         # 无变更（已有新浪标注）
docs/data-source-map.md / third-party-data-source-integration.md  # 更新能力说明
```

### 3.2 client.py

- `kline(code, scale, datalen)`：`CN_MarketData.getKLineData`，参数 `symbol/scale/ma=no/datalen`；JSON 非 list 抛 `SinaError`。
- `parse_kline_rows(raw, symbol, start, end, freq)`：日期/时间解析、股→手、分钟 amount 透传、日线 amount 推算；过滤窗口外行；坏行跳过。
- `bulletin_dates(symbol, kind)` 保留；新增 `announcements(symbol)` 合并四类结果（同报告期取最早）。
- `share_history(symbol)`：按列区块解析 `变动日期/公告日期/总股本/流通A股`，输出历史行列表；`share_structure()` 保持现有快照直取。

### 3.3 provider.py

- `_DATASETS = ("realtime", "depth5", "daily", "minute", "full_minute", "financial")`；
- `iter_daily/get_daily`：单标的 count 模式、按窗口切片（约 360 日历日/片，≤400 根），`_DAILY_SCHEMA` 与腾讯一致；
- `iter_minute/get_minute`：仅 `freq="1m"`，`datalen` 按窗口估算（默认 500，上限 1500），`_MINUTE_SCHEMA` 与腾讯一致；`minute_history_days = 5`；
- `get_intraday_batch`：逐标的当日窗口 1m（`datalen≈240+60`），`today_only` 过滤，失败记日志跳过；
- `get_intraday_latest`：`symbols=None` 时经 Market_Center 枚举全市场，逐标的最新 `count` 根；
- `get_financials(table, symbols, latest_only)`：
  - `shares` → 新浪股本历史（万股×10000，公告日期门控）；
  - `income/balance_sheet/cash_flow` → TSV 中文科目 → canonical 列，按报告期 + 公告日过滤；
  - `metrics` → 指标 typecode → canonical，三表派生比率按同花顺口径；
- 全部方法对上游失败抛 `ProviderRequestError`；全量分钟逐标的失败隔离但不伪造数据。

### 3.4 路由注册与缓存

- `plugin.yaml` 声明六项数据集 → 设置页候选与偏好白名单自动生效；
- provider 内对财务三表按 `(table, symbol, latest_only)` 做当日内存缓存，避免 `metrics` 派生重复请求；跨日自动清空；
- 分钟/日 K 逐标的节流 0.12s；不在锁内做网络请求；失败不跨源静默回退。

---

## 4. 测试计划

| 层级 | 用例 |
| :--- | :--- |
| 纯函数 | 日/分钟 K 字段与单位（股→手、分钟 amount 元透传、日线 amount 推算）、窗口过滤、坏行跳过；财务 typecode/科目 → canonical；公告映射（四类、首披、无映射跳过）；股本历史万股→股 + 公告日门控 |
| provider 契约 | `get_daily/iter_daily`、`get_minute/iter_minute`、`get_intraday_batch/latest`（含今日过滤）、`get_financials` 五表；失败 → `ProviderRequestError`；无映射报告期不产出 |
| 协作 | 同花顺路由下 `shares` 委托新浪，其他表仍走同花顺；委托异常不污染其他表 |
| 能力矩阵 | `sina` 出现在 realtime/depth5/daily/minute/full_minute/financial 候选；`fuyao` 仍保留 financial 候选 |
| 回归 | `test_capability_matrix.py`、`test_tencent.py`、`test_financial_shares.py`、`test_fundamental_factors.py`、`test_sina.py`；前端构建；Ruff；`git diff --check` |

> 真实网络拉取作为人工验收项（记录样本与时间点），不写成依赖外网的单元测试。

---

## 5. 验收标准

1. 设置页六项能力候选中出现「新浪财经」；切换到新浪后 `usable=True`，偏好白名单包含 `sina`。
2. 日 K/分钟 K 落盘帧单位为手/元，时间戳为北京墙钟；分钟历史深度声明保守（5 交易日）。
3. 全量分钟修复轮/增量轮可产出当日 1m 帧；个别标的失败不导致整轮失败，也不伪造缺失分钟。
4. 财务路由产出带 `announce_date` 的 canonical 行；无公告映射的报告期不进 parquet（防未来函数）。
5. 同花顺财务路由下股本表由新浪补齐，其他财务表仍由同花顺提供。
6. 请求/解析失败 fail-closed，不跨源静默回退；所有适用测试、前端构建、Ruff、`git diff --check` 通过。

---

## 6. 风险与升级复核

- **接口稳定性**：公开接口无 SLA；字段位置/编码变化会 fail-closed 暴露，不猜字段。
- **1m 完整性**：上游单日约 238 根且偶缺分钟，禁止插值；若下游要求严格 240 根，应切换 TickFlow/TdxQuant。
- **日 K 深度**：`datalen≤1800`（2000 返回空）；按窗口切片避免静默截断；复权可由本源 `adj_factor` 或其他因子源承担。
- **公告映射脆弱性**：中文标题解析失败或无分类页时该期跳过；若大量期缺失，财务因子会稀疏——上线前按标的抽检映射覆盖率。
- **全量分钟负载**：无批量端点、全市场逐标的约 10 分钟量级；建议按标的池启用并设置合理刷新间隔。
- **上游变更**：合并时确认插件自动发现、`plugin.yaml datasets` 白名单、前端 `source-labels.ts` 未冲突。
- **回滚**：撤回插件六项数据集声明与同花顺委托即可；用户偏好残留 `sina` 由 getter 自动回退默认源。

---

## 7. 实施顺序

1. 扩展 `client.py`：K 线解析、公告合并、股本历史列对齐。
2. 扩展 `provider.py`：日/分钟/全量分钟/财务五表契约方法。
3. 更新 `plugin.yaml` 数据集声明与描述。
4. 同花顺 `shares` 委托新浪股本。
5. 编写/扩充测试；后端定向 + 回归 + Ruff；前端标签测试与构建。
6. 更新数据源地图与第三方整合文档；核对 diff 未触碰既有改动。

---

## 8. 阶段一更新（a-stock-data 整合）

在 a-stock-data 能力整合阶段一补充 `adj_factor`：新浪 qfq（累计除数）与 hfq（累计乘数）
同日乘积为全期总因子，据此反推项目单事件 `ex_factor`。仅沪深个股产出；北交所上游无
复权因子文件（404）、基金使用 s/u 等差折算口径，均明确跳过。详细背景见
`a-stock-data-plan.md`。

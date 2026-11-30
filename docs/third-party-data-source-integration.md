# 第三方数据源整合:腾讯分 K / 新浪行情 / 东方财富

> 🍴 **状态声明**:本文记录本 fork 已落地的数据源整合,均与上游仓库无关。
> "实测"结论来自 2026-11-27/28 真实网络请求,上游接口可能变更;
> 接入代码位于 `backend/app/plugins/{tencent,eastmoney}/`,
> 配套测试为 `backend/tests/test_{tencent,eastmoney_factors}.py`。
> 升级合并上游时需按 [演进与升级基线](./secondary-development.md#0-本仓库演进基线) 复核本文件列出的改动点。

## 目录

- [1. 为什么需要外部数据源](#1-为什么需要外部数据源)
- [2. 腾讯公开行情:补齐分钟 K](#2-腾讯公开行情补齐分钟-k)
- [3. 东方财富:日频事件因子](#3-东方财富日频事件因子龙虎榜--融资融券)
- [4. 配置与运维](#4-配置与运维)
- [5. 改动清单与升级复核](#5-改动清单与升级复核)

---

## 1. 为什么需要外部数据源

项目默认数据源为 TickFlow。当前账号为 Free 档,`data/capabilities.json` 的探测日志显示分钟能力全部无权限:

```
kline.minute.by_symbol(无权限) / kline.minute.batch(无权限) /
intraday(无权限) / intraday.batch(无权限) / intraday.universe(无权限)
```

表现是:分时图空白、手动"获取分钟 K"返回 403、分钟策略回测报"回测区间内无分钟K数据"。
`data/kline_minute/` 与 `data/kline_etf_minute/` 均为 0 个 parquet 文件,分钟同步开关默认关闭。

**关键认知**:代码链路是完整的(Provider 契约 → 能力矩阵 → 源路由 → 同步落盘 → 分时图/回测),
缺的是"一个可用的分钟源"。因此这里的数据源都以插件形式接入,不改核心链路,
只做" datasets 声明 + provider 实现 + 门禁口径校准"。

数据源插件的通用约定见 [plugin-development.md](./plugin-development.md) 与
[custom-data-source.md](./custom-data-source.md)。

---

## 2. 腾讯公开行情:补齐分钟 K

### 2.1 上游端点实测

腾讯提供无需注册、无需 token 的公开 HTTP GET 端点。实测结果(2026-11-27):

| 端点 | 用途 | 实测结论 |
| :--- | :--- | :--- |
| `https://qt.gtimg.cn/q=sh600519,sz000001,hk00700` | 实时快照 + 五档 | 通。GBK 编码、`~` 分隔、支持批量、含五档盘口和成交额 |
| `https://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sh600519,m1,,,1000` | **真正的分钟 OHLC K 线** | 通。m1/m5/m15/m30/m60 都支持,行序 `[时间,开,收,高,低,量,{},额]` |
| `https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=sh600519` | 当日分时 | 通。09:30–15:30 共 267 点,价格+累计量额,需差分 |
| `https://web.ifzq.gtimg.cn/appstock/app/day/query?code=sh600519` | 最近 5 日分时 | 通。股票/指数/ETF/港股/北交所都覆盖;`date` 参数无效,不支持批量 |
| `https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600519,day,,,120,qfq` | 前复权日 K | 通。备用直取,不进路由 |

> 注意:`web.ifzq.gtimg.cn` 的 mkline 路径会 301 到 `web3`,代理环境下不稳定;
> 分钟 K 必须使用**无 `web.` 前缀**的 `ifzq.gtimg.cn` 主机。

### 2.2 能力边界(务必先读)

分钟 K 的**历史深度由上游硬限制**,不接受日期范围参数(指定起止日期返回空):

| 周期 | 实测最大根数 | 约覆盖 |
| :--- | :--- | :--- |
| m1 | 482 | ≈2 个交易日 |
| m5 | 320 | ≈7 个交易日 |
| m15 | 320 | ≈1 个月 |
| m30 | 320 | ≈2 个月 |
| m60 | 320 | ≈4 个月 |

因此本源定位为 **近两日分时 + 日常增量积累**,不是长历史回补源:

- ✅ 可解决:当日/近两日分时图、自选迷你分时、盘中信号、逐日盘后增量落盘。
- ⚠️ 不能完全解决:一次性补齐数月 m1 历史。想要长历史仍需 TickFlow Pro/Expert 或 TdxQuant。

### 2.3 字段口径与实现要点

代码位置:`backend/app/plugins/tencent/{client.py,provider.py,plugin.yaml}`。

**client.py**
- 三个端点封装为一个 `httpx.Client` 连接池,超时 10s,异常归一为 `TencentError`。
- `to_code()` / `from_code()` 做项目 symbol 与腾讯代码的双向映射:
  `600519.SH ↔ sh600519`、`000001.SZ ↔ sz000001`、`920002.BJ ↔ bj920002`、`00700.HK ↔ hk00700`;
  裸代码按 6/5/9→sh、0/1/2/3→sz、4/8/920→bj、5 位→hk 推断。
- 实时快照按 GBK 解码,`v_<code>="..."` 正则提取,字段以 `~` 分隔。

**provider.py**
- `datasets: [minute]`。只声明逐标的可全市场覆盖的分钟能力。
  `realtime`/`depth5` 因无法枚举全市场标的,仅通过 `raw()` 按需直取,不进路由。
- 分钟行序 **收在第三位**:`[时间, 开, 收, 高, 低, 量(手), {}, 额]`。
  按 OHLC 顺序读会把收盘价错当成最高价,这是最容易踩的坑。
- `datetime`:北京墙钟 `YYYYMMDDHHMM` → naive `Datetime("us")`,满足
  [分钟时区守卫](../CONTRIBUTING.md)(`minute_normalizer._enforce_minute_beijing_wallclock`)。
- `volume`:单位手,实测逐分钟求和与日 K 成交量完全一致(39806 vs 39808)。
- `amount`:上游额字段口径未经文档确认,按 `volume(手) × 100 × close` 推算成交额(元)。
  实测推算值与 `day/query` 的累计额吻合(491 手 × 100 × 1469.99 = 72,176,509 元)。
- 逐标的请求节流 0.12s;上游失败抛 `ProviderRequestError`,由同步层 fail-closed,
  **不静默回退 TickFlow**(否则用户以为切了源,实际走免费档)。

### 2.4 门禁改造(唯一的核心源码改动)

原 `app/api/kline.py` 的分钟批量门禁只认 TickFlow 档位或全量分钟服务健康,
切到插件后仍会 403。改动:

```python
# 原: if not capset.has(Cap.KLINE_MINUTE_BATCH):
# 改: if not _minute_allowed(capset):
```

`_minute_allowed()` 已是统一判定入口:TickFlow 看档位,插件看 dataset 声明与可用性。
`daily_pipeline.py` 的盘后同步与 `intraday_monitor_support()` 本来就走
`_resolve_minute_provider()`,无需改动。

### 2.5 使用方式

1. 在 **设置 → 数据源 → 分钟K** 选择「腾讯行情」(无需 Key)。
2. 打开分钟同步开关(数据页);盘后管道会自动逐日增量落盘。
3. 分时图、迷你分时、分钟回测自动解锁。近两日数据即时可用,更长历史逐日积累。

### 2.6 验证结果

- `backend/tests/test_tencent.py` **11 例全过**:代码映射、分钟字段顺序与单位、窗口过滤、
  GBK 解析、异常降级、门禁放行。
- 回归矩阵(tencent + news + cache + fuyao)通过。
- 端到端落盘:以真实接口 `sync_and_persist_minute(['600519.SH'], days=2)` 写入 482 行 parquet,
  单日读回 241 行(09:30–15:00),字段完整、时间口径正确。
- 容器重启后 `/api/settings/capability-matrix` 的 minute 候选中出现 `tencent: available=true`。

---

## 3. 东方财富:日频事件因子(龙虎榜 / 融资融券)

东方财富公开数据中心补的是**日频事件**:龙虎榜与融资融券都按日全市场披露、
可回溯历史,天然适合做截面因子。
个股资金流此前已通过 `scripts/ingest_moneyflow_factors.py` 落 ext_data 因子通道,
本次不重复建设。

### 3.1 接口实测(2026-11-27/28)

| 报表 | 单日规模 | 关键字段 |
| :--- | :--- | :--- |
| `RPT_DAILYBILLBOARD_DETAILSNEW` | 60~90 行(含可转债/B 股) | `BILLBOARD_NET_AMT` / `ACCUM_AMOUNT` / `DEAL_NET_RATIO` / `EXPLANATION` |
| `RPTA_WEB_RZRQ_GGMX` | ~4500 行(含 ETF/可转债),`pageSize` 上限 500 → 约 9 页 | `RZYE` / `RQYE` / `RZMRE` / `RZJME5D` / `SZ` / `RZYEZB` |

- 都走 `datacenter-web.eastmoney.com/api/data/v1/get`,按 `TRADE_DATE` / `DATE` 精确过滤;
  该域名 httpx 实测可达(行情类 push2 接口仍需 curl 子进程)。
- `SECUCODE` 带交易所后缀,辅以代码首位过滤(0/3/6/4/8)排除可转债/ETF/B 股。
- 龙虎榜同一标的可因多条「上榜原因」重复出现(单日 86 行 → 去重后 55 只),
  口径取**绝对值最大的一条**净买入额并记录原因条数;不做求和
  ——不同原因的成交额窗口不同(3 日累计 vs 当日),求和会重复计算。

### 3.2 数据 → 因子

落盘 `data/financials/{lhb_metrics,margin_metrics}/part.parquet`,`announce_date` = 交易日。
`backtest/fundamentals.py` 新增 `freq="daily"` 分支,与财务/股东表共用同一套加载与调用点,
因此因子库、检验、挖掘、回测、矩阵路径自动可见。

| 分组 | 因子 | 口径 |
| :--- | :--- | :--- |
| 龙虎榜 | `lhb_net_ratio` | 净买入额 / 成交额(%) |
| | `lhb_on_board` | 是否上榜(1/0) |
| | `lhb_reason_count` | 上榜原因条数 |
| 融资融券 | `margin_balance_ratio` | 融资余额 / 流通市值(%) |
| | `margin_buy_ratio` | 融资买入额 / 流通市值(%) |
| | `margin_net_5d_ratio` | 5 日融资净买入 / 流通市值(%) |
| | `margin_short_ratio` | 融券余额 / 流通市值(%) |

**日频表与报告期表的差异(关键)**

- 报告期表:公告日次日起**前向填充**到下一期;
- 日频表:只在**次一交易日**生效,**不前向填充**——「没上榜」≠「沿用上次上榜」;
- 只有显式声明 `fill` 的因子才在数据覆盖区间内把空值填 0
  (未上龙虎榜 ⇒ 净买占比 0);两融未覆盖保持 null,
  避免把"非两融标的"当成 0 杠杆。
- 比例口径统一以流通市值归一,避免净额直接参与截面排序被市值主导。

### 3.3 触发与运维

- `/eastmoney` 页:两张表的覆盖状态(行数/标的数/日期范围)+ 同步按钮 + 最新明细;
- `POST /api/eastmoney/sync/{lhb_metrics|margin_metrics}?days=N`:后台线程增量同步,
  默认最近 20 个交易日,上限 400;
- 逐日节流 1.2s:龙虎榜 1 请求/日、两融约 9 请求/日,首次长历史回补需数小时;
- `GET /api/eastmoney/status` / `GET /api/eastmoney/data/{table}` 供页面与脚本消费;
- 因子批量回测在缺表时给出的提示已带具体同步入口
  (`missing_hint()` 按来源表区分 数据页 / 东方财富页)。

### 3.4 验证

- `backend/tests/test_eastmoney_factors.py` **10 例**:代码过滤、龙虎榜去重口径、
  两融比例、T+1 生效、未上榜填 0、覆盖前 null、矩阵/面板双路径一致、
  增量合并幂等、因子分组、非法表名拒绝。
- 真实落盘 2026-11-26/27:龙虎榜 120 行 / 93 标的,两融 3541 行 / 3541 标的。
- 真实面板抽样:300502.SZ 于 11-27 上榜 → 11-30 因子 `lhb_on_board=1`、
  `lhb_net_ratio=2.33`;两融 11-26 数据在 11-27 生效(`margin_balance_ratio=4.24`)。

### 3.5 展示口径:统一语义词与来源标注

外部字段名(如 `jjzf` / `lhb_net_ratio`)只应出现在接口层,页面一律用项目统一语义词,
并如实标注"这份数据是谁给的"。

**语义词表(单一出处)**

- `frontend/src/lib/field-labels.ts`:原始字段 → 中文标签 + 计量单位
  (`price` / `amount` / `volume` / `ratio` / `percent` / `count` / `date` / `datetime`),
  同时负责数值格式化、对齐与空值语义。口径按字段声明,不做类型猜测:
  - `ratio` = 0.0123 → 1.23%;`percent` = 1.23 → 1.23%。混用会直接产出 123% 的假数据;
  - `turnover` 在财务是存货周转率、在行情是换手率,由页面列规范显式覆盖;
  - 未识别字段保留原始键名追加在末尾,上游新增字段不会静默丢失。
- `frontend/src/custom/eastmoney/columns.ts`:
  按落盘表声明列顺序与覆盖口径,字段名取自 `plugins/eastmoney/client.py` 的落盘 schema。

**来源标注**

- `frontend/src/lib/source-labels.ts`:插件 id → 展示名;`pull.url` 域名 → 上游展示名。
- 后端 `services/dimension_source.py`:概念/行业成分实际来自哪些扩展表、上游是谁
  (`/api/ext-data` 的 `source_label`、`/api/sector-rotation` 的 `sources`),
  页面与轮动卡据此标注"成分来源"。**不写死同花顺** —— 用户把扩展表换成自有源后,
  标签会如实变成"扩展数据";内置预设仍是同花顺(fuyao 指数接口)分类。

> 概念/行业板块当前的主数据源是**同花顺分类**(`ext_gn_ths` / `ext_hy_ths` 内置预设,
> 复用 `FUYAO_API_KEY`)。

---

## 4. 配置与运维

| 数据源 | Key | 声明数据集 | 路由位置 | 缓存 |
| :--- | :--- | :--- | :--- | :--- |
| 腾讯行情 | 无 | `minute` | 设置 → 数据源 → 分钟K | 无(直取上游,逐日落 parquet) |
| 新浪财经 | 无 | `realtime`, `depth5`, `daily`, `minute`, `full_minute`, `financial` | 设置 → 数据源 → 能力路由 | 无(逐标的/分页直取,无缓存层) |
| TdxQuant | `TDXQUANT_API_KEY` | 六项(含 `minute`, `full_minute`) | 设置 → 数据源 | 按积分计费 |
| 同花顺 (fuyao) | `FUYAO_API_KEY` | `realtime`, `daily`, `adj_factor`, `financial` | 设置 → 数据源 + `/news` 新闻页 | `tf:news:*` |
| 东方财富 | 无 | —(日频事件,不参与能力路由) | `/eastmoney` 页 → 龙虎榜/两融同步 | 落 parquet,无缓存层 |

**选择建议**

- 只要近两日分时和日常增量:选腾讯,零配置零成本。
- 要免 token 的一站式能力(含财务/股本/估值/日K/分钟K):选新浪财经;
  全量分钟需逐标的拉取,全市场一轮约 10 分钟量级,1m 偶缺分钟不插值。
- 要龙虎榜 / 两融这类日频事件因子:用东方财富,免 token、按日全市场。
- 要长历史分钟回测:配置 TdxQuant(按积分)或升级 TickFlow 档位;
  腾讯可作为低成本日常补充。
- 同花顺财务路由缺股本表:其 shares 子表显式委托新浪 F10 股本历史补齐,
  三表/指标仍由同花顺提供(能力互补,非失败回退)。

**安全提醒**

- 腾讯接口免 token,但为公开接口,无 SLA,可能被限流或变更。
- 各源的失败都是 fail-closed:源不可用时对应能力显示不可用,**不会静默跨源请求**;
  东财日频事件同步失败时只记录日志,不写入占位行(空表 ≠ 当日无事件)。

---

## 5. 改动清单与升级复核

本 fork 因数据源整合改动/新增的文件:

**新增**
```
backend/app/plugins/tencent/{__init__.py,client.py,provider.py,plugin.yaml}
backend/app/plugins/sina/{__init__.py,client.py,provider.py,plugin.yaml}  # 新浪六项能力
backend/tests/test_sina.py
backend/tests/test_sina_fuyao_shares.py    # 同花顺 shares 委托新浪契约
backend/app/plugins/fuyao/{provider.py,plugin.yaml}  # shares 委托新浪(能力互补)
docs/external-project-capability-analysis/sina-data-source-plan.md
backend/app/plugins/eastmoney/{client.py,provider.py,plugin.yaml}   # 既有, 本次扩展龙虎榜/两融
backend/app/services/eastmoney_sync.py
backend/app/services/dimension_source.py            # 概念/行业来源识别 (扩展表 pull.url → 上游名)
backend/app/custom/eastmoney.py
backend/tests/test_tencent.py
backend/tests/test_eastmoney_factors.py
backend/tests/test_dimension_source.py
frontend/src/custom/eastmoney/{extension.tsx,Page.tsx,columns.ts}
frontend/src/lib/field-labels.ts                     # 统一字段语义词表 + 格式化
frontend/src/lib/source-labels.ts                    # 数据源展示名 / 上游域名反查
frontend/src/lib/{field-labels,source-labels}.test.ts
frontend/src/components/SourceTag.tsx
docs/third-party-data-source-integration.md           # 本文
```

**修改**
```
backend/app/api/kline.py                 # minute-batch 门禁改用 _minute_allowed
backend/app/backtest/fundamentals.py     # 因子来源表维度 + 日频事件表分支 (freq="daily")
backend/app/backtest/{factor,engine,mining_runtime}.py  # 多表快照加载
backend/app/api/ext_data.py              # 扩展表列表返回 source_label (上游展示名)
backend/app/services/sector_rotation.py  # 返回 sources (板块成分来源)
backend/app/custom/eastmoney.py          # status: source=id + display_name
backend/tests/test_sector_rotation.py    # 板块来源断言
frontend/src/lib/api.ts                  # 东方财富 类型与请求封装
frontend/src/lib/queryKeys.ts            # 东方财富 查询键
frontend/src/custom/concept-analysis/Page.tsx   # 成分来源标注 (随扩展表)
frontend/src/custom/industry-analysis/Page.tsx  # 同上
frontend/src/components/SectorRotationCard.tsx  # 成分来源 + 行情基准标注
README.md                                # 文档索引(本文)
```

**上游合并复核清单**

1. `app/api/kline.py` 的门禁改动可能与上游权限模型冲突,升级后确认 `_minute_allowed` 语义未变。
2. `app/main.py` 未改动(后端扩展走 `app/custom/` 自动发现),确认上游仍保留该发现机制。
3. `plugin.yaml` 的 `datasets` 白名单与 `capabilities.py` 的 `CAPABILITY_REGISTRY` 若上游调整,需重新核对声明。
4. `frontend/src/custom/*/extension.tsx` 的 `order` 字段与 `navLayout.ts` 的排序逻辑若上游改动,复核导航顺序。
5. 东财数据中心报表名(`RPT_DAILYBILLBOARD_DETAILSNEW` / `RPTA_WEB_RZRQ_GGMX`)与
   `pageSize` 上限可能调整,变更时同步 `plugins/eastmoney/client.py` 的常量;
   两融单日超过 40 页会被 `DATACENTER_MAX_PAGES` 截断,需复核是否为上游扩表。
6. 新浪公开接口字段位置、`Referer` 要求与 GB18030 编码可能变更,变更时同步
   `plugins/sina/client.py` 的解析常量;五档量「股→手」的 `/100` 转换与
   `turnoverratio`/`changepercent` 百分数→小数转换必须用固定样本回归复核。
7. 新浪 K 线 `scale`/`datalen` 上限(日线 1800 / 1m 1500)与 1m 单日根数(约 238)
   若变化,同步 `plugins/sina/provider.py` 的 slice/count 常量;财报公告四分类页
   的中文标题解析若失效,必须先补映射再声明 `financial` 路由,禁止用报告期冒充公告日。
8. `plugins/fuyao/provider.py` 的 shares 委托仅覆盖同花顺无股本接口的缺口;
   上游若新增股本接口须移除委托,避免重复来源。

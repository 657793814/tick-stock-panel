<div align="center">
<a id="top"></a>

# <picture><source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark-title.svg"><img src="brand/logo-title.svg" width="30" alt="TSP Logo"></picture> TSP · 多市场智能量化工作台

<br/>

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](./LICENSE)
[![Release](https://img.shields.io/github/v/release/657793814/tick-stock-panel?style=for-the-badge&label=release)](https://github.com/657793814/tick-stock-panel/releases)
[![Test: Backend + Frontend](https://github.com/657793814/tick-stock-panel/actions/workflows/ci.yml/badge.svg)](https://github.com/657793814/tick-stock-panel/actions/workflows/ci.yml)
[![Docker: 发版构建](https://github.com/657793814/tick-stock-panel/actions/workflows/docker.yml/badge.svg)](https://github.com/657793814/tick-stock-panel/actions/workflows/docker.yml)
[![GitHub stars](https://img.shields.io/github/stars/657793814/tick-stock-panel?style=social)](https://github.com/657793814/tick-stock-panel/stargazers)

**自托管 · 零运维 · 核心能力全部开放成接口的 A 股 / 港股 / 美股量化工作台**

`数据 → 指标 → 策略 → 回测 → 监控` 一条链 · `趋势研判` · `智能选股` · `因子挖掘` · `AI 助手` · `多市场`

<table>
<tr><td align="center"><big><b>3.11+</b></big><br/><sub>Python · Polars</sub></td>
<td align="center"><big><b>6000+</b></big><br/><sub>测试用例 · CI 守护</sub></td>
<td align="center"><big><b>ms 级</b></big><br/><sub>全市场策略扫描</sub></td>
<td align="center"><big><b>75</b></big><br/><sub>开放端点 · MCP</sub></td>
<td align="center"><big><b>1 容器</b></big><br/><sub>零外部数据库</sub></td></tr>
</table>

**[🧭 新增能力](#-在原基础上新增的能力)** · **[✨ 核心功能](#-核心功能)** · **[📸 界面预览](#-界面预览)** · **[🏗️ 架构](#%EF%B8%8F-架构)** · **[⚡ 性能](#-性能)** · **[🌐 开放能力](#-开放能力open-api--mcp)** · **[🚀 快速开始](#-快速开始)** · **[📚 文档](#-完整文档)**

</div>

---

> 🧩 本仓库基于开源项目 [Tick Stock Panel](https://github.com/shy3130/tick-stock-panel) 的数据管道与策略内核继续演进，由 [657793814](https://github.com/657793814) 维护；原始 MIT 许可与署名完整保留，详见 [LICENSE](./LICENSE)。
>
> 在原有 A 股主链路之上，这里补齐了**研判、选股、多市场、研究与参考数据、新闻资讯、持仓提醒**一整层能力，界面与工程链路也重做了一遍。增量清单见 [新增能力](#-在原基础上新增的能力)，实现细节见 [功能手册](./docs/features.md) 与 [多市场口径](./docs/multimarket.md)。

> [!IMPORTANT]
> ⚠️ 本项目是**本地量化工作台**，不是盯盘软件、也不是荐股服务。
> **已内置**：可解释的智能选股（进攻 / 稳健 / 观察三组候选 + 每条推荐理由与风险标签，ST、退市、次新、低流动性先剔除）与趋势研判（趋势分 + 历史同状态概率）。
> **明确不做**：涨停预测、目标价、买卖指令与收益承诺；不对标同花顺 / 通达信。数据源已插件化，可任意接入第三方数据源。仅供学习与研究使用。

📮 问题反馈：邮件 **657793814@qq.com**，或扫码加微信「咚咚锵」（见[支持与交流](#-支持与交流)）· 觉得有用请点个 ⭐ Star

---

<a id="why-tsp"></a>

## 💡 为什么做 TSP

| 用脚本/拼凑工具做量化，你大概率遇到过 | TSP 的解法 |
| :--- | :--- |
| 数据源绑死，换一家要重写整套拉数代码 | **能力路由矩阵**：6 类数据集按源能力独立路由，换源不换口径 |
| 策略、回测、监控各用一套工具，口径对不上 | 全站统一 **enriched 口径**：策略 → 回测 → 监控 → 复盘一条链 |
| 想知道「现在强不强」「该看哪些票」，只能凭感觉 | **趋势研判**给状态与历史概率，**智能选股**给三组候选榜单 + 推荐理由与风险标签 |
| 研报、涨停池、龙虎榜、估值历史散在十几个网站 | **研究 / 参考 / 东财数据**一页读完，落盘后直接进策略与回测 |
| 想查个数据要在几个页面来回点 | **AI 助手**：一句话问出全站数据，取数过程逐条可核对 |
| 想基于面板做自己的工具/机器人，只能爬页面 | **开放接口 + MCP**：Token 六档权限、75 端点契约化、SSE 事件流 |
| 付费终端贵、云平台数据出不了本地 | **自托管**：Docker 单容器，数据全落本地 Parquet，零运维 |

<a id="increments"></a>

## 🧭 在原基础上新增的能力

原有版本解决的是「A 股数据 → 指标 → 策略 → 回测 → 监控」这条主链路。这里不动主链路，把下面几块补齐。

| 方向 | 在原基础上新增了什么 |
| :--- | :--- |
| **🌏 多市场** | A 股 / 港股 / 美股按 `market` 隔离，顶部一键切换；港美股各有独立指数池、强度梯队与市场环境口径，A 股路径、返回值与数据目录保持原样 |
| **🎯 智能选股** | 内置推荐能力：全市场 enriched 快照可解释打分，输出稳健 / 进攻 / 观察三组榜单，每条带**推荐理由**与**风险标签**；ST、退市、次新、低流动性、连板高位先剔除再排序 |
| **📉 趋势研判** | 七因子合成 −100~100 趋势分映射五档状态，配历史同状态 5 / 10 / 20 日概率分布；样本不足 20 次直接标为不可用，不用先验值填坑 |
| **🔎 研究与参考数据** | 研报 / 涨停池 / 事件驱动 / 宏观日历只读查询；申万行业变迁、估值历史、ST 名单、上市退市状态落盘成四个点时因子组（T+1 生效），可直接进策略与回测 |
| **💰 东方财富** | 龙虎榜与融资融券日频数据免 token 拉取，因子化后进策略、回测与监控 |
| **📰 新闻资讯** | 资讯 / 快讯 / 公告 / 热门专题 / 异动解读 / 个股分时六区块，按区块独立降级，单块失败不影响整页 |
| **⏰ 持仓提醒** | 按买入批次记录成本，自动生成止盈止损与到期监控规则，复用既有监控引擎推送 |
| **🧠 AI 助手与开放接口** | 一句话问全站数据、工具足迹逐条可核对；75 端点契约 + MCP 12 工具 + SSE 事件流，写操作走确认卡 |
| **🎨 界面与工作区** | 25 个页面全面重做，扩展页单文件化（删目录即卸载）、页面插件免重建上传、菜单按内置 / 自定义 / 扩展分类管理 |
| **🛠️ 工程链路** | 6000+ 用例、ruff 增量门禁、CI 路径过滤与分级触发、仓库洁净检查（构建与测试产物不入库）、版本号一致性校验 |

> 新增能力一律做成**可插拔增量**：既有接口签名、A 股主链路与数据文件格式不动，升级时按 [演进与升级基线](./docs/secondary-development.md#0-本仓库演进基线) 复核 `market` 透传与隔离行为即可。

<a id="features"></a>

## ✨ 核心功能

### 策略与研究

| 模块 | 功能 |
| :--- | :--- |
| **🔀 能力路由** | 6 类数据集按源能力独立路由，换源不换口径；龙虎榜 / 两融 / 资金流等专有能力直连 |
| **📊 指标流水线** | 15 列基础行情落盘，37 个技术指标读取时现算，信号布尔列由信号库注入 |
| **🔍 策略引擎** | 全自定义策略 + 自定义信号 + AI 生成，毫秒级扫全 A 股；策略包一键导出 / 导入 |
| **🧪 回测研究** | 因子 / 策略 / 分钟回测，T+1、费用、滑点，因子归因，稳健参数筛选与滚动样本外检验 |
| **🔬 因子平台与挖掘** | DSL 自定义因子与检验组合；样本外搜索多因子组合，显式发布、永不上线，策略守护每日复验 |

### 观察、账户与数据

| 模块 | 功能 |
| :--- | :--- |
| **📊 看板 / 市场环境** | 涨跌分布、成交额、涨停连板、情绪雷达一屏概览；情绪周期 6 阶段 + 概念 / 行业主线排名 |
| **🚨 异动与监控** | 竞价 / 盘中 / 偏移三类异动一页覆盖；四类规则 AND/OR + 语音播报 + 飞书 / 企微 / 邮件 / Webhook |
| **🏆 连板与板块** | 连板梯队、概念轮动 + 盘后 AI 复盘（注入龙虎榜与盘前风向标）；板块涨幅与 RPS 轮动、成员明细 |
| **📈 个股与指数** | 9 类关键价位 + AI 四维分析、财务五表；宽基 / 行业指数日 K 与分时，按市场切换指数池 |
| **⭐ 自选与持仓** | 分组自选、缺日 K 按需补齐（SSE 进度）；持仓提醒自动生成止盈止损规则；模拟盘多账户对比与策略跟单 |
| **🗂️ 数据、资讯与研究** | 新闻六区块、研报 / 涨停池 / 事件日历、申万变迁 / 估值历史 / ST / 上市退市、龙虎榜与两融、插件化数据扩展 |
| **🌏 多市场** | A 股 / 港股 / 美股按 `market` 隔离，港美股指数、强度梯队与市场环境独立口径 |
| **🧠 AI 助手与扩展** | 一句话问全站数据；17 个官方页面单文件扩展、页面插件上传即挂载、菜单分类管理 |
| **🌐 开放接口** | Token 六档权限，75 端点契约化，读 + 写闭环，SSE 事件流，MCP 12 工具 |

> 📄 **25 个页面的完整功能细节**见 [docs/features.md](./docs/features.md) 与 [screenshots/](./screenshots/README.md)。

---

<a id="screenshots"></a>

## 📸 界面预览

以下为已配置环境的实际截图。策略与扩展内容需自行创建或导入，具体界面随版本、数据源与配置而变化；点击图片可查看原图。

<table>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/看板.png"><img src="./screenshots/看板.png" alt="看板 Dashboard"></a><br><b>看板 Dashboard</b><br><sub>市场全貌、情绪与观察记录。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/智能选股.png"><img src="./screenshots/智能选股.png" alt="智能选股 Smart Picks"></a><br><b>智能选股 Smart Picks</b><br><sub>进攻 / 稳健 / 观察三组候选，附推荐理由与风险标签。</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/趋势研判.png"><img src="./screenshots/趋势研判.png" alt="趋势研判 Trend"></a><br><b>趋势研判 Trend</b><br><sub>趋势分 + 历史同状态概率分布，不猜点位。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/策略.png"><img src="./screenshots/策略.png" alt="策略 Screener"></a><br><b>策略 Screener</b><br><sub>组织策略池，查看命中结果。</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/回测.png"><img src="./screenshots/回测.png" alt="回测 Backtest"></a><br><b>回测 Backtest</b><br><sub>净值、回撤与交易明细对照。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/监控中心.png"><img src="./screenshots/监控中心.png" alt="监控中心 Monitor"></a><br><b>监控中心 Monitor</b><br><sub>配置监控规则，追踪告警记录。</sub></td>
  </tr>
</table>

<div align="center">

### 📸 [查看更多界面截图 »](./screenshots/README.md)

</div>

---

<a id="architecture"></a>
<a id="️-架构"></a>

## 🏗️ 架构

**一切设计围绕一条主线：核心底座 + 扩展层。**

- **核心域（8 个）** 拥有数据与语义 —— 数据底座、能力路由、订阅锚点、策略与回测、因子与挖掘、环境数据生产、监控推送管道、扩展数据存储 + 认证配置。自洽的最小系统，不依赖外围。
- **扩展域（5 条通道）** 只消费核心契约 —— 数据源插件、扩展数据表、自定义策略/信号、页面扩展、后端 `custom` 模块。**删除目录即卸载、复制目录即导入**。
- 25 个页面里 **17 个官方页面本身就是扩展**（单文件 `frontend/src/custom/<ns>/extension.tsx`）——监控中心页面可以整个换掉，规则引擎与推送管道属核心照常运行。连 AI 助手都是扩展域的参考实现。

<div align="center">
  <img src="./assets/architecture.svg" width="920" alt="TSP 架构总览 — 网关居中的开放单体：消费端双通道接入，核心域 8 域拥有数据与语义，扩展域 5 通道只消费契约">
</div>

| 架构特点 | 一句话说明 |
| :--- | :--- |
| 🔀 **能力路由矩阵** | 6 类数据集按源声明能力独立路由，换源不换口径；fail-closed（声明缺失即拒） |
| 🧬 **单一 enriched 口径** | 只存 15 列基础数据、读取时现算 37 个指标、信号列由信号库注入；策略 → 回测 → 监控 → 复盘吃同一份数据 |
| 📁 **文件型零运维存储** | Parquet + DuckDB，单容器零外部数据库，数据 100% 落在本地 |
| 🔁 **回测 = 实盘同路径** | 策略执行只此一条 `StrategyEngine.run`；分钟策略逐日回放 +「当日已知」纪律，杜绝未来函数 |
| 🛡️ **稳健与守护** | 参数按 K 段折外稳健分排名而非样本内得分；发布策略每日复验并判定健康 / 观察 / 退役。详见 [挖掘](./docs/mining.md) 与 [AI 策略迭代](./docs/strategy-iteration.md) |
| 🏛️ **网关居中的开放单体** | 面板密码会话与 Token 网关双通道并行；75 端点契约快照 + CI 守护，SSE 与 MCP 平等开放 |
| 🚀 **重活进程隔离** | 回测跑在 spawn worker 子进程，刷新 / 切页重连不丢任务，主服务不被计算卡住 |

**多市场**：`market` 参数（默认 `cn`）隔离三个市场，港股 / 美股在指数池、日 K 同步、市场环境、强度梯队、AI 复盘上各有口径；港美股无涨停/连板策略、无分时与板块数据，A 股路径与行为不变。实现清单与边界见 [多市场口径](./docs/multimarket.md)。

**技术栈**：Python 3.11 + FastAPI + Polars + DuckDB + Parquet（后端）· React 18 + TypeScript + Vite + Tailwind + Lightweight Charts（前端）· 自研仓位模拟回测引擎 · MCP Python SDK（stdio）· 单容器两阶段构建。

---

<a id="performance"></a>

## ⚡ 性能

数字全部来自本仓库的真实测试与实现，不是口号。

| 场景 | 表现 | 靠什么 |
| :--- | :--- | :--- |
| 全市场策略扫描 | **毫秒级** | Polars 列式引擎 + enriched 预计算，谓词下推过滤 |
| 指标与信号 | 只存 **15 列**，读取时现算 **37 个**指标 + 信号列 | 分层缓存：存储最小化、读取零冗余、写入即失效 |
| 盘后管道 | 增量分区，只算新交易日 | enriched 按日分区 + 指标流水线增量帧 |
| 回测 | 子进程隔离不卡主服务，刷新重连不丢任务 | spawn worker + 持久 run ID + 重活并发闸 |
| 开放网关 | **75 端点** · 每 Token 120 次/分 | 进程内滑动窗口限流 O(1)，认证→scope→限流单函数裁决 |
| 事件推送 | 告警落盘即广播，**亚秒级**到 SSE | 进程内事件总线（丢旧保新）+ 一次性票据订阅 |
| 部署与兼容 | 单容器**零外部数据库**，新老 CPU 双内核 | polars rtcompat 兼容内核，运行时自动探测 |

低配机器的内存占用与参数建议见 [部署指南 · 内存占用](./docs/deployment.md#内存占用与低配机器)。

---

<a id="open-api"></a>

## 🌐 开放能力（Open API + MCP）

面板的能力不只长在页面上 —— **全部开放成受控接口**，外部程序与 AI 客户端平等消费。

| 能力 | 说明 |
| :--- | :--- |
| **API Token** | `设置 → 开放接口` 创建，明文只显示一次，SHA-256 哈希存储，吊销立即生效 |
| **网络门禁** | Token 通道默认仅本机 / 内网，公网一律 403（`API_TOKEN_LOCAL_ONLY=0` 放开，远程推荐 SSH 隧道） |
| **六档 scope** | `read:market` / `read:ext` / `write:ext` / `read:analysis` / `run:backtest` / `paper:trade`，管理面永不开放给 Token |
| **75 端点契约** | `GET /api/openapi.json?tier=a` 机器可读，契约快照测试 + CI 守护，开放面变更必须显式确认 |
| **数据写闭环** | `write:ext` 程序化写入扩展表行数据，与内置数据同台分析；表结构锁死管理面 |
| **SSE 与 MCP** | 60 秒一次性票据订阅实时告警（只继承 scope 不放大权限）；MCP 12 个精选工具，模拟盘交易刻意不交给 AI |
| **示例与文档** | [examples/open-api](./examples/open-api/README.md) 四个零依赖示例 · [开放平台设计](./docs/open-platform-plan.md) · [MCP 服务器](./mcp-server/README.md) |

```bash
# 十行内跑通第一个调用
curl -H "Authorization: Bearer tsp_xxxx" \
  "http://localhost:3018/api/kline/daily?symbol=600519.SH&limit=10"
```

> 开放接口面向**本部署的工具集成与本地自动化**（自有页面、脚本、机器人、MCP 客户端），不作为数据对外分发通道。

---

<a id="assistant"></a>

## 🤖 AI 对话助手

不想挨个页面点着找数据？**把问题直接问出来** —— 助手在本地真实数据上调用工具取数，逐字流式作答，每次取数都可展开核对。

![AI 对话助手 — 市场总览问答](./screenshots/AI对话助手.png)

| 类别 | 覆盖能力 |
| :--- | :--- |
| **个股 / 大盘** | 实时快照（支持批量）· 日线区间 · 关键价位 · 财务五表 · 看板总览 · 指数行情 · 市场环境 · 异动监控 |
| **板块 / 我的数据** | 概念 / 行业轮动与资金排名 · 自选（含备注与实时涨跌）· 持仓提醒 · 信号库 |
| **策略 / 扩展 / 健康** | 策略目录与执行 · 因子目录与排名 · 扩展表读写 · 完整性检查与同步进度 |
| **动作（须确认）** | 生成信号策略 · 创建 AI 策略草稿 · 运行回测 · 加入自选 · 数据补全 |

- **工具足迹卡** — 工具名、参数、耗时、结果摘要都可展开核对，取数可核对是设计铁律
- **动作确认卡** — 写操作先弹确认卡，点「确认执行」才运行；拒绝或 120 秒超时自动取消（可开免确认，安全阀不受影响）
- **打开方式** — 悬浮球 / 侧栏「AI 助手」/ `⌘K`；逐字流式、非模态可拖宽、会话跨设备同步，答完附固定风险提示

> ⚠️ 助手是数据分析工具，不提供买卖指令；涉及交易决策的问题会转换为客观的技术 / 财务状态、关键价位、风险因素与条件情景。未配 Key 或不支持工具调用时 fail-closed 并提示前往设置。

---

<a id="quick-start"></a>

## 🚀 快速开始

```bash
git clone https://github.com/657793814/tick-stock-panel.git
cd tick-stock-panel
cp .env.example .env            # compose 的 env_file 要求 .env 存在
docker compose up --build -d
```

**打开 <http://localhost:3018> 即可使用**，数据落在仓库根目录的 `./data`。

| 方式 | 适合谁 | 前置要求 |
| :--- | :--- | :--- |
| **[A · Compose 本地构建](#install-compose)**（上方命令） | ⭐ 推荐：跑当前源码的完整能力 | Docker |
| **[B · 本机 AI 代部署](#install-ai)** | 完全不想碰命令行 | 任一本机 AI 编程助手 |
| **[C · Dev 模式](#install-dev)** | 想改代码 / 深度定制 | Python ≥ 3.11 · Node ≥ 20 · uv · pnpm |
| **[D · 桌面客户端](#install-desktop)** | 想要原生窗口、免装环境 | Windows 10+ / macOS（Apple Silicon） |

<a id="install-compose"></a>

### 方式 A：Docker Compose（推荐）

> ⚠️ `docker-compose.yml` 把宿主机 `./frontend/dist` 挂到容器 `/app/static`。改过前端源码要先 `pnpm --dir frontend install && pnpm --dir frontend build` 重建，否则 3018 仍是旧界面；后端 `.py` 改动只需 `docker compose restart`。
>
> 不要用 `ghcr.io/shy3130/...` 或 `ghcr.io/657793814/...:latest` 当部署入口：前者不含本仓库能力，后者只在打 `v*` tag 时构建、日常不刷新。Codex CLI 挂载、版本覆盖与 GHCR 试跑见 [部署指南](./docs/deployment.md)。

<a id="install-ai"></a>

### 方式 B：本机 AI 代部署

装一个本机 AI 编程助手（Trae / Codex / OpenCode / ZCode / WorkBuddy 等），新建空文件夹打开，把这段话原样发给它：

```text
帮我部署项目 https://github.com/657793814/tick-stock-panel 到本机:
克隆到当前文件夹;先 cp .env.example .env;有 Docker 就执行 docker compose up --build -d 本地构建(确保包含仓库最新改动);不要用 GHCR 现成镜像代替本地构建;
缺少的依赖(Docker / Python / Node)帮我一起装好;
最后告诉我浏览器打开哪个地址、需要填哪些 Key。
```

<a id="install-dev"></a>

### 方式 C：Dev 模式

```bash
cp .env.example .env       # 按需填 TICKFLOW_API_KEY(留空 = None 模式)
./dev.sh                   # Windows: .\dev.ps1
```

自动检查依赖、释放端口、同时起前后端：后端 → <http://localhost:3018> · 前端 → <http://localhost:3011>。**停止请用 Ctrl-C**（点窗口 X 不会走清理逻辑）。端口占用、日志位置与 Windows 启动参数见 [部署指南](./docs/deployment.md)。

<a id="install-desktop"></a>

### 方式 D：桌面客户端

从 [Releases](https://github.com/657793814/tick-stock-panel/releases) 下载对应安装包：Windows 双击 `TSP-Setup-x64-*.exe`；macOS 下载 `TSP-macos-arm64-*.dmg`。macOS 的 Gatekeeper 拦截、「已损坏」处理与数据位置见 [部署指南 · 桌面客户端安装注意](./docs/deployment.md#桌面客户端安装注意macos)。

> 若本仓库尚未发布安装包，请改用方式 A / C 从源码构建；上游 Releases 的安装包不含本仓库改动。

### 跑起来后的第一次使用

1. **设置 → 凭据与能力** → 点 **重新检测**，确认档位与能力路由矩阵
2. **设置 → 立即跑盘后管道**：拉日 K + 计算 enriched（None / Free 走 free-api，当日数据盘后 1–2 小时可用）
3. **智能选股**看三组候选 → **趋势研判**看趋势分与历史概率 → **自选**加标的
4. **策略**页点策略卡片扫描 / 配自定义信号 → **回测**页选区间，看净值 / 夏普 / 交易明细（SSE 实时进度）
5. **监控中心**配规则、**异动监控**覆盖全时段、**持仓提醒**自动生成止盈止损
6. **研究数据 / 参考数据 / 东方财富**补齐研报、涨停池、事件日历、申万行业、估值历史与龙虎榜
7. 配好 AI Key，**悬浮球 / ⌘K** 呼出助手直接问；接自己的程序就用 **设置 → 开放接口** 建 Token，或配 [MCP](./mcp-server/README.md)

---

<a id="configuration"></a>

## ⚙️ 配置

所有配置从根目录 `.env` 读取（复制 `.env.example` 开始），也可在面板 **设置** 页修改。最常用的三项：

```ini
TICKFLOW_API_KEY=              # 留空 = None 模式(历史日K免费);填 Key 解锁更多
AI_API_KEY=                    # 留空 = 关闭 AI;填 Key 启用策略生成与 AI 对话助手
PORT=3018                      # 服务端口
```

> 📖 完整配置项（数据源档位、AI、服务、密码、老 CPU 兼容、内存保护）见 [配置详解](./docs/configuration.md) 与 [部署指南](./docs/deployment.md)。

---

<a id="roadmap"></a>

## 🗺️ 版本与路线

当前版本 **1.0.0**（本仓库首个正式版本，从上游 `0.3.x` 重新起算）。A 股主链路随上游持续演进，本仓库在其上叠加研判、选股、多市场与工程链路。

- **逐条变更**见 [CHANGELOG.md](./CHANGELOG.md)；**发布状态**见 [Releases](https://github.com/657793814/tick-stock-panel/releases)，上游见 [上游 Releases](https://github.com/shy3130/tick-stock-panel/releases)。
- **版本号唯一权威**是 `frontend/package.json`，`scripts/check_version.py` 在 CI 中校验各处一致性与 CHANGELOG 条目；发版用 `scripts/bump_version.py`。

---

<a id="documentation"></a>

## 📚 完整文档

> 🗂️ 不知道从哪看？[**文档索引**](./docs/README.md) 按「用 → 改 → 设计 → 归档」分层，先挑任务再挑文档。

| 文档 | 内容 |
| :--- | :--- |
| [部署指南](./docs/deployment.md) | 四种部署方式、老 CPU 兼容、内存与低配机器、访问密码、桌面安装 |
| [配置详解](./docs/configuration.md) | `.env` 每个配置项：数据源、AI、服务、密码、数据目录 |
| [功能手册](./docs/features.md) | 25 个页面逐块说明：能力、口径、接口、边界 |
| [多市场口径](./docs/multimarket.md) | 港美股隔离方式、实现清单、存储口径与能力边界 |
| [策略指南](./docs/strategy.md) · [AI 策略迭代](./docs/strategy-iteration.md) · [因子挖掘](./docs/mining.md) | 策略体系与扩展方式、AI 协作协议、挖掘口径与发布边界 |
| [开放平台设计](./docs/open-platform-plan.md) · [MCP](./mcp-server/README.md) · [示例](./examples/open-api/README.md) | Token 体系、Tier 契约、AI 客户端接入与可运行示例 |
| [自定义数据源](./docs/custom-data-source.md) · [插件开发](./docs/plugin-development.md) · [页面 SDK](./docs/page-sdk.md) | 数据源接入契约、插件规范、页面插件产物契约 |
| [开发与升级指南](./docs/secondary-development.md) | 前端插槽、后端策略接口、合并上游的复核清单 |
| [变更日志](./CHANGELOG.md) · [贡献指南](./CONTRIBUTING.md) | 每版能力变化、提交与 DCO 要求 |

---

<a id="community"></a>
<a id="️-支持与交流"></a>

## ❤️ 支持与交流

<div align="center">

**扫码添加微信「咚咚锵」** · 交流使用问题、功能建议与多市场适配

<br/>

<img src="./assets/support/wechat-qr.jpg" alt="微信二维码 · 咚咚锵 · 扫码交流" height="280" />

<br/>

<sub>也可邮件 657793814@qq.com；问题复现步骤与截图越具体越好。</sub>

</div>

---

<a id="disclaimer"></a>
<a id="️-免责声明"></a>

## ⚠️ 免责声明

本项目仅供**学习与量化研究**，**不构成任何投资建议**。智能选股与趋势研判输出的是技术面强弱排序与历史统计分布，不代表未来收益，也不构成买卖指令。回测结果不代表未来表现。A 股有风险，入市需谨慎。数据准确性以数据源官方为准。

<a id="license"></a>
<a id="-license"></a>

## 📄 License

[MIT](./LICENSE) © tick-stock-panel contributors

> **分发与再发布须知**：依据 MIT 协议，分发本软件或其任何部分（包括 fork 后发布、修改再发布、封装为自有产品或服务）时，必须完整保留原始版权声明与许可文本。未经版权所有者书面许可，移除、遮蔽或篡改版权署名、许可声明，或在再分发时隐匿本项目来源，均构成协议违约与著作权侵权。协议全文与第三方组件许可清单亦可见应用内「设置 → 关于 → 开源许可」。

**贡献**：提交 PR 前请阅读 [CONTRIBUTING.md](./CONTRIBUTING.md)；所有提交须用 `git commit -s` 签署 DCO，并同意其中第 14 节的贡献再许可条款。

本项目依赖 [TickFlow](https://tickflow.org/auth/register?ref=V3KDKGXPEA) 提供数据服务；内置插件 [fuyao](https://fuyao.aicubes.cn/docs/api-reference/)（同花顺 REST）与 [TdxQuant](https://help.tdx.com.cn/quant/)（通达信量化）需自备 API Key。使用前请遵守各自服务条款。

## 致谢与来源

本项目基于开源项目 [Tick Stock Panel](https://github.com/shy3130/tick-stock-panel) 持续演进，原始版权与许可完整保留；上游已链接并认可 [LINUX DO 社区](https://linux.do)。

---

<div align="center">

**⭐ 觉得本项目有用？点个 Star 就是最大的支持**

**[⬆️ 回到顶部](#top)**

</div>

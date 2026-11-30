<div align="center">
<a id="top"></a>

# <picture><source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark-title.svg"><img src="brand/logo-title.svg" width="30" alt="TSP Logo"></picture> TSP · 多市场智能量化工作台

<br/>

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](./LICENSE)
[![Release](https://img.shields.io/github/v/release/657793814/tick-stock-panel?style=for-the-badge&label=release)](https://github.com/657793814/tick-stock-panel/releases)
[![Engine: Polars](https://img.shields.io/badge/Engine-Polars-6f42c1?style=for-the-badge)](https://pola.rs/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Node 20+](https://img.shields.io/badge/Node.js-20+-339933?style=for-the-badge&logo=nodedotjs&logoColor=white)](https://nodejs.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)

[![Docker: 发版构建](https://github.com/657793814/tick-stock-panel/actions/workflows/docker.yml/badge.svg)](https://github.com/657793814/tick-stock-panel/actions/workflows/docker.yml)
[![Test: Backend + Frontend](https://github.com/657793814/tick-stock-panel/actions/workflows/ci.yml/badge.svg)](https://github.com/657793814/tick-stock-panel/actions/workflows/ci.yml)
[![GitHub stars](https://img.shields.io/github/stars/657793814/tick-stock-panel?style=social)](https://github.com/657793814/tick-stock-panel/stargazers)

**自托管 · 零运维 · 核心能力全部开放成接口的 A 股 / 港股 / 美股量化工作台**

`策略` · `回测` · `监控` · `因子挖掘` · `趋势研判` · `智能选股` · `AI 助手` · `多市场` · `Polars` · `React`

<table>
<tr><td align="center"><big><b>3.11+</b></big><br/><sub>Python 后端</sub></td>
<td align="center"><big><b>20+</b></big><br/><sub>Node 前端</sub></td>
<td align="center"><big><b>18</b></big><br/><sub>React · TypeScript</sub></td>
<td align="center"><big><b>6000+</b></big><br/><sub>测试用例 · CI 守护</sub></td>
<td align="center"><big><b>ms 级</b></big><br/><sub>全市场策略扫描</sub></td>
<td align="center"><big><b>1 容器</b></big><br/><sub>零外部数据库</sub></td></tr>
</table>

**[🧭 在原基础上新增的能力](#-在原基础上新增的能力)** · **[✨ 核心功能](#-核心功能)** · **[📸 界面预览](#-界面预览)** · **[🏛️ 架构](#%EF%B8%8F-架构)** · **[⚡ 性能](#-性能)** · **[🌐 开放能力](#-开放能力open-api--mcp)** · **[🚀 快速开始](#-快速开始)** · **[📚 完整文档](#-完整文档)** · **[💬 联系我](#-支持与交流)**

</div>

---

> 🧩 本仓库基于开源项目 [Tick Stock Panel](https://github.com/shy3130/tick-stock-panel) 的数据管道与策略内核继续演进，由 [657793814](https://github.com/657793814) 维护；原始 MIT 许可与署名完整保留，详见 [LICENSE](./LICENSE) 与下方 License 说明。
>
> 在原有 A 股能力之上，这里补齐了多市场、趋势研判与智能选股、研究与参考数据、新闻资讯、持仓提醒等一整层能力，界面与工程链路也重做了一遍 —— 增量清单见 [在原基础上新增的能力](#-在原基础上新增的能力)，实现细节与升级复核见 [架构 · 多市场扩展](#多市场扩展--港美股独立口径) 与 [演进与升级基线](./docs/secondary-development.md#0-本仓库演进基线)。

---

> [!IMPORTANT]
> ⚠️ 本项目谨作为本地量化提供解决思路与方案，**不作为投资软件或者看盘软件**。**明确不做**：不对标同花顺 / 通达信，不内置「AI 荐股 / 涨停预测」。数据源已插件化，可任意接入第三方数据源。仅供学习研究使用。

📮 问题反馈与使用交流：邮件 **657793814@qq.com**，或扫码添加微信「咚咚锵」（见[支持与交流](#-支持与交流)）· 觉得有用请点个 ⭐ Star

---

<a id="why-tsp"></a>
<a id="-为什么做-tsp"></a>

## 💡 为什么做 TSP

| 用脚本/拼凑工具做量化,你大概率遇到过         | TSP 的解法                                                                                               |
| :------------------------------------------- | :------------------------------------------------------------------------------------------------------- |
| 数据源绑死,换一家要重写整套拉数代码          | **能力路由矩阵**:6 类数据集按源能力独立路由,随时换源,指标与回测口径不变                                  |
| 策略、回测、监控各用一套工具,口径对不上      | 全站统一 **enriched 数据口径**:策略 → 回测 → 监控 → 复盘一条链                                           |
| 盘中异动靠人盯盘,错过就是错过                | **竞价/盘中/偏移**全时段异动 + 实时弹窗、语音播报、飞书推送                                              |
| 想知道「现在强不强」,只能凭感觉              | **趋势研判 + 智能选股**:趋势分给状态,概率给历史同状态的样本分布(不足 20 次就不给),选股按硬风险先剔除 |
| 研报、涨停池、龙虎榜、估值历史散在十几个网站 | **研究数据 + 参考数据 + 东方财富**:研报/涨停池/事件日历/申万变迁/估值历史/龙虎榜一页读完, 参考数据还能直接进回测 |
| 想查个数据要在几个页面之间来回点             | **AI 对话助手**:一句话问出全站数据,取数过程逐条可见、可展开核对;还能经确认卡放行生成信号、跑回测、补数据 |
| 想基于面板数据做自己的工具/机器人,只能爬页面 | **开放接口 + MCP**:Token 六档权限、75 端点契约化、SSE 事件流,AI 客户端即插即用                           |
| 付费终端贵、云端平台数据出不了本地           | **自托管**:Docker 单容器,数据全部落在本地 Parquet,零运维                                                 |

<a id="increments"></a>
<a id="-在原基础上新增的能力"></a>

## 🧭 在原基础上新增的能力

原有版本解决的是「A 股数据 → 指标 → 策略 → 回测 → 监控」这条主链路。这里在不动主链路的前提下，把**研判、选股、多市场、研究数据、资讯与提醒**这几块补齐，并重做了界面与工程链路。

| 方向 | 在原基础上新增了什么 |
| :--- | :--- |
| **🌏 多市场** | A 股 / 港股 / 美股按 `market` 参数隔离，顶部一键切换；港美股各有独立指数池、强度梯队与市场环境口径，A 股路径、返回值与数据目录保持原样 |
| **📉 趋势研判** | 七因子合成 −100~100 趋势分并映射五档状态，配历史同状态 5 / 10 / 20 日概率分布与 AI 解读；样本不足 20 次直接标为不可用，不用先验值填坑 |
| **🎯 智能选股** | 全市场 enriched 快照打分，输出稳健 / 进攻 / 观察三组榜单，每条带推荐理由与风险标签；ST、退市、次新、低流动性、连板高位先剔除再排序 |
| **🔎 研究与参考数据** | 研报 / 涨停池 / 事件驱动 / 宏观日历只读查询；申万行业变迁、估值历史、ST 名单、上市退市状态落盘成四个点时因子组（T+1 生效），可直接进策略与回测 |
| **💰 东方财富** | 龙虎榜与融资融券日频数据免 token 拉取，因子化后进策略、回测与监控 |
| **📰 新闻资讯** | 资讯 / 快讯 / 公告 / 热门专题 / 异动解读 / 个股分时六区块，按区块独立降级，单块失败不影响整页 |
| **⏰ 持仓提醒** | 按买入批次记录成本，自动生成止盈止损与到期监控规则，复用既有监控引擎推送 |
| **🧠 AI 助手与开放接口** | 一句话问全站数据、工具足迹逐条可核对；75 端点契约 + MCP 12 工具 + SSE 事件流，写操作走确认卡 |
| **🎨 界面与工作区** | 25 个页面全面重做，扩展页单文件化（删目录即卸载）、页面插件免重建上传、菜单设置按内置 / 自定义 / 扩展分类管理 |
| **🛠️ 工程链路** | 6000+ 用例、ruff 增量门禁、CI 路径过滤与分级触发、仓库洁净检查（构建与测试产物不入库） |

> 新增能力一律做成**可插拔增量**：既有接口签名、A 股主链路与数据文件格式不动，升级时按 [演进与升级基线](./docs/secondary-development.md#0-本仓库演进基线) 复核 `market` 透传与隔离行为即可。

<a id="features"></a>
<a id="-核心功能"></a>

## ✨ 核心功能

### 数据与策略研究

| 模块 | 功能 |
| :--- | :--- |
| **🔀 能力路由** | 6 类数据集按源能力独立路由, 换源不换口径; 另有龙虎榜/两融/资金流等专有能力直连 |
| **📊 指标流水线** | 15 列基础行情落盘, 37 个技术指标读取时现算, 信号布尔列由信号库注入 |
| **🔍 策略引擎** | 全自定义策略 + 自定义信号 + AI 生成, 毫秒级扫全 A 股; 策略包一键导出/导入 |
| **🧪 回测研究** | 因子/策略/分钟回测, T+1/费用/滑点, 因子归因, 稳健参数筛选与滚动样本外检验 |
| **🔬 因子平台** | DSL 自定义因子 + 检验组合, 与策略双向联动(四条桥) |
| **⛏️ 因子挖掘** | 样本外搜索多因子组合, 显式发布、永不上线; 策略守护每日复验 |
| **📉 趋势研判** | 七因子趋势分(五档) + 历史同状态概率分布 + AI 解读, 不猜点位、不承诺收益 |
| **🎯 智能选股** | 全市场快照打分, 稳健/进攻/观察三组榜单, 附推荐理由与风险标签, 硬风险直接剔除 |

### 市场观察与监控

| 模块 | 功能 |
| :--- | :--- |
| **🌡️ 市场环境** | 情绪周期 6 阶段 + 概念/行业主线排名 |
| **🚨 异动监控** | 竞价/盘中/偏移三类异动一页覆盖 |
| **📡 监控中心** | 四类规则 AND/OR + 语音播报 + 飞书/企微/邮件/Webhook 推送 |
| **🏆 连板梯队** | 连板统计 + 概念轮动 + 盘后 AI 复盘 |
| **🧩 概念 / 行业板块** | 板块涨幅与 RPS 轮动、成员明细、盘中切换事件 |
| **📈 指数行情** | 宽基/行业指数日K与分时, 按市场(A股/港股/美股)切换指数池, 支持区间调整与手动刷新 |

### 个股、账户与提醒

| 模块 | 功能 |
| :--- | :--- |
| **📊 看板总览** | 涨跌分布、成交额、涨停连板、情绪雷达一屏概览 |
| **⭐ 自选与补齐** | 分组管理; 缺日K时按需补齐所选标的, 补齐进度 SSE 通知 |
| **📈 个股分析** | 9 类关键价位 + AI 四维分析 |
| **📄 财务概况** | 指标/利润/资产负债/现金流/股本五表, 按报告期查看 |
| **⏰ 持仓提醒** | 按买入批次记录成本, 自动生成止盈止损 / 到期监控规则 |
| **💼 模拟盘** | 多账户对比, 绑定策略自动跟单, 成交与盈亏复盘 |
| **🖼️ 复盘海报** | 图像模型生成 K 线/城市主视觉 + 服务端叠加中文排版, 一键导出精美 PNG, 可随复盘推送到企微/邮件/飞书 |

### 数据、资讯与研究

| 模块 | 功能 |
| :--- | :--- |
| **📰 新闻资讯** | 资讯 / 快讯 / 公告 / 热门专题 / 异动解读 / 个股分时, 扶摇源响应缓存(当日 10 分钟短 TTL) |
| **🔎 研究数据** | 研报 · 涨停池 · 事件驱动 · 宏观日历, 东财与华尔街见闻公开端点只读查询 |
| **📚 参考数据** | 申万行业变迁 · 估值历史 · ST 名单 · 上市退市状态, 落盘后作为点时因子进回测 |
| **💰 东方财富** | 龙虎榜 · 融资融券日频数据, 免 token 拉取, 因子化后进策略与回测 |
| **🧰 数据扩展** | 插件化数据源, 扩展字段成页, 两级拉取 / 分页 / 历史回补 / 多盘快照 |
| **🌏 多市场** | A 股 / 港股 / 美股按 `market` 参数隔离, 顶部一键切换; 港美股指数、强度梯队与市场环境独立口径 |

### 开放能力与工作区扩展

| 模块 | 功能 |
| :--- | :--- |
| **🌐 开放接口** | Token 六档权限, 75 端点契约化, 读+写闭环, SSE 事件流 |
| **🔌 MCP 服务器** | 12 个工具把面板能力交给任意 AI 客户端 |
| **🧠 AI 对话助手** | 一句话问全站数据, 工具足迹逐条可核对, 写操作走确认卡 |
| **🧩 扩展页面** | 17 个官方页面单文件化, 删目录即卸载、复制即导入 |
| **📦 页面插件** | 页面打包产物上传即挂载, 免重建宿主, 刷新生效 |
| **🎛️ 菜单设置** | 显隐/排序 + 分类 + 内置/自定义/扩展三类管理与架构徽标 |

> 📄 **25 个页面的完整功能细节**见 [docs/features.md](./docs/features.md) 与 [screenshots/](./screenshots/README.md) —— 上表之外, 回测四种研究视图、异动三时间线、页面插件运行时分发等都在其中。

---

<a id="screenshots"></a>
<a id="-界面预览"></a>

## 📸 界面预览

以下为已配置环境的实际截图。策略与扩展内容需自行创建或导入，具体界面随版本、数据源与配置而变化；点击图片可查看原图。

<table>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/看板.png"><img src="./screenshots/看板.png" alt="看板 Dashboard"></a><br><b>看板 Dashboard</b><br><sub>市场全貌、情绪与观察记录。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/策略.png"><img src="./screenshots/策略.png" alt="策略 Screener"></a><br><b>策略 Screener</b><br><sub>组织策略池，查看命中结果。</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/回测.png"><img src="./screenshots/回测.png" alt="回测 Backtest"></a><br><b>回测 Backtest</b><br><sub>净值、回撤与交易明细对照。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/挖掘因子.png"><img src="./screenshots/挖掘因子.png" alt="挖掘 Mining"></a><br><b>挖掘 Mining</b><br><sub>因子组合、样本外检验与发布。</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/监控中心.png"><img src="./screenshots/监控中心.png" alt="监控中心 Monitor"></a><br><b>监控中心 Monitor</b><br><sub>配置监控规则，追踪告警记录。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/市场环境分析.png"><img src="./screenshots/市场环境分析.png" alt="市场环境 Regime"></a><br><b>市场环境 Regime</b><br><sub>情绪周期、概念与行业主线。</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="./screenshots/智能选股.png"><img src="./screenshots/智能选股.png" alt="智能选股 Smart Picks"></a><br><b>智能选股 Smart Picks</b><br><sub>进攻 / 稳健 / 观察三组榜单，附推荐理由与风险标签。</sub></td>
    <td width="50%" valign="top"><a href="./screenshots/趋势研判.png"><img src="./screenshots/趋势研判.png" alt="趋势研判 Trend"></a><br><b>趋势研判 Trend</b><br><sub>趋势分 + 历史同状态概率分布，不猜点位。</sub></td>
  </tr>
</table>

<div align="center">

### 📸 [查看更多界面截图 »](./screenshots/README.md)

</div>

---

<a id="architecture"></a>
<a id="-架构"></a>
<a id="️-架构"></a>

## 🏗️ 架构

**TSP 的一切设计围绕一条主线:核心底座 + 扩展层。**

- **核心域(8 个)** 拥有数据与语义 —— 数据底座、能力路由、指标与执行、事件与开放通道。它们是自洽的最小系统,不依赖任何外围。
- **扩展域(5 条通道)** 只消费核心契约 —— 数据源插件、扩展数据表、自定义策略/信号、页面扩展、后端 custom 模块。**可整体替换或移除而不伤核心**:删除目录即卸载、复制目录即导入。
- 你看到的 25 个页面里,**17 个官方页面本身就是扩展**(单文件 `frontend/src/custom/<ns>/extension.tsx`)—— 监控中心页面可以整个换掉,规则引擎与推送管道属核心照常运行。**连 AI 对话助手都是扩展域的参考实现。**

> 一句话:核心是引擎,其余皆插件。下面这张图,先看懂虚线框与实线框的边界,就看懂了 TSP。

### 总览 · 网关居中的开放单体


> **双通道并行**:面板走密码会话,外部走 Token 网关 —— 互不影响、互不挤占限流。核心域 8 个域是数据与语义的所有者;扩展域 5 条通道只消费契约,零核心改动。

<div align="center">
  <img src="./assets/architecture.svg" width="920" alt="TSP 架构总览 — 网关居中的开放单体: 消费端双通道接入, 核心域 8 域拥有数据与语义, 扩展域 5 通道只消费契约">
</div>

### 架构特点

| 架构特点 | 一句话说明 |
| :--- | :--- |
| 🔀 **能力路由矩阵** | 6 类数据集按源声明能力独立路由——换源不换口径,指标与回测结果不变 |
| 🧬 **单一 enriched 口径** | 只存 15 列基础数据、读取时现算 37 个指标、信号列由信号库注入;策略 → 回测 → 监控 → 复盘吃同一份数据 |
| 📁 **文件型零运维存储** | Parquet + DuckDB,单容器零外部数据库,数据 100% 落在本地 |
| 🔁 **回测 = 实盘同路径** | 策略执行只此一条 `StrategyEngine.run`;分钟策略逐日回放 +「当日已知」纪律,杜绝未来函数 |
| 🛡️ **稳健参数筛选** | 参数按 K 段折外稳健分(0.6×中位+0.4×最差)排名而非样本内得分:主目标白名单 + 最小交易数门槛 + Top-20 全窗退化率 + 冠军收敛/高原判据;滚动样本外检验每折重优化防过拟合,冠军/最新折参数一键应用到策略 |
| 🛡️ **策略守护** | 发布的策略自动落基线,每日用新数据 K 段真实回测复验:退化自动判定 健康/观察/退役(交易数枯竭即退役),连续观察告警;退役只标记不删档,支持任意策略手动入护(尾随参考基线)。冠军按稳健分(中位+最差折)选出并做权重精调;健康冠军间低相关(日收益 Pearson≤0.7)可一键生成组合策略并入护;实验室战报聚合守护/挖掘/名额,挖掘名额满时新候选等位 |
| 🏛️ **网关居中的开放单体** | 面板密码会话与 Token 网关双通道并行;75 端点契约快照 + CI 守护,SSE 事件流与 MCP 平等开放 |
| 🚀 **重活进程隔离** | 回测跑在 spawn worker 子进程,刷新/切页重连不丢任务,主服务永不被计算卡住 |

### 核心域 / 扩展域边界

按「**数据与语义的归属 + 依赖箭头方向**」划分,而非页面外观:

|                     | 内容                                                                                                                   | 划线依据                                  |
| :------------------ | :--------------------------------------------------------------------------------------------------------------------- | :---------------------------------------- |
| **核心域 · 8**      | 数据底座 / 能力路由 / 订阅锚点(自选) / 策略与回测 / 因子与挖掘 / 环境数据生产 / 监控推送管道 / 扩展数据存储 + 认证配置 | 被多个模块消费其数据与语义,自身不依赖外围 |
| **扩展域 · 5 通道** | 数据源插件 · 扩展数据表 · 自定义策略/信号 · 页面扩展(单文件源码 + 运行时页面插件) · 后端 custom 模块                       | 只消费核心契约,可整体替换/移除而不伤核心  |

设置 → 菜单设置里每个页面带 `核心 / 扩展` 架构徽标与 `内置 / 自定义 / 扩展` 类型徽标;17 个官方页面(概念/行业板块、个股分析、财务概况、研究数据、参考数据、新闻、智能选股、趋势研判、监控中心、异动监控、持仓提醒、模拟盘、信号库、复盘、连板梯队、东方财富)已全部落地为 `frontend/src/custom/<ns>/extension.tsx` **单文件扩展** —— 删除目录即卸载、复制目录即导入;例如监控中心页面可换,规则引擎与推送管道属核心照常运行。新装默认隐藏这些扩展页面(菜单设置一键开启),老用户升级自动保持原菜单位置与排序。免宿主重建的运行时分发走**页面插件**(设置 → 页面插件,契约见 [docs/page-sdk.md](./docs/page-sdk.md))。详见 [docs/open-platform-plan.md](./docs/open-platform-plan.md)。

### 多市场扩展 · 港美股独立口径

> 在多市场注册表之上接入**港股、美股**，与 A 股并列为三个市场：指数池、日 K 同步、市场环境、强度梯队、AI 复盘各有独立口径。**A 股（`cn`）路径、返回、存储目录名、行为一律不变**；新增能力全部以 `market` 参数（默认 `cn`）隔离，缓存按市场分离。

| 能力 | 实现 | 关键接口 / 存储 |
| :--- | :--- | :--- |
| ① 全局市场切换 | `frontend/src/lib/market.tsx`（MarketProvider/useMarket/marketLabel）+ `lib/storage.ts`（`global-market` kv）+ `Layout.tsx` 顶部切换 chip + `MarketNotSupported.tsx` | 切换后各市场页面走对应市场数据/缓存 |
| ② 市场注册表 | `backend/app/markets.py`：`MarketMeta` / `ALL_MARKETS=[cn,hk,us]`；`market_of`、`normalize_symbol`、`get_market`、`exchanges_for`、`is_trading_now`、`has_limit`、`market_limit_pct`（委托 `app.price_limits`，港美股返回 None）、`stamp_tax_for`、`lot_size_for` | 港美股 `has_limit=False`；印花税 hk 双边 0.001/us 0 |
| ③ 港美股数据同步 | `POST /api/pipeline/run-market?market=hk\|us` → `daily_pipeline.run_market_sync`；标的走 `get_instruments_market` 维表；日K 前复权（`adjust="forward"`，港美股无独立除权因子表）；enriched 由既有 `run_pipeline` merge-upsert 只重算该市场标的 | `instruments_index_{hk,us}/instruments.parquet`；`kline_daily` / `kline_daily_enriched`（本地按现状共享目录，见下） |
| ④ 港美股指数 | `backend/app/services/index_sync_market.py` + `api/indices_market.py`（router `/api/indices/market`，`market` Query 默认 `hk`）：港股 HSI/恒生科技/恒生国企/红筹/创业板 GEM/恒生综合；美股标普500/纳斯达克/道琼斯/纳斯达克100/VIX；腾讯多级兜底（day/newfqkline/qt 快照）+ 东财重试 | `kline_index_daily_{hk,us}`、`instruments_index_{hk,us}` |
| ⑤ 强度梯队 | `api/screener/limit-ladder?market=hk\|us`：20 日动量档位（≥3%/8%/15%/25%）、新高/动量/放量、60 日新高/新低、板块过滤（港美股板块缺失时降级为无板块过滤） | 替代连板梯队，market 参数透传 |
| ⑥ 市场环境 Regime | `api/regime/*` 支持 `market`，动量子维度替代投机，数据 `data/regime_{hk,us}` | market 参数透传 |
| ⑦ 看板总览 | 看板总览支持 `market` 参数 | 按市场路由总览数据/缓存 |
| ⑧ 港美股 AI 复盘 | 专用 system prompt（禁用涨停/连板）、NDJSON 流式、按市场隔离 + `GET /api/market-recap/market-data` 数据版复盘 | 市场隔离数据 |
| ⑨ 港美股选股门控 | 涨停类策略（`signal_limit_up`/`signal_broken_limit_up` 等）在 hk/us 自动过滤并提示；仅在明确 market 时才影响策略运行 | `api/strategy.py` run/run-all 门控；涨停类策略标记（tags 含涨停/连板） |
| ⑩ 回测市场印花税 | `backtest/engine.py`（MatcherConfig.market、`_stamp_tax_pct`）、`backtest/factor.py`（FactorConfig.market、`_round_trip_cost`）：显式 market 时用 `markets.stamp_tax_for` 覆盖策略自定义值（hk 双边 0.001、us 0）；market=None 时 A 股单边口径不变 | 矩阵缓存 `.backtest_matrix_cache_{market}` |
| ⑪ 个股关键价位 / market 路由 | 个股关键价位支持 market 路由 | 按市场路由 enriched 目录 |

#### 本地存储口径适配（现状适配，非照搬参考目录结构）

- 本地 A 股只有单一 `kline_daily` / `kline_daily_enriched`（共用 `stock` 池），**无港美股独立目录**。为保持最小改动、不破坏共享 enriched 路径，港美股日K/enriched 写入同一目录，由既有 `run_pipeline` merge-upsert 只对指定市场标的重算。
- 港美股个股维表单独存 `instruments_index_{hk,us}/instruments.parquet`，避免污染 A 股共用 `instruments` 池；`repository.get_instruments_market` 默认 `cn`，A 股行为不变。
- 港美股无成交额、无概念/行业、无分时（`/minute` 恒空）；美股指数历史仅快照标记 `snapshot:true`；涨停/连板策略在港美股不可用（已门控）。

#### 当前边界与升级复核（诚实声明）

- **页面层**：看板、策略、回测、自选、市场环境、指数、数据页及复盘/分析类扩展页已读取 `useMarket` 并传 `market`；未接入的页面仍按 A 股（`cn`）口径展示。
- **接口层**：`overview` / `screener` / `regime` / `kline` / `abnormal` / `watchlist` / `stock_analysis` 等接口已接受 `market` 查询参数；其他接口保持上游 A 股默认行为。
- **能力边界**：港美股不支持涨停/连板类策略、分时与板块/概念行业数据；美股指数历史仅以 `snapshot:true` 标记快照。A 股路径、返回与存储目录名保持不变。
- **升级复核**：本章节为增量能力，合并上游后按 [演进与升级基线](./docs/secondary-development.md#0-本仓库演进基线) 重新核对 `market` 透传与市场隔离行为。

> 本章节由多市场扩展复刻工作沉淀，随后续集成推进更新。

### 关键机制

| 机制                 | 说明                                                                                                                                                                                                                     |
| :------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **能力路由矩阵**     | 各数据集按源声明能力独立路由,注册表集中定义、可扩展:TICKFLOW 档位探测(None/Free/Starter/Pro/Expert)+ 插件源能力声明,fail-closed(声明 `pct_unit` 未声明即拒)。同一数据集可随时换源,指标与回测口径不变                     |
| **财务多源合并**     | 按 `(symbol, period_end)` 报告期累积,多源取并集、逐列按公告日取最新(PIT);公告前一律空值,绝不填 0                                                                                                                         |
| **非路由数据集直连** | 龙虎榜/盘前风向标/交易日历等 fuyao 专有能力不进路由矩阵,由独立服务直连消费——按日 JSON 缓存(历史不可变)、交易日回退、四态降级                                                                                             |
| **回测执行隔离**     | 回测在 spawn worker 子进程运行,持久 run ID,刷新/切页重连不丢任务;子进程结果消息经锁保护回传                                                                                                                              |
| **开放网关**         | Token 通道与面板密码会话并行互不影响:网络门禁(默认仅本机/内网, `API_TOKEN_LOCAL_ONLY=0` 放开) → 认证 → 六档 scope 校验 → 每 Token 滑动窗口限流(默认 120 次/分,O(1) 内存)→ 放行;管理面(数据同步/表结构/设置)永不开放给 Token                                                         |
| **事件总线**         | 进程内发布/订阅(慢消费者丢旧保新,广播失败不反噬主流程),告警落盘唯一入口已挂接;SSE 流按票据 scope 过滤,票据一次性 60 秒过期                                                                                               |
| **交易日探针**       | fuyao 交易日历(确定性,含调休)→ tickflow 全市场行情时间戳探针(OR 语义)→ 工作日兜底;节假日自动停掉实时轮询与分钟增量,零无效请求                                                                                            |
| **扩展自动发现**     | 后端 `app/custom/<包>/` 启动时自动发现、注册独立路由(版本不符或 setup 失败即隔离跳过);前端 `src/custom/<ns>/extension.tsx` 单文件即完整扩展(组件+路由+导航),构建时自动挂载 —— 删除目录即整体卸载、复制目录即导入;运行时分发走**页面插件**(上传即挂载,免重建宿主) |

### 技术栈

| 层           | 选型                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| :----------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **后端**     | ![Python](https://img.shields.io/badge/Python_3.11+-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?logo=pydantic&logoColor=white) APScheduler · sse-starlette                                                                                                                                                                                                                                                                       |
| **数据**     | ![Polars](https://img.shields.io/badge/Polars-CD882D?logo=polars&logoColor=white)（计算）· ![DuckDB](https://img.shields.io/badge/DuckDB-FFF100?logo=duckdb&logoColor=black)（查询）· Parquet（存储）                                                                                                                                                                                                                                                                                                                                                                     |
| **回测**     | 自研仓位模拟引擎(T+1/费用/滑点/分钟回放)· vectorbt(部分路径)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| **数据源**   | [TickFlow](https://tickflow.org/auth/register?ref=V3KDKGXPEA) 官方 SDK · fuyao(同花顺 REST) · [TdxQuant](https://help.tdx.com.cn/quant/)(通达信量化,实时/五档/日K/复权/分钟) · 插件化扩展(YAML 自定义源)                                                                                                                                                                                                                                                                                                                                                                              |
| **AI**(可选) | ![OpenAI兼容](https://img.shields.io/badge/OpenAI兼容-412991?logo=openai&logoColor=white) Chat Completions 与 Responses 双协议 · DeepSeek / 通义 / Ollama 等 · 策略生成 / 报告 / **对话助手**(助手依赖工具调用能力, 需 OpenAI 兼容接口)                                                                                                                                                                                                                                                                                                     |
| **MCP**      | [mcp-server](./mcp-server/README.md)(官方 SDK 2.x, stdio) — 12 工具按 scope 暴露,权限裁决复用开放网关                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| **前端**     | ![React 18](https://img.shields.io/badge/React_18-61DAFB?logo=react&logoColor=black) ![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white) ![Tailwind](https://img.shields.io/badge/Tailwind-06B6D4?logo=tailwindcss&logoColor=white) Tanstack Query · [Lightweight Charts](https://www.tradingview.com/lightweight-charts/)(TradingView 开源) · ![ECharts](https://img.shields.io/badge/ECharts-AA344D?logo=apacheecharts&logoColor=white) · dnd-kit |
| **部署**     | ![Docker](https://img.shields.io/badge/Docker_单容器-2496ED?logo=docker&logoColor=white) 两阶段构建,前端 dist 拷进后端镜像                                                                                                                                                                                                                                                                                                                                                                                                                                                |

---

<a id="performance"></a>
<a id="-性能"></a>

## ⚡ 性能

不是口号 —— 每一行都有机制支撑,数字全部来自本仓库的真实测试与实现。

### 核心引擎

| 场景           | 表现                                                              | 靠什么                                         |
| :------------- | :---------------------------------------------------------------- | :--------------------------------------------- |
| 全市场策略扫描 | **毫秒级**                                                        | Polars 列式引擎 + enriched 预计算,谓词下推过滤 |
| 指标与信号     | 只存 **15 列**基础数据, 读取时现算 **37 个**指标 + 信号列                     | 分层缓存:存储最小化、读取零冗余、写入即失效    |
| 盘后管道       | 增量分区,只算新交易日                                             | enriched 按日分区 + 指标流水线增量帧           |
| 实时行情       | 自选优先,全市场按档位分流                                         | 交易日探针,节假日自动停轮,零无效请求           |
| 回测           | 子进程隔离不卡主服务,刷新重连不丢任务                             | spawn worker + 持久 run ID + 重活并发闸        |
| 部署与兼容     | 单容器**零外部数据库**(Parquet + DuckDB 文件型) · 新老 CPU 双内核 | polars rtcompat 兼容内核,运行时自动探测        |

> 开放层的性能(网关裁决 O(1)、契约快照守护、亚秒级事件推送等)见下方[开放能力](#-开放能力open-api--mcp)章节。

| 能力         | 表现                               | 靠什么                                       |
| :----------- | :-------------------------------- | :------------------------------------------ |
| 开放 API     | **75 端点** · 每 Token 120 次/分    | 进程内滑动窗口限流,O(1) 内存,零外部依赖    |
| 网关裁决     | 认证→scope→限流,纯内存单函数完成    | 单一裁决点(`evaluate`),无数据库往返        |
| 契约稳定性   | 机器可读契约 + **快照测试**守护     | 开放面增删必须显式改快照,CI 拦截无意识变更 |
| 数据写闭环   | 外部写入复用管理端同一校验/落盘路径 | `write:ext` 只写行数据,表结构锁死管理面    |
| 事件推送     | 告警落盘即广播,**亚秒级**到 SSE 流  | 进程内事件总线(丢旧保新)+ 一次性票据订阅   |
| MCP 工具调用 | 12 工具按 scope 联动暴露            | 薄桥零业务逻辑,权限裁决复用网关            |
| 质量保障     | **6000+ 测试用例** · CI 状态以本仓库 Actions 为准 | GitHub Actions CI(后端全量 + 前端单测/构建)     |

---

<a id="open-api"></a>
<a id="-开放能力open-api--mcp"></a>

## 🌐 开放能力(Open API + MCP)

面板的核心能力不只长在页面上 —— **全部开放成受控接口**,外部程序与 AI 客户端平等消费:

> 🌐 **上游开放平台门户**：[tsp.shy313.com](https://tsp.shy313.com/)（上游服务，与本仓库部署无关）
> 本仓库的开放接口随本地部署提供: **设置 → 开放接口** 创建 Token, [examples/open-api](./examples/open-api/README.md) 可直接运行。

<table>
  <tr>
    <td width="50%" align="center"><b>设置 → 开放接口 · Token 管理</b><br/><sub>明文只显示一次,六档 scope 按需授予</sub></td>
    <td width="50%" align="center"><b>设置 → 菜单设置 · 架构标注</b><br/><sub>每页核心/扩展徽标,悬停看归属原因</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="./screenshots/开放接口.png" alt="开放接口 Token 管理"></td>
    <td width="50%"><img src="./screenshots/菜单架构标注.png" alt="菜单核心/扩展架构标注"></td>
  </tr>
</table>

| 能力            | 说明                                                                                                                                                                           |
| :-------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **API Token**   | `设置 → 开放接口` 创建,明文只显示一次,SHA-256 哈希存储,吊销立即生效                                                                                                            |
| **网络门禁**    | Token 通道默认仅本机/内网调用,公网一律 403(`API_TOKEN_LOCAL_ONLY=0` 显式放开,远程推荐 SSH 隧道);门禁先于验签,不泄露 Token 有效性也不消耗限流额度                              |
| **六档 scope**  | `read:market` / `read:ext` / `write:ext` / `read:analysis` / `run:backtest` / `paper:trade`,管理面永不开放给 Token                                                             |
| **75 端点契约** | `GET /api/openapi.json?tier=a` 机器可读,Postman/代码生成即用;**契约快照测试 + CI 守护**,开放面变更必须显式确认                                                                 |
| **数据写闭环**  | `write:ext` 程序化写入扩展表行数据(与内置数据同台分析),表结构锁死在管理面                                                                                                      |
| **SSE 事件流**  | 60 秒一次性票据订阅实时告警推送,票据只继承 scope 不放大权限                                                                                                                    |
| **MCP 服务器**  | 12 个精选工具,按 Token scope 暴露;模拟盘交易刻意不交给 AI                                                                                                                      |
| **示例与文档**  | [examples/open-api](./examples/open-api/README.md) 四个零依赖可运行示例 · [docs/features.md → 开放接口](./docs/features.md) · [开放平台设计方案](./docs/open-platform-plan.md) |

> 开放接口面向**本部署的二次开发与本地工具集成**(自有页面、脚本、机器人、MCP 客户端),不作为数据对外分发通道;公网部署默认仅接受内网 Token 调用,详见 [configuration.md → 开放接口网络门禁](./docs/configuration.md#开放接口网络门禁默认仅本机内网)。

```bash
# 十行内跑通第一个调用
curl -H "Authorization: Bearer tsp_xxxx" \
  "http://localhost:3018/api/kline/daily?symbol=600519.SH&limit=10"
```

---

<a id="assistant"></a>
<a id="-ai-对话助手"></a>

## 🤖 AI 对话助手

不想挨个页面点着找数据?**把问题直接问出来** —— 助手在本地真实数据上调用工具取数, 逐字流式作答, 每次取数都可展开核对。

![AI 对话助手 — 市场总览问答](./screenshots/AI对话助手.png)

| 打开方式          | 说明                                 |
| :---------------- | :----------------------------------- |
| **悬浮球**        | 可拖动, 位置记忆; 生成中带状态指示点 |
| **侧栏「AI 助手」行** | 左上角状态区 (AI 配置行下方), 一键展开 |
| **⌘K / Ctrl+K**   | 全局快捷键随时呼出, Esc 关闭         |

### 能问什么

21 个查询工具覆盖全站页面能力, 5 个动作工具经确认卡放行 (可开免确认):

| 类别             | 覆盖能力                                                                                                                    |
| :--------------- | :-------------------------------------------------------------------------------------------------------------------------- |
| **个股**         | 实时行情快照(支持批量) · 日线区间 · 关键价位分析 · 财务五表(指标/利润/资负/现金流/股本)                                     |
| **大盘**         | 看板总览(涨跌家数·成交额·涨停连板·情绪雷达) · 指数行情 · 市场环境(regime) · 异动监控                                        |
| **板块**         | 概念/行业板块盘中轮动、切换事件与资金排名                                                                                   |
| **我的数据**     | 自选列表(含备注与实时涨跌) · 持仓提醒 · 信号库                                                                              |
| **策略与因子**   | 策略目录 · 执行策略取标的 · 因子目录 · 因子全市场排名                                                                   |
| **扩展内容**     | 扩展数据表(列表·字段·数据日期, 读行支持过滤/排序/日期范围) · 自定义策略与信号                                               |
| **数据健康**     | 完整性检查(日线/enriched/分钟K 覆盖区间与停更、财务表缺口、单标的滞后) · 同步任务进度                                       |
| **动作(须确认)** | 生成信号策略(声明式白名单条件, 落库即用) · 创建 AI 策略草稿(草稿态, 发布后生效) · 运行策略回测 · 加入自选 · 数据补全(盘后管道/财务表/分钟K扩展, 后台执行·单飞去重) |

### 交互设计

- **工具足迹卡** — 每次调用的工具名、参数、耗时、结果摘要均可展开核对; 取数可核对是设计铁律
- **动作确认卡** — 生成信号/回测/加自选/数据补全等写操作先弹确认卡(完整待执行参数可见), 你点「确认执行」才真正运行; 拒绝或 120 秒超时自动取消; 可在助手界面开启免确认(默认关, 轮次检查点安全阀不受影响)
- **逐字流式 + 非模态面板** — 从页面右缘滑入可拖宽(宽度记忆), 边看行情边问; 新会话带分组快捷建议, 个股问答附走势双图(日K + 分时)
- **会话历史跨设备** — 服务端注册表同步(回测/挖掘/优化/滚动任务同步接回), 本地存储降级为缓存
- **固定合规提示** — 每条回答完成后附风险提示与数据口径提示; 轮次检查点与连续执行上限可在设置调整

### 扩展域的参考实现

后端 `app/custom/assistant/` + 前端 `src/custom/assistant/` 各自独立, 删除目录即整体卸载(见上方[架构](#-架构)); 数据补全工具与数据页共用同一条触发路径, 单飞去重天然一致。未配置 AI Key 或供应商不支持工具调用时 fail-closed, 直接提示前往设置页。

> ⚠️ 助手是数据分析工具, 不提供买卖指令; 涉及交易决策的问题会转换为客观的技术/财务状态、关键价位、风险因素与条件情景。

---

<a id="quick-start"></a>
<a id="-快速开始"></a>

## 🚀 快速开始

<div align="center">

### 已装 Docker?本地构建跑起来 ⬇️

```bash
git clone https://github.com/657793814/tick-stock-panel.git
cd tick-stock-panel
cp .env.example .env            # compose 的 env_file 要求 .env 存在
docker compose up --build -d
```

**打开 <http://localhost:3018> 即可使用** · 本地构建以当前仓库源码为准，包含本仓库的多市场与界面能力；数据落在仓库根目录的 `./data`。

> ⚠️ `docker-compose.yml` 会把宿主机 `./frontend/dist` 挂载到容器 `/app/static`。如果你改过前端源码，先执行 `pnpm --dir frontend install && pnpm --dir frontend build` 重建 dist 再启动，否则 3018 仍显示旧界面。后端 `.py` 改动只需 `docker compose restart`。

**还没决定要不要部署?** 可先看 **[完整功能说明](./docs/features.md)** 与 **[截图预览](#-界面预览)**。

</div>

<br/>

| 方式                                  | 适合谁                      | 前置要求                                                                             |
| :------------------------------------ | :-------------------------- | :----------------------------------------------------------------------------------- |
| **[A · Compose 本地构建](#install-compose)**(即上方命令) | ⭐ 推荐:跑当前源码的完整能力 | Docker |
| **[B · 本机 AI 代部署](#install-ai)** | 完全不想碰命令行 | 任一本机 AI 编程助手 |
| **[C · Dev 模式](#install-dev)** | 想改代码 / 深度定制 | Python ≥ 3.11 · Node ≥ 20 · [uv](https://docs.astral.sh/uv/) · pnpm(`npm i -g pnpm`) |
| **[D · 桌面客户端](#install-desktop)** | 想要原生桌面窗口、免装环境 | Windows 10+ / macOS(Apple Silicon) |

<a id="install-compose"></a>

### 方式 A:Docker Compose(本地构建,全套挂载,推荐)

```bash
cp .env.example .env
docker compose up --build -d
# 打开 http://localhost:3018
```

> 不要用 `docker run ... ghcr.io/shy3130/tick-stock-panel:latest` 或 `ghcr.io/657793814/tick-stock-panel:latest` 作为本仓库的部署入口：前者不含本仓库新增的能力，后者不保证包含当前源码的改动。GHCR 镜像只作为可选试跑，且**只在打 `v*` tag 发版时构建**，日常提交不会刷新，入口见 [docs/deployment.md](./docs/deployment.md)。

<details>
<summary><b>🐳 Codex CLI 挂载、版本覆盖与插件开关(点开查看)</b></summary>

镜像内置固定版本的 **Codex CLI**，Compose 会将主机 `${HOME}/.codex` 只读挂载到容器，因此主机需先完成 Codex 登录。若主机 Codex 使用 loopback local-access provider，容器会保留实际端口并自动将主机名映射为 `host.docker.internal`。需要覆盖镜像内版本时可设置构建参数：

```bash
CODEX_CLI_VERSION=0.144.3 docker compose up --build
```

> **Windows 用户注意**：纯 PowerShell / CMD 下 `HOME` 环境变量通常未设置，会导致挂载路径解析失败、容器读不到 Codex 登录态。请在 `.env` 中显式指定主机 Codex 目录：
>
> ```bash
> # PowerShell 示例(实际路径以本机为准)
> echo "CODEX_HOME_HOST=C:\Users\你的用户名\.codex" >> .env
> ```

> Codex CLI 模式允许 TickFlow 容器读取本机 Codex 登录凭据，仅应在受信任的本机环境启用。凭据目录以只读方式挂载，不会写入镜像。


</details>

> 📖 Docker 进阶、老 CPU 兼容、访问密码设置等见 [docs/deployment.md](./docs/deployment.md)。

<a id="install-ai"></a>

### 方式 B:本机 AI 代部署(AI玩家首选)

装一个本机 AI 编程助手(Trae / Codex / OpenCode / ZCode / WorkBuddy 等,任选其一),新建一个空文件夹用助手打开,把下面这段话原样发给它:

```text
帮我部署项目 https://github.com/657793814/tick-stock-panel 到本机:
克隆到当前文件夹;先 cp .env.example .env;有 Docker 就执行 docker compose up --build -d 本地构建(确保包含仓库最新改动);不要用 GHCR 现成镜像代替本地构建;
缺少的依赖(Docker / Python / Node)帮我一起装好;
最后告诉我浏览器打开哪个地址、需要填哪些 Key。
```

AI 会自动完成克隆、装依赖、启动服务,完成后浏览器打开 <http://localhost:3018> 即可;`TICKFLOW_API_KEY` 等配置按 AI 提示填,详见 [配置](#️-配置)。

<a id="install-dev"></a>

### 方式 C:Dev 模式(二次开发推荐)

```bash
cp .env.example .env       # 按需填 TICKFLOW_API_KEY(留空 = None 模式)
./dev.sh                   # Windows: .\dev.ps1
```

自动检查 / 下载依赖、释放端口、同时起前后端。后端 → <http://localhost:3018> · 前端 → <http://localhost:3011>。

Windows 启动器的可用参数:

```powershell
.\dev.ps1                  # 开发模式, 后端文件变更自动重载
.\dev.ps1 -NoReload        # 内测/长时间运行: 不启用 --reload, 不会反复全量预热
.\dev.ps1 -Force           # 已有同端口实例时先结束它再启动
.\dev.ps1 -BackendPort 8000 -FrontendPort 5173
```

- **停止请用 Ctrl-C**,不要点窗口右上角的 X —— 只有 Ctrl-C 会走到清理逻辑,结束整棵进程树。
- 子进程输出重定向到 `data/logs/{backend,frontend}.{out,err}.log`,启动器本身只做有界 tail,内存占用恒定。排查问题优先看这几个文件,后端自身的 `data/logs/backend.log` 会单独按大小轮转 (10MB×3)。
- 启动前会检测同端口是否已有本项目后端:有则直接拒绝启动并打印 PID,避免多开叠加内存(每个实例常驻 1GB 以上)。换端口调试的实例不会被误杀。

<a id="install-desktop"></a>

### 方式 D:桌面客户端(Windows / macOS)

从本仓库的 [Releases](https://github.com/657793814/tick-stock-panel/releases) 下载对应安装包:Windows 双击 `TSP-Setup-x64-*.exe` 按向导安装即可;macOS 下载 `TSP-macos-arm64-*.dmg`。

> 若本仓库尚未发布安装包,请改用方式 A / C 从源码构建；上游 [Releases](https://github.com/shy3130/tick-stock-panel/releases/latest) 的安装包不含本仓库的新增改动。

<details>
<summary><b>🍎 macOS 安装注意事项(点开查看)</b></summary>

- **仅支持 Apple Silicon(M 系列芯片)**,暂无 Intel 版本。
- **数据位置**:用户数据(API Key、AI 配置、自选、行情数据)存放在 `~/Library/Application Support/TSP`,**升级替换 TSP.app 不会丢失**。
- **≤ v0.3.6 老用户升级须知**:旧版把数据存在 App 包内部(`TSP.app/Contents/MacOS/data`),直接用新 App 替换会把旧数据一起移入废纸篓。升级前请先备份该目录;若已替换,可从废纸篓把旧 `TSP.app` 拖出并取出 `Contents/MacOS/data`,恢复进新 App 同位置后启动一次,程序会自动把数据迁移到上述安全位置。
- 打开 dmg 后,请先把 **TSP.app 拖入「应用程序(Applications)」再运行**;不要直接在 dmg 挂载窗口里双击运行 —— 挂载卷是只读的,会导致启动即退出。
- 首次打开会被 macOS Gatekeeper 拦截(安装包暂未做开发者签名与公证):前往 **系统设置 → 隐私与安全性**,下滑到「已阻止使用 "TSP"」→ 点 **仍要打开**,再按提示确认一次。
- 若提示 **「"TSP" 已损坏,无法打开」**,或完成上一步后仍一闪退出:打开「终端」执行下面的命令,然后再启动(`xattr` 为 macOS 自带命令,作用是移除下载文件上的隔离标记,不会改动系统设置):

```bash
xattr -dr com.apple.quarantine /Applications/TSP.app
```

</details>

### 内存占用与低配机器

以下为已有环境的测量与配置参考，实际资源需求随数据规模、版本与机器而变化。

后端启动后会在内存里保留一份完整的 enriched 历史宽表(指标 + 扩展数据列),供策略扫描、监控和回测直接复用,这是主要的内存来源。实测(243 个交易日、约 108 万行、105 列):

| 场景 | 常驻内存 | 启动预热峰值 |
| :-- | --: | --: |
| 默认配置(按 CPU 核数并行) | ~1.3 GB | ~1.5–1.8 GB |
| `POLARS_MAX_THREADS=2` | ~0.8 GB | ~1.2 GB |

给出的是 macOS arm64 实测值。Windows 的内存工作集通常比 macOS 的 RSS 更"实",同一数据量下数值接近或略高;Polars 释放的页不会立即归还系统,所以监控里看到的是历史高水位而不是实时占用。

**2 GB 内存的服务器/小主机建议:**

```ini
# .env
POLARS_MAX_THREADS=2        # 主要收益项: 用约 40% 的构建耗时换 500MB 内存
```

```yaml
# docker-compose.yml 的 app 服务
    mem_limit: 1500m
    memswap_limit: 3g         # 留 swap 缓冲, 避免偶发峰值直接触发 OOM kill
```

- **不要在 2 GB 机器上跑回测/稳健优化/因子挖掘**:这类任务会另起独立 worker 进程并重新加载整套后端,单个约 800 MB,与主进程叠加必然超出。
- **不要多开实例**:每个后端实例都会各自构建一份历史缓存。重复运行启动脚本会叠加占用,Windows 可用下面的命令确认是否只有一个:

  ```powershell
  Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -like '*uvicorn*app.main:app*' } |
    Select-Object ProcessId, ParentProcessId, CommandLine
  ```

- **确认预热规模**:`data/logs/backend.log` 中的 `enriched 历史缓存: N rows` 表示本次预热实际载入的行数,N 越大占用越高。历史数据较少时(例如首次只同步了几十天)内存会明显低于上表。

**内存保护环境变量**(`/health` 的 `memory` 字段可实时观察主进程 RSS / 系统可用 / cgroup 节流计数):

| 变量 | 默认 | 作用 |
| :-- | :-- | :-- |
| `TICK_WORKER_RSS_LIMIT_BYTES` | `6442450944` (6GiB) | 回测/优化独立 worker 的 RSS 上限, 超限终止并返回明确错误(而非拖垮整机); `0` = 不限制。也可在 **设置 → 系统设置 → 性能与内存** 以 GiB 配置 (保存后下一任务生效, 无需重启); 环境变量显式设置时优先于界面配置 |
| `TICK_HEAVY_MIN_AVAILABLE_BYTES` | `1073741824` (1GiB) | 有效可用内存低于该值时, 新的重任务(回测/因子批量/挖掘)挂起等待内存恢复; 有效预算取宿主机与容器 cgroup v1/v2 的较小值, 包含父级限额和 `memory.high`; `0` = 不检查 |
| `TICK_DUCKDB_READ_CONCURRENCY` | `3` | DuckDB 并发读上限。读查询走独立连接(MVCC), 同步期的长扫描不再阻塞交互读; 并发数越高峰值内存越大, `1` = 完全串行(旧行为) |

### 跑起来后的第一次使用

1. **设置 → 凭据与能力** → 点 **重新检测**,确认档位标签与能力路由矩阵
2. **设置** → **立即跑盘后管道**:拉日 K + 计算 enriched 表(None / Free 走 free-api,当日数据盘后 1-2 小时可用)
3. **自选**页加标的 → **策略**页点策略卡片扫描 / 配自定义信号
4. **回测**页选策略 + 区间 → 看净值 / 夏普 / 交易明细(SSE 实时进度),结果可导出 CSV、存候选一键复测
5. **监控中心**配规则,盘中实时弹窗 + 持久化记录;**异动监控**覆盖竞价/盘中/偏移全时段;**持仓提醒**按买入批次自动生成止盈止损规则
6. **研究数据 / 参考数据 / 东方财富**补齐研报、涨停池、事件日历、申万行业、估值历史与龙虎榜 —— 参考数据与东财落盘后自动进因子库/回测;**趋势研判**看趋势分与历史概率,**智能选股**看三组榜单
7. 配好 AI Key 后,**悬浮球 / ⌘K** 呼出 **AI 对话助手**,直接问「今天市场怎么样」「我的自选表现如何」「我的扩展数据表里有什么」,或让它「生成一个放量站上 20 日线的信号」「检查一下数据完整性」——写操作会先弹确认卡, 你点确认才执行
8. 想接自己的程序?**设置 → 开放接口**建个 Token,照着 [examples/open-api](./examples/open-api/README.md) 十分钟跑通第一个脚本;AI 玩家直接配 [MCP](./mcp-server/README.md)
9. 想定制页面?核心之外 17 个官方页面都是单文件扩展(新装默认隐藏,在**设置 → 菜单设置**开启);自己开发的页面用 [frontend/page-pack-template](./frontend/page-pack-template) 打包,经**设置 → 页面插件**上传即用,宿主无需重建

---

<a id="configuration"></a>
<a id="️-配置"></a>
<a id="-配置"></a>

## ⚙️ 配置

所有配置从根目录 `.env` 读取(复制 `.env.example` 开始),也可在面板 **设置** 页修改。最常用的三项:

```ini
TICKFLOW_API_KEY=              # 留空 = None 模式(历史日K免费);填 Key 解锁更多
AI_API_KEY=                    # 留空 = 关闭 AI;填 Key 启用策略生成与 AI 对话助手
PORT=3018                      # 服务端口
```

> 📖 完整配置项(数据源档位、AI、服务、密码、老 CPU 兼容)见 [docs/configuration.md](./docs/configuration.md)。

---

<a id="roadmap"></a>
<a id="️-路线图"></a>

## 🗺️ 路线图

以下保留上游早期阶段与版本规划记录；本仓库的发布状态请查看 [Releases](https://github.com/657793814/tick-stock-panel/releases)，上游发布状态见 [上游 Releases](https://github.com/shy3130/tick-stock-panel/releases)。

> 表内版本行里的端点数是**该版本当时的契约规模**（61 / 65 / 68），当前规模见上文 [开放能力](#-开放能力open-api--mcp)（75 端点）。
> **v1.0.0 是本仓库首个正式版本**：版本号从上游 `0.3.x` 重新起算，逐条变更见 [CHANGELOG](./CHANGELOG.md)。

| Phase                 | 内容                                                                                                                               | 状态          |
| :-------------------- | :--------------------------------------------------------------------------------------------------------------------------------- | :------------ |
| 0-1                   | 仓库骨架 · FastAPI 壳 · 能力探测 · K 线同步与分析页                                                                                | ✅            |
| 2-3                   | Polars enriched 流水线 · Screener · 回测引擎(T+1/手续费/止损)                                                                      | ✅            |
| 4-5                   | 监控引擎 · 四类监控规则 · 实时 SSE 推送 · 持久化记录                                                                               | ✅            |
| 6                     | 个股分析(专用日 K + 9 类关键价位 + AI 四维分析)                                                                                    | ✅            |
| **v0.2**              | 因子挖掘全链路 · 市场阶段与主线识别 · 异动监控 · 数据源插件化                                                                      | ✅            |
| **v0.3**              | 能力路由矩阵 · fuyao 数据源(财务/龙虎榜/风向标) · 分钟策略与回测 · 交易日探针 · 全时段异动中心 · 回测导出与候选复测                | ✅            |
| **AI 助手**           | 对话式数据问答与操作: 21 查询 + 5 动作工具(确认卡放行可免确认, 含生成信号/创建策略草稿/回测/加自选/数据补全) · 逐字流式 + 工具足迹卡 · 完全解耦扩展模块 | ✅            |
| **v0.3.2 开放能力版** | API Token + 六档 scope 网关 · 61 端点契约(快照+CI 守护) · 扩展数据读写闭环 · SSE 事件流 · MCP 服务器 · 核心/扩展域边界标注         | ✅            |
| **v0.3.6**            | [TdxQuant](https://help.tdx.com.cn/quant/) 数据源(realtime/五档/日K/复权/分钟) · 11 官方页面单文件扩展化 + 运行时页面插件 · 扩展表两级拉取配方(概念/行业出厂即用) · AI Responses 协议与会话跨设备 · 情绪评分口径可配置 · 财务画像手动拉取 · 策略池叠加分组 · 65 端点契约 | 🚧          |
| **v0.3.7**            | 模拟盘重构(多账户对比·策略自动执行) · 桌面修复(TdxQuant Key 探测·macOS 数据目录移出 .app 包) · 界面缩放 transform scale 修复 · 策略安全校验加固(GH #475) · 68 端点契约 | 🚧          |
| **v1.0.0 研究线**      | **趋势研判**(七因子趋势分 + 历史同状态概率, 样本不足即不给) · **智能选股**(稳健/进攻/观察三组 + 硬风险剔除) · **研究数据**(研报/涨停池/事件驱动/宏观日历) · **参考数据**(申万变迁/估值历史/ST/上市退市, 作为点时因子进回测) · **新闻资讯**(资讯/快讯/公告/专题/异动解读) · **东方财富**(龙虎榜/两融因子化) · **持仓提醒** · **信号库** | ✅            |
| **v1.0.0 多市场与界面** | A 股 / 港股 / 美股按 `market` 隔离 · 全站 UI 重做 · 策略与因子线整合；边界与升级复核见 [演进与升级基线](./docs/secondary-development.md#0-本仓库演进基线)                | ✅ 已落地 |

---

<a id="documentation"></a>
<a id="-完整文档"></a>

## 📚 完整文档

> 🗂️ **不知道从哪看?** [**文档索引**](./docs/README.md) 按「用 → 改 → 设计 → 归档」分层, 先挑任务再挑文档。
> 📝 **每个版本改了什么**见 [CHANGELOG.md](./CHANGELOG.md); 历史方案与审查报告归档在 [docs/plans](./docs/plans/README.md)。

### 安装与日常使用

| 文档                                                                                               | 内容                                                                 |
| :--- | :--- |
| [部署指南](./docs/deployment.md) | 部署方式(Dev / Docker / GH Actions)、老 CPU 兼容、更新代码、访问密码 |
| [配置说明](./docs/configuration.md) | 所有 `.env` 配置项详解(数据源、AI、服务、密码、数据目录) |
| [完整功能说明](./docs/features.md) | 各功能模块详细说明(策略/指标/回测/监控/个股分析/数据扩展/开放接口) |

### 策略与研究

| 文档                                                                                               | 内容                                                                 |
| :--- | :--- |
| [策略体系](./docs/strategy.md) | 策略体系(全自定义化 + 三种扩展方式 + 文件结构) |
| [AI 策略迭代](./docs/strategy-iteration.md) | AI 策略迭代协议:台账 / 证据包 / 门槛判定 / 提示词卡片 |
| [因子与策略挖掘](./docs/mining.md) | 因子与策略挖掘口径、防泄漏、任务隔离和发布边界 |
| [市场环境](./docs/market-phase.md) | 市场情绪周期 6 阶段与概念/行业主线识别的口径与设计 |
| [策略编写规范](./backend/app/strategy/prompts/strategy-guide.md) | 策略开发完整规范(AI 生成与手写) |

### 开放接口与 AI 集成

| 文档                                                                                               | 内容                                                                 |
| :--- | :--- |
| [开放平台设计](./docs/open-platform-plan.md) | 开放平台设计:核心域/扩展域边界、Token 体系、Tier 契约与分期路线 |
| [MCP 服务器](./mcp-server/README.md) | MCP 服务器配置(AI 客户端接入)与工具清单 |
| [开放接口示例](./examples/open-api/README.md) | 开放接口可运行示例(行情/写入/回测/事件流) |

### 数据源与扩展开发

| 文档                                                                                               | 内容                                                                 |
| :--- | :--- |
| [自定义数据源](./docs/custom-data-source.md) | 自定义数据源接入、能力路由契约、YAML 配置与 mock 联调示例 |
| [数据源插件开发](./docs/plugin-development.md) | 数据源插件开发规范(以 fuyao 为参考实现) |
| [外部数据源插件安装](./docs/external-data-source-packages.md) | ZIP 安装、Key 配置、版本维护和开发模板 |
| [第三方数据源整合](./docs/third-party-data-source-integration.md) | 腾讯分K / 东方财富接入方案:接口实测、能力边界、龙虎榜·两融因子化、字段口径、安全边界与升级复核 |
| [二次开发指南](./docs/secondary-development.md) | 代码二次开发、前端插槽、后端策略接口与 AI 开发模板 |
| [本仓库演进基线](./docs/secondary-development.md#0-本仓库演进基线) | 起点版本、已落地的能力、与上游的版本关系及升级复核清单 |
| [页面 SDK](./docs/page-sdk.md) | 页面插件开发指南:产物契约、能力桥 ctx、打包与上传、安全边界 |

---

<a id="community"></a>
<a id="️-支持与交流"></a>
<a id="-支持与交流"></a>

## ❤️ 支持与交流

<div align="center">

**扫码添加微信「咚咚锵」** · 交流使用问题、功能建议与多市场适配

<br/>

<img src="./assets/support/wechat-qr.jpg" alt="微信二维码 · 咚咚锵 · 扫码交流" height="280" />

<br/>

<sub>有问题也可以邮件联系 657793814@qq.com；问题复现步骤与截图越具体越好。</sub>

</div>

---

<a id="disclaimer"></a>
<a id="️-免责声明"></a>

## ⚠️ 免责声明

本项目仅供**学习与量化研究**,**不构成任何投资建议**。回测结果不代表未来收益。A 股有风险,入市需谨慎。数据准确性以数据源官方为准。

<a id="license"></a>
<a id="-license"></a>

## 📄 License

[MIT](./LICENSE) © tick-stock-panel contributors

> **分发与再发布须知**:依据 MIT 协议,分发本软件或其任何部分(包括 fork 后发布、修改再发布、封装为自有产品或服务)时,必须完整保留原始版权声明与许可文本。未经版权所有者书面许可,移除、遮蔽或篡改版权署名、许可声明,或在再分发时隐匿本项目来源,均构成协议违约与著作权侵权,版权所有者保留依法追究责任的权利。
>
> 协议全文与第三方组件许可清单亦可见应用内「设置 → 关于 → 开源许可」。

**贡献**:提交 PR 前请阅读 [CONTRIBUTING.md](./CONTRIBUTING.md);所有提交须用 `git commit -s` 签署 DCO(贡献来源声明),并同意其中第 14 节的贡献再许可条款。

本项目依赖 [TickFlow](https://tickflow.org/auth/register?ref=V3KDKGXPEA) 提供数据服务,使用前请遵守其服务条款

内置数据源插件 [fuyao](https://fuyao.aicubes.cn/docs/api-reference/) 提供同花顺 REST 数据接口(行情 / 财务 / 龙虎榜 / 盘前风向标 / 交易日历等),需自备 API Key,使用前请遵守其服务条款

内置数据源插件 [TdxQuant](https://help.tdx.com.cn/quant/) 提供通达信量化数据服务(实时行情 / 五档盘口 / 日K / 复权因子 / 分钟K),需自备 API Key,使用前请遵守其服务条款

## 致谢与来源

本项目基于开源项目 [Tick Stock Panel](https://github.com/shy3130/tick-stock-panel) 持续演进，原始版权与许可完整保留；上游已链接并认可 [LINUX DO 社区](https://linux.do)。问题反馈请走[支持与交流](#-支持与交流)中的微信二维码。

---

<div align="center">

**⭐ 觉得本项目有用?点个 Star 就是最大的支持**

**[⬆️ 回到顶部](#top)**

</div>

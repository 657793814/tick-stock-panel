# 归档文档

这里放**已经结束**的文档：一次性方案、迁移清单、校准记录、审查报告。它们有价值 —— 记录了当时为什么这么设计、试过什么、结论是什么 —— 但**不代表当前实现**。

需要确认某个能力现在是否存在，以 [功能手册](../features.md) 和代码为准；每篇文件顶部也有归档说明。

## 方案与设计

| 文档 | 当时的主题 | 现状 |
| :--- | :--- | :--- |
| [AI 生成策略通用约束](./ai-strategy-constraints-plan.md) | 约束 AI 生成策略的结构与风控字段 | 已实施（2026-11-29） |
| [自动策略实验室](./auto-strategy-lab-plan.md) | 挖掘 → 组合 → 守护的闭环 | P1 / P2a / P2b / P2d / P3 已实施；P2c（overlay 候选）按约定不做 |
| [后端数据性能计划](./backend-data-performance-plan.md) | 四条数据链路的耗时与内存优化 | 历史计划，结论已合入代码 |
| [一切皆扩展：架构路线](./ext-architecture-plan.md) | 因子 / 信号 / 指标 / 策略全面定义化 | 架构演进草稿，扩展机制以 [页面 SDK](../page-sdk.md) 与 [开发指南](../secondary-development.md) 为准 |
| [因子体系专业化设计](./factor-system-design.md) | 因子后端技术 spec：schema、DSL、统计口径 | 设计提案；§11 的页面结论已被 [因子平台总体方案](../factor-platform-plan.md) 取代 |
| [模拟盘设计方案](./paper-trading-plan.md) | 虚拟账户的目标形态与分期路径 | 模拟盘已上线（多账户 + 策略跟单 + 成交复盘） |
| [成交回放与港美股多市场](./paper-replay-and-multi-market-plan.md) | 模拟盘成交回放、港美股能力补齐 | 多市场三市场口径已上线；成交回放见功能手册 |
| [稳健参数优化与滚动样本外](./robust-optimizer-plan.md) | 用稳健筛选取代样本内网格排名 | 已实施（见回测页稳健参数与滚动样本外检验） |
| [个股详情图表迁移](./stock-detail-lightweight-charts-plan.md) | 迁移到 TradingView Lightweight Charts | 已实施（2026-11-05） |

## 策略迁移与校准

| 文档 | 当时的主题 | 现状 |
| :--- | :--- | :--- |
| [stock-picker 能力整合规划 v2](./stock-picker-integration-plan.md) | 把 stock-picker 的策略能力整合进本仓库 | 交付记录，整合项已按规划分批落地 |
| [stock-picker 全因子映射表](./stock-picker-factor-mapping.md) | 19 个因子逐项映射到本项目 | 阶段 1 交付物 |
| [C 类另类数据契约](./stock-picker-alt-data-contract.md) | 另类数据因子的接入契约 | 阶段 2 补充说明 |
| [stock-picker 权重 OOS 校准](./stock-picker-weight-calibration.md) | 权重校准工具与演示结论 | 工具已交付；**演示结论为「不可采纳」，未改任何策略权重** |
| [quantjourney 迁移映射](./quantjourney-strategy-migration-map.md) | 51 个示例策略的迁移清单 | 迁移清单，逐条对应策略库文件 |
| [quantjourney 迁移规格](./quantjourney-strategy-migration-spec.md) | 迁移的字段与表达式规格 | 同上 |

## 数据源与限频

| 文档 | 当时的主题 | 现状 |
| :--- | :--- | :--- |
| [TickFlow Pro Phase 1 探针](./tickflow-pro-phase1-probe.md) | 限频安全性的验证记录 | 探针记录，结论已并入限频实现 |
| [TickFlow Pro 共享限频预算](./tickflow-pro-shared-rate-limit.md) | 进程内 + 跨产品的错峰预算 | 决策记录，实现见数据源层 |

## 审查报告

| 文档 | 当时的主题 | 现状 |
| :--- | :--- | :--- |
| [第三方付费内容审查](./项目审查报告-第三方付费内容.md) | 第三方数据 / 赞助 / 许可 / 商业化的现状与红线 | 一次性审查报告（2026-11 基线） |
| [回测问题审查与修正记录](./backtest-issues-audit.md) | 2026-11-30 回测问题清单、误报排除与逐项修正状态 | 审查报告 + 修正记录，逐项状态见文内 §3 |

## 外部项目能力分析

跨项目的能力调研单独放在 [`../external-project-capability-analysis/`](../external-project-capability-analysis/)，共 6 篇：a-stock-data、khunter、sina 数据源三份接入方案，以及 pynecore / quantjourney / wickline 三份能力分析与整合建议。

---

## 归档规则

1. 方案落地后，把「现在怎么用」写进 [功能手册](../features.md) 或对应指南，原方案稿移到这里。
2. 移动时用 `git mv` 保留历史，并修正文件内的相对链接（引用仓库根目录文件要写 `../../`）。
3. 文件顶部加一行归档说明，写清「记录当时状态、不代表当前实现」。
4. 本页表格同步补一行，注明结论状态 —— 后来的人最需要知道的是「这份文档的结论还算不算数」。

# 文档索引

TSP 的文档按「用 → 改 → 设计 → 归档」四层组织。不知道从哪看时，按下面的顺序走。

| 你现在要做什么 | 先看 |
| :--- | :--- |
| 把项目跑起来 | [部署指南](./deployment.md) → [配置详解](./configuration.md) |
| 搞清楚每个页面能干什么 | [功能手册](./features.md) |
| 写策略 / 做回测 / 看市场环境 | [策略指南](./strategy.md) → [AI 策略迭代](./strategy-iteration.md) → [因子与策略挖掘](./mining.md) |
| 接自己的程序或 AI 客户端 | [开放平台设计](./open-platform-plan.md) → [`mcp-server/README.md`](../mcp-server/README.md) |
| 加数据源 / 写扩展页面 | [自定义数据源](./custom-data-source.md) → [数据源插件开发](./plugin-development.md) → [页面 SDK](./page-sdk.md) |
| 改源码、合并上游 | [开发与升级指南](./secondary-development.md) |
| 查某个数据从哪来 | [页面数据来源地图](./data-source-map.md) |

---

## 入门与使用

| 文档 | 内容 |
| :--- | :--- |
| [部署指南](./deployment.md) | 四种部署方式（Compose 本地构建 / AI 代部署 / Dev 模式 / 桌面客户端）、老 CPU 兼容、内存与低配机器、访问密码 |
| [配置详解](./configuration.md) | `.env` 每个配置项：数据源、AI、服务、密码、数据目录 |
| [访问密码](./deploy-password.md) | 公网部署时首次设密码的限制与操作 |
| [功能手册](./features.md) | 25 个页面逐块说明：能力、口径、接口、边界 |
| [模拟盘跟单：两套绑定机制](./paper-follow.md) | 旧版事件规则与新版参数快照的分工、存储位置、互斥关系、备份边界与界面数量口径 |
| [多市场口径](./multimarket.md) | A 股 / 港股 / 美股的隔离方式、实现清单、存储口径与能力边界 |
| [页面数据来源地图](./data-source-map.md) | 每个页面的数据实际来自哪个源、哪张表 |
| [回测证据与版本记录](./backtest-evidence.md) | 回测自动生成的未来数据核查报告与版本留痕 |

## 策略与研究

| 文档 | 内容 |
| :--- | :--- |
| [策略指南](./strategy.md) | 策略体系、三种扩展方式、文件结构与运行链路 |
| [AI 策略迭代](./strategy-iteration.md) | 生成—诊断—修改的协作协议：台账、证据包、门槛判定 |
| [因子与策略挖掘](./mining.md) | 挖掘的金融口径、防泄漏、任务隔离与发布边界 |
| [市场环境](./market-phase.md) | 情绪周期 6 阶段与概念 / 行业主线识别的口径与持久化 |
| [因子平台总体方案](./factor-platform-plan.md) | 因子研究线的产品与架构设计、两线边界、路线图（现行设计基线） |

## 数据源与扩展

| 文档 | 内容 |
| :--- | :--- |
| [自定义数据源](./custom-data-source.md) | 能力路由契约、YAML 配置、mock 联调 |
| [数据源插件开发](./plugin-development.md) | 插件规范（以 fuyao 为参考实现） |
| [外部数据源插件安装](./external-data-source-packages.md) | ZIP 安装、Key 配置、版本维护 |
| [统一导入与扩展包](./extension-packages.md) | 设置 → 导入与备份：策略 / 因子 / 信号 / 数据源包的统一入口 |
| [第三方数据源整合](./third-party-data-source-integration.md) | 腾讯分 K / 新浪 / 东方财富的接口实测、能力边界、字段口径 |
| [页面插件 SDK](./page-sdk.md) | 页面产物契约、能力桥 `ctx`、打包上传与安全边界 |

## 开放接口与开发

| 文档 | 内容 |
| :--- | :--- |
| [开放平台设计](./open-platform-plan.md) | 核心域 / 扩展域边界、Token 与 scope、Tier 契约、事件流 |
| [开发与升级指南](./secondary-development.md) | 前端插槽、后端策略接口、AI 开发模板、合并上游的复核清单 |
| [贡献指南](../CONTRIBUTING.md) | 分支、提交、测试、Ruff 与 DCO 要求 |
| [变更日志](../CHANGELOG.md) | 每个版本的能力变化（发版必读） |

## 历史归档

一次性方案、迁移清单、外部项目分析与审查报告都放在 [`plans/`](./plans/README.md)，文件顶部有归档说明。

**它们记录的是当时的判断与实施结果，不代表当前实现。** 需要确认某个能力现在是否存在，以 [功能手册](./features.md) 和代码为准。

---

## 文档维护约定

- **放哪里**：用户会用到的操作说明放 `docs/` 根；一次性方案、迁移清单、审查报告放 `docs/plans/`；跨项目的能力分析放 `docs/external-project-capability-analysis/`。
- **写完就归档**：方案落地后，把「现状」写进 `features.md` 或对应指南，原方案稿移入 `plans/` 并加归档说明，避免两份描述互相打架。
- **路径要能点开**：移动文档时同步修正相对链接（`docs/plans/` 内的文档引用根目录文件需 `../../`），CI 的仓库洁净检查与文档链接检查都会看。
- **版本与日志**：版本号唯一权威是 `frontend/package.json`；用户可见改动写进 [`CHANGELOG.md`](../CHANGELOG.md) 的 `[Unreleased]`；发版用 `python3 scripts/bump_version.py X.Y.Z`，详见变更日志顶部的「维护约定」。

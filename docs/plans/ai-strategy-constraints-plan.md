# AI 生成策略通用约束方案

> 📦 **已归档（历史文档）**：本文记录当时的方案、实施过程或审查结论，不代表当前实现。
> 现行能力见 [功能手册](../features.md)，扩展与升级约定见 [开发指南](../secondary-development.md)。


状态：已实施（2026-11-29）

范围：`backend/app/strategy/ai_generator.py`、策略提示词文档、AI 生成链路测试；另附「策略大白话解读」功能（§11）。

## 1. 背景

AI 策略生成器当前通过 `AIStrategyGenerator._SYSTEM_PREFIX` 注入“文件与范围铁律”和 7 条生成要求，再拼接 `prompts/strategy-guide-compact.md`。现有约束已经覆盖：

- 单文件、不得修改项目源码、AI 策略目录与 `ai_` 前缀；
- import 白名单与危险调用拦截；
- `META.params`、`META.scoring`、信号白名单、执行后端入口校验；
- Polars 向量化优先。

但缺少一组跨策略、跨执行后端都成立的“通用约束”，尤其是：

1. **未来函数**：`filter_history` 中 `shift(-N)`、全表 `max/last/cum_*` 回填历史行等写法没有被提示词明确禁止，也没有硬校验。
2. **确定性**：`datetime.now()`、`date.today()` 等运行时时间没有约束，同一策略在不同日期可能产生不同结果。
3. **A 股交易制度**：T+1、涨跌停不可成交、ST/停牌/新股等边界只在零散文档中出现。
4. **鲁棒性**：空表、空值、缺失列、除零、参数类型转换没有统一要求。
5. **过拟合与可解释性**：参数数量、硬编码股票/日期、规则可复述性没有统一口径。

这些问题不会让代码报错，但会让回测结果“看起来合理却是错的”，属于 `CONTRIBUTING.md` §5.3 明确禁止的未来函数和错误金融口径风险。

## 2. 现状与调用链

```text
POST /api/strategies/build
POST /api/strategies/build/stream
POST /api/strategies/ai/generate
        │
        ▼
AIStrategyGenerator.generate / stream / _call_llm
        │
        ├─ _SYSTEM_PREFIX + _get_guide()
        ├─ LLM 输出
        └─ validate_code
             ├─ _validate_safety（AST 安全白名单，全项目共用）
             ├─ _extract_meta
             ├─ _strategy_entrypoint_error
             ├─ _validate_meta_semantics
             └─ _validate_signals
```

关键边界：

- `_SYSTEM_PREFIX` 是 `generate`、`stream`、`repair_code`、`_call_llm` 的共同系统提示，是通用约束的唯一提示词落点。
- `_validate_safety` 同时被手动策略保存、内置种子、仓位策略、配置备份等链路复用，**不能**把“只针对 AI 生成”的新规则加进去，否则会改变非 AI 策略的兼容行为。
- AI 专属硬校验应放在 `AIStrategyGenerator.validate_code` 内，并复用现有 `needs_structural_repair` 的一次性修复流程。
- `prompts/strategy-guide-compact.md` 有 `len(guide) < 7000` 的测试预算（当前 5745 字符），不把完整约束再抄一遍，避免 token 膨胀和测试阈值漂移。

## 3. 目标与非目标

### 3.1 目标

- 所有 AI 入口统一获得同一组通用约束。
- 约束表述为“默认遵守”，与用户明确业务规则冲突时，安全与数据口径优先。
- 高置信、低误报的约束同时做 AST 硬校验。
- 不改变手动编写、内置策略、仓位策略的现有校验行为。
- 有可复现的测试证明约束生效，并证明合法策略不被误伤。

### 3.2 非目标

- 不建设完整沙箱；AST 校验仍不是执行隔离。
- 不检测所有可能的未来函数写法（例如 `cum_max()` 的语义歧义），这类只做提示词约束。
- 不硬限制参数个数、不扫描硬编码股票代码；这些保留为提示词建议，避免误伤合法策略。
- 不修改 `strategy-guide-compact.md` 的现有结构。

## 4. 约束设计

### 4.1 P0：提示词通用约束

在 `ai_generator.py` 增加模块级常量 `_COMMON_CONSTRAINTS`，插入 `_SYSTEM_PREFIX` 的“要求”之后、“策略开发指南”之前。

约束内容：

| 类别 | 约束 | 反例 |
| --- | --- | --- |
| 未来函数 | 历史/分钟策略每行只能使用该行及之前的数据 | `shift(-1)`、全表 `max()` 回填历史行 |
| 确定性 | 不使用运行时当前时间、随机、网络、环境变量 | `datetime.now()`、`date.today()` |
| A 股制度 | 默认 T+1、涨跌停不可成交、ST/停牌/新股不可买；做多不假设做空 | 当日买入当日卖出、涨停价直接成交 |
| 鲁棒性 | 处理空表、空值、缺失列、除零；参数显式转 `float/int` | `params["x"]` 直接参与除法 |
| 数据口径 | 只用指南列出的字段和当前信号；`date` 参数先 `fromisoformat` | 引用财务/扩展/盘中数据 |
| 过拟合 | 参数不超过 8 个；规则可一句话解释；不硬编码股票/日期 | 为命中历史样本堆叠条件 |
| 性能 | 向量化优先；回看窗口和循环规模有上限 | 逐行 O(n²) |

### 4.2 P1：AI 专属 AST 硬校验

新增 `AIStrategyGenerator._validate_ai_constraints(code)`，在 `validate_code` 中紧跟 `_validate_safety` 调用。

只拦截两类高置信模式：

1. **负向 `shift`**
   - `pl.col("close").shift(-1)`；
   - `shift(periods=-1)`；
   - 首个参数为负整数字面量（含 `-1` 的 `UnaryOp` 形式）。

2. **非确定性当前时间**
   - `datetime.now()`、`datetime.datetime.now()`、`datetime.utcnow()`；
   - `date.today()`；
   - 仅当调用方来自 `import datetime` 或 `from datetime import date/datetime` 的别名时判定，避免误伤普通对象的同名方法。

错误信息统一以 `通用约束：` 开头，并加入 `needs_structural_repair` 的匹配前缀，使模型获得一次完整重写机会。

不做的硬校验：

- `cum_max()`、`df["date"].max()` 等无法可靠区分合法/非法语义的写法；
- 参数个数、硬编码股票代码；
- 随机数、网络、文件读取（import 白名单已覆盖）。

## 5. 文档同步

- `backend/app/strategy/prompts/strategy-guide.md`：新增“通用约束（AI 生成默认遵守）”章节，与系统提示保持一致，供“策略开发指南”链接的人类读者查看。
- `backend/app/strategy/prompts/strategy-builder-step2.md`：增加一条“修改后的策略同样遵守系统提示中的通用约束”。
- `backend/app/strategy/prompts/strategy-guide-compact.md`：不改，系统提示已覆盖，避免超出长度测试预算。

## 6. 实施步骤

1. 新增 `_COMMON_CONSTRAINTS` 并拼入 `_SYSTEM_PREFIX`。
2. 新增 `_validate_ai_constraints`，接入 `validate_code` 和 `needs_structural_repair`。
3. 同步 `strategy-guide.md` 与 `strategy-builder-step2.md`。
4. 补充测试：
   - 系统提示包含关键约束；
   - `shift(-1)` 被拒绝；
   - `datetime.now()` 被拒绝；
   - `shift(1)` 合法策略仍通过；
   - 第二步修改提示包含通用约束。
5. 执行验证矩阵并更新本文档“实施记录”。

## 7. 验证矩阵

```bash
cd backend
uv run --frozen pytest tests/test_ai_generator_prompt.py tests/test_strategy_safety_validation.py -q
uv run --frozen ruff check app/strategy/ai_generator.py tests/test_ai_generator_prompt.py

cd ../frontend
pnpm build

cd ..
git diff --check
```

最低验证要求：

- 新测试在未加约束时失败、加约束后通过；
- 现有 `test_ai_generator_prompt.py` 全部通过；
- 手动/内置策略的安全校验测试不受影响；
- 前端构建通过（本次附带修复策略开发指南链接）。

## 8. 兼容性与风险

- 仅影响 AI 生成链路，不改变手动策略保存、内置策略和仓位策略的校验。
- `shift(-1)` 在 AI 策略中没有合法用途，硬校验误报风险低。
- 时间别名只按 `datetime` 导入识别，`df.now()` 之类不会被误判。
- 提示词约束可能让模型更保守，但保留了“用户明确规则优先”的说明。
- 回滚方式：删除 `_COMMON_CONSTRAINTS`、`_validate_ai_constraints` 调用及对应测试即可，不涉及数据迁移。

## 9. 附带修复：策略开发指南链接

`frontend/src/components/screener/StrategyBuilderDialog.tsx` 原先把“策略开发指南”硬编码为上游仓库 `shy3130/tickflow-stock-panel`。现改为复用 `frontend/src/data/ossLicenses.ts` 的 `PROJECT_REPO_URL`，两处链接统一打开当前 fork：

```ts
const STRATEGY_GUIDE_URL = `${PROJECT_REPO_URL}/blob/main/backend/app/strategy/prompts/strategy-guide.md`
```

## 10. 实施记录

- `_COMMON_CONSTRAINTS` 已插入 `_SYSTEM_PREFIX` 的 7 条要求之后、策略开发指南之前；generate / stream / repair / `_call_llm` 共用同一份系统提示。
- `_validate_ai_constraints` 已在 `validate_code` 中紧跟 `_validate_safety` 调用，只拦负向 `shift`（位置/关键字/负数一元表达式）与来自 `datetime` 导入别名的 `now/today/utcnow` **调用**；错误前缀「通用约束：」已加入 `needs_structural_repair`。
- `strategy-guide.md` 增加第 9 章，`strategy-builder-step2.md` 增加第 12 条；`strategy-guide-compact.md` 未改；策略开发指南链接改为当前 fork 的 `PROJECT_REPO_URL`。
- 测试文件 `backend/tests/test_ai_generator_common_constraints.py` 覆盖提示词落点、四类未来函数写法、三类时间调用、误伤豁免、完整校验链路与第二步提示。
- 验证结果（2026-11-29）：
  - `uv run --frozen pytest tests/test_strategy_explainer.py tests/test_ai_generator_common_constraints.py tests/test_ai_generator_prompt.py tests/test_strategy_safety_validation.py tests/test_strategy_code_save.py tests/test_strategy_detail_signals.py -q` → **84 passed**（用 `--basetemp` 指向仓库内目录，规避沙箱对系统临时目录 `mkdir(exist_ok=True)` 的 EEXIST；默认临时目录下为 59 passed + 6 个夹具 setup error，非代码失败）。
  - `uv run --frozen ruff check` 新增文件 → **All checks passed**；`app/api/strategy.py` / `app/strategy/ai_generator.py` 仍有历史 Ruff 告警（I001、BLE001 等），本次未做无关清理。
  - 前端 `pnpm exec tsc -b` + `pnpm exec vite build --outDir node_modules/.cache/build-check-20261129 --emptyOutDir false` → **构建成功**（默认 `pnpm build` 因沙箱批量删除保护无法清空既有 `dist/assets`，非代码错误）。
  - `pnpm exec vitest run src/components/screener/StrategySettingsDialog.test.tsx` → **14 passed**。
- 剩余风险：`cum_max()`、全表 `max()` 回填等语义歧义写法仍只做提示词约束；AST 校验不是执行沙箱。

## 11. 附加功能：策略大白话解读

把已保存策略翻译成普通人能看懂的中文说明（不生成代码、不修改策略）。

- 后端 `backend/app/services/strategy_explainer.py`：复用 `generate_ai_text`，提示词要求四段式（挑什么股 / 如何排序 / 何时买卖 / 参数与风险）、只依据源码、不脑补、区分策略规则与 T+1 等交易制度；空响应失败关闭。
- API `POST /api/strategies/{strategy_id}/explain`：复用 `_strategy_source`（与 `/source` 同一注册表路径读取），AI 未配置返回 400，策略不存在返回 404，供应商异常返回 502 且只回显异常类型，不回显错误正文。
- 前端 `StrategySettingsDialog`：底部「大白话解读」按钮，结果在弹窗内单独面板展示；只读已保存代码，切换策略清空结果，未保存改动不会被解读；错误内联展示。API 封装为 `api.strategyExplain`，结果是一次性文本，不建 TanStack Query 缓存、不写用户文件。
- 测试：`backend/tests/test_strategy_explainer.py`（7 项，含空响应、未配置/缺模型、404、异常脱敏）+ `StrategySettingsDialog.test.tsx`（新增 2 项）。

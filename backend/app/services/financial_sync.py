"""财务数据独立同步服务。

解耦于 K-line 管道, 自有调度 + 自有存储。
能力门控: Cap.FINANCIAL (Expert 套餐)
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import threading
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from app.services.fs_utils import atomic_write_parquet
from app.tickflow.capabilities import Cap, CapabilitySet

logger = logging.getLogger(__name__)

# 每个 API 请求最多 100 个标的
_BATCH_SIZE = 100

# 财务报表 + 历史股本表
FINANCIAL_TABLES = ("metrics", "income", "balance_sheet", "cash_flow", "shares")


# ================================================================
# 同步进度
# ================================================================

# 单张表内各阶段占「该表进度」的百分比区间。按实测耗时分配而非均分:
# 两次拉取是大头, 合并与落盘只占尾部。
_PHASE_RANGES: dict[str, tuple[int, int]] = {
    "init": (0, 0),
    "backfill": (0, 25),
    "fetch": (25, 85),
    "merge": (85, 95),
    "write": (95, 99),
    "done": (100, 100),
}

# 数据源在拉取过程中上报的进度回调: (已处理标的数, 总标的数, 动作描述)。
# done=total=0 表示当前动作无法细分数量(如"预取三表"), 前端显示不确定态。
ProgressCallback = Callable[[int, int, str], None]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SyncProgress:
    """财务同步的实时进度 (内存快照, 供 /status 返回)。

    同步线程写、HTTP 线程读; 只保留当前一帧, 不落盘 —— 进度是瞬时信息,
    重启后没有意义, 与 job_store 持久化的盘后管道任务不同。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] | None = None

    def begin(self, tables: Sequence[str]) -> None:
        with self._lock:
            now = _now_iso()
            self._state = {
                "tables": list(tables),
                "table": None,
                "table_index": 0,
                "table_total": len(tables),
                "phase": "init",
                "message": "准备同步…",
                "done": 0,
                "total": 0,
                "pct": 0,
                "indeterminate": True,
                "started_at": now,
                "updated_at": now,
            }

    def step(
        self,
        table: str,
        phase: str,
        message: str,
        *,
        done: int = 0,
        total: int = 0,
    ) -> None:
        """更新当前动作。pct 由「已完成的表 + 表内阶段区间」估算, 单调不减。"""
        with self._lock:
            s = self._state
            if s is None:
                return
            tables: list[str] = s["tables"]
            index = tables.index(table) if table in tables else s["table_index"]
            lo, hi = _PHASE_RANGES.get(phase, (0, 100))
            if total > 0:
                frac = max(0.0, min(1.0, done / total))
            else:
                frac = 1.0 if phase in ("merge", "write", "done") else 0.0
            table_pct = lo + (hi - lo) * frac
            pct = int(round((index + table_pct / 100.0) / max(1, len(tables)) * 100))
            s.update(
                table=table,
                table_index=index,
                phase=phase,
                message=message,
                done=done,
                total=total,
                indeterminate=total <= 0,
                pct=max(s["pct"], min(100, pct)),
                updated_at=_now_iso(),
            )

    def end(self) -> None:
        with self._lock:
            self._state = None

    def snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            if self._state is None:
                return None
            return {k: v for k, v in self._state.items() if k != "tables"}


def _phase_reporter(
    progress: SyncProgress | None,
    table: str,
    phase: str,
    fallback: str,
) -> ProgressCallback | None:
    """把拉取层的 (done, total, label) 回调接到进度快照上。

    数据源未给动作描述时用 fallback(如"拉取最新报告期"), 保证每条进度都有
    「在干什么」的文字, 而不只是一个百分比。
    """
    if progress is None:
        return None

    def report(done: int, total: int, label: str = "") -> None:
        text = label or fallback
        if total > 0:
            text = f"{text} {done}/{total} 只"
        progress.step(table, phase, text, done=done, total=total)

    return report


def _accepts_progress(fn: Callable[..., Any]) -> bool:
    """provider.get_financials 是否支持 on_progress 参数 (旧插件不知道它)。"""
    try:
        return "on_progress" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


# ================================================================
# 同步函数
# ================================================================

def _get_symbols(data_dir: Path) -> list[str]:
    """从 instruments 表获取标的列表。"""
    inst_path = data_dir / "instruments" / "instruments.parquet"
    if not inst_path.exists():
        return []
    try:
        df = pl.read_parquet(inst_path, columns=["symbol"])
        return df["symbol"].to_list()
    except Exception as e:
        logger.warning("读取 instruments 失败: %s", e)
        return []


def _financial_is_custom() -> bool:
    """当前财务数据源是否走 custom (用于绕过 TickFlow Expert 套餐门槛)。"""
    from app.services import preferences
    provider = preferences.get_financial_provider()
    if provider == "tickflow":
        return False
    from app.data_providers import custom as custom_sources
    return custom_sources.provider_has_dataset(provider, "financial")


def _financial_capability_label() -> str:
    """门禁日志标签: "财务数据 ← fuyao" / "…(档位不足)", 便于判断该切哪个源。"""
    from app.data_providers.capabilities import capability_gate
    _, label = capability_gate("financial")
    return label


def _fetch_table(
    table: str,
    symbols: list[str],
    capset: CapabilitySet,
    latest_only: bool = True,
    *,
    on_progress: ProgressCallback | None = None,
) -> pl.DataFrame:
    """通过当前财务数据源拉取一张标准化财务表。

    on_progress: 分标的进度回调 (已处理, 总数, 动作描述)。TickFlow 在此分批,
    自定义源/插件在各自内部按批上报 —— 上层统一换算成进度百分比。
    """
    is_custom = _financial_is_custom()
    if not is_custom and not capset.has(Cap.FINANCIAL):
        logger.info("sync_%s skipped: %s 不可用", table, _financial_capability_label())
        return pl.DataFrame()
    if not symbols:
        logger.warning("sync_%s skipped: no symbols", table)
        return pl.DataFrame()

    # 自定义数据源分流
    if is_custom:
        from app.services import preferences
        from app.data_providers import custom as custom_sources
        try:
            provider = custom_sources.get_provider(preferences.get_financial_provider())
            if on_progress is not None and _accepts_progress(provider.get_financials):
                df = provider.get_financials(
                    table, symbols, latest_only=latest_only, on_progress=on_progress
                )
            else:
                df = provider.get_financials(table, symbols, latest_only=latest_only)
        except Exception as e:  # noqa: BLE001
            logger.warning("sync_%s custom provider failed: %s", table, e)
            return pl.DataFrame()
        if df.is_empty() or "symbol" not in df.columns:
            return pl.DataFrame()
        return df

    from app.tickflow.client import get_client
    tf = get_client()

    # 分批拉取
    api_method = {
        "metrics": tf.financials.metrics,
        "income": tf.financials.income,
        "balance_sheet": tf.financials.balance_sheet,
        "cash_flow": tf.financials.cash_flow,
        "shares": getattr(tf.financials, "shares", None),
    }[table]
    if api_method is None:
        logger.warning("sync_shares skipped: current TickFlow SDK does not support shares")
        return pl.DataFrame()

    all_records: list[dict] = []
    total_batches = (len(symbols) + _BATCH_SIZE - 1) // _BATCH_SIZE

    for i in range(0, len(symbols), _BATCH_SIZE):
        chunk = symbols[i : i + _BATCH_SIZE]
        batch_num = i // _BATCH_SIZE + 1
        try:
            data = api_method(chunk, latest=latest_only)
            # data 格式: { "600519.SH": [record, ...], ... }
            if isinstance(data, dict):
                for sym, records in data.items():
                    if isinstance(records, list):
                        for rec in records:
                            if isinstance(rec, dict):
                                rec["symbol"] = sym
                                all_records.append(rec)
            logger.debug("sync_%s batch %d/%d: %d records", table, batch_num, total_batches, len(data) if isinstance(data, dict) else 0)
        except Exception as e:
            logger.warning("sync_%s batch %d/%d failed: %s", table, batch_num, total_batches, e)
        if on_progress is not None:
            on_progress(min(i + len(chunk), len(symbols)), len(symbols), "")

    if not all_records:
        return pl.DataFrame()

    df = pl.DataFrame(all_records)
    if df.is_empty() or "symbol" not in df.columns:
        return pl.DataFrame()
    return df


def _write_table(table: str, df: pl.DataFrame, data_dir: Path) -> int:
    if df.is_empty() or "symbol" not in df.columns:
        return 0

    # 写入 Parquet (全量覆盖)
    out_dir = data_dir / "financials" / table
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "part.parquet"
    atomic_write_parquet(df, out_file)

    logger.info("sync_%s done: %d records written", table, len(df))
    return len(df)


def _sync_table(
    table: str,
    symbols: list[str],
    data_dir: Path,
    capset: CapabilitySet,
    latest_only: bool = True,
    *,
    on_progress: ProgressCallback | None = None,
) -> int:
    """同步单张财务表。返回写入的行数。"""
    return _write_table(
        table,
        _fetch_table(
            table, symbols, capset, latest_only=latest_only, on_progress=on_progress
        ),
        data_dir,
    )


def _merge_report_history(*frames: pl.DataFrame) -> pl.DataFrame:
    """按 (symbol, period_end) 合并各报告期, 同期多行逐列取最新非空值。

    语义(区分"覆盖"与"填空"): 每列独立取 announce_date 最新的非空值 —
    新同步行有值则覆盖旧值, 新行缺的列(如 fuyao 不提供的字段)由旧行补齐,
    实现多数据源并集共存。历史报告期不可变, 合并不会引入过期数据。
    无 announce_date 的帧按输入顺序, 后写优先(与旧行为 keep="last" 一致);
    公告日为空视为最旧, 不得压过带公告日的行。
    """
    valid = [
        frame
        for frame in frames
        if not frame.is_empty() and {"symbol", "period_end"} <= set(frame.columns)
    ]
    if not valid:
        return pl.DataFrame()
    merged = (
        pl.concat(valid, how="diagonal_relaxed")
        .filter(pl.col("symbol").is_not_null() & pl.col("period_end").is_not_null())
    )
    sort_keys = ["symbol", "period_end"] + (
        ["announce_date"] if "announce_date" in merged.columns else []
    )
    # 公告日为空排在最前: 排到最后会让"公告日未知"的旧行在逐列 last() 时胜出,
    # 产出 announce_date 是新公告、数值却是旧值的自相矛盾行。symbol/period_end
    # 已在上面过滤掉空值, 不受该参数影响。
    merged = merged.sort(sort_keys, nulls_last=False)
    value_cols = [c for c in merged.columns if c not in ("symbol", "period_end")]
    return (
        merged.group_by("symbol", "period_end")
        .agg([pl.col(c).drop_nulls().last() for c in value_cols])
        .sort(["symbol", "period_end"])
    )


def _sync_history_table_for_symbols(
    table: str,
    symbols: list[str],
    data_dir: Path,
    capset: CapabilitySet,
    *,
    progress: SyncProgress | None = None,
) -> int:
    """历史累积同步: 保留已有各期记录, 仅拉最新期 + 为新标的补全量历史。

    与 shares 同一模式。若改为 latest_only 全量覆盖, 历史各期会在每次同步时
    被冲掉, 财务因子将永远只有单期快照, 任何回测都是未来函数。
    """
    existing = get_financial_df(data_dir, table)
    if existing.is_empty() or not {"symbol", "period_end"} <= set(existing.columns):
        # 首次同步: 所有标的都要拉全量历史, 这就是该表的全部工作
        rows = _sync_table(
            table,
            symbols,
            data_dir,
            capset,
            latest_only=False,
            on_progress=_phase_reporter(progress, table, "fetch", "拉取历史报告期"),
        )
        if progress is not None:
            progress.step(table, "done", f"完成 · 写入 {rows} 行")
        return rows

    existing_symbols = set(existing["symbol"].drop_nulls().to_list())
    missing_symbols = [symbol for symbol in symbols if symbol not in existing_symbols]
    if missing_symbols and progress is not None:
        progress.step(
            table, "backfill", f"补全 {len(missing_symbols)} 只新标的的历史各期"
        )
    missing_history = (
        _fetch_table(
            table,
            missing_symbols,
            capset,
            latest_only=False,
            on_progress=_phase_reporter(progress, table, "backfill", "补全历史"),
        )
        if missing_symbols
        else pl.DataFrame()
    )
    current_symbols = [symbol for symbol in symbols if symbol in existing_symbols]
    if progress is not None:
        progress.step(
            table, "fetch", f"拉取 {len(current_symbols)} 只标的最新报告期"
        )
    latest = _fetch_table(
        table,
        current_symbols,
        capset,
        latest_only=True,
        on_progress=_phase_reporter(progress, table, "fetch", "拉取最新报告期"),
    )
    if progress is not None:
        progress.step(table, "merge", "合并历史报告期与新数据")
    merged = _merge_report_history(existing, missing_history, latest)
    if progress is not None:
        progress.step(table, "write", f"写入本地 parquet ({len(merged)} 行)")
    rows = _write_table(table, merged, data_dir)
    if progress is not None:
        progress.step(table, "done", f"完成 · {rows} 行")
    return rows


def sync_metrics(data_dir: Path, capset: CapabilitySet) -> int:
    """同步核心财务指标 (metrics), 历史各期累积保留。"""
    symbols = _get_symbols(data_dir)
    return _sync_history_table_for_symbols("metrics", symbols, data_dir, capset)


def sync_income(data_dir: Path, capset: CapabilitySet) -> int:
    """同步利润表, 历史各期累积保留。"""
    symbols = _get_symbols(data_dir)
    return _sync_history_table_for_symbols("income", symbols, data_dir, capset)


def sync_balance_sheet(data_dir: Path, capset: CapabilitySet) -> int:
    """同步资产负债表, 历史各期累积保留。"""
    symbols = _get_symbols(data_dir)
    return _sync_history_table_for_symbols("balance_sheet", symbols, data_dir, capset)


def sync_cash_flow(data_dir: Path, capset: CapabilitySet) -> int:
    """同步现金流量表, 历史各期累积保留。"""
    symbols = _get_symbols(data_dir)
    return _sync_history_table_for_symbols("cash_flow", symbols, data_dir, capset)


def sync_shares(data_dir: Path, capset: CapabilitySet) -> int:
    """同步历史股本表。"""
    symbols = _get_symbols(data_dir)
    return _sync_history_table_for_symbols("shares", symbols, data_dir, capset)


def sync_all(data_dir: Path, capset: CapabilitySet) -> dict[str, int]:
    """同步所有财务表。返回 {table: rows}。"""
    if not capset.has(Cap.FINANCIAL) and not _financial_is_custom():
        logger.info("sync_all financials skipped: %s 不可用", _financial_capability_label())
        return {}

    symbols = _get_symbols(data_dir)
    results: dict[str, int] = {}
    for table in FINANCIAL_TABLES:
        results[table] = _sync_history_table_for_symbols(
            table, symbols, data_dir, capset
        )

    # 同步完成后注册 DuckDB 视图
    _refresh_financials_views(data_dir)

    return results


# ================================================================
# DuckDB 视图
# ================================================================

def _refresh_financials_views(data_dir: Path) -> None:
    """刷新财务表 DuckDB 视图 (在 DataStore.db 上注册)。"""
    d = data_dir.as_posix()
    views = {
        "financials_metrics": f"{d}/financials/metrics/*.parquet",
        "financials_income": f"{d}/financials/income/*.parquet",
        "financials_balance_sheet": f"{d}/financials/balance_sheet/*.parquet",
        "financials_cash_flow": f"{d}/financials/cash_flow/*.parquet",
        "financials_shares": f"{d}/financials/shares/*.parquet",
    }
    for name, path in views.items():
        out = data_dir / "financials" / name.replace("financials_", "") / "part.parquet"
        if not out.exists():
            continue
        # 视图注册需要由 DataStore 完成,这里只做日志
        logger.debug("financial parquet ready: %s (%d rows)", name, out.stat().st_size)


def get_financial_df(data_dir: Path, table: str) -> pl.DataFrame:
    """读取本地财务 Parquet。"""
    path = data_dir / "financials" / table / "part.parquet"
    if not path.exists():
        return pl.DataFrame()
    try:
        return pl.read_parquet(path)
    except Exception as e:
        logger.warning("读取 financials/%s 失败: %s", table, e)
        return pl.DataFrame()


# ================================================================
# 调度器
# ================================================================

class FinancialScheduler:
    """独立调度器: 每周同步 metrics, 财务表支持手动同步。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._data_dir: Path | None = None
        self._capset: CapabilitySet | None = None
        self._lock = threading.Lock()
        self._last_sync: dict[str, str] = {}  # {table: iso_timestamp}
        # 手动同步(run_now)是否正在进行。前端据此显示"同步中"并防重复点击。
        self._is_syncing = False
        # 同步过程中的实时进度(当前表/阶段/已处理标的), 供 /status 返回。
        self._progress = SyncProgress()

    def start(self, data_dir: Path, capset: CapabilitySet, *, auto_schedule: bool = False) -> None:
        """初始化调度器，并按需启动周期同步后台任务。

        auto_schedule=False (默认): 仅初始化 (设置数据目录/能力 + 恢复 last_sync),
            供 /api/financials/sync/* 手动同步使用, 不启动自动调度。
        auto_schedule=True: 额外启动每周一次的 metrics 自动同步 (启动后 60s 首跑)。
        """
        # 先记录 data_dir/capset, 即使当前无 FINANCIAL 也保留引用:
        # 用户稍后在「设置」页升级到 Expert Key 时, update_capabilities() 会把新 capset
        # 推进来,trigger()/run_now() 才能用上 FINANCIAL。否则 _capset 永远是 None,
        # 即便 app.state.capabilities 已更新, 调度器仍报 "no FINANCIAL capability"。
        self._data_dir = data_dir
        self._capset = capset
        if not capset.has(Cap.FINANCIAL) and not _financial_is_custom():
            logger.info("FinancialScheduler skipped: %s 不可用", _financial_capability_label())
            return
        # 从持久化恢复上次同步时间: 重启后前端仍能显示真实最后同步时间,而非"尚未同步"
        try:
            from app.services import preferences
            restored = dict(preferences.get_financial_sync_times())
            # 老用户迁移兜底: 若某表在 preferences 无记录但 parquet 已存在(升级前同步过),
            # 用 parquet 文件的修改时间作为同步时间并补写持久化。
            for table in FINANCIAL_TABLES:
                if table in restored:
                    continue
                parquet = data_dir / "financials" / table / "part.parquet"
                if parquet.exists():
                    mtime = datetime.fromtimestamp(parquet.stat().st_mtime, tz=timezone.utc).isoformat()
                    restored[table] = mtime
                    preferences.set_financial_sync_time(table, mtime)
                    logger.info("FinancialScheduler backfilled last_sync for %s from parquet mtime", table)
            self._last_sync = restored
            if self._last_sync:
                logger.info("FinancialScheduler restored last_sync: %s", list(self._last_sync.keys()))
        except Exception as e:  # noqa: BLE001
            logger.warning("restore financial_sync_times failed: %s", e)

        if not auto_schedule:
            # 仅初始化 (手动同步用), 不启动周期任务。
            logger.info("FinancialScheduler initialized (auto-schedule disabled; manual sync only)")
            return

        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("FinancialScheduler started (auto-schedule enabled)")

    def _record_sync(self, table: str) -> None:
        """记录一张表的同步完成时间: 更新内存 + 持久化到 preferences.json。

        持久化确保即使重启,前端 /status 仍返回真实的最后同步时间,
        不会错误地显示"尚未同步"。
        """
        ts = datetime.now(timezone.utc).isoformat()
        self._last_sync[table] = ts
        try:
            from app.services import preferences
            preferences.set_financial_sync_time(table, ts)
        except Exception as e:  # noqa: BLE001
            logger.warning("persist financial_sync_time(%s) failed: %s", e)

    def update_capabilities(self, capset: CapabilitySet) -> None:
        """刷新调度器持有的能力集。

        用户在「设置」页新增/清除 API Key 后, settings API 会重新探测能力并更新
        app.state.capabilities; 必须同步推给本调度器, 否则 trigger()/run_now() 仍读
        启动时的旧 capset, 即便 app.state 已含 FINANCIAL, 调度器仍报
        "no FINANCIAL capability" 而拒绝同步 (表现为前端「全部同步」按钮闪一下无动作)。
        """
        prev = self._capset
        self._capset = capset
        had = bool(prev) and prev.has(Cap.FINANCIAL)
        now = capset.has(Cap.FINANCIAL)
        if had != now:
            logger.info(
                "FinancialScheduler capabilities updated: FINANCIAL %s -> %s", had, now
            )

    def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        logger.info("FinancialScheduler stopped")

    async def _run_loop(self) -> None:
        """每周执行一次 metrics 同步。"""
        try:
            while self._running:
                # 首次启动等 60s, 之后每 7 天执行一次
                await asyncio.sleep(60)
                if not self._running:
                    break

                # 每周: 只同步 metrics
                try:
                    rows = sync_metrics(self._data_dir, self._capset)
                    self._record_sync("metrics")
                    logger.info("FinancialScheduler: metrics synced, %d rows", rows)
                except Exception as e:
                    logger.warning("FinancialScheduler: metrics sync failed: %s", e)

                # 等待下一次 (7天)
                for _ in range(7 * 24 * 60):  # 每分钟检查一次 _running
                    if not self._running:
                        break
                    await asyncio.sleep(60)

        except asyncio.CancelledError:
            pass

    def _run_body(self, table: str | None) -> dict[str, int]:
        """同步逻辑本体(不加锁,假设调用方已持有 _is_syncing)。

        table=None 同步全部财务表;否则只同步指定表。
        每张表完成立即更新 last_sync,让前端轮询 /status 能看到进度递增;
        每张表内部按「补历史 → 拉最新 → 合并 → 写入」上报阶段与标的数,
        前端据此显示进度条与当前动作,不必再靠时间戳猜。
        """
        if table and table not in FINANCIAL_TABLES:
            return {}
        tables = [table] if table else list(FINANCIAL_TABLES)
        result: dict[str, int] = {}
        self._progress.begin(tables)
        try:
            self._progress.step(tables[0], "init", "解析标的池…")
            symbols = _get_symbols(self._data_dir)
            for t in tables:
                result[t] = _sync_history_table_for_symbols(
                    t, symbols, self._data_dir, self._capset, progress=self._progress
                )
                self._record_sync(t)
            _refresh_financials_views(self._data_dir)
        finally:
            self._progress.end()
        return result

    def run_now(self, table: str | None = None) -> dict[str, int]:
        """同步执行一次同步(阻塞调用线程)。

        ⚠ 全量同步需数分钟,务必在后台线程调用,不要直接在 HTTP 请求线程里阻塞,
        否则请求会长时间 pending 直至被浏览器/代理超时掐断(表现为"点击无反应")。
        HTTP 接口应调用 trigger() 立即返回,再让前端轮询 /status.syncing 看进度。

        用 _is_syncing 标志防并发:若已有同步在进行,本次直接跳过,
        避免重复请求拖慢服务端 / 触发上游限流。
        """
        if not self._capset or (not self._capset.has(Cap.FINANCIAL) and not _financial_is_custom()):
            return {}
        with self._lock:
            if self._is_syncing:
                logger.info("financial sync skipped: already running")
                return {"_skipped": 1}
            self._is_syncing = True
        try:
            return self._run_body(table)
        finally:
            with self._lock:
                self._is_syncing = False

    def trigger(self, table: str | None = None) -> dict[str, int]:
        """触发一次同步(非阻塞,立即返回)。

        在后台线程执行同步体,HTTP 请求无需等待。
        返回 {"started": True/False}:
          - False = 能力不足或已有同步在进行(被防并发跳过)
          - True  = 已在后台开始,前端应轮询 /status.syncing 观察进度

        ⚠ _is_syncing 在此处置 True(持锁),确保 trigger 返回时前端轮询
        /status 已能看到 syncing=True,无竞态窗口;同时防止快速重复点击
        启动多个后台线程。后台线程复用 _run_body 执行真正的同步逻辑。
        """
        if not self._capset or (not self._capset.has(Cap.FINANCIAL) and not _financial_is_custom()):
            return {"started": False, "reason": "no FINANCIAL capability"}
        with self._lock:
            if self._is_syncing:
                logger.info("financial sync trigger skipped: already running")
                return {"started": False, "reason": "already running"}
            # 持锁置位:保证 trigger 返回前 syncing 已为 True
            self._is_syncing = True

        def _bg() -> None:
            try:
                self._run_body(table)
            except Exception as e:  # noqa: BLE001
                logger.exception("background financial sync failed: %s", e)
            finally:
                with self._lock:
                    self._is_syncing = False

        t = threading.Thread(target=_bg, name="financial-sync", daemon=True)
        t.start()
        logger.info("financial sync triggered in background: table=%s", table or "all")
        return {"started": True}

    @property
    def is_syncing(self) -> bool:
        """手动同步是否正在进行(供 /status 返回,前端据此显示"同步中")。"""
        with self._lock:
            return self._is_syncing

    @property
    def last_sync(self) -> dict[str, str]:
        return dict(self._last_sync)

    @property
    def progress(self) -> dict[str, Any] | None:
        """当前同步的实时进度快照; 未在同步时为 None。"""
        return self._progress.snapshot()


# 全局单例
financial_scheduler = FinancialScheduler()

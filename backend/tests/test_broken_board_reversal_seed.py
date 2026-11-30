"""断板反包种子策略: 断板状态机口径的单元测试。"""

import importlib.util
from pathlib import Path

import numpy as np

from app.backtest.matrix import MarketDataMatrix

SEED = (
    Path(__file__).resolve().parents[1] / "app" / "strategy" / "seeds" / "broken_board_reversal.py"
)


def _strategy():
    spec = importlib.util.spec_from_file_location("seed_broken_board_reversal", SEED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.MATRIX_STRATEGY


def _matrix(cnl: np.ndarray, vol_ratio: float = 2.0) -> MarketDataMatrix:
    shape = cnl.shape
    zeros = lambda value: np.full(shape, value, dtype=np.float64)  # noqa: E731
    locked = np.zeros(shape, dtype=bool)
    locked[-1] = True  # 最后一日三只标的都涨停
    return MarketDataMatrix(
        timestamps=np.arange(shape[0], dtype=np.int64),
        timestamp_labels=tuple(str(i) for i in range(shape[0])),
        session_ids=np.zeros(shape[0], dtype=np.int64),
        symbols=("A", "B", "C"),
        names=("甲", "乙", "丙"),
        open=zeros(10.0),
        high=zeros(10.5),
        low=zeros(9.5),
        close=zeros(10.0),
        volume=zeros(1000.0),
        tradable=np.ones(shape, dtype=bool),
        limit_up_locked=locked,
        limit_down_locked=np.zeros(shape, dtype=bool),
        fields={
            "consecutive_limit_ups": cnl,
            "vol_ratio_5d": np.full(shape, vol_ratio),
            "ma20": np.full(shape, 9.0),
        },
    )


CNL = np.array(
    [
        [0.0, 0.0, 0.0],  # t0
        [2.0, 1.0, 2.0],  # t1
        [3.0, 1.0, 3.0],  # t2
        [4.0, 0.0, 4.0],  # t3 甲/丙 断板前 4 连板, 乙只有 1 板
        [0.0, 0.0, 5.0],  # t4 甲/乙 断板, 丙继续涨停
        [1.0, 1.0, 6.0],  # t5 全部涨停
    ]
)


def test_entry_needs_boards_then_break_then_limit_up():
    signals = _strategy().compute_signals(_matrix(CNL), {})
    # 只有甲满足「断板前≥2连板 + 昨日断板 + 今日涨停」
    assert signals.entry[5].tolist() == [1, 0, 0]


def test_volume_filter_blocks_weak_reversal():
    signals = _strategy().compute_signals(_matrix(CNL, vol_ratio=1.0), {})
    assert signals.entry[5].tolist() == [0, 0, 0]


def test_no_entry_without_enough_previous_boards():
    signals = _strategy().compute_signals(_matrix(CNL), {"min_prev_boards": 5})
    assert signals.entry[5].tolist() == [0, 0, 0]

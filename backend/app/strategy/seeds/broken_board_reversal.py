"""断板反包 — 连板≥2 后断板 1 日, 今日涨停放量反包"""

import numpy as np

from app.backtest.matrix import (
    MarketDataMatrix,
    SignalMatrix,
    make_signal_matrix,
    matrix_feature,
)
from app.backtest.matrix import (
    valid_shift as shift,
)

META = {
    "id": "broken_board_reversal",
    "name": "断板反包",
    "description": "≥2连板后断板1日, 今日再度涨停且放量(量比≥1.5)的反包接力",
    "tags": ["涨停", "反包"],
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "params": [
        {
            "id": "min_prev_boards",
            "label": "断板前最少连板",
            "type": "int",
            "default": 2,
            "min": 1,
            "max": 10,
            "step": 1,
        },
        {"id": "use_volume_filter", "label": "启用量比过滤", "type": "bool", "default": True},
        {
            "id": "vol_ratio_min",
            "label": "最低量比",
            "type": "float",
            "default": 1.5,
            "min": 0.5,
            "max": 5.0,
            "step": 0.1,
        },
    ],
    "scoring": {"change_pct": 0.4, "vol_ratio_5d": 0.3, "momentum_5d": 0.3},
    "order_by": "score",
    "descending": True,
    "limit": 50,
}

EXECUTION_BACKEND = "matrix_native"
# 入场是「断板状态 + 今日涨停」的组合条件, 信号库没有对应事件列; 按约定留空。
ENTRY_SIGNALS = []
EXIT_SIGNALS = ["signal_ma20_breakdown"]
STOP_LOSS = -0.06
MAX_HOLD_DAYS = 10


class BrokenBoardReversalMatrixStrategy:
    def required_fields(self) -> frozenset[str]:
        return frozenset({"close", "volume", "consecutive_limit_ups"})

    def required_warmup_bars(self, params: dict) -> int:
        del params
        return 60

    def compute_signals(self, market: MarketDataMatrix, params: dict) -> SignalMatrix:
        cnl = matrix_feature(market, "consecutive_limit_ups")
        # 今日涨停 + 昨日断板 (连续涨停数归零) + 断板前已有 N 连板。
        entry = market.limit_up_locked.astype(bool)
        entry &= shift(cnl, 1) == 0
        entry &= shift(cnl, 2) >= int(params.get("min_prev_boards", 2))
        if params.get("use_volume_filter", True):
            entry &= matrix_feature(market, "vol_ratio_5d") >= float(
                params.get("vol_ratio_min", 1.5)
            )
        ma20 = matrix_feature(market, "ma20")
        exit_ = (market.close < ma20) & (shift(market.close, 1) >= shift(ma20, 1))
        return make_signal_matrix(
            market.shape,
            entry=entry.astype(np.uint8),
            exit=exit_.astype(np.uint8),
            entry_signal_code=np.where(entry, 0, -1).astype(np.int16),
            exit_signal_code=np.where(exit_, 0, -1).astype(np.int16),
            exit_signal_ids=("signal_ma20_breakdown",),
        )


MATRIX_STRATEGY = BrokenBoardReversalMatrixStrategy()

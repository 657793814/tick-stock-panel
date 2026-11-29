"""IS→OOS 转移比分布的回归用例。

这个函数两条分支历史上都跑不通: 小样本分支用了未导入的 `itertools`,
大样本分支把 `islice` 直接传给 `len()`, 首次真正调用就抛 NameError/TypeError。
用例很小, 只守「两条分支都能出一个长度正确的数组」。

不用 pytest.importorskip: walkforward 只依赖 numpy, 后端环境恒有。
"""
from __future__ import annotations

import math

from app.backtest.walkforward import is_oos_transfer_distribution


def test_small_sample_lists_all_combinations():
    # n=6, half=3 → C(6,3)=20 组, 小于默认上限, 走 list(combinations) 分支
    result = is_oos_transfer_distribution(
        [1.0, 1.2, 0.8, 1.5, 1.1, 0.9],
        [0.9, 1.0, 0.7, 1.2, 0.95, 0.8],
    )
    assert len(result) == math.comb(6, 3)


def test_large_sample_is_capped():
    # n=12, half=6 → C(12,6)=924 组; 上限压到 5 时应只保留 5 组
    result = is_oos_transfer_distribution(
        [1.0] * 12, [0.9] * 12, max_combinations=5,
    )
    assert len(result) == 5


def test_too_few_folds_returns_empty():
    assert len(is_oos_transfer_distribution([1.0, 1.1, 0.9], [0.9, 1.0, 0.8])) == 0

"""K 线趋势研判: 多因子打分 + 历史同状态概率分桶。

设计口径（刻意保守）:
- 只描述【当前状态】与【历史上同状态之后的表现分布】, 不预测具体点位或涨跌幅;
- 概率一律来自样本统计, 样本不足时直接标记不可用, 不用先验值填补;
- 每个分项都给出原始值 / 归一化得分 / 权重 / 贡献, 前端可直接展示"分数是怎么来的",
  也便于后续用回测校验权重是否合理;
- 判定阈值是语义先验, 未经 OOS 校准, 结果里固定带免责声明。
"""
from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

import polars as pl

# 预测窗口(交易日)。5 = 一周, 10 = 半月, 20 = 一月。
HORIZONS: tuple[int, ...] = (5, 10, 20)
# 单状态单窗口的最低样本数, 低于此值不给概率。
MIN_SAMPLES = 20
# 均线计算需要 60 根 K 作预热, 不足则状态为空。
WARMUP_BARS = 60

STATES: tuple[str, ...] = ("strong_bear", "weak_bear", "neutral", "weak_bull", "strong_bull")
STATE_LABELS: dict[str, str] = {
    "strong_bear": "强空头",
    "weak_bear": "弱空头",
    "neutral": "震荡",
    "weak_bull": "弱多头",
    "strong_bull": "强多头",
}
# 状态到 -1..1 的语义位置, 供前端画色带时取色。
STATE_TONE: dict[str, float] = {
    "strong_bear": -1.0,
    "weak_bear": -0.5,
    "neutral": 0.0,
    "weak_bull": 0.5,
    "strong_bull": 1.0,
}

# (key, 展示名, 权重)。权重和为 1, 缺失因子按剩余权重重新归一。
FACTORS: tuple[tuple[str, str, float], ...] = (
    ("ma_trend", "均线多空排列", 0.20),
    ("ma_slope", "中期均线斜率", 0.14),
    ("price_position", "价格相对均线位置", 0.12),
    ("macd", "MACD 动能", 0.16),
    ("rsi", "RSI 强弱", 0.10),
    ("momentum", "20 日动量", 0.16),
    ("volume", "量价配合", 0.12),
)

DISCLAIMER = (
    "趋势分与概率均为历史统计结果, 不构成投资建议。概率回答的是"
    "「历史上处于同一状态时, 之后 N 个交易日上涨的比例」, 不代表本次一定如此; "
    "样本不足时不给概率。"
)


def _num(row: Mapping[str, Any], key: str) -> float | None:
    """取数值字段, 兼容 None/NaN/inf。"""
    value = row.get(key)
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def classify(score: float) -> str:
    """趋势分 → 五档状态。阈值是语义先验, 见模块 docstring。"""
    if score >= 45:
        return "strong_bull"
    if score >= 15:
        return "weak_bull"
    if score > -15:
        return "neutral"
    if score > -45:
        return "weak_bear"
    return "strong_bear"


def _rsi_score(rsi: float) -> float:
    """RSI 映射到 -1..1; 超买/超卖都打折, 因为两端的方向含义会反转。"""
    score = _clamp((rsi - 50.0) / 20.0)
    if rsi >= 75 or rsi <= 25:
        return score * 0.4
    return score


def evaluate_row(
    row: Mapping[str, Any],
    *,
    ma20_ref: float | None = None,
    close_ref: float | None = None,
) -> dict[str, Any]:
    """对单根 K 线打分。

    ma20_ref: 5 根之前的 MA20 (算斜率); close_ref: 20 根之前的收盘 (算动量)。
    任一必需字段缺失时对应因子记为 None, 从加权中剔除, 不按 0 处理。
    """
    close = _num(row, "close")
    ma5 = _num(row, "ma5")
    ma20 = _num(row, "ma20")
    ma60 = _num(row, "ma60")
    if close is None or ma20 is None:
        return {"score": None, "state": None, "components": []}

    raw: dict[str, float | None] = {}

    # 1) 均线排列: 短中期剪刀差 + 中长期剪刀差
    if ma5 is not None and ma60 is not None and ma20 > 0 and ma60 > 0:
        short_gap = (ma5 / ma20 - 1.0) if ma20 else 0.0
        long_gap = (ma20 / ma60 - 1.0) if ma60 else 0.0
        raw["ma_trend"] = 0.5 * _clamp(short_gap / 0.03) + 0.5 * _clamp(long_gap / 0.06)

    # 2) MA20 斜率 (5 日)
    if ma20_ref is not None and ma20_ref > 0:
        raw["ma_slope"] = _clamp((ma20 / ma20_ref - 1.0) / 0.02)

    # 3) 价格相对 MA20 的偏离
    raw["price_position"] = _clamp((close / ma20 - 1.0) / 0.06)

    # 4) MACD 柱: 用收盘价归一, 跨股票可比
    hist = _num(row, "macd_hist")
    if hist is not None and close > 0:
        raw["macd"] = _clamp((hist / close) / 0.004)

    # 5) RSI
    rsi = _num(row, "rsi_14")
    if rsi is not None:
        raw["rsi"] = _rsi_score(rsi)

    # 6) 20 日动量
    if close_ref is not None and close_ref > 0:
        raw["momentum"] = _clamp((close / close_ref - 1.0) / 0.12)

    # 7) 量价配合: 放量只在与 20 日动量同向时加分, 反向放量是风险
    vol_ratio = _num(row, "vol_ratio_5d")
    if vol_ratio is not None and close_ref is not None and close_ref > 0:
        direction = 1.0 if close >= close_ref else -1.0
        raw["volume"] = _clamp((vol_ratio - 1.0) / 0.8) * direction

    components: list[dict[str, Any]] = []
    total_weight = 0.0
    weighted = 0.0
    for key, label, weight in FACTORS:
        value = raw.get(key)
        if value is None:
            continue
        total_weight += weight
        weighted += value * weight
        components.append({
            "key": key,
            "label": label,
            "score": round(value, 4),
            "weight": weight,
            "contribution": round(value * weight, 4),
            "raw": _raw_note(key, row, ma20_ref, close_ref),
        })

    if total_weight <= 0:
        return {"score": None, "state": None, "components": []}

    score = weighted / total_weight * 100.0
    # 贡献按剩余权重归一后重算, 前端堆叠各分项正好等于总分
    for item in components:
        item["contribution"] = round(item["score"] * item["weight"] / total_weight * 100.0, 2)
    return {
        "score": round(score, 2),
        "state": classify(score),
        "components": components,
    }


def _raw_note(key: str, row: Mapping[str, Any], ma20_ref: float | None,
              close_ref: float | None) -> dict[str, Any]:
    """分项原始值, 仅用于前端解释"为什么是这个分"。"""
    if key == "ma_trend":
        return {"ma5": _num(row, "ma5"), "ma20": _num(row, "ma20"), "ma60": _num(row, "ma60")}
    if key == "ma_slope":
        return {"ma20": _num(row, "ma20"), "ma20_5d_ago": ma20_ref}
    if key == "price_position":
        return {"close": _num(row, "close"), "ma20": _num(row, "ma20")}
    if key == "macd":
        return {"macd_hist": _num(row, "macd_hist"), "close": _num(row, "close")}
    if key == "rsi":
        return {"rsi_14": _num(row, "rsi_14")}
    if key == "momentum":
        return {"close": _num(row, "close"), "close_20d_ago": close_ref}
    if key == "volume":
        return {"vol_ratio_5d": _num(row, "vol_ratio_5d")}
    return {}


def _percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return ordered[int(pos)]
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def bucket_stats(
    rows: list[Mapping[str, Any]],
    *,
    horizons: Iterable[int] = HORIZONS,
    min_samples: int = MIN_SAMPLES,
) -> dict[str, dict[str, dict[str, Any]]]:
    """按状态分桶统计未来收益。

    返回 {state: {horizon: {available, samples, up_prob, median, p25, p75, mean, best, worst}}}。
    只统计窗口完整（未来 N 根 K 存在）的样本, 避免用未走完的窗口污染概率。
    """
    closes = [_num(row, "close") for row in rows]
    scored: list[tuple[int, str]] = []
    for i, row in enumerate(rows):
        ma20_ref = _num(rows[i - 5], "ma20") if i >= 5 else None
        close_ref = closes[i - 20] if i >= 20 else None
        result = evaluate_row(row, ma20_ref=ma20_ref, close_ref=close_ref)
        state = result["state"]
        if state:
            scored.append((i, state))

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for state in STATES:
        out[state] = {}
        for horizon in horizons:
            returns: list[float] = []
            for i, st in scored:
                if st != state:
                    continue
                j = i + horizon
                if j >= len(closes):
                    continue
                base, future = closes[i], closes[j]
                if base is None or future is None or base <= 0:
                    continue
                returns.append(future / base - 1.0)
            samples = len(returns)
            if samples < min_samples:
                out[state][str(horizon)] = {
                    "available": False,
                    "samples": samples,
                    "reason": f"样本不足（{samples} < {min_samples}）",
                }
                continue
            up = sum(1 for r in returns if r > 0) / samples
            out[state][str(horizon)] = {
                "available": True,
                "samples": samples,
                "up_prob": round(up, 4),
                "median": round(_percentile(returns, 0.5) or 0.0, 4),
                "p25": round(_percentile(returns, 0.25) or 0.0, 4),
                "p75": round(_percentile(returns, 0.75) or 0.0, 4),
                "mean": round(sum(returns) / samples, 4),
                "best": round(max(returns), 4),
                "worst": round(min(returns), 4),
            }
    return out


def _confidence(samples: int, agreement: float) -> dict[str, Any]:
    if samples >= 60 and agreement >= 0.6:
        return {"level": "high", "label": "较高"}
    if samples >= 25:
        return {"level": "medium", "label": "中等"}
    return {"level": "low", "label": "偏低"}


def _state_since(history: list[dict[str, Any]], state: str) -> str | None:
    since = None
    for item in reversed(history):
        if item["state"] != state:
            break
        since = item["date"]
    return since


def _change_pct(rows: list[Mapping[str, Any]]) -> float | None:
    last = rows[-1]
    direct = _num(last, "change_pct")
    if direct is not None:
        # enriched 里是小数(0.0214), 对外统一成百分数(2.14); 以 1.5 为界判口径。
        pct = direct * 100.0 if abs(direct) <= 1.5 else direct
        return round(pct, 2)
    if len(rows) < 2:
        return None
    prev, close = _num(rows[-2], "close"), _num(rows[-1], "close")
    if prev and close is not None:
        return round((close / prev - 1.0) * 100.0, 2)
    return None


def _warnings(rows: list[Mapping[str, Any]], state: str | None, horizons: dict[str, Any],
              agreement: float) -> list[str]:
    out: list[str] = []
    if len(rows) < WARMUP_BARS + 20:
        out.append(f"历史数据仅 {len(rows)} 根 K 线, 统计样本偏少, 概率仅供参考")
    if state is None:
        out.append("缺少均线数据, 无法给出趋势状态（请确认日 K 已同步且复权因子可用）")
        return out
    h5 = horizons.get("5") or {}
    if not h5.get("available"):
        out.append("该状态历史样本不足 20 次, 已隐藏上涨概率（宁可不给, 不用先验值填）")
    if agreement < 0.5:
        out.append("各分项方向分歧较大, 趋势分可信度下降")
    last = rows[-1] if rows else {}
    rsi = _num(last, "rsi_14")
    if rsi is not None and rsi >= 75:
        out.append(f"RSI14 = {rsi:.1f} 处于超买区, 短期回调风险上升")
    if rsi is not None and rsi <= 25:
        out.append(f"RSI14 = {rsi:.1f} 处于超卖区, 下跌动能可能衰减但不宜抄底")
    vol_ratio = _num(last, "vol_ratio_5d")
    if vol_ratio is not None and vol_ratio >= 2.0:
        out.append(f"近 5 日成交量为均值 {vol_ratio:.1f} 倍, 放量后波动通常放大")
    return out


def _agreement(components: list[dict[str, Any]], score: float) -> float:
    if not components or score == 0:
        return 0.0
    sign = 1 if score > 0 else -1
    same = sum(1 for c in components if (c["score"] > 0) == (sign > 0) and c["score"] != 0)
    return round(same / len(components), 3)


def analyze_frame(
    df: pl.DataFrame,
    symbol: str,
    *,
    name: str | None = None,
    horizons: Iterable[int] = HORIZONS,
    min_samples: int = MIN_SAMPLES,
) -> dict[str, Any]:
    """对单只标的的日 K 做趋势研判。

    入参 df 需含 date/close 与指标列（ma5/ma20/ma60/macd_hist/rsi_14/vol_ratio_5d）,
    与 repo.get_daily 的返回一致。数据不足 60 根时返回 state=None 而不是猜一个。
    """
    if df.is_empty() or "close" not in df.columns:
        return {
            "symbol": symbol, "name": name, "as_of": None, "close": None,
            "score": None, "state": None, "state_label": None, "state_since": None,
            "bars": 0, "components": [], "horizons": {}, "history": [],
            "confidence": {"level": "low", "label": "偏低"},
            "warnings": ["没有可用的日 K 数据, 请先同步行情"], "disclaimer": DISCLAIMER,
        }

    rows = df.sort("date").to_dicts()
    dates = [str(r.get("date")) for r in rows]

    history: list[dict[str, Any]] = []
    scored: list[dict[str, Any] | None] = []
    for i, row in enumerate(rows):
        ma20_ref = _num(rows[i - 5], "ma20") if i >= 5 else None
        close_ref = _num(rows[i - 20], "close") if i >= 20 else None
        result = evaluate_row(row, ma20_ref=ma20_ref, close_ref=close_ref)
        scored.append(result)
        if result["state"] and result["score"] is not None:
            history.append({
                "date": dates[i],
                "score": result["score"],
                "state": result["state"],
            })

    current = scored[-1] if scored else None
    score = current["score"] if current else None
    state = current["state"] if current else None
    components = current["components"] if current else []

    agreement = _agreement(components, score or 0.0)
    state_horizons = bucket_stats(rows, horizons=horizons, min_samples=min_samples).get(state or "", {})
    sample5 = (state_horizons.get("5") or {}).get("samples", 0)
    confidence = _confidence(int(sample5 or 0), agreement)
    confidence["agreement"] = agreement
    confidence["samples"] = int(sample5 or 0)

    close = _num(rows[-1], "close")
    levels: dict[str, Any] = {}
    level_summary = None
    try:
        from app.indicators.levels import compute_levels, summarize_levels

        levels = compute_levels(df)
        level_summary = summarize_levels(levels, close)
    except Exception:  # noqa: BLE001 — 价位只是辅助信息, 失败不影响趋势结论
        levels, level_summary = {}, None

    return {
        "symbol": symbol,
        "name": name,
        "as_of": dates[-1],
        "close": close,
        "change_pct": _change_pct(rows),
        "score": score,
        "state": state,
        "state_label": STATE_LABELS.get(state) if state else None,
        "state_tone": STATE_TONE.get(state) if state else None,
        "state_since": _state_since(history, state) if state else None,
        "bars": len(rows),
        "components": components,
        "horizons": state_horizons,
        "history": history[-120:],
        "confidence": confidence,
        "level_summary": level_summary,
        "levels": levels,
        "warnings": _warnings(rows, state, state_horizons, agreement),
        "disclaimer": DISCLAIMER,
    }


# ================================================================
# AI 解读
# ================================================================

_SYSTEM_PROMPT = """你是 A 股技术面解读助手。用户会给你一个已经算好的趋势研判 JSON,
其中包含多因子打分明细, 以及「该状态在历史上出现后, 未来 5/10/20 个交易日上涨的概率与收益分布」。

必须遵守:
1. 只解释给定数据, 不得引入 JSON 里没有的行情、新闻或财务事实, 不得编造数字;
2. 明确说明概率的含义是历史同状态频率, 不是对本次的承诺;
3. 禁止给出买入/卖出/加仓/减仓等操作建议, 禁止给出目标价、止损价、预期收益;
4. 引用概率时必须同时给出样本数; 若某窗口 available=false, 直接说明样本不足, 不要估算;
5. 语气客观, 不夸张, 不喊单;
6. 输出 4 段以内, 总长不超过 350 字, 每段用一个短标题开头:
   【趋势状态】【主要依据】【概率怎么读】【风险提示】"""


def build_interpret_messages(result: Mapping[str, Any]) -> list[dict[str, str]]:
    """构造 AI 解读消息。只喂结论与分项, 不喂整段历史序列, 控制上下文体积。"""
    slim = {
        "symbol": result.get("symbol"),
        "name": result.get("name"),
        "as_of": result.get("as_of"),
        "close": result.get("close"),
        "change_pct": result.get("change_pct"),
        "score": result.get("score"),
        "state": result.get("state"),
        "state_label": result.get("state_label"),
        "state_since": result.get("state_since"),
        "bars": result.get("bars"),
        "confidence": result.get("confidence"),
        "components": [
            {
                "label": c.get("label"),
                "score": c.get("score"),
                "weight": c.get("weight"),
                "contribution": c.get("contribution"),
                "raw": c.get("raw"),
            }
            for c in (result.get("components") or [])
        ],
        "horizons": result.get("horizons"),
        "level_summary": result.get("level_summary"),
        "warnings": result.get("warnings"),
    }
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": "趋势研判结果(JSON):\n```json\n"
         + json.dumps(slim, ensure_ascii=False) + "\n```"},
    ]


async def interpret_stream(result: Mapping[str, Any]):
    """流式产出 NDJSON 事件, 协议与个股 AI 分析一致(meta/delta/error/done)。"""
    yield json.dumps({"type": "meta", "score": result.get("score"),
                      "state": result.get("state_label")}, ensure_ascii=False)
    if result.get("state") is None:
        yield json.dumps({"type": "error", "message": "趋势状态为空, 无法解读"}, ensure_ascii=False)
        return
    try:
        from app.services.ai_provider import stream_ai_text

        got = False
        async for delta in stream_ai_text(
            build_interpret_messages(result),
            temperature=0.3,
            max_tokens=None,
            prefer_final_answer=True,
        ):
            got = True
            yield json.dumps({"type": "delta", "content": delta}, ensure_ascii=False)
        if not got:
            yield json.dumps({"type": "error", "message": "AI 未返回正文(输出被截断), 请重试"},
                             ensure_ascii=False)
            return
    except Exception as exc:  # noqa: BLE001 — 流式接口必须把异常转成事件, 否则前端卡死
        yield json.dumps({"type": "error", "message": f"AI 解读失败: {exc}"}, ensure_ascii=False)
        return
    yield json.dumps({"type": "done"}, ensure_ascii=False)


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None

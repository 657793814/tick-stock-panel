"""智能选股 —— 量价趋势榜单。

与 screener 的区别:
- screener 是「按用户条件筛选」, 需要人先想清楚条件;
- 这里是「主动给出候选」: 用同一份全市场快照做可解释打分, 分成进攻 / 稳健 / 观察三组,
  每只给出因子贡献理由与风险标签, 并显式披露「这是技术面强弱排序, 不是收益承诺」。

口径约束:
- 所有分数来自当日快照里已算好的指标, 不引入未来数据;
- 风险标签只要命中就展示, 不因为分数高而隐藏;
- ST / 退市 / 流动性不足的标的不进「稳健」组, 避免把不可交易的票推荐给低风险偏好用户。
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

import polars as pl

# 分组: 进攻(动量+量能) / 稳健(趋势+估值+波动可控) / 观察(分数够但带风险)
GROUPS: tuple[str, ...] = ("attack", "stable", "watch")
GROUP_LABELS: dict[str, str] = {
    "attack": "进攻",
    "stable": "稳健",
    "watch": "观察",
}
GROUP_HINTS: dict[str, str] = {
    "attack": "量能放大且趋势向上, 波动与回撤通常更大",
    "stable": "趋势平稳、估值不极端, 优先排除 ST 与流动性不足",
    "watch": "分数达标但存在需要盯住的风险项, 只作观察线索",
}

# 各分项权重。缺失分项按剩余权重归一, 不按 0 计。
_WEIGHTS: dict[str, float] = {
    "trend": 0.40,
    "macd": 0.15,
    "volume": 0.25,
    "strength": 0.12,
    "valuation": 0.08,
}

_MIN_SAMPLES = 200  # 全市场可打分标的最少数量, 否则视为数据异常
_MIN_AMOUNT = 50_000_000.0      # 稳健组最低成交额(元)
_MIN_AMOUNT_ATTACK = 100_000_000.0
_MIN_MARKET_CAP = 5_000_000_000.0
_MAX_ATR_RATIO = 0.05           # ATR/收盘 <= 5% 视为波动可控
_MAX_CONSEC_LIMIT = 3           # 连板 >= 3 标记追高风险
_NEW_LISTING_DAYS = 60


def _num(row: Mapping[str, Any], key: str) -> float | None:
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


def _change_pct(row: Mapping[str, Any]) -> float:
    """涨跌幅统一成百分数。

    enriched 快照里的 change_pct 是小数(0.0214), 而事件/前端口径是百分数(2.14)。
    以 1.5 为界判口径: A 股单日涨跌幅不可能超过 1.5 倍(150%), 超过即说明已是百分数。
    """
    value = _num(row, "change_pct") or 0.0
    return value * 100.0 if abs(value) <= 1.5 else value


def _clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _fmt_pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def score_candidate(
    row: Mapping[str, Any],
    *,
    pe_ttm: float | None = None,
    pb_mrq: float | None = None,
) -> dict[str, Any]:
    """单只标的打分。返回 0~100 的 score、分项得分与可读理由素材。

    必需字段: close / ma20。其余缺失只影响对应分项。
    """
    close = _num(row, "close")
    ma20 = _num(row, "ma20")
    if close is None or ma20 is None or close <= 0 or ma20 <= 0:
        return {"scorable": False, "reason": "缺少收盘价或 MA20"}

    ma60 = _num(row, "ma60")
    change_pct = _change_pct(row)

    parts: dict[str, float | None] = {}
    detail: dict[str, Any] = {
        "close": close,
        "change_pct": change_pct,
        "ma20_gap": round(close / ma20 - 1.0, 4),
    }

    # 1) 趋势: 价格站上 MA20 + 中期均线抬升
    gap_short = close / ma20 - 1.0
    trend = 0.5 * _clamp(gap_short / 0.08)
    if ma60:
        gap_long = ma20 / ma60 - 1.0
        detail["ma60_gap"] = round(gap_long, 4)
        trend += 0.5 * _clamp(gap_long / 0.10)
    else:
        trend = trend * 2.0 * 0.7  # MA60 缺失时打折, 不把半个趋势当完整趋势
    parts["trend"] = _clamp(trend)

    # 2) MACD 柱 (用收盘价归一)
    hist = _num(row, "macd_hist")
    if hist is not None:
        parts["macd"] = _clamp((hist / close) / 0.004)

    # 3) 量能: 放量方向 + 换手率适中区间
    vol_ratio = _num(row, "vol_ratio_5d")
    turnover = _num(row, "turnover_rate")
    vol_score = None
    if vol_ratio is not None:
        direction = 1.0 if change_pct >= 0 else -1.0
        vol_score = _clamp((vol_ratio - 1.0) / 0.8) * direction
    if turnover is not None:
        if 1.0 <= turnover <= 8.0:
            turnover_score = 0.4
        elif turnover < 0.5:
            turnover_score = -0.4
        elif turnover > 15.0:
            turnover_score = -0.6
        else:
            turnover_score = 0.0
        vol_score = turnover_score if vol_score is None else 0.7 * vol_score + 0.3 * turnover_score
        detail["turnover_rate"] = round(turnover, 2)
    if vol_score is not None:
        parts["volume"] = _clamp(vol_score)

    # 4) 短线强度: 当日涨幅 + 连板
    strength = _clamp(change_pct / 5.0) * 0.6
    consec = _num(row, "consecutive_limit_ups") or 0.0
    strength += min(consec, 3.0) / 3.0 * 0.4
    parts["strength"] = _clamp(strength)

    # 5) 估值: 亏损或极端估值扣分, 合理区间给正分
    if pe_ttm is not None and pe_ttm > 0:
        detail["pe_ttm"] = round(pe_ttm, 2)
        if pe_ttm <= 30:
            parts["valuation"] = 0.6
        elif pe_ttm <= 60:
            parts["valuation"] = 0.2
        elif pe_ttm <= 100:
            parts["valuation"] = -0.3
        else:
            parts["valuation"] = -0.8
    elif pe_ttm is not None and pe_ttm <= 0:
        detail["pe_ttm"] = round(pe_ttm, 2)
        parts["valuation"] = -1.0
    if pb_mrq is not None and pb_mrq > 0:
        detail["pb_mrq"] = round(pb_mrq, 2)
        if pb_mrq > 15:
            parts["valuation"] = min(parts.get("valuation", 0.0), -0.5)

    total_weight = 0.0
    weighted = 0.0
    components: list[dict[str, Any]] = []
    for key, weight in _WEIGHTS.items():
        value = parts.get(key)
        if value is None:
            continue
        total_weight += weight
        weighted += value * weight
        components.append({
            "key": key,
            "score": round(value, 4),
            "weight": weight,
            "contribution": round(value * weight, 4),
        })

    if total_weight <= 0:
        return {"scorable": False, "reason": "各项指标均缺失"}

    raw = weighted / total_weight
    score = round(50.0 + 50.0 * raw, 1)
    for item in components:
        item["contribution"] = round(item["score"] * item["weight"] / total_weight * 50.0, 2)
    components.sort(key=lambda c: c["contribution"], reverse=True)
    return {
        "scorable": True,
        "score": score,
        "raw": round(raw, 4),
        "components": components,
        "detail": detail,
    }


_LABELS = {
    "trend": "趋势结构",
    "macd": "MACD 动能",
    "volume": "量能配合",
    "strength": "短线强度",
    "valuation": "估值",
}


def _reasons(scored: Mapping[str, Any], row: Mapping[str, Any]) -> list[str]:
    detail = scored.get("detail") or {}
    out: list[str] = []
    gap = detail.get("ma20_gap")
    if gap is not None:
        if gap >= 0:
            out.append(f"站上 20 日均线 {_fmt_pct(gap)}")
        else:
            out.append(f"低于 20 日均线 {_fmt_pct(abs(gap))}")
    gap60 = detail.get("ma60_gap")
    if gap60 is not None and gap60 > 0:
        out.append(f"20 日线高于 60 日线 {_fmt_pct(gap60)}，中期结构向上")
    vr = _num(row, "vol_ratio_5d")
    if vr is not None and vr >= 1.2:
        out.append(f"近 5 日量能为均值 {vr:.1f} 倍")
    turnover = detail.get("turnover_rate")
    if turnover is not None and 1.0 <= turnover <= 8.0:
        out.append(f"换手率 {turnover:.1f}%，流动性正常")
    pe = detail.get("pe_ttm")
    if pe is not None:
        out.append(f"市盈率TTM {pe:.1f}" if pe > 0 else "市盈率为负（亏损）")
    # 分项不足三条时, 用正向贡献项补齐
    for comp in scored.get("components") or []:
        if len(out) >= 3:
            break
        if comp["contribution"] <= 0:
            continue
        label = _LABELS.get(comp["key"])
        if label and not any(label in text for text in out):
            out.append(f"{label}为正贡献（{comp['contribution']:+.1f} 分）")
    return out[:4]


def _risks(
    row: Mapping[str, Any],
    *,
    name: str,
    pe_ttm: float | None,
    pb_mrq: float | None,
    listing_date: date | None,
    as_of: date,
) -> list[str]:
    risks: list[str] = []
    amount = _num(row, "amount")
    if "ST" in name.upper() or "退" in name:
        risks.append("风险警示/退市整理标的")
    if listing_date is not None and (as_of - listing_date).days < _NEW_LISTING_DAYS:
        risks.append(f"上市不足 {_NEW_LISTING_DAYS} 天（次新股波动大）")
    if amount is not None and amount < _MIN_AMOUNT:
        risks.append(f"成交额仅 {amount / 1e8:.2f} 亿，流动性偏弱")
    consec = _num(row, "consecutive_limit_ups") or 0.0
    if consec >= _MAX_CONSEC_LIMIT:
        risks.append(f"已连续 {int(consec)} 个涨停，追高风险")
    change_pct = _change_pct(row)
    if change_pct >= 9.8:
        risks.append("当日涨幅已超 9.8%，短线追高风险")
    if pe_ttm is not None and pe_ttm <= 0:
        risks.append("当前亏损（PE 为负）")
    elif pe_ttm is not None and pe_ttm > 100:
        risks.append(f"市盈率 {pe_ttm:.0f} 倍，估值偏高")
    if pb_mrq is not None and pb_mrq > 15:
        risks.append(f"市净率 {pb_mrq:.1f} 倍，估值偏高")
    return risks


def _latest_valuation(valuation: pl.DataFrame | None) -> dict[str, dict[str, float | None]]:
    """估值表取每只标的的最新一条。表为空/缺列时返回空字典(不阻塞推荐)。"""
    if valuation is None or valuation.is_empty():
        return {}
    if "symbol" not in valuation.columns or "announce_date" not in valuation.columns:
        return {}
    frame = valuation.sort("announce_date")
    out: dict[str, dict[str, float | None]] = {}
    for row in frame.to_dicts():
        symbol = str(row.get("symbol") or "")
        if not symbol:
            continue
        out[symbol] = {"pe_ttm": _num(row, "pe_ttm"), "pb_mrq": _num(row, "pb_mrq")}
    return out


def _st_symbols(st: pl.DataFrame | None, as_of: date) -> set[str]:
    """最近一个交易日的 ST 名单。表里有历史, 取最后一天避免把摘帽的仍当 ST。"""
    if st is None or st.is_empty() or "symbol" not in st.columns:
        return set()
    if "announce_date" in st.columns:
        latest = st["announce_date"].max()
        if latest is not None:
            st = st.filter(pl.col("announce_date") == latest)
    return {str(s) for s in st["symbol"].to_list()}


def _group_of(
    item: Mapping[str, Any],
    *,
    risks: list[str],
    row: Mapping[str, Any],
    scored: Mapping[str, Any],
) -> str | None:
    """按风格归组。命中多个时按「进攻 > 稳健 > 观察」归入一个, 不重复推荐。"""
    score = item["score"]
    amount = _num(row, "amount") or 0.0
    vr = _num(row, "vol_ratio_5d") or 0.0
    atr = _num(row, "atr_14")
    close = _num(row, "close") or 0.0
    cap = _num(row, "market_cap")
    pe = (scored.get("detail") or {}).get("pe_ttm")
    hard_risks = [r for r in risks if ("ST" in r or "退市" in r or "次新" in r or "流动性" in r)]
    if hard_risks:
        return None
    # 连板属于追高: 只进观察组, 不因分数高就放进进攻/稳健
    if (_num(row, "consecutive_limit_ups") or 0.0) >= _MAX_CONSEC_LIMIT:
        return "watch" if score >= 50 else None
    if score >= 58 and amount >= _MIN_AMOUNT_ATTACK and vr >= 1.1:
        return "attack"
    atr_ok = True if atr is None or close <= 0 else (atr / close) <= _MAX_ATR_RATIO
    pe_ok = pe is None or (0 < pe <= 60)
    if score >= 55 and atr_ok and pe_ok and (cap is None or cap >= _MIN_MARKET_CAP):
        return "stable"
    if score >= 52 and risks:
        return "watch"
    return None


def build_board(
    snapshot: pl.DataFrame,
    *,
    as_of: date,
    valuation: pl.DataFrame | None = None,
    st_table: pl.DataFrame | None = None,
    listing_dates: Mapping[str, date] | None = None,
    per_group: int = 15,
) -> dict[str, Any]:
    """全市场快照 → 三组榜单。

    snapshot 需含 symbol/name/close/change_pct/amount/turnover_rate/vol_ratio_5d/
    ma20/ma60/macd_hist/atr_14(可选)/market_cap(可选)。
    """
    if snapshot is None or snapshot.is_empty():
        return {
            "as_of": str(as_of), "universe": 0, "scored": 0, "groups": {},
            "hints": GROUP_HINTS, "disclaimer": DISCLAIMER,
            "warnings": ["没有可用的日线快照，请先同步行情"],
        }

    val_map = _latest_valuation(valuation)
    st_set = _st_symbols(st_table, as_of)
    listing_dates = listing_dates or {}

    buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in GROUPS}
    seen: set[str] = set()
    scored_count = 0
    for row in snapshot.to_dicts():
        symbol = str(row.get("symbol") or "")
        if not symbol:
            continue
        name = str(row.get("name") or symbol)
        val = val_map.get(symbol, {})
        scored = score_candidate(row, pe_ttm=val.get("pe_ttm"), pb_mrq=val.get("pb_mrq"))
        if not scored.get("scorable"):
            continue
        scored_count += 1
        risks = _risks(
            row, name=name, pe_ttm=val.get("pe_ttm"), pb_mrq=val.get("pb_mrq"),
            listing_date=listing_dates.get(symbol), as_of=as_of,
        )
        if "ST" in name.upper() and "风险警示" not in " ".join(risks):
            risks.insert(0, "风险警示标的")
        base = {
            "symbol": symbol,
            "name": name,
            "score": scored["score"],
            "close": scored["detail"].get("close"),
            "change_pct": scored["detail"].get("change_pct"),
            "reasons": _reasons(scored, row),
            "risks": risks,
            "metrics": {
                **scored["detail"],
                "vol_ratio_5d": _num(row, "vol_ratio_5d"),
                "amount": _num(row, "amount"),
                "market_cap": _num(row, "market_cap"),
            },
            "components": scored["components"],
        }
        group = _group_of(base, risks=risks, row=row, scored=scored)
        if not group or symbol in seen:
            continue
        seen.add(symbol)
        base["group"] = group
        buckets[group].append(base)

    groups: dict[str, Any] = {}
    for group in GROUPS:
        items = sorted(buckets[group], key=lambda x: x["score"], reverse=True)[:per_group]
        groups[group] = {
            "label": GROUP_LABELS[group],
            "hint": GROUP_HINTS[group],
            "count": len(items),
            "items": items,
        }

    warnings: list[str] = []
    if scored_count < _MIN_SAMPLES:
        warnings.append(f"仅 {scored_count} 只标的可打分，快照可能不完整")
    if not val_map:
        warnings.append("估值表为空，本次未纳入 PE/PB 过滤；同步参考数据后结果更稳")
    if not st_set:
        warnings.append("ST 名单为空，已按名称识别风险警示；建议同步 ST 参考数据")

    return {
        "as_of": str(as_of),
        "universe": snapshot.height,
        "scored": scored_count,
        "groups": groups,
        "hints": GROUP_HINTS,
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }


DISCLAIMER = (
    "榜单按当日量价与估值快照排序，属于技术面强弱线索，不是收益承诺，也不构成投资建议。"
    "分数只反映「当前状态相对其他标的的强弱」，不含消息面与基本面质量判断；"
    "风险标签命中即展示，请自行核对公告与流动性。"
)


def listing_date_map(instruments: pl.DataFrame | None) -> dict[str, date]:
    """维表 → {symbol: 上市日}。缺字段时返回空表, 次新标签自然不生效。"""
    if instruments is None or instruments.is_empty() or "symbol" not in instruments.columns:
        return {}
    if "listing_date" not in instruments.columns:
        return {}
    out: dict[str, date] = {}
    for row in instruments.select(["symbol", "listing_date"]).to_dicts():
        value = row.get("listing_date")
        if value is None:
            continue
        if isinstance(value, date):
            out[str(row["symbol"])] = value
        else:
            try:
                out[str(row["symbol"])] = date.fromisoformat(str(value)[:10])
            except ValueError:
                continue
    return out


def recent_window(as_of: date, days: int = _NEW_LISTING_DAYS) -> date:
    return as_of - timedelta(days=days)

"""Deterministic volume-price anomaly pattern classifier for HKEX stocks."""

from __future__ import annotations

from typing import Any

PAT_CLIMAX_TOP = "⚡ 天量見頂／長上影"
PAT_CLIMAX_ABSORB = "🧲 天量承接／探底回升"
PAT_BREAKOUT = "🚀 放量突破"
PAT_IGNITION = "🔥 縮量轉放量啟動"
PAT_DISTRIBUTION = "💥 爆量陰跌／派發"
PAT_SURGE_BULL = "📊 單邊放量急升"
PAT_SURGE_BEAR = "📊 單邊放量下挫"
PAT_SURGE_CHURN = "📊 高量換手異動"

BULLISH_PATTERNS = {PAT_BREAKOUT, PAT_IGNITION, PAT_CLIMAX_ABSORB, PAT_SURGE_BULL}


def _candle_ratios(item: dict[str, Any]) -> tuple[float, float, float, float]:
    o = item.get("open")
    h = item.get("high")
    l = item.get("low")
    c = item.get("close")
    if o is None or h is None or l is None or c is None or h <= l:
        return 0.0, 0.0, 0.0, 0.5
    rng = h - l
    upper = max(0.0, h - max(o, c)) / rng
    lower = max(0.0, min(o, c) - l) / rng
    body = abs(c - o) / rng
    close_pos = (c - l) / rng
    return round(upper, 3), round(lower, 3), round(body, 3), round(close_pos, 3)


def classify_pattern(
    item: dict[str, Any],
    *,
    streak_days: int = 0,
) -> dict[str, Any]:
    badges: list[str] = []

    eff_rvol = float(item.get("eff_rvol") or 0.0)
    chg = float(item.get("change_pct") or 0.0)
    o = item.get("open")
    c = item.get("close")
    h = item.get("high")
    vwap = item.get("vwap")
    sma20 = item.get("sma20")
    high_1m = item.get("high_1m")
    high_3m = item.get("high_3m")
    high_52w = item.get("high_52w")
    low_52w = item.get("low_52w")
    gap_pct = item.get("gap_pct") or 0.0
    quiet_vol_ratio = item.get("quiet_vol_ratio")
    range_comp = item.get("range_compression")

    if quiet_vol_ratio is None:
        v10 = item.get("avg_vol_10d") or 0
        v30 = item.get("avg_vol_30d") or 0
        if v10 > 0 and v30 > 0:
            quiet_vol_ratio = round(v10 / v30, 2)

    upper_wick, lower_wick, body_ratio, close_pos = _candle_ratios(item)
    is_green = (c is not None and o is not None and c > o) or chg > 0

    near_high = bool(
        h is not None
        and (
            (high_1m and h >= high_1m * 0.95)
            or (high_3m and h >= high_3m * 0.95)
            or (high_52w and h >= high_52w * 0.95)
        )
    )
    breaks_resistance = bool(
        c is not None
        and (
            (high_1m and c >= high_1m * 0.995)
            or (high_3m and c >= high_3m * 0.995)
            or (high_52w and c >= high_52w * 0.995)
            or (gap_pct >= 3.0 and close_pos >= 0.65)
        )
    )
    was_quiet = bool(
        (quiet_vol_ratio is not None and quiet_vol_ratio <= 0.85)
        or (range_comp is not None and range_comp <= 0.80)
    )

    if eff_rvol >= 3.5 and near_high and (upper_wick >= 0.45 or (body_ratio <= 0.25 and abs(chg) <= 2.0)):
        pattern = PAT_CLIMAX_TOP
        side = "bear"
    elif eff_rvol >= 3.0 and lower_wick >= 0.45 and close_pos >= 0.55:
        pattern = PAT_CLIMAX_ABSORB
        side = "bull"
    elif eff_rvol >= 2.5 and chg >= 2.0 and is_green and upper_wick < 0.35 and breaks_resistance:
        pattern = PAT_BREAKOUT
        side = "bull"
    elif eff_rvol >= 2.5 and chg >= 2.0 and is_green and was_quiet:
        pattern = PAT_IGNITION
        side = "bull"
    elif eff_rvol >= 2.5 and chg <= -3.0 and (
        close_pos <= 0.35
        or (c is not None and vwap is not None and c < vwap)
        or (c is not None and sma20 is not None and c < sma20)
    ):
        pattern = PAT_DISTRIBUTION
        side = "bear"
    else:
        if chg >= 2.0:
            pattern = PAT_SURGE_BULL
            side = "bull"
        elif chg <= -2.0:
            pattern = PAT_SURGE_BEAR
            side = "bear"
        else:
            pattern = PAT_SURGE_CHURN
            side = "bear"

    if eff_rvol >= 5.0:
        badges.append("🔥 極端爆量")
    if c is not None and high_52w and c >= high_52w * 0.99:
        badges.append("52W新高")
    elif c is not None and low_52w and c <= low_52w * 1.01:
        badges.append("52W新低")

    if c is not None and vwap:
        if c >= vwap and side == "bull":
            badges.append("站上VWAP")
        elif c < vwap and side == "bear":
            badges.append("失守VWAP")

    if item.get("earnings_badge"):
        badges.append(item["earnings_badge"])
    if streak_days >= 2:
        badges.append(f"連{streak_days}日")

    item["upper_wick_pct"] = round(upper_wick * 100.0, 1)
    item["lower_wick_pct"] = round(lower_wick * 100.0, 1)
    item["body_pct"] = round(body_ratio * 100.0, 1)
    item["close_pos_pct"] = round(close_pos * 100.0, 1)
    item["pattern"] = pattern
    item["side"] = side
    item["badges"] = badges
    item["anomaly_score"] = round(eff_rvol * 10.0 + abs(chg) * 1.5, 2)
    return item

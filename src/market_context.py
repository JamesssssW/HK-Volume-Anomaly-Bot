"""HK market-wide (2800.HK / 3033.HK / 2828.HK) and individual same-time-of-day volume comparison (lunch-break aware)."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import pandas as pd
import requests
import yfinance as yf

from src.hk_calendar import HKT_TZ, ScanMode
from src.scanner import TV_HEADERS, TV_HK_SCAN_URL

logger = logging.getLogger(__name__)

# Liquid HKEX index ETFs with reliable intraday volume on both yfinance 15m and TradingView
HK_MARKET_BENCHMARKS: tuple[tuple[str, str, str], ...] = (
    ("2800.HK", "盈富基金", "HKEX:2800"),
    ("3033.HK", "恒生科技", "HKEX:3033"),
    ("2828.HK", "恒生國企", "HKEX:2828"),
)


def resolve_hk_slot_window(elapsed_minutes: int, total_minutes: int, mode: ScanMode) -> tuple[int, str]:
    """Return (elapsed_trading_minutes_window, display_label) for HKEX same-time-of-day comparison."""
    if mode == "close" or elapsed_minutes >= total_minutes:
        return total_minutes, "全日"
    if elapsed_minutes <= 20:
        return 15, "頭15m"
    if elapsed_minutes <= 35:
        return 30, "頭30m"
    if 155 <= elapsed_minutes <= 170:
        return 165, "午後頭15m"
    snapped = max(15, (elapsed_minutes // 15) * 15)
    return snapped, f"首{snapped}m"


def _bar_trading_minute(hour: int, minute: int) -> int | None:
    """Map an HKT bar timestamp to continuous HKEX trading minute [0..329], or None if outside hours/lunch."""
    cur = hour * 60 + minute
    am_open = 9 * 60 + 30
    am_close = 12 * 60
    pm_open = 13 * 60
    pm_close = 16 * 60
    if am_open <= cur < am_close:
        return cur - am_open
    if pm_open <= cur < pm_close:
        return 150 + (cur - pm_open)
    return None


def compute_hk_same_slot_ratios_from_df(
    df: pd.DataFrame | None,
    window_minutes: int,
) -> dict[str, Any]:
    """Compute today's cumulative HKEX volume in [0, window_minutes) trading mins vs yesterday & 5-day avg.

    Automatically excludes the 12:00-13:00 HKT lunch break.
    """
    empty: dict[str, Any] = {
        "slot_vol": None,
        "yday_slot_vol": None,
        "avg_5d_slot_vol": None,
        "vs_yday_slot": None,
        "vs_5d_slot": None,
        "latest_close": None,
        "change_pct": None,
    }
    if df is None or df.empty or "Volume" not in df.columns:
        return empty

    work = df.copy()
    if work.index.tz is None:
        work.index = work.index.tz_localize(HKT_TZ)
    else:
        work.index = work.index.tz_convert(HKT_TZ)

    trading_mins = [
        _bar_trading_minute(ts.hour, ts.minute)
        for ts in work.index
    ]
    work["_t_min"] = trading_mins
    regular_all = work[work["_t_min"].notna()]
    if regular_all.empty:
        return empty

    cutoff = max(15, window_minutes)
    slot_df = regular_all[regular_all["_t_min"] < cutoff]
    if slot_df.empty:
        return empty

    daily_slot_vol = slot_df.groupby(slot_df.index.date)["Volume"].sum().sort_index()
    daily_slot_vol = daily_slot_vol[daily_slot_vol > 0]
    if daily_slot_vol.empty:
        return empty

    today_date = daily_slot_vol.index[-1]
    today_vol = float(daily_slot_vol.iloc[-1])

    prior = daily_slot_vol.iloc[:-1]
    yday_vol = float(prior.iloc[-1]) if len(prior) >= 1 else None
    avg_5d_vol = float(prior.tail(5).mean()) if len(prior) >= 1 else None

    vs_yday = round(today_vol / yday_vol, 2) if yday_vol and yday_vol > 0 else None
    vs_5d = round(today_vol / avg_5d_vol, 2) if avg_5d_vol and avg_5d_vol > 0 else None

    daily_close = regular_all.groupby(regular_all.index.date)["Close"].last().sort_index()
    latest_close = round(float(daily_close.loc[today_date]), 2) if today_date in daily_close.index else None
    prev_closes = daily_close[daily_close.index < today_date]
    change_pct: float | None = None
    if latest_close is not None and len(prev_closes) >= 1:
        prev_c = float(prev_closes.iloc[-1])
        if prev_c > 0:
            change_pct = round(((latest_close - prev_c) / prev_c) * 100.0, 2)

    return {
        "slot_vol": int(today_vol),
        "yday_slot_vol": int(yday_vol) if yday_vol is not None else None,
        "avg_5d_slot_vol": int(avg_5d_vol) if avg_5d_vol is not None else None,
        "vs_yday_slot": vs_yday,
        "vs_5d_slot": vs_5d,
        "latest_close": latest_close,
        "change_pct": change_pct,
    }


def _fetch_tv_hk_benchmarks() -> dict[str, dict[str, Any]]:
    payload = {
        "symbols": {"tickers": [tv_sym for _, _, tv_sym in HK_MARKET_BENCHMARKS], "query": {"types": []}},
        "columns": ["name", "close", "change", "volume", "average_volume_10d_calc", "relative_volume_10d_calc"],
    }
    try:
        resp = requests.post(TV_HK_SCAN_URL, headers=TV_HEADERS, json=payload, timeout=15)
        resp.raise_for_status()
        out: dict[str, dict[str, Any]] = {}
        name_map = {tk: zh for tk, zh, _ in HK_MARKET_BENCHMARKS}
        for row in resp.json().get("data", []) or []:
            vals = row.get("d", [])
            if len(vals) < 6 or not vals[0]:
                continue
            code_digits = str(vals[0]).strip()
            tk = f"{int(code_digits):04d}.HK" if code_digits.isdigit() else f"{code_digits}.HK"
            out[tk] = {
                "ticker": tk,
                "name_zh": name_map.get(tk, tk),
                "latest_close": round(float(vals[1]), 2) if vals[1] is not None else None,
                "change_pct": round(float(vals[2]), 2) if vals[2] is not None else None,
                "tv_rvol": round(float(vals[5]), 2) if vals[5] is not None else None,
            }
        return out
    except Exception as exc:
        logger.debug("TradingView HK benchmark fetch failed: %s", exc)
        return {}


def _fetch_single_benchmark_15m(ticker: str, name_zh: str, window_minutes: int) -> tuple[str, dict[str, Any]]:
    try:
        df = yf.Ticker(ticker).history(period="7d", interval="15m", auto_adjust=False)
        metrics = compute_hk_same_slot_ratios_from_df(df, window_minutes)
        metrics["ticker"] = ticker
        metrics["name_zh"] = name_zh
        return ticker, metrics
    except Exception as exc:
        logger.debug("yfinance 15m HK benchmark fetch failed for %s: %s", ticker, exc)
        return ticker, {"ticker": ticker, "name_zh": name_zh}


def classify_hk_market_regime(benchmarks: dict[str, dict[str, Any]]) -> str:
    """Classify overall HK market volume-price regime from 2800.HK (HSI) & 3033.HK (HSTECH)."""
    core = [benchmarks.get("2800.HK"), benchmarks.get("3033.HK")]
    core = [b for b in core if b]
    if not core:
        return "⚪ 港股大市量能參考"

    vol_ratios = [
        b.get("vs_5d_slot") or b.get("vs_yday_slot") or b.get("tv_rvol")
        for b in core
    ]
    vol_ratios = [float(v) for v in vol_ratios if v is not None]
    chgs = [float(b["change_pct"]) for b in core if b.get("change_pct") is not None]

    avg_vol = sum(vol_ratios) / len(vol_ratios) if vol_ratios else 1.0
    avg_chg = sum(chgs) / len(chgs) if chgs else 0.0

    if avg_vol >= 1.20:
        if avg_chg >= 0.30:
            return "🟢 港股放量進攻"
        if avg_chg <= -0.30:
            return "🔴 港股放量承壓"
        return "🟠 港股放量分歧"
    if avg_vol <= 0.85:
        return "🟡 港股縮量震盪"
    return "⚪ 港股量能平穩"


def fetch_hk_market_context(
    elapsed_minutes: int,
    total_minutes: int,
    *,
    mode: ScanMode,
) -> dict[str, Any]:
    """Fetch 2800.HK / 3033.HK / 2828.HK same-time-of-day volume comparison with TV fallback."""
    window_minutes, slot_label = resolve_hk_slot_window(elapsed_minutes, total_minutes, mode)
    tv_snap = _fetch_tv_hk_benchmarks()
    benchmarks: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = [
            pool.submit(_fetch_single_benchmark_15m, tk, name_zh, window_minutes)
            for tk, name_zh, _ in HK_MARKET_BENCHMARKS
        ]
        for fut in as_completed(futs):
            tk, yf_data = fut.result()
            merged = dict(tv_snap.get(tk, {"ticker": tk}))
            for k, v in yf_data.items():
                if v is not None:
                    merged[k] = v
            benchmarks[tk] = merged

    ordered = [benchmarks[tk] for tk, _, _ in HK_MARKET_BENCHMARKS if tk in benchmarks]
    hsi = benchmarks.get("2800.HK", {})
    hsi_ratio = hsi.get("vs_5d_slot") or hsi.get("vs_yday_slot") or hsi.get("tv_rvol")

    return {
        "slot_label": slot_label,
        "window_minutes": window_minutes,
        "regime": classify_hk_market_regime(benchmarks),
        "benchmarks": ordered,
        "hsi_ratio": float(hsi_ratio) if hsi_ratio is not None else None,
    }

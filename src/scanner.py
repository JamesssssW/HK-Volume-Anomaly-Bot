"""TradingView Hong Kong (HKEX) Scanner API client for intraday and close volume anomaly scans."""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

import requests

from src.config import HKScannerConfig
from src.hk_calendar import ScanMode
from src.rvol_curve import calc_projected_rvol, calc_projected_turnover, expected_cum_fraction

logger = logging.getLogger(__name__)

TV_HK_SCAN_URL = "https://scanner.tradingview.com/hongkong/scan"
TV_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}

SECTOR_ZH_MAP: dict[str, str] = {
    "Electronic Technology": "半導體/硬體",
    "Technology Services": "科網軟件",
    "Finance": "金融",
    "Health Technology": "生技醫藥",
    "Health Services": "醫療服務",
    "Consumer Services": "消費服務",
    "Consumer Non-Durables": "必需消費",
    "Consumer Durables": "消費製造",
    "Retail Trade": "零售",
    "Energy Minerals": "能源",
    "Producer Manufacturing": "工業製造",
    "Industrial Services": "工業服務",
    "Transportation": "航運物流",
    "Utilities": "公用事業",
    "Communications": "電訊",
    "Non-Energy Minerals": "礦業金屬",
    "Process Industries": "化工材料",
    "Commercial Services": "商業服務",
    "Distribution Services": "分銷貿易",
}

TV_HK_COLUMNS: list[str] = [
    "name",                         # 0 (raw HKEX numeric code, e.g. "700")
    "description",                  # 1 (Traditional Chinese name with lang=zh_TW)
    "exchange",                     # 2
    "close",                        # 3
    "open",                         # 4
    "high",                         # 5
    "low",                          # 6
    "change",                       # 7
    "volume",                       # 8
    "average_volume_10d_calc",      # 9
    "average_volume_30d_calc",      # 10
    "relative_volume_10d_calc",     # 11
    "relative_volume_intraday|5",   # 12
    "Value.Traded",                 # 13
    "market_cap_basic",             # 14
    "sector",                       # 15
    "industry",                     # 16
    "SMA20",                        # 17
    "SMA50",                        # 18
    "SMA200",                       # 19
    "EMA20",                        # 20
    "High.1M",                      # 21
    "High.3M",                      # 22
    "Low.1M",                       # 23
    "price_52_week_high",           # 24
    "price_52_week_low",            # 25
    "RSI",                          # 26
    "ATR",                          # 27
    "VWAP",                         # 28
    "gap",                          # 29
    "earnings_release_next_date",   # 30
    "earnings_release_date",        # 31
]


def fmt_hk_code(raw_code: str) -> str:
    """Format raw HKEX code (e.g. '700' or '00700.HK') into yfinance-compatible 4-digit '0700.HK'."""
    code = str(raw_code).strip().upper().replace(".HK", "")
    if code.isdigit():
        return f"{int(code):04d}.HK"
    return f"{code}.HK"


def _f(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _i(val: Any) -> int:
    if val is None:
        return 0
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return 0


def _sector_to_zh(sector: str, industry: str) -> str:
    ind_low = (industry or "").lower()
    if "semiconductor" in ind_low:
        return "半導體"
    if "bank" in ind_low:
        return "銀行"
    if "insurance" in ind_low:
        return "保險"
    if "real estate" in ind_low:
        return "地產"
    if "motor" in ind_low or "auto" in ind_low:
        return "汽車"
    if "biotech" in ind_low or "pharma" in ind_low:
        return "生技醫藥"
    if "casino" in ind_low or "gaming" in ind_low:
        return "濠賭"
    if "internet" in ind_low or "software" in ind_low:
        return "科網軟件"
    if "gold" in ind_low or "metal" in ind_low or "mining" in ind_low:
        return "礦業金屬"
    if "oil" in ind_low or "gas" in ind_low or "coal" in ind_low:
        return "能源"
    return SECTOR_ZH_MAP.get(sector, sector or "港股")


def _parse_earnings_badge(
    next_ts: float | None,
    last_ts: float | None,
    ref_date: date,
) -> tuple[str | None, int | None]:
    candidates: list[int] = []
    for ts in (next_ts, last_ts):
        if ts is None:
            continue
        try:
            d = datetime.fromtimestamp(float(ts), tz=timezone.utc).date()
            diff = (d - ref_date).days
            if -2 <= diff <= 7:
                candidates.append(diff)
        except (OverflowError, OSError, ValueError):
            continue

    if not candidates:
        return None, None

    diff = min(candidates, key=lambda x: (abs(x), x < 0))
    if diff == 0:
        return "業績當日", 0
    if diff == -1:
        return "剛公佈業績", -1
    if diff == -2:
        return "業績後2日", -2
    if 1 <= diff <= 5:
        return f"業績倒數{diff}日", diff
    return None, diff


def _post_tv_hk_scan(payload: dict[str, Any], timeout: int = 25) -> list[dict[str, Any]]:
    resp = requests.post(TV_HK_SCAN_URL, headers=TV_HEADERS, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return data.get("data", []) or []


def _parse_row(
    vals: list[Any],
    *,
    mode: ScanMode,
    elapsed_minutes: int,
    total_minutes: int,
    ref_date: date,
) -> dict[str, Any] | None:
    if len(vals) < len(TV_HK_COLUMNS):
        return None

    raw_code = str(vals[0] or "").strip()
    if not raw_code:
        return None
    hk_code = fmt_hk_code(raw_code)
    name_zh = str(vals[1] or hk_code).replace("\u3000", " ").strip()

    close_p = _f(vals[3])
    open_p = _f(vals[4])
    high_p = _f(vals[5])
    low_p = _f(vals[6])
    change_pct = _f(vals[7])
    volume = _i(vals[8])
    avg_vol_10d = _i(vals[9])
    avg_vol_30d = _i(vals[10])
    cum_rvol_10d = round(volume / avg_vol_10d, 2) if avg_vol_10d > 0 else 0.0
    raw_rvol_10d = _f(vals[11]) or cum_rvol_10d
    tv_intraday_rvol = _f(vals[12])
    turnover = _f(vals[13])
    if turnover is None and close_p is not None:
        turnover = close_p * volume
    turnover = turnover or 0.0
    mcap = _f(vals[14]) or 0.0
    sector = str(vals[15] or "")
    industry = str(vals[16] or "")

    if mode == "intraday":
        proj_rvol = calc_projected_rvol(volume, avg_vol_10d, elapsed_minutes, total_minutes)
        proj_turnover = calc_projected_turnover(turnover, elapsed_minutes, total_minutes)
        eff_rvol = round(max(proj_rvol, raw_rvol_10d), 2)
    else:
        proj_rvol = round(raw_rvol_10d, 2)
        proj_turnover = turnover
        eff_rvol = round(raw_rvol_10d, 2)

    earnings_badge, earnings_days = _parse_earnings_badge(_f(vals[30]), _f(vals[31]), ref_date)

    return {
        "ticker": hk_code,
        "raw_code": raw_code,
        "name": name_zh,
        "exchange": str(vals[2] or "HKEX"),
        "close": round(close_p, 2) if close_p is not None else None,
        "open": round(open_p, 2) if open_p is not None else None,
        "high": round(high_p, 2) if high_p is not None else None,
        "low": round(low_p, 2) if low_p is not None else None,
        "change_pct": round(change_pct, 2) if change_pct is not None else 0.0,
        "volume": volume,
        "avg_vol_10d": avg_vol_10d,
        "avg_vol_30d": avg_vol_30d,
        "cum_rvol_10d": cum_rvol_10d,
        "raw_rvol_10d": round(raw_rvol_10d, 2),
        "tv_intraday_rvol": round(tv_intraday_rvol, 2) if tv_intraday_rvol is not None else None,
        "proj_rvol": proj_rvol,
        "eff_rvol": eff_rvol,
        "turnover_hkd": turnover,
        "proj_turnover_hkd": proj_turnover,
        "market_cap_hkd": mcap,
        "sector": sector,
        "industry": industry,
        "sector_zh": _sector_to_zh(sector, industry),
        "sma20": _f(vals[17]),
        "sma50": _f(vals[18]),
        "sma200": _f(vals[19]),
        "ema20": _f(vals[20]),
        "high_1m": _f(vals[21]),
        "high_3m": _f(vals[22]),
        "low_1m": _f(vals[23]),
        "high_52w": _f(vals[24]),
        "low_52w": _f(vals[25]),
        "rsi": round(_f(vals[26]), 1) if _f(vals[26]) is not None else None,
        "atr": _f(vals[27]),
        "vwap": _f(vals[28]),
        "gap_pct": round(_f(vals[29]), 2) if _f(vals[29]) is not None else None,
        "earnings_badge": earnings_badge,
        "earnings_days": earnings_days,
    }


def scan_hk_volume_anomalies(
    cfg: HKScannerConfig,
    *,
    mode: ScanMode,
    elapsed_minutes: int,
    total_minutes: int,
    ref_date: date,
) -> list[dict[str, Any]]:
    """Query TradingView HKEX Scanner and apply HKD liquidity & volume filters."""
    filters: list[dict[str, Any]] = [
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
        {"left": "exchange", "operation": "equal", "right": "HKEX"},
        {"left": "market_cap_basic", "operation": "egreater", "right": cfg.min_market_cap_hkd},
        {"left": "close", "operation": "egreater", "right": cfg.min_price_hkd},
        {"left": "average_volume_10d_calc", "operation": "egreater", "right": cfg.min_avg_vol_10d},
    ]

    if mode == "intraday":
        frac = max(expected_cum_fraction(elapsed_minutes, total_minutes), 0.08)
        server_min_raw_rvol = round(max(0.12, frac * (cfg.min_rvol * 0.85)), 3)
        server_min_turnover = max(3_000_000.0, cfg.min_turnover_hkd * frac * 0.7)
        filters.extend(
            [
                {"left": "relative_volume_10d_calc", "operation": "egreater", "right": server_min_raw_rvol},
                {"left": "Value.Traded", "operation": "egreater", "right": server_min_turnover},
            ]
        )
    else:
        filters.extend(
            [
                {"left": "relative_volume_10d_calc", "operation": "egreater", "right": cfg.min_rvol},
                {"left": "Value.Traded", "operation": "egreater", "right": cfg.min_turnover_hkd},
            ]
        )

    payload = {
        "filter": filters,
        "options": {"lang": "zh_TW"},
        "markets": ["hongkong"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "columns": TV_HK_COLUMNS,
        "sort": {"sortBy": "relative_volume_10d_calc", "sortOrder": "desc"},
        "range": [0, cfg.tv_fetch_limit],
    }

    raw_rows = _post_tv_hk_scan(payload)
    logger.info("TradingView HKEX [%s] returned %d raw rows", mode, len(raw_rows))

    candidates: list[dict[str, Any]] = []
    min_eff_rvol = (
        cfg.early_open_min_rvol
        if mode == "intraday" and elapsed_minutes <= 20
        else cfg.min_rvol
    )

    for row in raw_rows:
        item = _parse_row(
            row.get("d", []),
            mode=mode,
            elapsed_minutes=elapsed_minutes,
            total_minutes=total_minutes,
            ref_date=ref_date,
        )
        if not item:
            continue

        if item["eff_rvol"] < min_eff_rvol:
            continue
        if mode == "intraday":
            if (
                item["turnover_hkd"] < cfg.min_turnover_hkd
                and item["proj_turnover_hkd"] < cfg.min_turnover_hkd
            ):
                continue
        else:
            if item["turnover_hkd"] < cfg.min_turnover_hkd:
                continue

        abs_chg = abs(item["change_pct"])
        if abs_chg < cfg.min_abs_change_pct and item["eff_rvol"] < cfg.extreme_rvol_bypass_change:
            continue
        candidates.append(item)

    candidates.sort(key=lambda x: (x["eff_rvol"], abs(x["change_pct"])), reverse=True)
    logger.info("TradingView HKEX [%s] passed local filters: %d candidates", mode, len(candidates))
    return candidates

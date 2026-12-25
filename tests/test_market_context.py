"""Unit tests for HK market context (2800/3033/2828), lunch-break filtering, and Futu 5-digit links."""

from datetime import datetime

import pandas as pd
import pytest

from src.config import HKScannerConfig
from src.formatter import build_intraday_embeds, format_hk_futu_link
from src.hk_calendar import HKT_TZ, resolve_hk_session
from src.market_context import (
    classify_hk_market_regime,
    compute_hk_same_slot_ratios_from_df,
    resolve_hk_slot_window,
)


def _build_hk_15m_df(daily_bars: dict[str, list[tuple[str, float, int]]]) -> pd.DataFrame:
    rows, idx = [], []
    for day_str, bars in daily_bars.items():
        for hhmm, close_p, vol in bars:
            idx.append(pd.Timestamp(f"{day_str} {hhmm}:00", tz=HKT_TZ))
            rows.append({"Open": close_p, "High": close_p, "Low": close_p, "Close": close_p, "Volume": vol})
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx))


def test_hk_slot_window_labels():
    assert resolve_hk_slot_window(15, 330, "intraday") == (15, "頭15m")
    assert resolve_hk_slot_window(30, 330, "intraday") == (30, "頭30m")
    assert resolve_hk_slot_window(165, 330, "intraday") == (165, "午後頭15m")
    assert resolve_hk_slot_window(330, 330, "close") == (330, "全日")


def test_hk_same_slot_ignores_lunch_bars():
    df = _build_hk_15m_df(
        {
            "2026-12-22": [("09:30", 20.0, 1000), ("12:15", 20.0, 99999), ("13:00", 20.2, 500)],
            "2026-12-23": [("09:30", 20.5, 1000), ("12:30", 20.5, 99999), ("13:00", 20.6, 500)],
            "2026-12-24": [("09:30", 21.0, 2400), ("13:00", 21.2, 600)],
        }
    )
    r15 = compute_hk_same_slot_ratios_from_df(df, window_minutes=15)
    assert r15["slot_vol"] == 2400
    assert r15["vs_yday_slot"] == pytest.approx(2.4, abs=0.01)

    r_pm = compute_hk_same_slot_ratios_from_df(df, window_minutes=165)
    assert r_pm["slot_vol"] == 3000
    assert r_pm["vs_yday_slot"] == pytest.approx(2.0, abs=0.01)


def test_hk_regime_and_futu_links():
    assert format_hk_futu_link("0700.HK", "騰訊控股") == "[**0700.HK 騰訊控股**](https://www.futunn.com/hk/stock/00700-HK)"
    assert "放量進攻" in classify_hk_market_regime(
        {"2800.HK": {"vs_5d_slot": 1.4, "change_pct": 0.8}, "3033.HK": {"vs_5d_slot": 1.6, "change_pct": 1.5}}
    )

    session = resolve_hk_session("intraday", now=datetime(2026, 12, 23, 9, 45, tzinfo=HKT_TZ))
    mc = {
        "slot_label": "頭15m",
        "regime": "🟢 港股放量進攻",
        "benchmarks": [{"ticker": "2800.HK", "name_zh": "盈富基金", "change_pct": 0.8, "vs_yday_slot": 1.4, "vs_5d_slot": 1.3}],
    }
    alerts = [
        {
            "ticker": "0700.HK",
            "name": "騰訊控股",
            "pattern": "🚀 放量突破",
            "alert_reason": "🆕 新觸發",
            "side": "bull",
            "badges": ["52W新高"],
            "close": 420.0,
            "change_pct": 4.2,
            "eff_rvol": 3.8,
            "cum_rvol_10d": 0.45,
            "turnover_hkd": 4_500_000_000,
            "market_cap_hkd": 3_900_000_000_000,
            "sector_zh": "科網軟件",
            "slot_label": "頭15m",
            "vs_yday_slot": 3.5,
            "vs_5d_slot": 3.1,
        }
    ]
    embeds = build_intraday_embeds(alerts, session, HKScannerConfig(), market_context=mc)
    assert "開市頭 15 分鐘" in embeds[0]["title"]
    desc = embeds[0]["description"]
    assert desc.index("港股大市同時段量能比較") < desc.index("0700.HK")
    assert "https://www.futunn.com/hk/stock/02800-HK" in desc
    assert "https://www.futunn.com/hk/stock/00700-HK" in desc

"""Unit tests for HK Discord embed formatting (separate green bull & red bear cards)."""

from datetime import datetime

from src.config import HKScannerConfig
from src.formatter import (
    COLOR_CLOSE_BEAR,
    COLOR_CLOSE_BULL,
    COLOR_INTRADAY_BEAR,
    COLOR_INTRADAY_BULL,
    build_close_embeds,
    build_intraday_embeds,
)
from src.hk_calendar import HKT_TZ, resolve_hk_session


def _sample_bull() -> dict:
    return {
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


def _sample_bear() -> dict:
    return {
        "ticker": "9988.HK",
        "name": "阿里巴巴-W",
        "pattern": "💥 爆量陰跌／派發",
        "alert_reason": "🆕 新觸發",
        "side": "bear",
        "badges": [],
        "close": 95.5,
        "change_pct": -3.6,
        "eff_rvol": 3.2,
        "cum_rvol_10d": 0.40,
        "turnover_hkd": 3_200_000_000,
        "market_cap_hkd": 1_800_000_000_000,
        "sector_zh": "科網軟件",
        "slot_label": "頭15m",
        "vs_yday_slot": 2.9,
        "vs_5d_slot": 2.7,
    }


def _sample_market_context() -> dict:
    return {
        "slot_label": "頭15m",
        "regime": "🟢 港股放量進攻",
        "benchmarks": [
            {
                "ticker": "2800.HK",
                "name_zh": "盈富基金",
                "change_pct": 0.8,
                "vs_yday_slot": 1.4,
                "vs_5d_slot": 1.3,
            }
        ],
    }


def test_intraday_splits_bull_green_and_bear_red():
    session = resolve_hk_session("intraday", now=datetime(2026, 12, 23, 9, 45, tzinfo=HKT_TZ))
    embeds = build_intraday_embeds(
        [_sample_bull(), _sample_bear()],
        session,
        HKScannerConfig(),
        market_context=_sample_market_context(),
    )
    assert len(embeds) == 2

    bull_card, bear_card = embeds
    assert bull_card["color"] == COLOR_INTRADAY_BULL == 0x10B981
    assert "開市頭 15 分鐘" in bull_card["title"]
    assert "多頭異動" in bull_card["title"]
    assert "港股大市同時段量能比較" in bull_card["description"]
    assert "0700.HK" in bull_card["description"]
    assert "9988.HK" not in bull_card["description"]

    assert bear_card["color"] == COLOR_INTRADAY_BEAR == 0xEF4444
    assert "派發反轉警戒" in bear_card["title"]
    assert "港股派發與反轉警戒" in bear_card["description"]
    assert "9988.HK" in bear_card["description"]
    assert "0700.HK" not in bear_card["description"]
    assert "港股大市同時段量能比較" not in bear_card["description"]


def test_intraday_bull_only_single_green_card():
    session = resolve_hk_session("intraday", now=datetime(2026, 12, 23, 10, 30, tzinfo=HKT_TZ))
    embeds = build_intraday_embeds(
        [_sample_bull()],
        session,
        HKScannerConfig(),
        market_context=_sample_market_context(),
    )
    assert len(embeds) == 1
    assert embeds[0]["color"] == COLOR_INTRADAY_BULL
    assert "0700.HK" in embeds[0]["description"]
    assert "港股大市同時段量能比較" in embeds[0]["description"]


def test_intraday_bear_only_single_red_card_with_header():
    session = resolve_hk_session("intraday", now=datetime(2026, 12, 23, 10, 30, tzinfo=HKT_TZ))
    embeds = build_intraday_embeds(
        [_sample_bear()],
        session,
        HKScannerConfig(),
        market_context=_sample_market_context(),
    )
    assert len(embeds) == 1
    assert embeds[0]["color"] == COLOR_INTRADAY_BEAR
    assert "派發反轉警戒" in embeds[0]["title"]
    assert "港股大市同時段量能比較" in embeds[0]["description"]
    assert "9988.HK" in embeds[0]["description"]


def test_close_embeds_remain_green_and_red():
    session = resolve_hk_session("close", now=datetime(2026, 12, 23, 16, 15, tzinfo=HKT_TZ))
    embeds = build_close_embeds(
        [_sample_bull(), _sample_bear()],
        session,
        HKScannerConfig(),
        market_context=_sample_market_context(),
    )
    assert len(embeds) == 2
    assert embeds[0]["color"] == COLOR_CLOSE_BULL == 0x10B981
    assert embeds[1]["color"] == COLOR_CLOSE_BEAR == 0xEF4444

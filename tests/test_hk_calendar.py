"""Unit tests for HKEX trading calendar, half-days, and lunch-break elapsed minutes."""

from datetime import date, datetime

from src.hk_calendar import (
    HKT_TZ,
    calc_hk_elapsed_minutes,
    hk_session_total_minutes,
    is_hkex_half_day,
    is_hkex_trading_day,
    resolve_hk_session,
)


def test_hkex_holidays_and_half_days_2026():
    assert not is_hkex_trading_day(date(2026, 1, 1))
    assert not is_hkex_trading_day(date(2026, 2, 17))   # CNY
    assert not is_hkex_trading_day(date(2026, 12, 25))  # Christmas
    assert is_hkex_half_day(date(2026, 12, 24))         # Christmas Eve
    assert hk_session_total_minutes(date(2026, 12, 24)) == 150
    assert is_hkex_trading_day(date(2026, 12, 23))
    assert hk_session_total_minutes(date(2026, 12, 23)) == 330


def test_lunch_break_pauses_elapsed_minutes():
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 23, 9, 45, tzinfo=HKT_TZ)) == 15
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 23, 12, 0, tzinfo=HKT_TZ)) == 150
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 23, 12, 35, tzinfo=HKT_TZ)) == 150
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 23, 13, 15, tzinfo=HKT_TZ)) == 165
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 23, 16, 0, tzinfo=HKT_TZ)) == 330
    assert calc_hk_elapsed_minutes(datetime(2026, 12, 24, 14, 0, tzinfo=HKT_TZ), is_half_day=True) == 150


def test_resolve_hk_session_auto():
    s1 = resolve_hk_session("auto", now=datetime(2026, 12, 23, 10, 0, tzinfo=HKT_TZ))
    assert s1.mode == "intraday"
    assert s1.elapsed_minutes == 30

    s2 = resolve_hk_session("auto", now=datetime(2026, 12, 23, 16, 15, tzinfo=HKT_TZ))
    assert s2.mode == "close"
    assert s2.elapsed_minutes == 330

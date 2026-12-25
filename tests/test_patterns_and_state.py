"""Unit tests for HKEX volume-price pattern classification and state manager."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.patterns import PAT_BREAKOUT, PAT_CLIMAX_TOP, PAT_DISTRIBUTION, PAT_IGNITION, classify_pattern
from src.state_manager import append_close_log_csv, calc_streak_days, filter_intraday_alerts, load_state, save_state


def test_patterns_and_badges():
    bo = classify_pattern(
        {
            "ticker": "0981.HK",
            "open": 30.0,
            "high": 33.0,
            "low": 29.8,
            "close": 32.8,
            "change_pct": 8.0,
            "eff_rvol": 5.2,
            "high_1m": 32.0,
            "high_52w": 32.5,
            "vwap": 31.5,
            "earnings_badge": "剛公佈業績",
        },
        streak_days=2,
    )
    assert bo["pattern"] == PAT_BREAKOUT
    assert "🔥 極端爆量" in bo["badges"]
    assert "52W新高" in bo["badges"]
    assert "剛公佈業績" in bo["badges"]
    assert "連2日" in bo["badges"]

    ig = classify_pattern(
        {
            "ticker": "1810.HK",
            "open": 25.0,
            "high": 26.5,
            "low": 24.9,
            "close": 26.2,
            "change_pct": 4.8,
            "eff_rvol": 3.0,
            "high_1m": 30.0,
            "quiet_vol_ratio": 0.75,
        }
    )
    assert ig["pattern"] == PAT_IGNITION

    dist = classify_pattern(
        {
            "ticker": "9988.HK",
            "open": 90.0,
            "high": 90.5,
            "low": 84.0,
            "close": 84.5,
            "change_pct": -6.0,
            "eff_rvol": 3.5,
            "vwap": 87.0,
        }
    )
    assert dist["pattern"] == PAT_DISTRIBUTION
    assert dist["side"] == "bear"


def test_state_dedup_escalation_and_csv(tmp_path: Path):
    p = tmp_path / "state.json"
    st = load_state(p, "2026-12-23")
    t0 = datetime(2026, 12, 23, 1, 45, tzinfo=timezone.utc)

    r1 = filter_intraday_alerts([{"ticker": "0700.HK", "eff_rvol": 3.0, "pattern": PAT_BREAKOUT}], st, now_utc=t0)
    assert len(r1) == 1
    r2 = filter_intraday_alerts(
        [{"ticker": "0700.HK", "eff_rvol": 3.3, "pattern": PAT_BREAKOUT}],
        st,
        now_utc=t0 + timedelta(minutes=30),
    )
    assert r2 == []
    r3 = filter_intraday_alerts(
        [{"ticker": "0700.HK", "eff_rvol": 4.2, "pattern": PAT_CLIMAX_TOP}],
        st,
        now_utc=t0 + timedelta(minutes=60),
    )
    assert len(r3) == 1
    save_state(p, st)
    assert load_state(p, "2026-12-24")["intraday_alerts"] == {}

    assert calc_streak_days({"2026-12-22": ["0700.HK"], "2026-12-23": ["0700.HK"]}, "0700.HK", "2026-12-24") == 3

    csv_p = tmp_path / "volume_log.csv"
    items = [{"ticker": "0700.HK", "name": "騰訊控股", "close": 420.0, "change_pct": 4.0, "volume": 100, "avg_vol_10d": 30, "eff_rvol": 3.3}]
    assert append_close_log_csv(csv_p, "2026-12-23", items) == 1
    assert append_close_log_csv(csv_p, "2026-12-23", items) == 1
    assert len(csv_p.read_text(encoding="utf-8").strip().splitlines()) == 2

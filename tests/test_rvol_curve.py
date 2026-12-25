"""Unit tests for HKEX 330-min U-shaped intraday volume curve."""

import pytest

from src.rvol_curve import calc_projected_rvol, expected_cum_fraction, rvol_tier


def test_hk_curve_monotonic_and_endpoints():
    assert expected_cum_fraction(0) == 0.0
    assert expected_cum_fraction(330) == 1.0
    prev = 0.0
    for m in range(5, 335, 5):
        v = expected_cum_fraction(m)
        assert v >= prev
        prev = v


def test_early_floor_and_half_day_scaling():
    assert calc_projected_rvol(240_000, 1_000_000, elapsed_minutes=5) == pytest.approx(3.0, abs=0.05)
    assert expected_cum_fraction(75, total_minutes=150) == pytest.approx(expected_cum_fraction(165, total_minutes=330), abs=1e-6)


def test_rvol_tiers():
    assert rvol_tier(2.4) == 0
    assert rvol_tier(2.5) == 1
    assert rvol_tier(4.0) == 2
    assert rvol_tier(6.0) == 3
    assert rvol_tier(10.0) == 4

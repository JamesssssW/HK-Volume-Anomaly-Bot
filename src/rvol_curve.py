"""HKEX 330-minute intraday cumulative volume curve (morning open, afternoon reopen, closing auction)."""

from __future__ import annotations

# Piecewise-linear cumulative volume share for a standard 330-min HKEX session
# (09:30-12:00 = 150m, 13:00-16:00 = 180m; 12:00-13:00 lunch break excluded).
HK_INTRADAY_VOL_CURVE: tuple[tuple[int, float], ...] = (
    (0, 0.000),    # 09:30 HKT
    (15, 0.115),   # 09:45 HKT (Morning open surge)
    (30, 0.195),   # 10:00 HKT
    (60, 0.300),   # 10:30 HKT
    (90, 0.385),   # 11:00 HKT
    (120, 0.460),  # 11:30 HKT
    (150, 0.530),  # 12:00 HKT (Morning close)
    (165, 0.595),  # 13:15 HKT (Afternoon reopen surge)
    (195, 0.670),  # 13:45 HKT
    (225, 0.740),  # 14:15 HKT
    (255, 0.810),  # 14:45 HKT
    (285, 0.875),  # 15:15 HKT
    (300, 0.910),  # 15:30 HKT
    (315, 0.950),  # 15:45 HKT
    (330, 1.000),  # 16:00 HKT (Closing auction)
)

MIN_EFFECTIVE_FRACTION = 0.08


def expected_cum_fraction(elapsed_minutes: int, total_minutes: int = 330) -> float:
    """Return expected cumulative fraction of full-day HKEX volume elapsed at `elapsed_minutes`."""
    if elapsed_minutes <= 0:
        return 0.0
    if total_minutes <= 0 or elapsed_minutes >= total_minutes:
        return 1.0

    scaled_min = (elapsed_minutes / total_minutes) * 330.0
    for idx in range(1, len(HK_INTRADAY_VOL_CURVE)):
        t0, f0 = HK_INTRADAY_VOL_CURVE[idx - 1]
        t1, f1 = HK_INTRADAY_VOL_CURVE[idx]
        if scaled_min <= t1:
            ratio = (scaled_min - t0) / (t1 - t0)
            return f0 + ratio * (f1 - f0)
    return 1.0


def calc_projected_rvol(
    cum_volume: float,
    avg_vol_10d: float,
    elapsed_minutes: int,
    total_minutes: int = 330,
) -> float:
    """Compute time-adjusted Projected RVOL for HKEX intraday scanning."""
    if cum_volume <= 0 or avg_vol_10d <= 0:
        return 0.0
    frac = max(expected_cum_fraction(elapsed_minutes, total_minutes), MIN_EFFECTIVE_FRACTION)
    projected_full_day = cum_volume / frac
    return round(projected_full_day / avg_vol_10d, 2)


def calc_projected_turnover(
    cum_turnover: float,
    elapsed_minutes: int,
    total_minutes: int = 330,
) -> float:
    """Estimate full-day HKD turnover from cumulative intraday turnover."""
    if cum_turnover <= 0:
        return 0.0
    frac = max(expected_cum_fraction(elapsed_minutes, total_minutes), MIN_EFFECTIVE_FRACTION)
    return cum_turnover / frac


def rvol_tier(eff_rvol: float) -> int:
    """Map effective RVOL to escalation tier (0=below threshold, 1..4)."""
    if eff_rvol >= 10.0:
        return 4
    if eff_rvol >= 6.0:
        return 3
    if eff_rvol >= 4.0:
        return 2
    if eff_rvol >= 2.5:
        return 1
    return 0

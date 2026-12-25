"""Configuration and environment variable loading for HK-Volume-Anomaly-Bot."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _collect_webhooks(var_names: tuple[str, ...]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for name in var_names:
        raw = os.environ.get(name, "").strip()
        if not raw:
            continue
        for token in re.split(r"[\s,;]+", raw):
            u = token.strip()
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
    return urls


@dataclass(frozen=True)
class HKScannerConfig:
    # HKEX liquidity & quality filters (HKD) — filters out penny/shell stocks
    min_market_cap_hkd: float = 3_000_000_000.0  # HK$30億
    min_price_hkd: float = 1.0                   # >= HK$1.00
    min_turnover_hkd: float = 30_000_000.0       # HK$3,000萬
    min_avg_vol_10d: int = 500_000
    min_rvol: float = 2.5
    early_open_min_rvol: float = 3.0             # First 20 mins of morning session
    min_abs_change_pct: float = 2.0
    extreme_rvol_bypass_change: float = 4.0      # Capture climax doji even if |chg| < 2%

    # Limits & enrichment
    tv_fetch_limit: int = 80
    enrich_top_n: int = 20
    intraday_max_alerts: int = 12
    close_max_per_side: int = 10

    # State & persistence paths
    state_path: Path = Path("state.json")
    history_path: Path = Path("history.json")
    log_csv_path: Path = Path("volume_log.csv")
    output_dir: Path = Path("output")
    history_retention_days: int = 30

    # Webhooks
    webhooks: list[str] = field(default_factory=list)
    error_webhooks: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "HKScannerConfig":
        root = base_dir or Path(".")
        webhooks = _collect_webhooks(
            (
                "HK_VOL_ANOMALY_DISCORD_WEBHOOK_1",
                "HK_VOL_ANOMALY_DISCORD_WEBHOOK_2",
                "HK_VOL_ANOMALY_DISCORD_WEBHOOK_URLS",
                "DISCORD_WEBHOOK_URL",
                "DISCORD_WEBHOOK_URL_2",
                "DISCORD_WEBHOOK_URLS",
            )
        )
        error_webhooks = _collect_webhooks(
            (
                "HK_VOL_ANOMALY_ERROR_WEBHOOK_URL",
                "DISCORD_ERROR_WEBHOOK_URL",
            )
        )
        return cls(
            min_market_cap_hkd=_env_float("MIN_MARKET_CAP_HKD", 3_000_000_000.0),
            min_price_hkd=_env_float("MIN_PRICE_HKD", 1.0),
            min_turnover_hkd=_env_float("MIN_TURNOVER_HKD", 30_000_000.0),
            min_avg_vol_10d=_env_int("MIN_AVG_VOL_10D", 500_000),
            min_rvol=_env_float("MIN_RVOL", 2.5),
            early_open_min_rvol=_env_float("EARLY_OPEN_MIN_RVOL", 3.0),
            min_abs_change_pct=_env_float("MIN_ABS_CHANGE_PCT", 2.0),
            extreme_rvol_bypass_change=_env_float("EXTREME_RVOL_BYPASS_CHANGE", 4.0),
            tv_fetch_limit=_env_int("TV_FETCH_LIMIT", 80),
            enrich_top_n=_env_int("ENRICH_TOP_N", 20),
            intraday_max_alerts=_env_int("INTRADAY_MAX_ALERTS", 12),
            close_max_per_side=_env_int("CLOSE_MAX_PER_SIDE", 10),
            state_path=root / "state.json",
            history_path=root / "history.json",
            log_csv_path=root / "volume_log.csv",
            output_dir=root / "output",
            webhooks=webhooks,
            error_webhooks=error_webhooks,
        )

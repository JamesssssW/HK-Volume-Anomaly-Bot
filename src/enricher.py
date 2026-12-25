"""Selective yfinance enrichment for top HKEX candidates (5-day contraction + same-slot 1D/5D ratios)."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import yfinance as yf

from src.market_context import compute_hk_same_slot_ratios_from_df

logger = logging.getLogger(__name__)


def _fetch_ticker_metrics(
    ticker: str,
    *,
    window_minutes: int | None = None,
    slot_label: str | None = None,
    hsi_ratio: float | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "quiet_vol_ratio": None,
        "range_compression": None,
        "slot_label": slot_label,
        "vs_yday_slot": None,
        "vs_5d_slot": None,
        "rel_to_hsi_slot": None,
    }
    tk_obj = yf.Ticker(ticker)

    try:
        hist = tk_obj.history(period="2mo", interval="1d", auto_adjust=False)
        if hist is not None and len(hist) >= 12:
            prior = hist.iloc[:-1]
            if len(prior) >= 10:
                vol_5d = float(prior["Volume"].tail(5).mean())
                vol_30d = float(prior["Volume"].tail(30).mean())
                if vol_30d > 0:
                    out["quiet_vol_ratio"] = round(vol_5d / vol_30d, 2)

                pct_range = (prior["High"] - prior["Low"]) / prior["Close"].replace(0, float("nan"))
                pct_range = pct_range.dropna()
                if len(pct_range) >= 10:
                    rng_5d = float(pct_range.tail(5).mean())
                    rng_20d = float(pct_range.tail(20).mean())
                    if rng_20d > 0:
                        out["range_compression"] = round(rng_5d / rng_20d, 2)
    except Exception as exc:
        logger.debug("yfinance daily enrichment failed for %s: %s", ticker, exc)

    if window_minutes is not None:
        try:
            df_15m = tk_obj.history(period="7d", interval="15m", auto_adjust=False)
            slot = compute_hk_same_slot_ratios_from_df(df_15m, window_minutes)
            out["vs_yday_slot"] = slot.get("vs_yday_slot")
            out["vs_5d_slot"] = slot.get("vs_5d_slot")
            base_ratio = out["vs_5d_slot"] or out["vs_yday_slot"]
            if base_ratio is not None and hsi_ratio and hsi_ratio > 0:
                out["rel_to_hsi_slot"] = round(base_ratio / hsi_ratio, 2)
        except Exception as exc:
            logger.debug("yfinance 15m slot enrichment failed for %s: %s", ticker, exc)

    return out


def enrich_candidates(
    candidates: list[dict[str, Any]],
    *,
    top_n: int = 20,
    max_workers: int = 6,
    window_minutes: int | None = None,
    slot_label: str | None = None,
    hsi_ratio: float | None = None,
) -> list[dict[str, Any]]:
    targets = candidates[:top_n]
    if not targets:
        return candidates

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(
                _fetch_ticker_metrics,
                c["ticker"],
                window_minutes=window_minutes,
                slot_label=slot_label,
                hsi_ratio=hsi_ratio,
            ): c
            for c in targets
        }
        for fut in as_completed(future_map):
            item = future_map[fut]
            try:
                metrics = fut.result()
            except Exception:
                metrics = {
                    "quiet_vol_ratio": None,
                    "range_compression": None,
                    "slot_label": slot_label,
                    "vs_yday_slot": None,
                    "vs_5d_slot": None,
                    "rel_to_hsi_slot": None,
                }
            item.update(metrics)

    for item in candidates[top_n:]:
        item.setdefault("quiet_vol_ratio", None)
        item.setdefault("range_compression", None)
        item.setdefault("slot_label", slot_label)
        item.setdefault("vs_yday_slot", None)
        item.setdefault("vs_5d_slot", None)
        item.setdefault("rel_to_hsi_slot", None)

    return candidates

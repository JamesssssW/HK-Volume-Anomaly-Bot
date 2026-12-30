"""CLI entrypoint for HK-Volume-Anomaly-Bot (intraday / close / auto)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from src.config import HKScannerConfig
from src.discord_client import DiscordClient
from src.enricher import enrich_candidates
from src.formatter import build_close_embeds, build_intraday_embeds
from src.hk_calendar import resolve_hk_session
from src.market_context import fetch_hk_market_context
from src.patterns import classify_pattern
from src.scanner import scan_hk_volume_anomalies
from src.state_manager import (
    append_close_log_csv,
    calc_streak_days,
    filter_intraday_alerts,
    load_history,
    load_state,
    save_history,
    save_state,
)

logger = logging.getLogger("hk_volume_anomaly")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HK Stock (HKEX) Volume Anomaly Scanner -> Discord")
    parser.add_argument(
        "--mode",
        choices=["auto", "intraday", "close"],
        default="auto",
        help="Scan mode (default: auto based on Asia/Hong_Kong time)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Save Discord Embed payloads to output/ without sending or mutating state",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass HKEX holiday skip and daily deduplication",
    )
    parser.add_argument(
        "--skip-enrich",
        action="store_true",
        help="Skip yfinance 5-day contraction & 15m slot enrichment",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser.parse_args(argv)


def run_scan(args: argparse.Namespace, cfg: HKScannerConfig) -> int:
    session = resolve_hk_session(args.mode)
    logger.info(
        "HK Session resolved: mode=%s hk_date=%s hkt=%s trading=%s half_day=%s elapsed=%d/%d",
        session.mode,
        session.hk_date,
        session.hk_now.strftime("%H:%M"),
        session.is_trading_day,
        session.is_half_day,
        session.elapsed_minutes,
        session.total_minutes,
    )

    if not session.is_trading_day and not args.force:
        logger.info("HKEX is closed on %s; skipping silently.", session.hk_date)
        return 0

    market_context = fetch_hk_market_context(
        session.elapsed_minutes,
        session.total_minutes,
        mode=session.mode,
    )
    logger.info(
        "HK Market context [%s]: %s",
        market_context.get("slot_label"),
        market_context.get("regime"),
    )

    candidates = scan_hk_volume_anomalies(
        cfg,
        mode=session.mode,
        elapsed_minutes=session.elapsed_minutes,
        total_minutes=session.total_minutes,
        ref_date=session.hk_now.date(),
    )

    if not args.skip_enrich and candidates:
        enrich_candidates(
            candidates,
            top_n=cfg.enrich_top_n,
            window_minutes=market_context.get("window_minutes"),
            slot_label=market_context.get("slot_label"),
            hsi_ratio=market_context.get("hsi_ratio"),
        )

    history_days = load_history(cfg.history_path)
    state = load_state(cfg.state_path, session.hk_date)

    for item in candidates:
        streak = calc_streak_days(history_days, item["ticker"], session.hk_date)
        classify_pattern(item, streak_days=streak)

    candidates.sort(key=lambda x: x.get("anomaly_score", 0.0), reverse=True)

    client = DiscordClient(
        cfg.webhooks,
        dry_run=args.dry_run,
        output_dir=cfg.output_dir,
        job_name=session.mode,
    )

    if session.mode == "intraday":
        alerts = filter_intraday_alerts(candidates, state, force_send=args.force)[: cfg.intraday_max_alerts]
        if not alerts:
            logger.info("No new/escalated HK intraday volume anomalies; staying silent.")
            return 0
        embeds = build_intraday_embeds(alerts, session, cfg, market_context=market_context)
        total_chars = sum(
            len(e.get("title", "")) + len(e.get("description", "")) + len(e.get("footer", {}).get("text", ""))
            for e in embeds
        )
        if len(embeds) > 1 and total_chars > 5500:
            for embed in embeds:
                client.send(embeds=[embed])
        else:
            client.send(embeds=embeds)
        if not args.dry_run:
            save_state(cfg.state_path, state)
        logger.info("Sent %d HK intraday radar alerts.", len(alerts))
        return 0

    embeds = build_close_embeds(
        candidates,
        session,
        cfg,
        market_context=market_context,
    )
    for embed in embeds:
        client.send(embeds=[embed])

    if not args.dry_run:
        state["close_sent"] = True
        save_state(cfg.state_path, state)
        history_days[session.hk_date] = [c["ticker"] for c in candidates]
        save_history(cfg.history_path, history_days, retention_days=cfg.history_retention_days)
        logged = append_close_log_csv(cfg.log_csv_path, session.hk_date, candidates)
        logger.info("HK Close summary sent; persisted %d tickers to history & volume_log.csv.", logged)
    else:
        logger.info("[DRY-RUN] HK Close summary generated (%d embeds, %d candidates).", len(embeds), len(candidates))

    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    cfg = HKScannerConfig.from_env(Path(__file__).resolve().parent)
    try:
        return run_scan(args, cfg)
    except Exception as exc:
        logger.exception("HK-Volume-Anomaly-Bot failed: %s", exc)
        if not args.dry_run and cfg.error_webhooks:
            try:
                err_client = DiscordClient(cfg.error_webhooks, dry_run=False, username="港股 Volume Bot 告警")
                err_client.send(content=f"⚠️ **HK-Volume-Anomaly-Bot 執行失敗** (`mode={args.mode}`): `{exc}`")
            except Exception:
                logger.exception("Failed to send error alert to Discord.")
        return 1


if __name__ == "__main__":
    sys.exit(main())

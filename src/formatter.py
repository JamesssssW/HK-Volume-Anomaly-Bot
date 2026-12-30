"""Discord Embed formatter for HKEX intraday radar and close summary volume anomaly reports."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from src.config import HKScannerConfig
from src.hk_calendar import HKSessionInfo
from src.patterns import (
    PAT_BREAKOUT,
    PAT_CLIMAX_ABSORB,
    PAT_CLIMAX_TOP,
    PAT_DISTRIBUTION,
    PAT_IGNITION,
)

COLOR_INTRADAY_BULL = 0x10B981
COLOR_INTRADAY_BEAR = 0xEF4444
COLOR_CLOSE_BULL = 0x10B981
COLOR_CLOSE_BEAR = 0xEF4444

MAX_DESC_LEN = 3900


def format_hk_futu_link(hk_code: str, name_zh: str = "") -> str:
    """Format HKEX ticker as a Futu HK 5-digit hyperlink (matching HK-Stock-RS-Bot)."""
    digits = re.sub(r"\D", "", str(hk_code))
    futu_code = f"{int(digits):05d}" if digits else str(hk_code).replace(".HK", "")
    label = f"{hk_code} {name_zh}".strip() if name_zh else hk_code
    return f"[**{label}**](https://www.futunn.com/hk/stock/{futu_code}-HK)"


def _fmt_hkd(val: float | None) -> str:
    if not val:
        return "0"
    if val >= 1e8:
        return f"{val / 1e8:.2f}億" if val < 1e10 else f"{val / 1e8:.0f}億"
    if val >= 1e4:
        return f"{val / 1e4:.0f}萬"
    return f"{val:.0f}"


def _fmt_chg(chg: float | None) -> str:
    if chg is None:
        return "0.0%"
    sign = "+" if chg > 0 else ""
    return f"{sign}{chg:.1f}%"


def _fmt_badges(badges: list[str]) -> str:
    if not badges:
        return ""
    return " " + " ".join(f"`{b}`" for b in badges)


def _join_lines_safe(lines: list[str], limit: int = MAX_DESC_LEN) -> str:
    out: list[str] = []
    total = 0
    for line in lines:
        add = len(line) + (1 if out else 0)
        if total + add > limit:
            out.append("…（其餘標的已省略以符合 Discord 字數上限）")
            break
        out.append(line)
        total += add
    return "\n".join(out)


def _format_market_context(market_context: dict[str, Any] | None) -> list[str]:
    if not market_context or not market_context.get("benchmarks"):
        return []
    slot_label = market_context.get("slot_label", "同時段")
    regime = market_context.get("regime", "⚪ 港股大市量能參考")
    lines = [f"**🌐 港股大市同時段量能比較（{slot_label}）** — `{regime}`"]
    for b in market_context["benchmarks"]:
        tk = b.get("ticker", "")
        name_zh = b.get("name_zh", "")
        chg = _fmt_chg(b.get("change_pct"))
        vs_yday = b.get("vs_yday_slot")
        vs_5d = b.get("vs_5d_slot")
        tv_rvol = b.get("tv_rvol")
        if vs_yday is not None and vs_5d is not None:
            vol_txt = f"{slot_label}量 **{vs_yday:.2f}x** 昨日 / **{vs_5d:.2f}x** 5日均"
        elif vs_yday is not None:
            vol_txt = f"{slot_label}量 **{vs_yday:.2f}x** 昨日"
        elif tv_rvol is not None:
            vol_txt = f"RVOL **{tv_rvol:.2f}x** (10日均)"
        else:
            vol_txt = "量能暫缺"
        lines.append(f"• {format_hk_futu_link(tk, name_zh)} `{chg}` · {vol_txt}")
    lines.append("")
    return lines


def _format_hk_row(item: dict[str, Any], *, is_intraday: bool) -> str:
    tk = item["ticker"]
    name_zh = item.get("name", "")
    pat = item.get("pattern", "")
    reason = item.get("alert_reason", "") if is_intraday else ""
    badges = _fmt_badges(item.get("badges") or [])
    price = item.get("close") or 0.0
    chg = _fmt_chg(item.get("change_pct"))
    eff_rvol = item.get("eff_rvol") or 0.0
    cum_rvol = item.get("cum_rvol_10d")
    if cum_rvol is None:
        cum_rvol = item.get("raw_rvol_10d") or 0.0
    turnover = _fmt_hkd(item.get("turnover_hkd"))
    mcap = _fmt_hkd(item.get("market_cap_hkd"))
    sec = item.get("sector_zh", "港股")
    reason_tag = f" `{reason}`" if reason else ""

    slot_label = item.get("slot_label") or "同段"
    vs_yday = item.get("vs_yday_slot")
    vs_5d = item.get("vs_5d_slot")
    slot_part = ""
    if vs_yday is not None and vs_5d is not None:
        slot_part = f"{slot_label}量 **{vs_yday:.1f}x** 昨日 / **{vs_5d:.1f}x** 5日均 · "
    elif vs_yday is not None:
        slot_part = f"{slot_label}量 **{vs_yday:.1f}x** 昨日 · "

    if is_intraday:
        rvol_txt = f"{slot_part}校正 **RVOL {eff_rvol:.1f}x** (累計 {cum_rvol:.2f}x)"
    else:
        rvol_txt = f"{slot_part}**RVOL {eff_rvol:.1f}x**"

    extra = ""
    if pat == PAT_CLIMAX_TOP and item.get("upper_wick_pct"):
        extra = f" · 上影線 {item['upper_wick_pct']:.0f}%"
    elif pat == PAT_CLIMAX_ABSORB and item.get("lower_wick_pct"):
        extra = f" · 下影線 {item['lower_wick_pct']:.0f}%"

    return (
        f"{format_hk_futu_link(tk, name_zh)} `{pat}`{reason_tag}{badges}\n"
        f"> `HK${price:.2f}` (**{chg}**) · {rvol_txt} · 成交 `{turnover}` · 市值 `{mcap}` · {sec}{extra}"
    )


def _time_header(session: HKSessionInfo) -> str:
    hk_str = session.hk_now.strftime("%Y-%m-%d %H:%M HKT")
    half_note = " · 半日市 12:00" if session.is_half_day else ""
    return f"{hk_str}{half_note}"


def build_intraday_embeds(
    alerts: list[dict[str, Any]],
    session: HKSessionInfo,
    cfg: HKScannerConfig,
    market_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bulls = [x for x in alerts if x.get("side") == "bull"]
    bears = [x for x in alerts if x.get("side") != "bull"]

    new_cnt = sum(1 for x in alerts if "新觸發" in str(x.get("alert_reason", "")))
    up_cnt = sum(1 for x in alerts if "升級" in str(x.get("alert_reason", "")) or "持續" in str(x.get("alert_reason", "")))
    flip_cnt = sum(1 for x in alerts if "轉向" in str(x.get("alert_reason", "")))

    if session.elapsed_minutes <= 20:
        title_base = "港股開市頭 15 分鐘量能雷達"
    elif session.elapsed_minutes <= 35:
        title_base = "港股開市頭 30 分鐘量能雷達"
    elif 155 <= session.elapsed_minutes <= 170:
        title_base = "港股午市重開頭 15 分鐘量能雷達"
    else:
        title_base = "港股盤中量能異動雷達"

    header_lines: list[str] = []
    header_lines.extend(_format_market_context(market_context))
    header_lines.extend(
        [
            f"`門檻：市值 ≥ {_fmt_hkd(cfg.min_market_cap_hkd)} · 成交 ≥ {_fmt_hkd(cfg.min_turnover_hkd)} · 校正 RVOL ≥ {cfg.min_rvol:.1f}x`",
            f"本輪新觸發 **{new_cnt}** · 升級 **{up_cnt}** · 形態轉向 **{flip_cnt}**（交易第 {session.elapsed_minutes} 分鐘）",
            "",
        ]
    )

    footer_text = "HK-Volume-Anomaly-Bot · 2800/3033/2828 Market Context + HKEX U-Curve RVOL"
    embeds: list[dict[str, Any]] = []

    if bulls:
        bull_lines = [*header_lines, "**🚀 港股多頭與突破異動**"]
        bull_lines.extend(_format_hk_row(x, is_intraday=True) for x in bulls)
        embeds.append(
            {
                "title": f"📡 {title_base}（多頭異動）｜{_time_header(session)}",
                "description": _join_lines_safe(bull_lines),
                "color": COLOR_INTRADAY_BULL,
                "footer": {"text": footer_text},
            }
        )

    if bears:
        bear_lines = ([] if bulls else list(header_lines)) + ["**💥 港股派發與反轉警戒**"]
        bear_lines.extend(_format_hk_row(x, is_intraday=True) for x in bears)
        embeds.append(
            {
                "title": f"⚠️ {title_base}（派發反轉警戒）｜{_time_header(session)}",
                "description": _join_lines_safe(bear_lines),
                "color": COLOR_INTRADAY_BEAR,
                "footer": {"text": footer_text},
            }
        )

    return embeds


def build_close_embeds(
    all_candidates: list[dict[str, Any]],
    session: HKSessionInfo,
    cfg: HKScannerConfig,
    market_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bulls = [x for x in all_candidates if x.get("side") == "bull"][: cfg.close_max_per_side]
    bears = [x for x in all_candidates if x.get("side") != "bull"][: cfg.close_max_per_side]

    pat_counts = Counter(x.get("pattern") for x in all_candidates)
    stat_parts = [
        f"🚀突破 {pat_counts.get(PAT_BREAKOUT, 0)}",
        f"🔥啟動 {pat_counts.get(PAT_IGNITION, 0)}",
        f"🧲承接 {pat_counts.get(PAT_CLIMAX_ABSORB, 0)}",
        f"⚡見頂 {pat_counts.get(PAT_CLIMAX_TOP, 0)}",
        f"💥派發 {pat_counts.get(PAT_DISTRIBUTION, 0)}",
    ]

    embeds: list[dict[str, Any]] = []

    bull_lines: list[str] = []
    bull_lines.extend(_format_market_context(market_context))
    bull_lines.extend(
        [
            f"`門檻：市值 ≥ {_fmt_hkd(cfg.min_market_cap_hkd)} · 成交 ≥ {_fmt_hkd(cfg.min_turnover_hkd)} · RVOL ≥ {cfg.min_rvol:.1f}x`",
            f"全日符合異動共 **{len(all_candidates)}** 隻｜" + " · ".join(stat_parts),
            "",
        ]
    )
    if bulls:
        bull_lines.append(f"**🚀 港股多頭放量 Top {len(bulls)}**")
        bull_lines.extend(_format_hk_row(x, is_intraday=False) for x in bulls)
    else:
        bull_lines.append("今日收市無符合門檻之多頭異常放量港股。")

    embeds.append(
        {
            "title": f"📊 港股收市量能異動定稿（多頭）｜{_time_header(session)}",
            "description": _join_lines_safe(bull_lines),
            "color": COLOR_CLOSE_BULL,
            "footer": {"text": "HK-Volume-Anomaly-Bot · Close Summary (1/2)"},
        }
    )

    bear_lines: list[str] = []
    if bears:
        bear_lines.append(f"**💥 港股派發與反轉警戒 Top {len(bears)}**")
        bear_lines.extend(_format_hk_row(x, is_intraday=False) for x in bears)
    else:
        bear_lines.append("今日收市無符合門檻之空頭派發或天量見頂警戒港股。")

    embeds.append(
        {
            "title": f"⚠️ 港股收市量能異動定稿（派發／警戒）｜{_time_header(session)}",
            "description": _join_lines_safe(bear_lines),
            "color": COLOR_CLOSE_BEAR,
            "footer": {"text": "HK-Volume-Anomaly-Bot · Close Summary (2/2)"},
        }
    )

    return embeds

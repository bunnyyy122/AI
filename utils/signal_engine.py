"""
signal_engine.py
----------------
The core of Phase 3 — combines ALL signals into one unified trade signal.

Signals combined:
  Phase 2: PCR, Max Pain, IV Rank
  Phase 3: EMA (15m + 1h), VWAP, RSI (15m), MACD (15m), Support/Resistance

Output:
  - Overall direction: BULLISH / BEARISH / NEUTRAL
  - Score: 0–100 (confidence score)
  - Trade recommendation: BUY CE / BUY PE / STAY OUT
  - All individual signal breakdown

Usage:
  python utils/signal_engine.py
  from utils.signal_engine import get_combined_signal
"""

import sys, os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from utils.ema_signals        import get_ema_signal
from utils.vwap_signals       import get_vwap_signal
from utils.rsi_signals        import get_rsi_signal
from utils.macd_signals       import get_macd_signal
from utils.support_resistance import get_sr_levels

# Phase 2 (optional — only works with live options data)
try:
    from utils.pcr_calculator  import compute_pcr_for_snapshot
    from utils.iv_rank         import compute_iv_rank_from_db
    from utils.max_pain        import compute_max_pain_from_db
    HAS_OPTIONS_DATA = True
except ImportError:
    HAS_OPTIONS_DATA = False


# ── SCORING WEIGHTS ───────────────────────────────────────────────────────────
# Each signal contributes a weighted score toward bullish or bearish

WEIGHTS = {
    "ema_15m":    15,   # EMA on 15-min chart
    "ema_1h":     15,   # EMA on 1-hour chart (higher timeframe)
    "vwap":       20,   # VWAP (most important intraday signal)
    "rsi":        15,   # RSI
    "macd":       15,   # MACD
    "pcr":        10,   # Put-Call Ratio
    "iv_rank":     5,   # IV Rank (entry filter only)
    "sr":          5,   # Support/Resistance position
}

SIGNAL_TO_SCORE = {
    "STRONG BULLISH": 100,
    "BULLISH":         75,
    "MILD BULLISH":    60,
    "OVERBOUGHT":      25,   # overbought = avoid buying CE
    "OVERSOLD":        75,   # oversold = opportunity for CE
    "NEUTRAL":         50,
    "MILD BEARISH":    40,
    "BEARISH":         25,
    "STRONG BEARISH":   0,
    "AT RESISTANCE":   35,
    "AT SUPPORT":      70,
}


# ── COMBINED SIGNAL ───────────────────────────────────────────────────────────

def get_combined_signal() -> dict:
    """
    Fetches all individual signals and combines them into one score.

    Returns:
        dict with:
          - overall_signal: BULLISH / BEARISH / NEUTRAL
          - score: 0–100 (>60 = CE, <40 = PE, 40-60 = neutral)
          - recommendation: BUY CE / BUY PE / STAY OUT
          - iv_filter_pass: bool (only trade if IV is not HIGH)
          - signals: dict of all individual signals
    """
    signals     = {}
    scores      = {}
    total_weight = 0
    weighted_sum = 0

    # ── EMA 15m ──────────────────────────────────────────────────────────────
    ema_15m = get_ema_signal("15m")
    signals["ema_15m"] = ema_15m
    if "signal" in ema_15m:
        s = SIGNAL_TO_SCORE.get(ema_15m["signal"], 50)
        scores["ema_15m"] = s
        weighted_sum += s * WEIGHTS["ema_15m"]
        total_weight += WEIGHTS["ema_15m"]

    # ── EMA 1h ───────────────────────────────────────────────────────────────
    ema_1h = get_ema_signal("1h")
    signals["ema_1h"] = ema_1h
    if "signal" in ema_1h:
        s = SIGNAL_TO_SCORE.get(ema_1h["signal"], 50)
        scores["ema_1h"] = s
        weighted_sum += s * WEIGHTS["ema_1h"]
        total_weight += WEIGHTS["ema_1h"]

    # ── VWAP ─────────────────────────────────────────────────────────────────
    vwap = get_vwap_signal("15m")
    signals["vwap"] = vwap
    if "signal" in vwap:
        s = SIGNAL_TO_SCORE.get(vwap["signal"], 50)
        scores["vwap"] = s
        weighted_sum += s * WEIGHTS["vwap"]
        total_weight += WEIGHTS["vwap"]

    # ── RSI ──────────────────────────────────────────────────────────────────
    rsi = get_rsi_signal("15m")
    signals["rsi"] = rsi
    if "signal" in rsi:
        s = SIGNAL_TO_SCORE.get(rsi["signal"], 50)
        scores["rsi"] = s
        weighted_sum += s * WEIGHTS["rsi"]
        total_weight += WEIGHTS["rsi"]

    # ── MACD ─────────────────────────────────────────────────────────────────
    macd = get_macd_signal("15m")
    signals["macd"] = macd
    if "signal" in macd:
        s = SIGNAL_TO_SCORE.get(macd["signal"], 50)
        scores["macd"] = s
        weighted_sum += s * WEIGHTS["macd"]
        total_weight += WEIGHTS["macd"]

    # ── S/R ──────────────────────────────────────────────────────────────────
    sr = get_sr_levels("1h")
    signals["sr"] = sr
    if "signal" in sr:
        s = SIGNAL_TO_SCORE.get(sr["signal"], 50)
        scores["sr"] = s
        weighted_sum += s * WEIGHTS["sr"]
        total_weight += WEIGHTS["sr"]

    # ── PCR (options data) ────────────────────────────────────────────────────
    iv_filter_pass = True
    pcr_signal     = None

    if HAS_OPTIONS_DATA:
        try:
            pcr = compute_pcr_for_snapshot()
            signals["pcr"] = pcr
            if "signal" in pcr:
                pcr_score = {"BULLISH": 75, "BEARISH": 25, "NEUTRAL": 50}.get(pcr["signal"], 50)
                scores["pcr"] = pcr_score
                weighted_sum += pcr_score * WEIGHTS["pcr"]
                total_weight += WEIGHTS["pcr"]
                pcr_signal = pcr["signal"]
        except Exception:
            pass

        try:
            iv = compute_iv_rank_from_db()
            signals["iv_rank"] = iv
            if "signal" in iv:
                # IV rank is a filter — HIGH IV blocks the trade
                if iv["signal"] == "HIGH":
                    iv_filter_pass = False
                iv_score = {"LOW": 70, "MEDIUM": 50, "HIGH": 30}.get(iv["signal"], 50)
                scores["iv_rank"] = iv_score
                weighted_sum += iv_score * WEIGHTS["iv_rank"]
                total_weight += WEIGHTS["iv_rank"]
        except Exception:
            pass

    # ── FINAL SCORE ───────────────────────────────────────────────────────────
    if total_weight == 0:
        return {"error": "Could not compute any signals. Check your database."}

    final_score = round(weighted_sum / total_weight, 1)

    # Overall direction
    if final_score >= 65:
        overall  = "BULLISH"
        direction = "CE"
    elif final_score <= 35:
        overall  = "BEARISH"
        direction = "PE"
    else:
        overall  = "NEUTRAL"
        direction = None

    # Count bullish vs bearish signals
    bull_count = sum(1 for s in scores.values() if s >= 60)
    bear_count = sum(1 for s in scores.values() if s <= 40)
    total_sigs = len(scores)

    # Recommendation
    if not iv_filter_pass:
        recommendation = "STAY OUT"
        rec_reason     = "❌ IV Rank is HIGH — options are overpriced. Wait for IV to drop."
    elif overall == "NEUTRAL":
        recommendation = "STAY OUT"
        rec_reason     = f"🟡 Mixed signals — score {final_score:.0f}/100. Need score >65 (CE) or <35 (PE)."
    elif overall == "BULLISH" and bull_count >= total_sigs * 0.6:
        recommendation = "BUY CE"
        rec_reason     = f"🟢 {bull_count}/{total_sigs} signals bullish. Score {final_score:.0f}/100."
    elif overall == "BEARISH" and bear_count >= total_sigs * 0.6:
        recommendation = "BUY PE"
        rec_reason     = f"🔴 {bear_count}/{total_sigs} signals bearish. Score {final_score:.0f}/100."
    else:
        recommendation = "STAY OUT"
        rec_reason     = f"⚠️  Signals not aligned enough. Score {final_score:.0f}/100. Need more confirmation."

    return {
        "timestamp":       datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "overall_signal":  overall,
        "score":           final_score,
        "direction":       direction,
        "recommendation":  recommendation,
        "rec_reason":      rec_reason,
        "iv_filter_pass":  iv_filter_pass,
        "bull_count":      bull_count,
        "bear_count":      bear_count,
        "total_signals":   total_sigs,
        "individual_scores": scores,
        "signals":         signals,
    }


# ── PRINT REPORT ──────────────────────────────────────────────────────────────

def print_signal_report(result: dict):
    if "error" in result:
        print(f"\n❌ Signal Engine Error: {result['error']}")
        return

    rec_icons = {
        "BUY CE":    "🚀 BUY CE",
        "BUY PE":    "🔻 BUY PE",
        "STAY OUT":  "🚫 STAY OUT",
    }
    rec = rec_icons.get(result["recommendation"], result["recommendation"])

    score = result["score"]
    bar_filled = int(score / 5)
    bar = "█" * bar_filled + "░" * (20 - bar_filled)

    print("\n" + "=" * 60)
    print("  🧠 SIGNAL ENGINE — COMBINED ANALYSIS")
    print("=" * 60)
    print(f"  Time              : {result['timestamp']}")
    print(f"  Overall Signal    : {result['overall_signal']}")
    print(f"  Score             : [{bar}] {score:.0f}/100")
    print(f"  Bull/Bear Signals : 🟢 {result['bull_count']} bullish | 🔴 {result['bear_count']} bearish | Total {result['total_signals']}")
    print(f"  IV Filter         : {'✅ Pass' if result['iv_filter_pass'] else '❌ Blocked (high IV)'}")
    print()
    print(f"  ┌─────────────────────────────────────────────┐")
    print(f"  │  RECOMMENDATION:  {rec:<28}│")
    print(f"  │  {result['rec_reason']:<45}│")
    print(f"  └─────────────────────────────────────────────┘")

    # Individual signal breakdown
    print(f"\n  📊 Individual Signal Scores:")
    sigs = result.get("signals", {})
    scores = result.get("individual_scores", {})

    rows = [
        ("EMA 15m",    "ema_15m", WEIGHTS["ema_15m"]),
        ("EMA 1h",     "ema_1h",  WEIGHTS["ema_1h"]),
        ("VWAP",       "vwap",    WEIGHTS["vwap"]),
        ("RSI",        "rsi",     WEIGHTS["rsi"]),
        ("MACD",       "macd",    WEIGHTS["macd"]),
        ("PCR",        "pcr",     WEIGHTS["pcr"]),
        ("IV Rank",    "iv_rank", WEIGHTS["iv_rank"]),
        ("S/R Levels", "sr",      WEIGHTS["sr"]),
    ]

    for label, key, weight in rows:
        sig = sigs.get(key, {})
        if "error" in sig:
            print(f"  {'  ' + label:<16} ⚠️  {sig['error'][:40]}")
        elif "signal" in sig:
            sc    = scores.get(key, 50)
            icon  = "🟢" if sc >= 60 else ("🔴" if sc <= 40 else "🟡")
            print(f"  {icon}  {label:<14} {sig['signal']:<18} score={sc:>3}  weight={weight}%")

    print()
    from utils.ema_signals        import print_ema_report
    from utils.vwap_signals       import print_vwap_report
    from utils.rsi_signals        import print_rsi_report
    from utils.macd_signals       import print_macd_report
    from utils.support_resistance import print_sr_report

    print("  📋 Detailed Signals:")
    print_ema_report(sigs.get("ema_15m", {}), "15m")
    print_ema_report(sigs.get("ema_1h", {}), "1h")
    print_vwap_report(sigs.get("vwap", {}))
    print_rsi_report(sigs.get("rsi", {}))
    print_macd_report(sigs.get("macd", {}))
    print_sr_report(sigs.get("sr", {}))
    print("=" * 60)


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n⏳ Computing all signals...")
    result = get_combined_signal()
    print_signal_report(result)

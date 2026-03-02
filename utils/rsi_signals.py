"""
rsi_signals.py
--------------
Generates RSI (Relative Strength Index) signals for Nifty 50.

RSI (14) measures momentum on a scale of 0–100:
  RSI > 70  → Overbought → Expect pullback → PE opportunity
  RSI < 30  → Oversold   → Expect bounce  → CE opportunity
  RSI 50–70 → Bullish momentum (not overbought yet)
  RSI 30–50 → Bearish momentum (not oversold yet)
  RSI = 50  → Neutral pivot

Advanced signals:
  RSI Divergence : Price makes new high but RSI doesn't → bearish divergence
  RSI Centerline : RSI crossing 50 = momentum shift signal

Usage:
  from utils.rsi_signals import get_rsi_signal
"""

import pandas as pd
import numpy as np
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── THRESHOLDS ────────────────────────────────────────────────────────────────

RSI_OVERBOUGHT  = 70
RSI_OVERSOLD    = 30
RSI_BULL_ZONE   = 50   # Above = bullish, below = bearish


# ── CORE SIGNAL ───────────────────────────────────────────────────────────────

def compute_rsi_signal(df: pd.DataFrame) -> dict:
    """
    Computes RSI signal and divergence detection.

    Args:
        df: DataFrame with columns rsi_14, close, timestamp (last 20+ candles)

    Returns:
        dict with signal, RSI value, divergence, centerline cross
    """
    if df.empty or len(df) < 5:
        return {"error": "Not enough data for RSI signal"}

    latest = df.iloc[-1]
    prev   = df.iloc[-2]

    rsi       = latest["rsi_14"]
    prev_rsi  = prev["rsi_14"]
    close     = latest["close"]

    if pd.isna(rsi):
        return {"error": "RSI value is NaN — need more historical data"}

    # Centerline cross (momentum shift)
    crossed_above_50 = prev_rsi < 50 <= rsi
    crossed_below_50 = prev_rsi > 50 >= rsi

    # Extreme zone entries
    just_entered_overbought = prev_rsi < RSI_OVERBOUGHT <= rsi
    just_entered_oversold   = prev_rsi > RSI_OVERSOLD >= rsi
    exiting_overbought      = prev_rsi >= RSI_OVERBOUGHT and rsi < RSI_OVERBOUGHT
    exiting_oversold        = prev_rsi <= RSI_OVERSOLD and rsi > RSI_OVERSOLD

    # Bearish divergence: price higher but RSI lower (over last 5 candles)
    bearish_divergence = False
    bullish_divergence = False

    if len(df) >= 10:
        window      = df.tail(10)
        price_trend = window["close"].iloc[-1] - window["close"].iloc[0]
        rsi_trend   = window["rsi_14"].iloc[-1] - window["rsi_14"].iloc[0]

        if price_trend > 0 and rsi_trend < -5:
            bearish_divergence = True  # Price up but RSI down = weakness
        if price_trend < 0 and rsi_trend > 5:
            bullish_divergence = True  # Price down but RSI up = strength

    # RSI direction (slope)
    rsi_slope = round(rsi - df.iloc[-4]["rsi_14"] if len(df) >= 4 else 0, 2)

    # Signal logic
    if exiting_overbought:
        signal  = "BEARISH"
        strength = 4
        msg     = f"🔴🔴 RSI exiting overbought ({rsi:.1f} < {RSI_OVERBOUGHT}). Momentum cooling — PE entry zone."
    elif just_entered_overbought:
        signal  = "OVERBOUGHT"
        strength = 2
        msg     = f"⚠️  RSI just entered overbought ({rsi:.1f}). Watch for reversal — avoid new CE buys."
    elif rsi >= RSI_OVERBOUGHT:
        signal  = "OVERBOUGHT"
        strength = 2
        msg     = f"🔴 RSI {rsi:.1f} — Overbought zone. Market stretched. Avoid buying CE. PE may work."
    elif exiting_oversold:
        signal  = "BULLISH"
        strength = 4
        msg     = f"🟢🟢 RSI exiting oversold ({rsi:.1f} > {RSI_OVERSOLD}). Momentum recovering — CE entry zone."
    elif just_entered_oversold:
        signal  = "OVERSOLD"
        strength = 4
        msg     = f"⚠️  RSI just entered oversold ({rsi:.1f}). Watch for bounce — avoid new PE buys."
    elif rsi <= RSI_OVERSOLD:
        signal  = "OVERSOLD"
        strength = 4
        msg     = f"🟢 RSI {rsi:.1f} — Oversold zone. Market compressed. CE bounce may work."
    elif crossed_above_50:
        signal  = "BULLISH"
        strength = 3
        msg     = f"🟢 RSI crossed ABOVE 50 ({rsi:.1f}). Bullish momentum shift. CE bias."
    elif crossed_below_50:
        signal  = "BEARISH"
        strength = 3
        msg     = f"🔴 RSI crossed BELOW 50 ({rsi:.1f}). Bearish momentum shift. PE bias."
    elif rsi > 55:
        signal  = "MILD BULLISH"
        strength = 3
        msg     = f"🟡 RSI {rsi:.1f} — Mild bullish momentum. Not overbought yet."
    elif rsi < 45:
        signal  = "MILD BEARISH"
        strength = 3
        msg     = f"🟡 RSI {rsi:.1f} — Mild bearish momentum. Not oversold yet."
    else:
        signal  = "NEUTRAL"
        strength = 3
        msg     = f"🟡 RSI {rsi:.1f} — Neutral zone (45-55). No clear momentum. Wait."

    # Add divergence alert to message
    if bearish_divergence:
        msg += " ⚠️ BEARISH DIVERGENCE detected (price up, RSI falling)."
    if bullish_divergence:
        msg += " ⚠️ BULLISH DIVERGENCE detected (price down, RSI rising)."

    return {
        "signal":               signal,
        "strength":             strength,
        "message":              msg,
        "rsi":                  round(rsi, 2),
        "prev_rsi":             round(prev_rsi, 2),
        "rsi_slope":            rsi_slope,
        "is_overbought":        rsi >= RSI_OVERBOUGHT,
        "is_oversold":          rsi <= RSI_OVERSOLD,
        "crossed_above_50":     crossed_above_50,
        "crossed_below_50":     crossed_below_50,
        "exiting_overbought":   exiting_overbought,
        "exiting_oversold":     exiting_oversold,
        "bearish_divergence":   bearish_divergence,
        "bullish_divergence":   bullish_divergence,
        "close":                round(close, 2),
        "timestamp":            str(latest["timestamp"]),
    }


def get_rsi_signal(interval: str = "15m", n_candles: int = 20) -> dict:
    """Loads candles from DB and returns RSI signal."""
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT timestamp, close, rsi_14
        FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, conn, params=(interval, n_candles))
    conn.close()

    if df.empty:
        return {"error": f"No {interval} candle data found."}

    df = df.iloc[::-1].reset_index(drop=True)
    result = compute_rsi_signal(df)
    result["interval"] = interval
    return result


def print_rsi_report(result: dict):
    if "error" in result:
        print(f"  ❌ RSI: {result['error']}")
        return
    print(f"  RSI Signal          : {result['message']}")
    print(f"  RSI Value           : {result['rsi']} (prev: {result['prev_rsi']}, slope: {result['rsi_slope']:+.1f})")
    if result.get("bearish_divergence"):
        print(f"  🔔 ALERT: BEARISH RSI DIVERGENCE!")
    if result.get("bullish_divergence"):
        print(f"  🔔 ALERT: BULLISH RSI DIVERGENCE!")

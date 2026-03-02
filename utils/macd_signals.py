"""
macd_signals.py
---------------
Generates MACD (Moving Average Convergence Divergence) signals.

MACD Components:
  MACD Line    = EMA(12) - EMA(26)
  Signal Line  = EMA(9) of MACD Line
  Histogram    = MACD Line - Signal Line

Signals:
  MACD crosses ABOVE Signal Line → Bullish crossover → CE entry
  MACD crosses BELOW Signal Line → Bearish crossover → PE entry
  Histogram growing positive     → Bullish momentum building
  Histogram shrinking            → Momentum fading (potential reversal)
  MACD above zero line           → Overall bullish trend
  MACD below zero line           → Overall bearish trend

Usage:
  from utils.macd_signals import get_macd_signal
"""

import pandas as pd
import numpy as np
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── CORE SIGNAL ───────────────────────────────────────────────────────────────

def compute_macd_signal(df: pd.DataFrame) -> dict:
    """
    Computes MACD signal from a candles DataFrame.

    Args:
        df: DataFrame with macd, macd_signal, macd_hist, close, timestamp

    Returns:
        dict with signal, crossover detection, histogram analysis
    """
    if df.empty or len(df) < 3:
        return {"error": "Not enough data for MACD signal"}

    latest = df.iloc[-1]
    prev   = df.iloc[-2]
    prev2  = df.iloc[-3]

    macd      = latest["macd"]
    sig_line  = latest["macd_signal"]
    hist      = latest["macd_hist"]

    prev_macd = prev["macd"]
    prev_sig  = prev["macd_signal"]
    prev_hist = prev["macd_hist"]

    if any(pd.isna(v) for v in [macd, sig_line, hist]):
        return {"error": "MACD values are NaN — need more data"}

    # Crossovers
    bullish_crossover = prev_macd <= prev_sig and macd > sig_line   # MACD crossed above signal
    bearish_crossover = prev_macd >= prev_sig and macd < sig_line   # MACD crossed below signal

    # Zero line
    above_zero = macd > 0
    crossed_above_zero = prev_macd <= 0 < macd
    crossed_below_zero = prev_macd >= 0 > macd

    # Histogram analysis
    hist_growing_positive  = hist > 0 and hist > prev_hist          # bullish momentum building
    hist_shrinking_positive = hist > 0 and hist < prev_hist         # bullish momentum fading
    hist_growing_negative  = hist < 0 and hist < prev_hist          # bearish momentum building
    hist_shrinking_negative = hist < 0 and hist > prev_hist         # bearish momentum fading

    # Histogram reversal (3-candle confirmation)
    if len(df) >= 3:
        hist_reversal_bullish = prev2["macd_hist"] < prev_hist < hist and hist < 0  # hist recovering from lows
        hist_reversal_bearish = prev2["macd_hist"] > prev_hist > hist and hist > 0  # hist declining from highs
    else:
        hist_reversal_bullish = hist_reversal_bearish = False

    # MACD divergence
    macd_bullish_div = False
    macd_bearish_div = False

    if len(df) >= 8:
        window      = df.tail(8)
        price_trend = window["close"].iloc[-1] - window["close"].iloc[0]
        macd_trend  = window["macd"].iloc[-1] - window["macd"].iloc[0]

        if price_trend > 0 and macd_trend < 0:
            macd_bearish_div = True
        if price_trend < 0 and macd_trend > 0:
            macd_bullish_div = True

    # Signal logic (priority: crossover > zero line > histogram)
    if bullish_crossover and crossed_above_zero:
        signal   = "STRONG BULLISH"
        strength = 5
        msg      = f"🟢🟢 MACD bullish crossover + crossed above zero line! Very strong CE signal."
    elif bullish_crossover:
        signal   = "BULLISH"
        strength = 4
        msg      = f"🟢 MACD bullish crossover (MACD crossed above signal line). CE momentum building."
    elif bearish_crossover and crossed_below_zero:
        signal   = "STRONG BEARISH"
        strength = 1
        msg      = f"🔴🔴 MACD bearish crossover + crossed below zero line! Very strong PE signal."
    elif bearish_crossover:
        signal   = "BEARISH"
        strength = 2
        msg      = f"🔴 MACD bearish crossover (MACD crossed below signal line). PE momentum building."
    elif hist_growing_positive:
        signal   = "BULLISH"
        strength = 3
        msg      = f"🟢 MACD histogram growing positive ({hist:.4f}). Bullish momentum strengthening."
    elif hist_growing_negative:
        signal   = "BEARISH"
        strength = 3
        msg      = f"🔴 MACD histogram growing negative ({hist:.4f}). Bearish momentum strengthening."
    elif hist_reversal_bullish:
        signal   = "MILD BULLISH"
        strength = 3
        msg      = f"🟡 MACD histogram reversing up from lows. Possible bullish turn forming."
    elif hist_reversal_bearish:
        signal   = "MILD BEARISH"
        strength = 3
        msg      = f"🟡 MACD histogram reversing down from highs. Possible bearish turn forming."
    elif above_zero:
        signal   = "MILD BULLISH"
        strength = 3
        msg      = f"🟡 MACD above zero ({macd:.4f}). Bullish zone but no fresh crossover."
    else:
        signal   = "MILD BEARISH"
        strength = 3
        msg      = f"🟡 MACD below zero ({macd:.4f}). Bearish zone but no fresh crossover."

    if macd_bearish_div:
        msg += " ⚠️ BEARISH MACD DIVERGENCE (price up, MACD falling)."
    if macd_bullish_div:
        msg += " ⚠️ BULLISH MACD DIVERGENCE (price down, MACD rising)."

    return {
        "signal":                   signal,
        "strength":                 strength,
        "message":                  msg,
        "macd":                     round(macd, 4),
        "signal_line":              round(sig_line, 4),
        "histogram":                round(hist, 4),
        "prev_histogram":           round(prev_hist, 4),
        "above_zero":               above_zero,
        "bullish_crossover":        bullish_crossover,
        "bearish_crossover":        bearish_crossover,
        "hist_growing_positive":    hist_growing_positive,
        "hist_growing_negative":    hist_growing_negative,
        "macd_bullish_div":         macd_bullish_div,
        "macd_bearish_div":         macd_bearish_div,
        "close":                    round(latest["close"], 2),
        "timestamp":                str(latest["timestamp"]),
    }


def get_macd_signal(interval: str = "15m", n_candles: int = 20) -> dict:
    """Loads candles from DB and returns MACD signal."""
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT timestamp, close, macd, macd_signal, macd_hist
        FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, conn, params=(interval, n_candles))
    conn.close()

    if df.empty:
        return {"error": f"No {interval} candle data found."}

    df = df.iloc[::-1].reset_index(drop=True)
    result = compute_macd_signal(df)
    result["interval"] = interval
    return result


def print_macd_report(result: dict):
    if "error" in result:
        print(f"  ❌ MACD: {result['error']}")
        return
    trend = "⬆️" if result["above_zero"] else "⬇️"
    print(f"  MACD Signal         : {result['message']}")
    print(f"  MACD Values         : MACD={result['macd']} | Signal={result['signal_line']} | Hist={result['histogram']} {trend}")
    if result.get("bullish_crossover"):
        print(f"  🔔 ALERT: FRESH MACD BULLISH CROSSOVER!")
    if result.get("bearish_crossover"):
        print(f"  🔔 ALERT: FRESH MACD BEARISH CROSSOVER!")

"""
ema_signals.py
--------------
Generates EMA (Exponential Moving Average) crossover signals
from Nifty 50 price data.

EMAs used:
  EMA 9  → Fast (short-term trend)
  EMA 20 → Medium (momentum)
  EMA 50 → Slow (major trend)

Signals:
  STRONG BULLISH : EMA9 > EMA20 > EMA50 (all aligned up)
  BULLISH        : EMA9 > EMA20 (fast crossed above medium)
  BEARISH        : EMA9 < EMA20 (fast crossed below medium)
  STRONG BEARISH : EMA9 < EMA20 < EMA50 (all aligned down)
  NEUTRAL        : Mixed / no clear crossover

Usage:
  from utils.ema_signals import get_ema_signal
"""

import pandas as pd
import numpy as np
import sys, os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── CORE SIGNAL ───────────────────────────────────────────────────────────────

def compute_ema_signal(df: pd.DataFrame) -> dict:
    """
    Computes EMA crossover signal from a candles DataFrame.

    Args:
        df: DataFrame with columns ema_9, ema_20, ema_50, close, timestamp
            (already computed — stored in DB from Phase 1)

    Returns:
        dict with signal, strength, crossover details
    """
    if df.empty or len(df) < 3:
        return {"error": "Not enough candle data"}

    latest    = df.iloc[-1]
    prev      = df.iloc[-2]
    prev2     = df.iloc[-3]

    ema9  = latest["ema_9"]
    ema20 = latest["ema_20"]
    ema50 = latest["ema_50"]
    close = latest["close"]

    # Detect fresh crossovers (happened in last 2 candles)
    golden_cross = (
        prev["ema_9"] <= prev["ema_20"] and ema9 > ema20
    )  # EMA9 just crossed ABOVE EMA20

    death_cross = (
        prev["ema_9"] >= prev["ema_20"] and ema9 < ema20
    )  # EMA9 just crossed BELOW EMA20

    # Alignment check
    all_bullish = ema9 > ema20 > ema50
    all_bearish = ema9 < ema20 < ema50

    # Price vs EMAs
    price_above_all = close > ema9 > ema20
    price_below_all = close < ema9 < ema20

    # EMA slope (trend direction of EMA20 over last 3 candles)
    ema20_slope = (latest["ema_20"] - prev2["ema_20"]) / prev2["ema_20"] * 100

    # Signal logic
    if golden_cross and all_bullish:
        signal   = "STRONG BULLISH"
        strength = 5
        msg      = f"🟢🟢 Golden Cross + All EMAs aligned up. Strong buy CE signal."
    elif golden_cross:
        signal   = "BULLISH"
        strength = 4
        msg      = f"🟢 EMA9 just crossed ABOVE EMA20 (Golden Cross). Fresh bullish momentum."
    elif all_bullish:
        signal   = "BULLISH"
        strength = 3
        msg      = f"🟢 EMA9 > EMA20 > EMA50 — Bullish trend intact. Look for CE entries on dips."
    elif death_cross and all_bearish:
        signal   = "STRONG BEARISH"
        strength = 1
        msg      = f"🔴🔴 Death Cross + All EMAs aligned down. Strong buy PE signal."
    elif death_cross:
        signal   = "BEARISH"
        strength = 2
        msg      = f"🔴 EMA9 just crossed BELOW EMA20 (Death Cross). Fresh bearish momentum."
    elif all_bearish:
        signal   = "BEARISH"
        strength = 2
        msg      = f"🔴 EMA9 < EMA20 < EMA50 — Bearish trend intact. Look for PE entries on bounces."
    elif ema9 > ema20:
        signal   = "MILD BULLISH"
        strength = 3
        msg      = f"🟡 EMA9 > EMA20 but EMA50 not confirmed. Weak bullish — wait for confirmation."
    else:
        signal   = "NEUTRAL"
        strength = 3
        msg      = f"🟡 EMAs mixed — no clear trend. Avoid directional trades."

    # Distance of price from each EMA (in %)
    def pct_diff(a, b): return round((a - b) / b * 100, 2) if b else 0

    return {
        "signal":           signal,
        "strength":         strength,
        "message":          msg,
        "golden_cross":     golden_cross,
        "death_cross":      death_cross,
        "all_bullish":      all_bullish,
        "all_bearish":      all_bearish,
        "ema_9":            round(ema9, 2),
        "ema_20":           round(ema20, 2),
        "ema_50":           round(ema50, 2),
        "close":            round(close, 2),
        "ema20_slope_pct":  round(ema20_slope, 4),
        "price_vs_ema9":    pct_diff(close, ema9),
        "price_vs_ema20":   pct_diff(close, ema20),
        "price_vs_ema50":   pct_diff(close, ema50),
        "timestamp":        str(latest["timestamp"]),
    }


def get_ema_signal(interval: str = "15m", n_candles: int = 10) -> dict:
    """
    Loads candles from DB and returns EMA signal.

    Args:
        interval: '15m', '1h', or '1d'
        n_candles: How many candles to load (minimum 3)
    """
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT timestamp, close, ema_9, ema_20, ema_50
        FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, conn, params=(interval, n_candles))
    conn.close()

    if df.empty:
        return {"error": f"No {interval} candle data. Run historical_data.py first."}

    df = df.iloc[::-1].reset_index(drop=True)  # reverse to chronological
    result = compute_ema_signal(df)
    result["interval"] = interval
    return result


def print_ema_report(result: dict, interval: str = "15m"):
    if "error" in result:
        print(f"  ❌ EMA ({interval}): {result['error']}")
        return
    print(f"  EMA Signal [{interval}]  : {result['message']}")
    print(f"  EMA Values          : 9={result['ema_9']} | 20={result['ema_20']} | 50={result['ema_50']}")
    print(f"  Close vs EMAs       : vs EMA9={result['price_vs_ema9']:+.2f}% | vs EMA20={result['price_vs_ema20']:+.2f}% | vs EMA50={result['price_vs_ema50']:+.2f}%")
    if result["golden_cross"]:
        print(f"  🔔 ALERT: FRESH GOLDEN CROSS on {interval}!")
    if result["death_cross"]:
        print(f"  🔔 ALERT: FRESH DEATH CROSS on {interval}!")

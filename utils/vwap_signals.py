"""
vwap_signals.py
---------------
Generates VWAP (Volume Weighted Average Price) signals for intraday trading.

VWAP resets every day at 9:15 AM IST.
It's the single most important intraday level — institutions use it to decide
if they're buying or selling.

Signals:
  Price ABOVE VWAP → Bullish bias (institutions net buyers)
  Price BELOW VWAP → Bearish bias (institutions net sellers)
  Price AT VWAP    → Decision zone — wait for breakout

Key rules:
  - Strong CE trade: Price > VWAP + bouncing off VWAP as support
  - Strong PE trade: Price < VWAP + bouncing off VWAP as resistance
  - AVOID: trading near VWAP (±0.1%) — too choppy

Usage:
  from utils.vwap_signals import get_vwap_signal
"""

import pandas as pd
import numpy as np
import sys, os
from datetime import datetime, date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── THRESHOLDS ────────────────────────────────────────────────────────────────

VWAP_ZONE_PCT    = 0.15   # ±0.15% = "at VWAP" zone (too close to trade)
VWAP_STRONG_PCT  = 0.3    # >0.3% away from VWAP = strong signal


# ── CORE SIGNAL ───────────────────────────────────────────────────────────────

def compute_vwap_signal(df: pd.DataFrame) -> dict:
    """
    Computes VWAP signal from intraday candles.

    Args:
        df: DataFrame with timestamp, close, vwap columns (today's candles only)

    Returns:
        dict with signal, distance from VWAP, bounce detection
    """
    if df.empty:
        return {"error": "No intraday data"}

    # Filter to today only (VWAP resets daily)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    today = df["timestamp"].dt.date.max()
    df_today = df[df["timestamp"].dt.date == today].copy()

    if df_today.empty or df_today["vwap"].isna().all():
        return {"error": "No VWAP data for today. Market may not be open yet."}

    df_today = df_today.dropna(subset=["vwap"])
    latest   = df_today.iloc[-1]
    prev     = df_today.iloc[-2] if len(df_today) > 1 else latest

    close = latest["close"]
    vwap  = latest["vwap"]

    # Distance from VWAP
    diff_pts = round(close - vwap, 2)
    diff_pct = round((diff_pts / vwap) * 100, 3)

    # Detect VWAP bounce (price touched VWAP and bounced)
    prev_diff_pct = (prev["close"] - prev["vwap"]) / prev["vwap"] * 100
    bounced_off_vwap = (
        abs(prev_diff_pct) < VWAP_ZONE_PCT * 2 and   # was near VWAP
        abs(diff_pct) > abs(prev_diff_pct)             # now moving away
    )

    # Reclaim signal: price was below VWAP and just crossed above (or vice versa)
    vwap_reclaim_bullish = prev["close"] < prev["vwap"] and close > vwap
    vwap_reclaim_bearish = prev["close"] > prev["vwap"] and close < vwap

    # Signal logic
    if abs(diff_pct) <= VWAP_ZONE_PCT:
        signal  = "NEUTRAL"
        msg     = f"🟡 Price is AT VWAP (±{VWAP_ZONE_PCT}%). Too choppy to trade — wait for breakout."
        bias    = "WAIT"
    elif diff_pct > VWAP_STRONG_PCT:
        if vwap_reclaim_bullish:
            signal = "STRONG BULLISH"
            msg    = f"🟢🟢 Price just RECLAIMED VWAP from below! Strong CE opportunity. VWAP now support at {vwap:.0f}."
        else:
            signal = "BULLISH"
            msg    = f"🟢 Price {diff_pct:+.2f}% ABOVE VWAP ({vwap:.0f}). Bullish bias. Buy CE on dips to VWAP."
        bias = "CE"
    elif diff_pct < -VWAP_STRONG_PCT:
        if vwap_reclaim_bearish:
            signal = "STRONG BEARISH"
            msg    = f"🔴🔴 Price just LOST VWAP from above! Strong PE opportunity. VWAP now resistance at {vwap:.0f}."
        else:
            signal = "BEARISH"
            msg    = f"🔴 Price {diff_pct:+.2f}% BELOW VWAP ({vwap:.0f}). Bearish bias. Buy PE on bounces to VWAP."
        bias = "PE"
    elif diff_pct > 0:
        signal = "MILD BULLISH"
        msg    = f"🟡 Price slightly above VWAP ({diff_pct:+.2f}%). Weak signal — wait for more distance."
        bias   = "WATCH_CE"
    else:
        signal = "MILD BEARISH"
        msg    = f"🟡 Price slightly below VWAP ({diff_pct:+.2f}%). Weak signal — wait for more distance."
        bias   = "WATCH_PE"

    return {
        "signal":                signal,
        "bias":                  bias,
        "message":               msg,
        "close":                 round(close, 2),
        "vwap":                  round(vwap, 2),
        "diff_pts":              diff_pts,
        "diff_pct":              diff_pct,
        "bounced_off_vwap":      bounced_off_vwap,
        "vwap_reclaim_bullish":  vwap_reclaim_bullish,
        "vwap_reclaim_bearish":  vwap_reclaim_bearish,
        "candles_today":         len(df_today),
        "timestamp":             str(latest["timestamp"]),
    }


def get_vwap_signal(interval: str = "15m") -> dict:
    """Loads today's intraday candles from DB and returns VWAP signal."""
    conn = get_connection()

    # Get today's date from the most recent candle
    df = pd.read_sql_query("""
        SELECT timestamp, close, vwap
        FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT 50
    """, conn, params=(interval,))
    conn.close()

    if df.empty:
        return {"error": f"No {interval} candle data found."}

    df = df.iloc[::-1].reset_index(drop=True)
    result = compute_vwap_signal(df)
    result["interval"] = interval
    return result


def print_vwap_report(result: dict):
    if "error" in result:
        print(f"  ❌ VWAP: {result['error']}")
        return
    print(f"  VWAP Signal         : {result['message']}")
    print(f"  VWAP Level          : {result['vwap']} | Close: {result['close']} | Diff: {result['diff_pct']:+.3f}%")
    if result.get("bounced_off_vwap"):
        print(f"  🔔 ALERT: VWAP Bounce detected!")
    if result.get("vwap_reclaim_bullish"):
        print(f"  🔔 ALERT: BULLISH VWAP reclaim!")
    if result.get("vwap_reclaim_bearish"):
        print(f"  🔔 ALERT: BEARISH VWAP breakdown!")

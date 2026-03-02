"""
historical_data.py
------------------
Fetches historical Nifty 50 OHLCV (price) data using yfinance
and computes all technical indicators.

What it fetches:
  - 2 years of daily OHLCV data
  - 6 months of 1-hour candles
  - 1 month of 15-minute candles (yfinance limit)

Technical indicators computed:
  - EMA 9, 20, 50
  - VWAP (intraday only)
  - RSI (14)
  - MACD (12, 26, 9)

Usage:
  python scrapers/historical_data.py            # Fetch all timeframes
  python scrapers/historical_data.py --interval 15m
"""

import yfinance as yf
import pandas as pd
import numpy as np
import sys
import os
import argparse
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# Nifty 50 index ticker on Yahoo Finance
NIFTY_TICKER  = "^NSEI"
NIFTY50_TICKER = "^NSEI"

# What to fetch per interval
INTERVALS = {
    "1d":  {"period": "2y",  "label": "Daily (2 years)"},
    "1h":  {"period": "730d", "label": "1-Hour (2 years)"},  # yfinance max for 1h
    "15m": {"period": "60d", "label": "15-Minute (60 days)"},  # yfinance max for 15m
}


# ── TECHNICAL INDICATORS ──────────────────────────────────────────────────────

def add_ema(df: pd.DataFrame, period: int) -> pd.Series:
    """Exponential Moving Average."""
    return df["Close"].ewm(span=period, adjust=False).mean()


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Relative Strength Index (RSI)."""
    delta = df["Close"].diff()
    gain  = delta.clip(lower=0)
    loss  = -delta.clip(upper=0)

    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()

    rs  = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def add_macd(df: pd.DataFrame, fast=12, slow=26, signal=9):
    """MACD, Signal Line, and Histogram."""
    ema_fast   = df["Close"].ewm(span=fast, adjust=False).mean()
    ema_slow   = df["Close"].ewm(span=slow, adjust=False).mean()
    macd       = ema_fast - ema_slow
    macd_sig   = macd.ewm(span=signal, adjust=False).mean()
    macd_hist  = macd - macd_sig
    return macd, macd_sig, macd_hist


def add_vwap(df: pd.DataFrame) -> pd.Series:
    """
    VWAP (Volume Weighted Average Price) — intraday only, resets each day.
    For daily candles, VWAP = typical price (no meaning across days).
    """
    typical_price = (df["High"] + df["Low"] + df["Close"]) / 3
    df = df.copy()
    df["_tp"] = typical_price
    df["_date"] = pd.to_datetime(df.index).date

    vwap_list = []
    for date, group in df.groupby("_date"):
        cumvol   = group["Volume"].cumsum()
        cumtpvol = (group["_tp"] * group["Volume"]).cumsum()
        vwap     = cumtpvol / cumvol
        vwap_list.append(vwap)

    return pd.concat(vwap_list).sort_index()


def compute_indicators(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Adds all technical indicators to the OHLCV DataFrame."""
    df = df.copy()

    df["ema_9"]  = add_ema(df, 9)
    df["ema_20"] = add_ema(df, 20)
    df["ema_50"] = add_ema(df, 50)
    df["rsi_14"] = add_rsi(df)

    df["macd"], df["macd_signal"], df["macd_hist"] = add_macd(df)

    # VWAP only for intraday
    if interval in ["15m", "1h"]:
        df["vwap"] = add_vwap(df)
    else:
        df["vwap"] = None

    return df


# ── DATA FETCHING ─────────────────────────────────────────────────────────────

def fetch_nifty_ohlcv(interval: str) -> pd.DataFrame:
    """
    Downloads Nifty 50 OHLCV data from Yahoo Finance.

    Returns:
        DataFrame with columns: timestamp, interval, open, high, low, close,
                                volume, ema_9, ema_20, ema_50, vwap,
                                rsi_14, macd, macd_signal, macd_hist
    """
    config = INTERVALS.get(interval)
    if not config:
        raise ValueError(f"Unsupported interval: {interval}. Choose from {list(INTERVALS.keys())}")

    print(f"📥 Fetching Nifty 50 {config['label']}...")

    ticker = yf.Ticker(NIFTY_TICKER)
    raw_df = ticker.history(period=config["period"], interval=interval)

    if raw_df.empty:
        print(f"⚠️  No data returned for interval={interval}")
        return pd.DataFrame()

    # Clean up
    raw_df = raw_df[["Open", "High", "Low", "Close", "Volume"]].copy()
    raw_df = raw_df.dropna()
    raw_df.index = pd.to_datetime(raw_df.index)

    # Remove timezone info for SQLite compatibility
    if raw_df.index.tz is not None:
        raw_df.index = raw_df.index.tz_convert("Asia/Kolkata").tz_localize(None)

    print(f"   Rows fetched: {len(raw_df)}")
    print(f"   Date range:   {raw_df.index[0].date()} → {raw_df.index[-1].date()}")

    # Compute indicators
    df_with_indicators = compute_indicators(raw_df, interval)

    # Flatten for storage
    result = pd.DataFrame({
        "timestamp":    df_with_indicators.index.strftime("%Y-%m-%d %H:%M:%S"),
        "interval":     interval,
        "open":         df_with_indicators["Open"].round(2),
        "high":         df_with_indicators["High"].round(2),
        "low":          df_with_indicators["Low"].round(2),
        "close":        df_with_indicators["Close"].round(2),
        "volume":       df_with_indicators["Volume"],
        "ema_9":        df_with_indicators["ema_9"].round(2),
        "ema_20":       df_with_indicators["ema_20"].round(2),
        "ema_50":       df_with_indicators["ema_50"].round(2),
        "vwap":         df_with_indicators["vwap"].round(2) if (df_with_indicators["vwap"].notna().any()) else None,
        "rsi_14":       df_with_indicators["rsi_14"].round(2),
        "macd":         df_with_indicators["macd"].round(4),
        "macd_signal":  df_with_indicators["macd_signal"].round(4),
        "macd_hist":    df_with_indicators["macd_hist"].round(4),
    })

    return result


# ── DATABASE STORAGE ──────────────────────────────────────────────────────────

def save_ohlcv(df: pd.DataFrame):
    """
    Saves OHLCV + indicator data to the nifty_ohlcv table.
    Uses INSERT OR IGNORE to skip duplicates.
    """
    if df.empty:
        print("⚠️  Nothing to save.")
        return

    conn   = get_connection()
    cursor = conn.cursor()

    rows_saved = 0
    for _, row in df.iterrows():
        cursor.execute("""
            INSERT OR IGNORE INTO nifty_ohlcv (
                timestamp, interval, open, high, low, close, volume,
                ema_9, ema_20, ema_50, vwap, rsi_14,
                macd, macd_signal, macd_hist
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            row["timestamp"], row["interval"],
            row["open"], row["high"], row["low"], row["close"], row["volume"],
            row["ema_9"], row["ema_20"], row["ema_50"],
            row.get("vwap"), row["rsi_14"],
            row["macd"], row["macd_signal"], row["macd_hist"]
        ))
        rows_saved += cursor.rowcount

    conn.commit()
    conn.close()
    print(f"💾 Saved {rows_saved} new OHLCV rows (interval: {df['interval'].iloc[0]})")


# ── UTILITIES ─────────────────────────────────────────────────────────────────

def get_latest_candles(interval: str = "15m", n: int = 100) -> pd.DataFrame:
    """
    Loads the latest N candles from the database for a given interval.
    Useful for live signal computation.
    """
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT * FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, conn, params=(interval, n))
    conn.close()
    return df.iloc[::-1].reset_index(drop=True)  # return in chronological order


def get_data_summary() -> dict:
    """Returns a summary of what data is in the database."""
    conn    = get_connection()
    cursor  = conn.cursor()
    summary = {}

    for interval in INTERVALS.keys():
        cursor.execute(
            "SELECT COUNT(*), MIN(timestamp), MAX(timestamp) FROM nifty_ohlcv WHERE interval = ?",
            (interval,)
        )
        row = cursor.fetchone()
        summary[interval] = {
            "rows":  row[0],
            "from":  row[1],
            "to":    row[2],
        }

    conn.close()
    return summary


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

def fetch_all():
    """Fetches all intervals and saves to database."""
    print("=" * 55)
    print("  Nifty 50 Historical Data Fetcher")
    print("=" * 55)

    for interval in INTERVALS.keys():
        print()
        df = fetch_nifty_ohlcv(interval)
        save_ohlcv(df)

    print("\n📊 Data Summary:")
    summary = get_data_summary()
    for interval, info in summary.items():
        print(f"   [{interval:4s}] {info['rows']:5d} rows | {info['from']} → {info['to']}")

    print("\n✅ All historical data fetched and saved!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nifty 50 Historical Data Fetcher")
    parser.add_argument(
        "--interval",
        choices=["1d", "1h", "15m", "all"],
        default="all",
        help="Which interval to fetch (default: all)"
    )
    args = parser.parse_args()

    if args.interval == "all":
        fetch_all()
    else:
        df = fetch_nifty_ohlcv(args.interval)
        save_ohlcv(df)
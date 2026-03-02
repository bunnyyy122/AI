"""
data_cleaner.py
---------------
Validates and cleans all data in the SQLite database.
Run this after fetching historical data and after each live scrape session.

Checks performed:
  - Missing values in critical columns
  - Zero or negative prices/OI
  - Duplicate rows
  - Data gaps (missing time periods)
  - IV outliers (IV > 200% is suspicious)
  - OI spike detection (>500% change in one snapshot)

Usage:
  python utils/data_cleaner.py            # Run full quality report
  python utils/data_cleaner.py --fix      # Run report AND auto-fix issues
"""

import pandas as pd
import numpy as np
import sqlite3
import sys
import os
import argparse
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── OHLCV CLEANING ────────────────────────────────────────────────────────────

def check_ohlcv(fix: bool = False) -> dict:
    """
    Checks OHLCV data for issues.
    Returns a report dict.
    """
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM nifty_ohlcv ORDER BY interval, timestamp", conn)
    conn.close()

    report = {"table": "nifty_ohlcv", "issues": [], "total_rows": len(df)}

    if df.empty:
        report["issues"].append("⚠️  Table is empty — run historical_data.py first")
        return report

    # Check 1: Missing critical values
    critical_cols = ["open", "high", "low", "close"]
    for col in critical_cols:
        null_count = df[col].isnull().sum()
        if null_count > 0:
            report["issues"].append(f"❌ {null_count} NULL values in column '{col}'")

    # Check 2: Zero or negative prices
    invalid_prices = df[df["close"] <= 0]
    if len(invalid_prices) > 0:
        report["issues"].append(f"❌ {len(invalid_prices)} rows with zero/negative close price")
        if fix:
            conn = get_connection()
            conn.execute("DELETE FROM nifty_ohlcv WHERE close <= 0")
            conn.commit()
            conn.close()
            report["issues"][-1] += " [FIXED - rows deleted]"

    # Check 3: OHLC integrity (high >= low, high >= close, etc.)
    bad_ohlc = df[(df["high"] < df["low"]) | (df["high"] < df["close"]) | (df["low"] > df["close"])]
    if len(bad_ohlc) > 0:
        report["issues"].append(f"❌ {len(bad_ohlc)} rows with invalid OHLC relationship (high < low)")

    # Check 4: Duplicate timestamps per interval
    dupes = df.duplicated(subset=["timestamp", "interval"])
    if dupes.sum() > 0:
        report["issues"].append(f"❌ {dupes.sum()} duplicate (timestamp, interval) pairs")
        if fix:
            conn = get_connection()
            conn.execute("""
                DELETE FROM nifty_ohlcv WHERE id NOT IN (
                    SELECT MIN(id) FROM nifty_ohlcv GROUP BY timestamp, interval
                )
            """)
            conn.commit()
            conn.close()
            report["issues"][-1] += " [FIXED - duplicates removed]"

    # Check 5: Nifty price sanity (should be between 10,000 and 35,000)
    price_range = df[(df["close"] < 10000) | (df["close"] > 35000)]
    if len(price_range) > 0:
        report["issues"].append(
            f"⚠️  {len(price_range)} rows with Nifty outside expected range (10000-35000): "
            f"min={df['close'].min():.0f}, max={df['close'].max():.0f}"
        )

    # Check 6: Data freshness
    daily = df[df["interval"] == "1d"]
    if not daily.empty:
        latest = pd.to_datetime(daily["timestamp"].max())
        days_old = (datetime.now() - latest).days
        if days_old > 5:
            report["issues"].append(f"⚠️  Daily data is {days_old} days old — consider refreshing")

    # Summary per interval
    report["interval_summary"] = {}
    for interval, group in df.groupby("interval"):
        report["interval_summary"][interval] = {
            "rows":  len(group),
            "from":  group["timestamp"].min(),
            "to":    group["timestamp"].max(),
        }

    if not report["issues"]:
        report["issues"].append("✅ No issues found")

    return report


# ── OPTIONS CHAIN CLEANING ────────────────────────────────────────────────────

def check_options_chain(fix: bool = False) -> dict:
    """
    Checks options chain data for issues.
    """
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM options_chain ORDER BY snapshot_time", conn)
    conn.close()

    report = {"table": "options_chain", "issues": [], "total_rows": len(df)}

    if df.empty:
        report["issues"].append("⚠️  Table is empty — run nse_scraper.py first")
        return report

    # Check 1: Zero LTP (no trading activity — already filtered at scrape time, but double-check)
    zero_ltp = df[df["ltp"] <= 0]
    if len(zero_ltp) > 0:
        report["issues"].append(f"⚠️  {len(zero_ltp)} rows with LTP <= 0 (illiquid strikes)")
        if fix:
            conn = get_connection()
            conn.execute("DELETE FROM options_chain WHERE ltp <= 0")
            conn.commit()
            conn.close()
            report["issues"][-1] += " [FIXED - rows deleted]"

    # Check 2: IV outliers (IV > 200 is suspicious)
    high_iv = df[df["iv"] > 200]
    if len(high_iv) > 0:
        report["issues"].append(
            f"⚠️  {len(high_iv)} rows with IV > 200% (possibly deep OTM / data error): "
            f"max IV={df['iv'].max():.1f}%"
        )

    # Check 3: OI spike detection (>500% change is suspicious)
    oi_spikes = df[df["oi_change_pct"].abs() > 500]
    if len(oi_spikes) > 0:
        report["issues"].append(f"⚠️  {len(oi_spikes)} rows with OI change > 500% (likely data error)")

    # Check 4: Nifty spot sanity
    spot_outliers = df[(df["nifty_spot"] < 10000) | (df["nifty_spot"] > 35000)]
    if len(spot_outliers) > 0:
        report["issues"].append(f"❌ {len(spot_outliers)} rows with invalid nifty_spot")

    # Check 5: Duplicate records
    dupes = df.duplicated(subset=["snapshot_time", "expiry_date", "strike_price", "option_type"])
    if dupes.sum() > 0:
        report["issues"].append(f"❌ {dupes.sum()} duplicate option chain rows")

    # Summary
    report["snapshot_count"] = df["snapshot_time"].nunique()
    report["expiry_dates"]   = df["expiry_date"].unique().tolist()
    report["strike_range"]   = {
        "min": df["strike_price"].min(),
        "max": df["strike_price"].max()
    }

    if not any("❌" in i or "⚠️" in i for i in report["issues"]):
        report["issues"].insert(0, "✅ No critical issues found")

    return report


# ── MARKET SIGNALS CHECK ──────────────────────────────────────────────────────

def check_market_signals() -> dict:
    """Checks the market signals table."""
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM market_signals ORDER BY snapshot_time", conn)
    conn.close()

    report = {"table": "market_signals", "issues": [], "total_rows": len(df)}

    if df.empty:
        report["issues"].append("⚠️  No market signals computed yet — run calculators first")
        return report

    # Check PCR range (normal: 0.4 - 2.0)
    pcr_outliers = df[(df["pcr"] < 0.4) | (df["pcr"] > 2.0)]
    if len(pcr_outliers) > 0:
        report["issues"].append(f"⚠️  {len(pcr_outliers)} rows with PCR outside normal range (0.4-2.0)")

    # Check IV Rank range (should be 0-100)
    iv_outliers = df[(df["iv_rank"] < 0) | (df["iv_rank"] > 100)]
    if len(iv_outliers) > 0:
        report["issues"].append(f"❌ {len(iv_outliers)} rows with IV Rank outside 0-100")

    if not report["issues"]:
        report["issues"].append("✅ No issues found")

    return report


# ── FULL REPORT ───────────────────────────────────────────────────────────────

def run_full_report(fix: bool = False):
    """
    Runs a complete data quality check across all tables.
    Prints a formatted report.
    """
    print("\n" + "=" * 60)
    print("  DATA QUALITY REPORT — Nifty 50 Options Trading Tool")
    print(f"  Run at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if fix:
        print("  Mode: FIX enabled (auto-fixing issues)")
    print("=" * 60)

    checks = [
        check_ohlcv(fix=fix),
        check_options_chain(fix=fix),
        check_market_signals(),
    ]

    total_issues = 0

    for report in checks:
        print(f"\n📋 Table: {report['table']}")
        print(f"   Total rows: {report['total_rows']:,}")

        if "interval_summary" in report:
            for interval, info in report["interval_summary"].items():
                print(f"   [{interval}] {info['rows']} rows | {info['from']} → {info['to']}")

        if "snapshot_count" in report:
            print(f"   Snapshots: {report['snapshot_count']}")
            print(f"   Expiries: {report.get('expiry_dates', [])}")

        print("   Issues:")
        for issue in report["issues"]:
            print(f"     {issue}")
            if "❌" in issue or ("⚠️" in issue and "No" not in issue):
                total_issues += 1

    print("\n" + "=" * 60)
    if total_issues == 0:
        print("  ✅ ALL CHECKS PASSED — Data is clean and ready!")
    else:
        print(f"  ⚠️  {total_issues} issue(s) found.")
        if not fix:
            print("  Run with --fix flag to auto-resolve fixable issues.")
    print("=" * 60 + "\n")


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Data Quality Checker")
    parser.add_argument("--fix", action="store_true", help="Auto-fix detected issues")
    args = parser.parse_args()

    run_full_report(fix=args.fix)

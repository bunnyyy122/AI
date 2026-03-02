"""
run_phase1.py
-------------
Master runner for Phase 1: Data Pipeline.

Run this script to execute all Phase 1 steps in the correct order:
  1. Create database and tables
  2. Fetch 2 years of historical Nifty price data
  3. Scrape live options chain (one snapshot)
  4. Run data quality check

Usage:
  python run_phase1.py

After this completes successfully, your database will have:
  - 2 years of daily Nifty 50 OHLCV data with indicators
  - 6 months of 1-hour Nifty candles
  - 60 days of 15-minute Nifty candles
  - 1 snapshot of live options chain data (OI, IV, PCR source data)
"""

import sys
import os
from datetime import datetime

# Make sure we can import from project root
sys.path.insert(0, os.path.dirname(__file__))


def step(n: int, title: str):
    print(f"\n{'=' * 55}")
    print(f"  STEP {n}: {title}")
    print(f"{'=' * 55}")


def run():
    print("\n" + "🚀 " * 18)
    print("  PHASE 1: Data Pipeline Setup")
    print(f"  Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🚀 " * 18)

    # ── STEP 1: Create Database ───────────────────────────────────────────────
    step(1, "Creating Database & Tables")
    try:
        from database import create_tables
        create_tables()
    except Exception as e:
        print(f"❌ Database creation failed: {e}")
        sys.exit(1)

    # ── STEP 2: Historical Data ───────────────────────────────────────────────
    step(2, "Fetching Historical Nifty 50 Price Data")
    print("This fetches 2 years of daily, 1-hour, and 15-min candles.")
    print("This may take 1-2 minutes...\n")
    try:
        from scrapers.historical_data import fetch_all
        fetch_all()
    except Exception as e:
        print(f"❌ Historical data fetch failed: {e}")
        print("   Make sure you have internet access and yfinance is installed.")
        print("   Try: pip install yfinance")
        sys.exit(1)

    # ── STEP 3: Live Options Chain Snapshot ───────────────────────────────────
    step(3, "Fetching Live NSE Options Chain")
    print("⚠️  This only works during market hours (9:15 AM - 3:30 PM IST, Mon-Fri)")
    print("   If market is closed, this step will be skipped.\n")

    from datetime import time as dtime
    now = datetime.now().time()
    market_open  = dtime(9, 15)
    market_close = dtime(15, 30)

    if market_open <= now <= market_close:
        try:
            from scrapers.nse_scraper import scrape_once
            df = scrape_once()
            print(f"✅ Options chain snapshot saved: {len(df)} rows")
        except Exception as e:
            print(f"⚠️  Options chain fetch failed: {e}")
            print("   This is not critical — it will work when you run it during market hours.")
    else:
        print(f"⏸️  Market is currently closed ({now.strftime('%H:%M')} IST)")
        print("   Run this during market hours to get live options data:")
        print("   python scrapers/nse_scraper.py")

    # ── STEP 4: Data Quality Check ────────────────────────────────────────────
    step(4, "Running Data Quality Check")
    try:
        from utils.data_cleaner import run_full_report
        run_full_report(fix=False)
    except Exception as e:
        print(f"⚠️  Data quality check failed: {e}")

    # ── DONE ──────────────────────────────────────────────────────────────────
    print("\n" + "✅ " * 18)
    print("  PHASE 1 COMPLETE!")
    print(f"  Finished at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    print("  What's in your database now:")
    print("    ✅ nifty_ohlcv   — 2 years of price data + indicators")
    print("    ✅ options_chain — Live snapshot (if market was open)")
    print("    ✅ market_signals — Ready for Phase 2 calculators")
    print()
    print("  Next steps:")
    print("    • To run live scraping every 15 min:")
    print("      python scrapers/nse_scraper.py --live")
    print()
    print("    • To check data quality anytime:")
    print("      python utils/data_cleaner.py")
    print()
    print("    • Ready for Phase 2? Build the calculators:")
    print("      PCR, Max Pain, IV Rank, SL/TP auto-calculator")
    print("✅ " * 18 + "\n")


if __name__ == "__main__":
    run()

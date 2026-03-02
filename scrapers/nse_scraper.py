"""
nse_scraper.py
--------------
Scrapes live Nifty 50 options chain data from NSE India.

What it fetches every 15 minutes (during market hours):
  - Strike prices (all available)
  - CE & PE: LTP, OI, OI Change, Volume, IV, Bid, Ask
  - Nifty spot price

Usage:
  python scrapers/nse_scraper.py             # Run once
  python scrapers/nse_scraper.py --live      # Run every 15 min during market hours
"""

import requests
import pandas as pd
import json
import time
import schedule
import argparse
import sys
import os
from datetime import datetime, time as dtime

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection, DB_PATH


# ── NSE API CONFIG ────────────────────────────────────────────────────────────

NSE_OC_URL = "https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY"
NSE_QUOTE_URL = "https://www.nseindia.com/api/quote-derivative?symbol=NIFTY"

# NSE requires browser-like headers to allow scraping
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.nseindia.com/option-chain",
    "Connection": "keep-alive",
    "sec-ch-ua": '"Chromium";v="123"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}

MARKET_OPEN  = dtime(9, 15)
MARKET_CLOSE = dtime(15, 30)


# ── SESSION MANAGEMENT ────────────────────────────────────────────────────────

def create_nse_session() -> requests.Session:
    """
    Creates a requests session with NSE cookies.
    NSE blocks requests without a valid cookie — this visits the homepage first.
    """
    session = requests.Session()
    session.headers.update(HEADERS)

    print("🔗 Initializing NSE session...")
    try:
        # Visit homepage to get cookies
        session.get("https://www.nseindia.com", timeout=10)
        time.sleep(1)  # brief pause before API call
        print("✅ NSE session ready")
    except requests.exceptions.RequestException as e:
        print(f"❌ Failed to connect to NSE: {e}")
        raise

    return session


# ── DATA FETCHING ─────────────────────────────────────────────────────────────

def fetch_options_chain(session: requests.Session) -> dict:
    """
    Fetches the full Nifty 50 options chain from NSE API.
    Returns raw JSON data.
    """
    try:
        response = session.get(NSE_OC_URL, timeout=15)
        response.raise_for_status()
        data = response.json()
        print(f"✅ Options chain fetched: {len(data.get('records', {}).get('data', []))} records")
        return data
    except requests.exceptions.HTTPError as e:
        print(f"❌ HTTP error fetching options chain: {e}")
        # Session may have expired — caller should recreate session
        raise
    except Exception as e:
        print(f"❌ Error fetching options chain: {e}")
        raise


# ── DATA PARSING ──────────────────────────────────────────────────────────────

def parse_options_chain(raw_data: dict) -> pd.DataFrame:
    """
    Parses raw NSE JSON into a clean DataFrame.

    Returns DataFrame with columns:
        expiry_date, strike_price, option_type,
        ltp, bid, ask, iv, delta, theta,
        oi, oi_change, oi_change_pct, volume, nifty_spot
    """
    records = raw_data.get("records", {})
    data    = records.get("data", [])
    spot    = records.get("underlyingValue", 0)

    rows = []

    for item in data:
        strike = item.get("strikePrice")
        expiry = item.get("expiryDate")

        # Process CE (Call)
        if "CE" in item:
            ce = item["CE"]
            rows.append(_extract_row(ce, strike, expiry, "CE", spot))

        # Process PE (Put)
        if "PE" in item:
            pe = item["PE"]
            rows.append(_extract_row(pe, strike, expiry, "PE", spot))

    df = pd.DataFrame(rows)
    df = df.dropna(subset=["ltp"])  # remove strikes with no trading activity
    df = df[df["ltp"] > 0]

    print(f"   Parsed {len(df)} rows | Nifty Spot: {spot}")
    return df


def _extract_row(option: dict, strike: float, expiry: str, opt_type: str, spot: float) -> dict:
    """Extracts a single CE or PE row from NSE data."""
    return {
        "expiry_date":    expiry,
        "strike_price":   strike,
        "option_type":    opt_type,
        "ltp":            option.get("lastPrice", 0),
        "bid":            option.get("bidprice", 0),
        "ask":            option.get("askPrice", 0),
        "iv":             option.get("impliedVolatility", 0),
        "delta":          option.get("delta", None),
        "theta":          option.get("theta", None),
        "oi":             option.get("openInterest", 0),
        "oi_change":      option.get("changeinOpenInterest", 0),
        "oi_change_pct":  option.get("pchangeinOpenInterest", 0),
        "volume":         option.get("totalTradedVolume", 0),
        "nifty_spot":     spot,
    }


# ── DATABASE STORAGE ──────────────────────────────────────────────────────────

def save_snapshot(df: pd.DataFrame, snapshot_time: str):
    """
    Saves a parsed options chain snapshot to the SQLite database.
    Uses INSERT OR IGNORE to avoid duplicates on the unique constraint.
    """
    conn = get_connection()
    cursor = conn.cursor()

    rows_inserted = 0

    for _, row in df.iterrows():
        cursor.execute("""
            INSERT OR IGNORE INTO options_chain (
                snapshot_time, expiry_date, strike_price, option_type,
                ltp, bid, ask, iv, delta, theta,
                oi, oi_change, oi_change_pct, volume, nifty_spot
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            snapshot_time,
            row["expiry_date"],
            row["strike_price"],
            row["option_type"],
            row["ltp"],
            row["bid"],
            row["ask"],
            row["iv"],
            row["delta"],
            row["theta"],
            row["oi"],
            row["oi_change"],
            row["oi_change_pct"],
            row["volume"],
            row["nifty_spot"],
        ))
        rows_inserted += cursor.rowcount

    conn.commit()
    conn.close()
    print(f"💾 Saved {rows_inserted} new rows to database at {snapshot_time}")


# ── MAIN SCRAPE FUNCTION ──────────────────────────────────────────────────────

def scrape_once(session: requests.Session = None) -> pd.DataFrame:
    """
    Performs one full scrape cycle:
    1. Fetch raw data from NSE
    2. Parse into DataFrame
    3. Save to SQLite
    Returns the DataFrame for inspection.
    """
    if session is None:
        session = create_nse_session()

    snapshot_time = datetime.now().strftime("%Y-%m-%d %H:%M:00")
    print(f"\n📡 Scraping options chain at {snapshot_time}")

    raw   = fetch_options_chain(session)
    df    = parse_options_chain(raw)
    save_snapshot(df, snapshot_time)

    return df


def is_market_open() -> bool:
    """Returns True if current time is within NSE market hours (9:15 AM - 3:30 PM)."""
    now = datetime.now().time()
    return MARKET_OPEN <= now <= MARKET_CLOSE


# ── LIVE SCHEDULER ────────────────────────────────────────────────────────────

def run_live():
    """
    Runs the scraper every 15 minutes during market hours.
    Automatically creates a new session if the old one expires.
    """
    print("🚀 Starting live options chain scraper (every 15 min, market hours only)")
    print(f"   Market hours: {MARKET_OPEN.strftime('%H:%M')} - {MARKET_CLOSE.strftime('%H:%M')}")

    session = create_nse_session()

    def job():
        nonlocal session
        if not is_market_open():
            print(f"⏸️  Market closed ({datetime.now().strftime('%H:%M')}) — skipping")
            return
        try:
            scrape_once(session)
        except Exception:
            # Session likely expired — recreate
            print("🔄 Recreating NSE session...")
            try:
                session = create_nse_session()
                scrape_once(session)
            except Exception as e:
                print(f"❌ Failed after session refresh: {e}")

    # Run immediately once, then every 15 minutes
    job()
    schedule.every(15).minutes.do(job)

    print("\n⏰ Scheduler running. Press Ctrl+C to stop.\n")
    while True:
        schedule.run_pending()
        time.sleep(30)


# ── UTILITIES ─────────────────────────────────────────────────────────────────

def get_latest_snapshot() -> pd.DataFrame:
    """Loads the most recent options chain snapshot from the database."""
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT * FROM options_chain
        WHERE snapshot_time = (SELECT MAX(snapshot_time) FROM options_chain)
    """, conn)
    conn.close()
    return df


def get_snapshot_at(timestamp: str) -> pd.DataFrame:
    """Loads the options chain snapshot at a specific time."""
    conn = get_connection()
    df = pd.read_sql_query(
        "SELECT * FROM options_chain WHERE snapshot_time = ?",
        conn, params=(timestamp,)
    )
    conn.close()
    return df


def list_snapshots() -> list:
    """Returns a list of all snapshot timestamps in the database."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT snapshot_time FROM options_chain ORDER BY snapshot_time DESC")
    times = [row["snapshot_time"] for row in cursor.fetchall()]
    conn.close()
    return times


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NSE Options Chain Scraper")
    parser.add_argument("--live", action="store_true", help="Run every 15 min during market hours")
    args = parser.parse_args()

    if args.live:
        run_live()
    else:
        df = scrape_once()
        print("\n📋 Sample data (first 10 rows):")
        print(df.head(10).to_string(index=False))
        print(f"\n📊 Total rows fetched: {len(df)}")
        print(f"📅 Expiry dates available: {df['expiry_date'].unique().tolist()}")

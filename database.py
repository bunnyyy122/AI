"""
database.py
-----------
Creates and manages the SQLite database for the Nifty 50 Options Trading Tool.
Run this FIRST before any other script.

Tables:
- options_chain    : Live options chain snapshots (OI, IV, LTP, etc.)
- nifty_ohlcv      : Historical Nifty 50 price data (OHLCV)
- market_signals   : Computed signals (PCR, Max Pain, IV Rank)
- trades_log       : Paper trade / live trade journal
"""

import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "nifty_trading.db")

def get_connection():
    """Returns a connection to the SQLite database."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # access columns by name
    return conn


def create_tables():
    """Creates all required tables if they don't already exist."""
    conn = get_connection()
    cursor = conn.cursor()

    # ── OPTIONS CHAIN TABLE ──────────────────────────────────────────────────
    # Stores a full snapshot of the NSE options chain every 15 minutes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS options_chain (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_time   TEXT NOT NULL,          -- '2024-04-01 09:30:00'
            expiry_date     TEXT NOT NULL,           -- '25-Apr-2024'
            strike_price    REAL NOT NULL,
            option_type     TEXT NOT NULL,           -- 'CE' or 'PE'

            -- Option pricing
            ltp             REAL,                   -- Last traded price
            bid             REAL,
            ask             REAL,
            iv              REAL,                   -- Implied Volatility (%)
            delta           REAL,
            theta           REAL,

            -- Open Interest
            oi              REAL,                   -- Open Interest
            oi_change       REAL,                   -- Change in OI from prev session
            oi_change_pct   REAL,                   -- % change in OI

            -- Volume
            volume          REAL,

            -- Nifty spot at time of snapshot
            nifty_spot      REAL,

            UNIQUE(snapshot_time, expiry_date, strike_price, option_type)
        )
    """)

    # ── NIFTY OHLCV TABLE ────────────────────────────────────────────────────
    # Stores Nifty 50 price candles (15-min and 1-hour)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS nifty_ohlcv (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            interval    TEXT NOT NULL,              -- '15m' or '1h' or '1d'
            open        REAL,
            high        REAL,
            low         REAL,
            close       REAL,
            volume      REAL,

            -- Technical indicators (populated after fetch)
            ema_9       REAL,
            ema_20      REAL,
            ema_50      REAL,
            vwap        REAL,
            rsi_14      REAL,
            macd        REAL,
            macd_signal REAL,
            macd_hist   REAL,

            UNIQUE(timestamp, interval)
        )
    """)

    # ── MARKET SIGNALS TABLE ─────────────────────────────────────────────────
    # Stores computed market signals per snapshot
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS market_signals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_time   TEXT NOT NULL UNIQUE,
            expiry_date     TEXT NOT NULL,

            -- Put-Call Ratio
            pcr             REAL,                   -- Total Put OI / Total Call OI
            pcr_signal      TEXT,                   -- 'BULLISH', 'BEARISH', 'NEUTRAL'

            -- Max Pain
            max_pain        REAL,                   -- Strike price of max pain
            nifty_spot      REAL,
            max_pain_diff   REAL,                   -- spot - max_pain

            -- IV Rank (0-100)
            iv_rank         REAL,
            iv_rank_signal  TEXT,                   -- 'LOW', 'MEDIUM', 'HIGH'

            -- ATM IV
            atm_iv          REAL,

            -- Total OI
            total_call_oi   REAL,
            total_put_oi    REAL
        )
    """)

    # ── IV HISTORY TABLE (for IV Rank calculation) ───────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS iv_history (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL UNIQUE,
            atm_iv      REAL
        )
    """)

    # ── TRADES LOG TABLE ─────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trades_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_time      TEXT,
            exit_time       TEXT,
            trade_type      TEXT,                   -- 'PAPER' or 'LIVE'
            direction       TEXT,                   -- 'CE' or 'PE'
            expiry_date     TEXT,
            strike_price    REAL,
            entry_premium   REAL,
            exit_premium    REAL,
            lot_size        INTEGER DEFAULT 50,
            margin_invested REAL,

            -- Auto-calculated levels
            sl_premium      REAL,                   -- Stop Loss premium level
            tp_premium      REAL,                   -- Target premium level

            -- AI model output at entry
            win_probability REAL,                   -- 0.0 to 1.0
            pcr_at_entry    REAL,
            iv_rank_at_entry REAL,

            -- Outcome
            outcome         TEXT,                   -- 'WIN', 'LOSS', 'OPEN'
            pnl             REAL,                   -- Profit or Loss in ₹
            notes           TEXT
        )
    """)

    conn.commit()
    conn.close()
    print("✅ Database created successfully at:", DB_PATH)
    print("   Tables: options_chain, nifty_ohlcv, market_signals, iv_history, trades_log")


if __name__ == "__main__":
    create_tables()

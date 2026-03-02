"""
iv_rank.py
----------
Computes IV Rank and IV Percentile for Nifty 50 options.

IV Rank  = (Current IV - 52-week Low IV) / (52-week High IV - 52-week Low IV) × 100
           Tells you WHERE current IV sits relative to its 1-year range.

IV Percentile = % of days in past year where IV was LOWER than today.
                More statistically accurate than IV Rank.

Signals:
  IV Rank  0–30  → LOW     ✅ BUY options (cheap premiums)
  IV Rank 30–60  → MEDIUM  ⚠️ Trade cautiously
  IV Rank 60–100 → HIGH    ❌ AVOID buying options (expensive premiums)

Usage:
  python utils/iv_rank.py
"""

import pandas as pd
import numpy as np
import sys, os
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── THRESHOLDS ────────────────────────────────────────────────────────────────

IV_LOW_THRESHOLD    = 30   # Below = cheap options, good to buy
IV_MEDIUM_THRESHOLD = 60   # Above = expensive options, avoid buying


# ── CORE CALCULATION ──────────────────────────────────────────────────────────

def get_atm_iv(df: pd.DataFrame) -> float:
    """
    Gets the ATM (At The Money) IV from an options chain snapshot.
    ATM = strike closest to current Nifty spot price.
    Returns average of ATM CE IV and ATM PE IV.
    """
    if df.empty or "nifty_spot" not in df.columns:
        return None

    spot = df["nifty_spot"].iloc[0]

    # Find ATM strike (closest to spot)
    strikes     = df["strike_price"].unique()
    atm_strike  = min(strikes, key=lambda x: abs(x - spot))

    atm_data = df[df["strike_price"] == atm_strike]
    atm_ce   = atm_data[atm_data["option_type"] == "CE"]["iv"].values
    atm_pe   = atm_data[atm_data["option_type"] == "PE"]["iv"].values

    ivs = []
    if len(atm_ce) > 0 and atm_ce[0] > 0:
        ivs.append(atm_ce[0])
    if len(atm_pe) > 0 and atm_pe[0] > 0:
        ivs.append(atm_pe[0])

    return round(np.mean(ivs), 2) if ivs else None


def compute_iv_rank(current_iv: float, iv_history: list) -> dict:
    """
    Computes IV Rank and IV Percentile.

    Args:
        current_iv: Today's ATM IV (%)
        iv_history: List of past IV values (last 252 trading days = ~1 year)

    Returns:
        dict with iv_rank, iv_percentile, signal, stats
    """
    if not iv_history or len(iv_history) < 20:
        return {
            "error": f"Insufficient IV history ({len(iv_history)} days). Need at least 20 days.",
            "current_iv": current_iv
        }

    iv_array = np.array([v for v in iv_history if v and v > 0])

    iv_52w_high = float(np.max(iv_array))
    iv_52w_low  = float(np.min(iv_array))
    iv_avg      = float(np.mean(iv_array))

    # IV Rank
    if iv_52w_high == iv_52w_low:
        iv_rank = 50.0  # can't compute, default to middle
    else:
        iv_rank = ((current_iv - iv_52w_low) / (iv_52w_high - iv_52w_low)) * 100

    iv_rank = round(max(0, min(100, iv_rank)), 1)  # clamp 0-100

    # IV Percentile (% of days where IV was lower than today)
    iv_percentile = round((np.sum(iv_array < current_iv) / len(iv_array)) * 100, 1)

    # Signal
    if iv_rank < IV_LOW_THRESHOLD:
        signal      = "LOW"
        signal_msg  = f"IV Rank {iv_rank:.0f}% — Options are CHEAP ✅ Good time to BUY options."
        recommendation = "BUY"
        color       = "GREEN"
    elif iv_rank < IV_MEDIUM_THRESHOLD:
        signal      = "MEDIUM"
        signal_msg  = f"IV Rank {iv_rank:.0f}% — Options are FAIRLY priced ⚠️ Trade with caution."
        recommendation = "NEUTRAL"
        color       = "YELLOW"
    else:
        signal      = "HIGH"
        signal_msg  = f"IV Rank {iv_rank:.0f}% — Options are EXPENSIVE ❌ Avoid buying. Consider spreads."
        recommendation = "AVOID_BUYING"
        color       = "RED"

    return {
        "current_iv":      current_iv,
        "iv_rank":         iv_rank,
        "iv_percentile":   iv_percentile,
        "iv_52w_high":     round(iv_52w_high, 2),
        "iv_52w_low":      round(iv_52w_low, 2),
        "iv_avg":          round(iv_avg, 2),
        "signal":          signal,
        "signal_message":  signal_msg,
        "recommendation":  recommendation,
        "color":           color,
        "history_days":    len(iv_array),
    }


def compute_iv_rank_from_db() -> dict:
    """
    Loads IV history from database, gets current IV, computes IV Rank.
    """
    conn = get_connection()

    # Get current ATM IV from latest options chain snapshot
    df_chain = pd.read_sql_query(
        """SELECT * FROM options_chain
           WHERE snapshot_time = (SELECT MAX(snapshot_time) FROM options_chain)""",
        conn
    )

    # Get IV history
    df_history = pd.read_sql_query(
        "SELECT date, atm_iv FROM iv_history ORDER BY date DESC LIMIT 252",
        conn
    )

    conn.close()

    if df_chain.empty:
        return {"error": "No options chain data. Run nse_scraper.py first."}

    current_iv = get_atm_iv(df_chain)
    if not current_iv:
        return {"error": "Could not compute ATM IV from latest snapshot."}

    # Save today's IV to history
    save_iv_to_history(current_iv)

    iv_list = df_history["atm_iv"].tolist() if not df_history.empty else []
    if current_iv not in iv_list:
        iv_list.insert(0, current_iv)

    result = compute_iv_rank(current_iv, iv_list)
    result["snapshot_time"] = df_chain["snapshot_time"].iloc[0]
    return result


def save_iv_to_history(iv_value: float):
    """Saves today's IV to the iv_history table."""
    today = datetime.now().strftime("%Y-%m-%d")
    conn  = get_connection()
    conn.execute(
        "INSERT OR IGNORE INTO iv_history (date, atm_iv) VALUES (?, ?)",
        (today, iv_value)
    )
    conn.commit()
    conn.close()


def save_iv_rank_to_db(result: dict):
    """Saves IV Rank to market_signals table."""
    if "error" in result or "snapshot_time" not in result:
        return

    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO market_signals (snapshot_time, iv_rank, iv_rank_signal, atm_iv)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(snapshot_time) DO UPDATE SET
            iv_rank=excluded.iv_rank,
            iv_rank_signal=excluded.iv_rank_signal,
            atm_iv=excluded.atm_iv
    """, (
        result["snapshot_time"],
        result["iv_rank"],
        result["signal"],
        result["current_iv"],
    ))
    conn.commit()
    conn.close()


def print_iv_rank_report(result: dict):
    """Prints a formatted IV Rank report."""
    if "error" in result:
        print(f"❌ IV Rank Error: {result['error']}")
        if "current_iv" in result:
            print(f"   Current IV: {result['current_iv']}")
        return

    icons = {"LOW": "🟢", "MEDIUM": "🟡", "HIGH": "🔴"}
    icon  = icons.get(result["signal"], "⚪")

    print("\n" + "=" * 55)
    print("  IV RANK ANALYSIS")
    print("=" * 55)
    print(f"  Snapshot Time   : {result.get('snapshot_time', 'N/A')}")
    print(f"  Current ATM IV  : {result['current_iv']:.1f}%")
    print(f"  52W High IV     : {result['iv_52w_high']:.1f}%")
    print(f"  52W Low IV      : {result['iv_52w_low']:.1f}%")
    print(f"  52W Avg IV      : {result['iv_avg']:.1f}%")
    print(f"  IV Rank         : {result['iv_rank']:.1f}%")
    print(f"  IV Percentile   : {result['iv_percentile']:.1f}%")
    print(f"  Signal          : {icon} {result['signal']}")
    print(f"  Recommendation  : {result['signal_message']}")
    print(f"  History Used    : {result['history_days']} trading days")

    # Visual bar
    rank = int(result['iv_rank'])
    bar  = "█" * (rank // 5) + "░" * (20 - rank // 5)
    print(f"\n  IV Rank Bar: [{bar}] {rank}%")
    print(f"              0%    LOW    30%   MED   60%   HIGH  100%")
    print("=" * 55)


if __name__ == "__main__":
    result = compute_iv_rank_from_db()
    print_iv_rank_report(result)
    save_iv_rank_to_db(result)

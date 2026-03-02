"""
max_pain.py
-----------
Calculates Max Pain for Nifty 50 options.

Max Pain = Strike price at which option writers (sellers) lose the LEAST money.
           Price tends to gravitate toward max pain near expiry (especially Wed/Thu).

How it works:
  For each possible strike price S:
    pain = Sum of all Call OI × max(0, S - strike) +
           Sum of all Put OI  × max(0, strike - S)
  Max Pain = strike with MINIMUM total pain

Usage:
  python utils/max_pain.py
"""

import pandas as pd
import numpy as np
import sys, os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── CORE CALCULATION ──────────────────────────────────────────────────────────

def compute_max_pain(df: pd.DataFrame) -> dict:
    """
    Computes Max Pain from an options chain DataFrame.

    Args:
        df: DataFrame with strike_price, option_type, oi columns

    Returns:
        dict with max_pain, pain_table, nifty_spot, distance info
    """
    if df.empty:
        return {"error": "No data provided"}

    calls = df[df["option_type"] == "CE"][["strike_price", "oi"]].copy()
    puts  = df[df["option_type"] == "PE"][["strike_price", "oi"]].copy()

    all_strikes = sorted(df["strike_price"].unique())
    nifty_spot  = df["nifty_spot"].iloc[0] if "nifty_spot" in df.columns else None

    pain_data = []

    for s in all_strikes:
        # Call pain: all call holders lose if spot < their strike
        call_pain = calls.apply(
            lambda row: row["oi"] * max(0, s - row["strike_price"]), axis=1
        ).sum()

        # Put pain: all put holders lose if spot > their strike
        put_pain = puts.apply(
            lambda row: row["oi"] * max(0, row["strike_price"] - s), axis=1
        ).sum()

        total_pain = call_pain + put_pain
        pain_data.append({
            "strike": s,
            "call_pain": call_pain,
            "put_pain": put_pain,
            "total_pain": total_pain
        })

    pain_df   = pd.DataFrame(pain_data)
    max_pain_row = pain_df.loc[pain_df["total_pain"].idxmin()]
    max_pain  = max_pain_row["strike"]

    # Distance from spot to max pain
    distance       = None
    distance_pct   = None
    direction       = None
    expiry_warning = False

    if nifty_spot:
        distance     = round(nifty_spot - max_pain, 2)
        distance_pct = round((distance / nifty_spot) * 100, 2)
        direction    = "ABOVE" if nifty_spot > max_pain else "BELOW"

        # Check day of week for expiry warning
        today = datetime.now().weekday()  # 0=Mon, 3=Thu
        if today in [2, 3]:  # Wednesday or Thursday
            expiry_warning = True

    # Top 5 strikes with highest combined OI (key support/resistance)
    combined = df.groupby("strike_price")["oi"].sum().reset_index()
    combined.columns = ["strike", "total_oi"]
    top_oi_strikes = combined.nlargest(5, "total_oi").to_dict("records")

    return {
        "max_pain":         float(max_pain),
        "nifty_spot":       float(nifty_spot) if nifty_spot else None,
        "distance":         distance,
        "distance_pct":     distance_pct,
        "spot_direction":   direction,
        "expiry_warning":   expiry_warning,
        "top_oi_strikes":   top_oi_strikes,
        "pain_table":       pain_df.round(0).to_dict("records"),
        "expiry_date":      df["expiry_date"].iloc[0] if "expiry_date" in df.columns else None,
    }


def compute_max_pain_from_db(snapshot_time: str = None) -> dict:
    """
    Loads options chain from DB and computes max pain.
    Uses latest snapshot if no time provided.
    """
    conn = get_connection()
    if snapshot_time:
        df = pd.read_sql_query(
            "SELECT * FROM options_chain WHERE snapshot_time = ?",
            conn, params=(snapshot_time,)
        )
    else:
        df = pd.read_sql_query(
            """SELECT * FROM options_chain
               WHERE snapshot_time = (SELECT MAX(snapshot_time) FROM options_chain)""",
            conn
        )
    conn.close()

    if df.empty:
        return {"error": "No options chain data. Run nse_scraper.py first."}

    result = compute_max_pain(df)
    result["snapshot_time"] = df["snapshot_time"].iloc[0]
    return result


def save_max_pain_to_db(result: dict):
    """Saves max pain to market_signals table."""
    if "error" in result:
        return

    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO market_signals (snapshot_time, expiry_date, max_pain, nifty_spot, max_pain_diff)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_time) DO UPDATE SET
            max_pain=excluded.max_pain,
            nifty_spot=excluded.nifty_spot,
            max_pain_diff=excluded.max_pain_diff
    """, (
        result["snapshot_time"],
        result.get("expiry_date"),
        result["max_pain"],
        result.get("nifty_spot"),
        result.get("distance"),
    ))
    conn.commit()
    conn.close()


def print_max_pain_report(result: dict):
    """Prints a formatted Max Pain report."""
    if "error" in result:
        print(f"❌ Max Pain Error: {result['error']}")
        return

    print("\n" + "=" * 55)
    print("  MAX PAIN ANALYSIS")
    print("=" * 55)
    print(f"  Snapshot Time : {result.get('snapshot_time', 'N/A')}")
    print(f"  Expiry        : {result.get('expiry_date', 'N/A')}")
    print(f"  Nifty Spot    : {result['nifty_spot']:,.2f}" if result['nifty_spot'] else "  Nifty Spot : N/A")
    print(f"  Max Pain      : {result['max_pain']:,.0f}")

    if result['distance'] is not None:
        arrow = "⬆️" if result['spot_direction'] == "ABOVE" else "⬇️"
        print(f"  Spot vs Pain  : {arrow} Spot is {abs(result['distance']):.0f} pts {result['spot_direction']} max pain ({result['distance_pct']:+.2f}%)")

        if abs(result['distance_pct']) > 2:
            print(f"  Magnetic Pull : ⚠️  Spot is far from max pain — expect gravitational pull toward {result['max_pain']:.0f}")
        else:
            print(f"  Magnetic Pull : ✅ Spot is close to max pain — low expiry risk")

    if result['expiry_warning']:
        print(f"\n  ⚠️  EXPIRY WARNING: Today is Wed/Thu — theta decay is high!")
        print(f"     Avoid buying options. Price likely to pin near {result['max_pain']:.0f}")

    print("\n  🏔️  Top 5 Strikes by Combined OI (Key Levels):")
    for r in result.get("top_oi_strikes", []):
        marker = " ← MAX PAIN" if r["strike"] == result["max_pain"] else ""
        print(f"     {r['strike']:>8.0f}  |  Total OI: {r['total_oi']:>12,.0f}{marker}")

    print("=" * 55)


if __name__ == "__main__":
    result = compute_max_pain_from_db()
    print_max_pain_report(result)
    save_max_pain_to_db(result)

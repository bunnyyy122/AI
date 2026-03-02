"""
pcr_calculator.py
-----------------
Computes Put-Call Ratio (PCR) from options chain data.

PCR = Total Put OI / Total Call OI

Signals:
  PCR > 1.2  → BULLISH  (too many puts = oversold = reversal up likely)
  PCR < 0.8  → BEARISH  (too many calls = overbought = reversal down likely)
  PCR 0.8-1.2 → NEUTRAL (sideways, avoid trading)

Usage:
  python utils/pcr_calculator.py              # compute from latest snapshot
  python utils/pcr_calculator.py --all        # compute for all snapshots
"""

import pandas as pd
import sys, os, argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── THRESHOLDS ────────────────────────────────────────────────────────────────

PCR_BULLISH_THRESHOLD = 1.2   # Above this = bullish sentiment
PCR_BEARISH_THRESHOLD = 0.8   # Below this = bearish sentiment


# ── CORE CALCULATION ──────────────────────────────────────────────────────────

def compute_pcr(df: pd.DataFrame) -> dict:
    """
    Computes PCR from an options chain DataFrame.

    Args:
        df: DataFrame with columns option_type, oi, expiry_date, strike_price

    Returns:
        dict with pcr, signal, total_call_oi, total_put_oi, breakdown by expiry
    """
    if df.empty:
        return {"error": "No data provided"}

    # Use nearest expiry only (weekly)
    nearest_expiry = df["expiry_date"].iloc[0] if "expiry_date" in df.columns else None

    calls = df[df["option_type"] == "CE"]
    puts  = df[df["option_type"] == "PE"]

    total_call_oi = calls["oi"].sum()
    total_put_oi  = puts["oi"].sum()

    if total_call_oi == 0:
        return {"error": "No call OI data found"}

    pcr = round(total_put_oi / total_call_oi, 3)

    # Generate signal
    if pcr > PCR_BULLISH_THRESHOLD:
        signal     = "BULLISH"
        signal_msg = f"PCR {pcr:.2f} > {PCR_BULLISH_THRESHOLD} → Market oversold with puts. Expect upside. Consider CE."
        color      = "GREEN"
    elif pcr < PCR_BEARISH_THRESHOLD:
        signal     = "BEARISH"
        signal_msg = f"PCR {pcr:.2f} < {PCR_BEARISH_THRESHOLD} → Market overbought with calls. Expect downside. Consider PE."
        color      = "RED"
    else:
        signal     = "NEUTRAL"
        signal_msg = f"PCR {pcr:.2f} is between {PCR_BEARISH_THRESHOLD}-{PCR_BULLISH_THRESHOLD} → Sideways market. Avoid directional trades."
        color      = "YELLOW"

    # Top 5 strikes by OI change (fresh buildup = smart money moving)
    top_call_buildup = (
        calls.nlargest(5, "oi_change")[["strike_price", "oi", "oi_change", "iv"]]
        .round(2).to_dict("records")
    )
    top_put_buildup = (
        puts.nlargest(5, "oi_change")[["strike_price", "oi", "oi_change", "iv"]]
        .round(2).to_dict("records")
    )

    return {
        "pcr":              pcr,
        "signal":           signal,
        "signal_message":   signal_msg,
        "color":            color,
        "total_call_oi":    int(total_call_oi),
        "total_put_oi":     int(total_put_oi),
        "nearest_expiry":   nearest_expiry,
        "top_call_buildup": top_call_buildup,
        "top_put_buildup":  top_put_buildup,
    }


def compute_pcr_for_snapshot(snapshot_time: str = None) -> dict:
    """
    Computes PCR from the database for a given snapshot time.
    If no snapshot_time given, uses the latest snapshot.
    """
    conn = get_connection()

    if snapshot_time:
        df = pd.read_sql_query(
            "SELECT * FROM options_chain WHERE snapshot_time = ? ORDER BY expiry_date, strike_price",
            conn, params=(snapshot_time,)
        )
    else:
        df = pd.read_sql_query(
            """SELECT * FROM options_chain
               WHERE snapshot_time = (SELECT MAX(snapshot_time) FROM options_chain)
               ORDER BY expiry_date, strike_price""",
            conn
        )
    conn.close()

    if df.empty:
        return {"error": "No options chain data in database. Run nse_scraper.py first."}

    snapshot_time = df["snapshot_time"].iloc[0]
    result = compute_pcr(df)
    result["snapshot_time"] = snapshot_time
    return result


def save_pcr_to_db(result: dict):
    """Saves PCR result to market_signals table."""
    if "error" in result:
        return

    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO market_signals (
            snapshot_time, expiry_date, pcr, pcr_signal,
            total_call_oi, total_put_oi
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_time) DO UPDATE SET
            pcr=excluded.pcr,
            pcr_signal=excluded.pcr_signal,
            total_call_oi=excluded.total_call_oi,
            total_put_oi=excluded.total_put_oi
    """, (
        result["snapshot_time"],
        result.get("nearest_expiry"),
        result["pcr"],
        result["signal"],
        result["total_call_oi"],
        result["total_put_oi"],
    ))
    conn.commit()
    conn.close()


def print_pcr_report(result: dict):
    """Prints a formatted PCR report."""
    if "error" in result:
        print(f"❌ PCR Error: {result['error']}")
        return

    icons = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"}
    icon  = icons.get(result["signal"], "⚪")

    print("\n" + "=" * 55)
    print("  PUT-CALL RATIO (PCR) ANALYSIS")
    print("=" * 55)
    print(f"  Snapshot Time : {result.get('snapshot_time', 'N/A')}")
    print(f"  Expiry        : {result.get('nearest_expiry', 'N/A')}")
    print(f"  Total Call OI : {result['total_call_oi']:,}")
    print(f"  Total Put OI  : {result['total_put_oi']:,}")
    print(f"  PCR           : {result['pcr']:.3f}")
    print(f"  Signal        : {icon} {result['signal']}")
    print(f"  Interpretation: {result['signal_message']}")

    print("\n  📈 Top 5 Call OI Buildup (Fresh Resistance):")
    for r in result.get("top_call_buildup", []):
        print(f"     Strike {r['strike_price']:.0f} | OI: {r['oi']:,.0f} | Change: +{r['oi_change']:,.0f} | IV: {r['iv']:.1f}%")

    print("\n  📉 Top 5 Put OI Buildup (Fresh Support):")
    for r in result.get("top_put_buildup", []):
        print(f"     Strike {r['strike_price']:.0f} | OI: {r['oi']:,.0f} | Change: +{r['oi_change']:,.0f} | IV: {r['iv']:.1f}%")

    print("=" * 55)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="Compute PCR for all snapshots")
    args = parser.parse_args()

    result = compute_pcr_for_snapshot()
    print_pcr_report(result)
    save_pcr_to_db(result)

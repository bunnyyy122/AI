"""
support_resistance.py
---------------------
Automatically detects Support and Resistance levels from Nifty price data.

Method: Swing High / Swing Low detection
  - Swing High: candle whose high is the highest among N candles on each side
  - Swing Low:  candle whose low is the lowest among N candles on each side
  - Levels that have been tested 2+ times are stronger

Also detects:
  - Nearest support below current price
  - Nearest resistance above current price
  - Risk distance (how far SL would need to be)

Usage:
  from utils.support_resistance import get_sr_levels
"""

import pandas as pd
import numpy as np
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── CONFIG ────────────────────────────────────────────────────────────────────

SWING_LOOKBACK    = 5      # candles on each side to confirm a swing
CLUSTER_ZONE_PCT  = 0.002  # levels within 0.2% are treated as same zone
MAX_LEVELS        = 5      # max S/R levels to return


# ── CORE DETECTION ────────────────────────────────────────────────────────────

def detect_swing_highs_lows(df: pd.DataFrame, lookback: int = SWING_LOOKBACK):
    """
    Detects swing highs and lows using a rolling window.

    A swing high = local maximum (no higher high within ±lookback candles)
    A swing low  = local minimum (no lower low within ±lookback candles)
    """
    swing_highs = []
    swing_lows  = []

    for i in range(lookback, len(df) - lookback):
        window_highs = df["high"].iloc[i - lookback: i + lookback + 1]
        window_lows  = df["low"].iloc[i - lookback: i + lookback + 1]

        if df["high"].iloc[i] == window_highs.max():
            swing_highs.append({
                "price":     df["high"].iloc[i],
                "timestamp": df["timestamp"].iloc[i],
                "type":      "resistance"
            })

        if df["low"].iloc[i] == window_lows.min():
            swing_lows.append({
                "price":     df["low"].iloc[i],
                "timestamp": df["timestamp"].iloc[i],
                "type":      "support"
            })

    return swing_highs, swing_lows


def cluster_levels(levels: list, zone_pct: float = CLUSTER_ZONE_PCT) -> list:
    """
    Groups nearby price levels into clusters (zones).
    Levels within zone_pct% of each other are merged.
    Returns clusters sorted by strength (touch count).
    """
    if not levels:
        return []

    sorted_levels = sorted(levels, key=lambda x: x["price"])
    clusters = []
    current_cluster = [sorted_levels[0]]

    for level in sorted_levels[1:]:
        prev_price = current_cluster[-1]["price"]
        if abs(level["price"] - prev_price) / prev_price <= zone_pct:
            current_cluster.append(level)
        else:
            clusters.append(current_cluster)
            current_cluster = [level]
    clusters.append(current_cluster)

    result = []
    for cluster in clusters:
        avg_price   = np.mean([c["price"] for c in cluster])
        touch_count = len(cluster)
        strength    = "STRONG" if touch_count >= 3 else "MODERATE" if touch_count == 2 else "WEAK"
        result.append({
            "price":       round(avg_price, 2),
            "touch_count": touch_count,
            "strength":    strength,
            "type":        cluster[0]["type"],
        })

    return sorted(result, key=lambda x: x["touch_count"], reverse=True)


def compute_sr_levels(df: pd.DataFrame) -> dict:
    """
    Full Support/Resistance computation.

    Args:
        df: DataFrame with high, low, close, timestamp columns

    Returns:
        dict with support levels, resistance levels, nearest levels
    """
    if df.empty or len(df) < SWING_LOOKBACK * 2 + 1:
        return {"error": f"Need at least {SWING_LOOKBACK * 2 + 1} candles for S/R detection"}

    current_price = df["close"].iloc[-1]

    swing_highs, swing_lows = detect_swing_highs_lows(df)

    resistance_levels = cluster_levels(swing_highs)[:MAX_LEVELS]
    support_levels    = cluster_levels(swing_lows)[:MAX_LEVELS]

    # Find nearest levels to current price
    res_above = [r for r in resistance_levels if r["price"] > current_price]
    sup_below = [s for s in support_levels if s["price"] < current_price]

    nearest_resistance = min(res_above, key=lambda x: x["price"]) if res_above else None
    nearest_support    = max(sup_below, key=lambda x: x["price"]) if sup_below else None

    # Risk zones
    resistance_dist_pts = None
    resistance_dist_pct = None
    support_dist_pts    = None
    support_dist_pct    = None

    if nearest_resistance:
        resistance_dist_pts = round(nearest_resistance["price"] - current_price, 2)
        resistance_dist_pct = round(resistance_dist_pts / current_price * 100, 2)

    if nearest_support:
        support_dist_pts = round(current_price - nearest_support["price"], 2)
        support_dist_pct = round(support_dist_pts / current_price * 100, 2)

    # Signal based on position between S/R
    signal = "NEUTRAL"
    msg    = "Price is between support and resistance."

    if nearest_resistance and resistance_dist_pct and resistance_dist_pct < 0.3:
        signal = "AT RESISTANCE"
        msg    = f"⚠️  Price is within {resistance_dist_pct:.2f}% of resistance at {nearest_resistance['price']:.0f}. Avoid CE entries here."
    elif nearest_support and support_dist_pct and support_dist_pct < 0.3:
        signal = "AT SUPPORT"
        msg    = f"✅ Price is within {support_dist_pct:.2f}% of support at {nearest_support['price']:.0f}. CE entry zone if other signals confirm."
    elif nearest_resistance and nearest_support:
        range_pct = (nearest_resistance["price"] - nearest_support["price"]) / current_price * 100
        msg = f"Price has {support_dist_pct:.2f}% cushion above support and {resistance_dist_pct:.2f}% room to resistance."

    return {
        "signal":               signal,
        "message":              msg,
        "current_price":        round(current_price, 2),
        "resistance_levels":    resistance_levels,
        "support_levels":       support_levels,
        "nearest_resistance":   nearest_resistance,
        "nearest_support":      nearest_support,
        "resistance_dist_pts":  resistance_dist_pts,
        "resistance_dist_pct":  resistance_dist_pct,
        "support_dist_pts":     support_dist_pts,
        "support_dist_pct":     support_dist_pct,
        "candles_analyzed":     len(df),
        "timestamp":            str(df["timestamp"].iloc[-1]),
    }


def get_sr_levels(interval: str = "1h", n_candles: int = 100) -> dict:
    """Loads candles from DB and returns S/R levels."""
    conn = get_connection()
    df = pd.read_sql_query("""
        SELECT timestamp, high, low, close
        FROM nifty_ohlcv
        WHERE interval = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, conn, params=(interval, n_candles))
    conn.close()

    if df.empty:
        return {"error": f"No {interval} candle data found."}

    df = df.iloc[::-1].reset_index(drop=True)
    result = compute_sr_levels(df)
    result["interval"] = interval
    return result


def print_sr_report(result: dict):
    if "error" in result:
        print(f"  ❌ S/R: {result['error']}")
        return

    print(f"  S/R Signal          : {result['message']}")
    print(f"  Current Price       : {result['current_price']}")

    if result["nearest_resistance"]:
        r = result["nearest_resistance"]
        print(f"  Nearest Resistance  : {r['price']:.0f} ({result['resistance_dist_pct']:+.2f}%, {r['strength']}, {r['touch_count']} touches)")

    if result["nearest_support"]:
        s = result["nearest_support"]
        print(f"  Nearest Support     : {s['price']:.0f} ({result['support_dist_pct']:+.2f}%, {s['strength']}, {s['touch_count']} touches)")

    print(f"\n  📊 All Resistance Levels:")
    for r in result.get("resistance_levels", []):
        print(f"     {r['price']:>8.0f}  [{r['strength']:8s}]  {r['touch_count']} touches")

    print(f"\n  📊 All Support Levels:")
    for s in result.get("support_levels", []):
        print(f"     {s['price']:>8.0f}  [{s['strength']:8s}]  {s['touch_count']} touches")

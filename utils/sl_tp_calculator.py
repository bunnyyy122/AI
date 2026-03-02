"""
sl_tp_calculator.py
-------------------
Automatically calculates Stop Loss and Take Profit levels
based on your exact trading parameters:
  - Max Loss : 1% of invested margin
  - RR Ratio : 2:1 (risk 1 → target 2)

Also recommends lot size and checks if the trade is viable.

Example:
  Margin = ₹1,00,000 → Max Loss = ₹1,000
  Entry Premium = ₹100, Lot Size = 50
  Cost per lot = ₹5,000
  SL = entry - (1000/50) = 100 - 20 = ₹80
  TP = entry + (2000/50) = 100 + 40 = ₹140

Usage:
  python utils/sl_tp_calculator.py
  python utils/sl_tp_calculator.py --margin 100000 --entry 120 --lots 1
"""

import sys, os, argparse
from dataclasses import dataclass
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database import get_connection


# ── CONFIG ────────────────────────────────────────────────────────────────────

NIFTY_LOT_SIZE       = 50    # Nifty 50 standard lot size (shares per lot)
MAX_LOSS_PCT         = 0.01  # 1% of margin
REWARD_TO_RISK_RATIO = 2.0   # 2:1 RR


# ── DATA CLASS ────────────────────────────────────────────────────────────────

@dataclass
class TradeSetup:
    """Holds all calculated values for a trade setup."""
    # Inputs
    margin:          float
    entry_premium:   float
    lots:            int
    direction:       str       # 'CE' or 'PE'
    strike:          Optional[float]
    expiry:          Optional[str]

    # Calculated
    lot_size:        int
    total_cost:      float     # entry_premium × lots × lot_size
    max_loss_rs:     float     # 1% of margin
    max_profit_rs:   float     # 2× max_loss
    sl_premium:      float     # premium at stop loss
    tp_premium:      float     # premium at take profit
    sl_points:       float     # how much premium drops to SL
    tp_points:       float     # how much premium rises to TP
    sl_pct:          float     # SL as % of entry
    tp_pct:          float     # TP as % of entry
    is_viable:       bool      # is the trade worth taking?
    viability_reason: str      # reason if not viable


# ── CORE CALCULATION ──────────────────────────────────────────────────────────

def calculate_sl_tp(
    margin:        float,
    entry_premium: float,
    lots:          int   = 1,
    direction:     str   = "CE",
    strike:        float = None,
    expiry:        str   = None,
    lot_size:      int   = NIFTY_LOT_SIZE,
) -> TradeSetup:
    """
    Calculates SL and TP levels for a Nifty options trade.

    Args:
        margin:        Total margin/capital invested (₹)
        entry_premium: Option premium at entry (₹)
        lots:          Number of lots to trade
        direction:     'CE' (Call) or 'PE' (Put)
        strike:        Strike price (optional, for display)
        expiry:        Expiry date (optional, for display)
        lot_size:      Shares per lot (default 50 for Nifty)

    Returns:
        TradeSetup with all calculated values
    """
    # Core values
    total_cost   = entry_premium * lots * lot_size
    max_loss_rs  = round(margin * MAX_LOSS_PCT, 2)
    max_profit_rs = round(max_loss_rs * REWARD_TO_RISK_RATIO, 2)

    # Premium movement needed for SL and TP
    # Per lot: loss = (entry - sl) × lot_size
    # So: sl = entry - (max_loss / (lots × lot_size))
    sl_points = round(max_loss_rs / (lots * lot_size), 2)
    tp_points = round(max_profit_rs / (lots * lot_size), 2)

    sl_premium = round(entry_premium - sl_points, 2)
    tp_premium = round(entry_premium + tp_points, 2)

    sl_pct = round((sl_points / entry_premium) * 100, 1)
    tp_pct = round((tp_points / entry_premium) * 100, 1)

    # Viability checks
    is_viable       = True
    viability_reason = "✅ Trade setup is valid"

    if sl_premium <= 0:
        is_viable        = False
        viability_reason = (
            f"❌ SL premium ({sl_premium}) is <= 0. "
            f"Reduce lots from {lots} to {max(1, lots-1)}, or increase margin."
        )
    elif sl_premium < entry_premium * 0.1:
        is_viable        = False
        viability_reason = (
            f"❌ SL too tight — premium can fall to {sl_premium} due to normal bid-ask spread. "
            f"Risk getting stopped out randomly."
        )
    elif total_cost > margin:
        is_viable        = False
        viability_reason = (
            f"❌ Trade cost (₹{total_cost:,.0f}) exceeds your margin (₹{margin:,.0f}). "
            f"Reduce lots or use a cheaper strike."
        )
    elif sl_pct < 5:
        is_viable        = False
        viability_reason = (
            f"⚠️  SL is only {sl_pct:.1f}% below entry — too tight for options. "
            f"Consider more margin or fewer lots."
        )

    return TradeSetup(
        margin=margin,
        entry_premium=entry_premium,
        lots=lots,
        direction=direction,
        strike=strike,
        expiry=expiry,
        lot_size=lot_size,
        total_cost=total_cost,
        max_loss_rs=max_loss_rs,
        max_profit_rs=max_profit_rs,
        sl_premium=sl_premium,
        tp_premium=tp_premium,
        sl_points=sl_points,
        tp_points=tp_points,
        sl_pct=sl_pct,
        tp_pct=tp_pct,
        is_viable=is_viable,
        viability_reason=viability_reason,
    )


def suggest_lots(margin: float, entry_premium: float, lot_size: int = NIFTY_LOT_SIZE) -> int:
    """
    Suggests the maximum number of lots you can trade
    without the total cost exceeding your margin.
    """
    cost_per_lot = entry_premium * lot_size
    if cost_per_lot <= 0:
        return 1
    max_lots = int(margin / cost_per_lot)
    return max(1, max_lots)


def log_trade(setup: TradeSetup, win_probability: float = None, notes: str = ""):
    """Logs a trade setup to the trades_log table."""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO trades_log (
            entry_time, trade_type, direction, expiry_date, strike_price,
            entry_premium, lot_size, margin_invested,
            sl_premium, tp_premium, win_probability, outcome, notes
        ) VALUES (?, 'PAPER', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
    """, (
        __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        setup.direction,
        setup.expiry,
        setup.strike,
        setup.entry_premium,
        setup.lots * setup.lot_size,
        setup.margin,
        setup.sl_premium,
        setup.tp_premium,
        win_probability,
        notes,
    ))
    conn.commit()
    trade_id = cursor.lastrowid
    conn.close()
    return trade_id


def print_trade_report(setup: TradeSetup):
    """Prints a formatted trade setup report."""
    print("\n" + "=" * 55)
    print("  SL / TP CALCULATOR — TRADE SETUP")
    print("=" * 55)

    print(f"\n  📋 INPUTS")
    print(f"  {'Margin Invested':<22} ₹{setup.margin:>12,.0f}")
    print(f"  {'Direction':<22}  {setup.direction}")
    print(f"  {'Strike':<22}  {setup.strike if setup.strike else 'N/A'}")
    print(f"  {'Expiry':<22}  {setup.expiry if setup.expiry else 'N/A'}")
    print(f"  {'Entry Premium':<22} ₹{setup.entry_premium:>12,.2f}")
    print(f"  {'Lots':<22}  {setup.lots}")
    print(f"  {'Lot Size':<22}  {setup.lot_size} shares")
    print(f"  {'Total Cost':<22} ₹{setup.total_cost:>12,.0f}")

    print(f"\n  💰 RISK / REWARD")
    print(f"  {'Max Loss (1% margin)':<22} ₹{setup.max_loss_rs:>12,.2f}")
    print(f"  {'Max Profit (2× risk)':<22} ₹{setup.max_profit_rs:>12,.2f}")
    print(f"  {'RR Ratio':<22}  1 : {REWARD_TO_RISK_RATIO:.0f}")

    print(f"\n  🎯 TRADE LEVELS")
    print(f"  {'Entry Premium':<22} ₹{setup.entry_premium:>8.2f}")
    print(f"  {'Stop Loss (SL)':<22} ₹{setup.sl_premium:>8.2f}  ({setup.sl_pct:.1f}% below entry, lose ₹{setup.sl_points:.0f}/share)")
    print(f"  {'Take Profit (TP)':<22} ₹{setup.tp_premium:>8.2f}  ({setup.tp_pct:.1f}% above entry, gain ₹{setup.tp_points:.0f}/share)")

    # Visual representation
    print(f"\n  📊 PREMIUM LADDER")
    print(f"        TP ₹{setup.tp_premium:>7.2f}  ▲ +{setup.tp_pct:.1f}%  ← EXIT (Profit ₹{setup.max_profit_rs:,.0f})")
    print(f"     Entry ₹{setup.entry_premium:>7.2f}  ── ENTRY POINT")
    print(f"        SL ₹{setup.sl_premium:>7.2f}  ▼ -{setup.sl_pct:.1f}%  ← EXIT (Loss   ₹{setup.max_loss_rs:,.0f})")

    print(f"\n  ✅ VIABILITY CHECK")
    print(f"  {setup.viability_reason}")

    if setup.is_viable:
        print(f"\n  🚀 TRADE IS READY. Place order and set:")
        print(f"     • Buy  {setup.direction} @ ₹{setup.entry_premium:.2f}")
        print(f"     • Exit if premium drops to ₹{setup.sl_premium:.2f} (SL hit)")
        print(f"     • Exit if premium rises to ₹{setup.tp_premium:.2f} (TP hit)")
    else:
        print(f"\n  🚫 DO NOT TAKE THIS TRADE. Fix the issue above first.")

    print("=" * 55)


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SL/TP Auto Calculator")
    parser.add_argument("--margin",  type=float, default=100000, help="Margin invested (₹)")
    parser.add_argument("--entry",   type=float, default=None,   help="Entry premium (₹)")
    parser.add_argument("--lots",    type=int,   default=None,   help="Number of lots")
    parser.add_argument("--dir",     type=str,   default="CE",   choices=["CE", "PE"])
    parser.add_argument("--strike",  type=float, default=None,   help="Strike price")
    parser.add_argument("--expiry",  type=str,   default=None,   help="Expiry date")
    args = parser.parse_args()

    if args.entry is None:
        # Interactive mode
        print("\n📊 SL/TP CALCULATOR — Interactive Mode")
        print("=" * 40)
        margin = float(input("  Enter your margin (₹): ") or 100000)
        entry  = float(input("  Entry premium (₹): "))
        lots   = int(input(f"  Lots (suggested: {suggest_lots(margin, entry)}): ") or suggest_lots(margin, entry))
        direction = input("  CE or PE? [CE]: ").strip().upper() or "CE"
        strike    = input("  Strike price (press Enter to skip): ").strip()
        expiry    = input("  Expiry date (press Enter to skip): ").strip()

        setup = calculate_sl_tp(
            margin=margin,
            entry_premium=entry,
            lots=lots,
            direction=direction,
            strike=float(strike) if strike else None,
            expiry=expiry if expiry else None,
        )
    else:
        lots = args.lots or suggest_lots(args.margin, args.entry)
        setup = calculate_sl_tp(
            margin=args.margin,
            entry_premium=args.entry,
            lots=lots,
            direction=args.dir,
            strike=args.strike,
            expiry=args.expiry,
        )

    print_trade_report(setup)

"""
run_phase2.py
-------------
Master runner for Phase 2: Core Calculators.

Runs all 4 calculators in sequence:
  1. PCR Calculator       → Market sentiment (bullish/bearish/neutral)
  2. Max Pain Calculator  → Price magnet near expiry
  3. IV Rank Calculator   → Options cheap or expensive?
  4. SL/TP Calculator     → Your exact entry levels (demo with sample values)

Usage:
  python run_phase2.py                        # Run all calculators
  python run_phase2.py --trade                # Run calculators + interactive SL/TP
"""

import sys, os, argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))


def section(title: str):
    print(f"\n{'━' * 55}")
    print(f"  {title}")
    print(f"{'━' * 55}")


def run(show_trade: bool = False):
    print("\n" + "🧮 " * 18)
    print("  PHASE 2: Core Calculators")
    print(f"  Running at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🧮 " * 18)

    # ── 1. PCR ────────────────────────────────────────────────────────────────
    section("CALCULATOR 1: Put-Call Ratio (PCR)")
    try:
        from utils.pcr_calculator import compute_pcr_for_snapshot, print_pcr_report, save_pcr_to_db
        result = compute_pcr_for_snapshot()
        print_pcr_report(result)
        save_pcr_to_db(result)
    except Exception as e:
        print(f"⚠️  PCR calculator error: {e}")
        print("   Make sure you have options chain data (run nse_scraper.py during market hours)")

    # ── 2. Max Pain ───────────────────────────────────────────────────────────
    section("CALCULATOR 2: Max Pain")
    try:
        from utils.max_pain import compute_max_pain_from_db, print_max_pain_report, save_max_pain_to_db
        result = compute_max_pain_from_db()
        print_max_pain_report(result)
        save_max_pain_to_db(result)
    except Exception as e:
        print(f"⚠️  Max Pain calculator error: {e}")

    # ── 3. IV Rank ────────────────────────────────────────────────────────────
    section("CALCULATOR 3: IV Rank")
    try:
        from utils.iv_rank import compute_iv_rank_from_db, print_iv_rank_report, save_iv_rank_to_db
        result = compute_iv_rank_from_db()
        print_iv_rank_report(result)
        save_iv_rank_to_db(result)
    except Exception as e:
        print(f"⚠️  IV Rank calculator error: {e}")
        print("   Note: IV Rank needs 20+ days of IV history. It builds up automatically over time.")

    # ── 4. SL/TP Demo ─────────────────────────────────────────────────────────
    section("CALCULATOR 4: SL/TP Calculator (Demo)")
    try:
        from utils.sl_tp_calculator import calculate_sl_tp, print_trade_report, suggest_lots

        if show_trade:
            # Interactive mode
            print("\n  Enter your trade details:")
            margin    = float(input("  Margin (₹): ") or 100000)
            entry     = float(input("  Entry premium (₹): "))
            lots      = int(input(f"  Lots (suggested: {suggest_lots(margin, entry)}): ") or suggest_lots(margin, entry))
            direction = input("  CE or PE? [CE]: ").strip().upper() or "CE"
            strike    = input("  Strike price (Enter to skip): ").strip()
            expiry    = input("  Expiry (Enter to skip): ").strip()

            setup = calculate_sl_tp(
                margin=margin,
                entry_premium=entry,
                lots=lots,
                direction=direction,
                strike=float(strike) if strike else None,
                expiry=expiry or None,
            )
        else:
            # Demo with sample values
            print("\n  Demo: ₹1,00,000 margin | Entry ₹120 | 1 lot | CE")
            setup = calculate_sl_tp(
                margin=100000,
                entry_premium=120.0,
                lots=1,
                direction="CE",
                strike=22500,
                expiry="27-Mar-2025",
            )

        print_trade_report(setup)

    except Exception as e:
        print(f"⚠️  SL/TP calculator error: {e}")

    # ── DONE ──────────────────────────────────────────────────────────────────
    print("\n" + "✅ " * 18)
    print("  PHASE 2 COMPLETE!")
    print()
    print("  All 4 calculators are ready. Use them individually:")
    print("    python utils/pcr_calculator.py       → PCR signal")
    print("    python utils/max_pain.py             → Max Pain level")
    print("    python utils/iv_rank.py              → IV Rank signal")
    print("    python utils/sl_tp_calculator.py     → SL/TP for any trade")
    print()
    print("  Or with your own trade details:")
    print("    python run_phase2.py --trade         → Interactive mode")
    print()
    print("  Ready for Phase 3? Build:")
    print("    EMA/VWAP/RSI/MACD signals on live Nifty price")
    print("✅ " * 18 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trade", action="store_true", help="Interactive SL/TP entry")
    args = parser.parse_args()
    run(show_trade=args.trade)

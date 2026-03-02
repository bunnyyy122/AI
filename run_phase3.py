"""
run_phase3.py
-------------
Master runner for Phase 3: Technical Analysis Layer.

Runs all 5 technical indicators + combines them into one signal:
  1. EMA Signals     (15m + 1h crossovers)
  2. VWAP Signal     (price above/below VWAP)
  3. RSI Signal      (overbought/oversold)
  4. MACD Signal     (momentum crossovers)
  5. Support/Resistance (nearest levels)
  → Signal Engine    (combined score + recommendation)

Usage:
  python run_phase3.py           # Full report
  python run_phase3.py --quick   # Just final recommendation
"""

import sys, os, argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))


def run(quick: bool = False):
    print("\n" + "📈 " * 18)
    print("  PHASE 3: Technical Analysis Layer")
    print(f"  Running at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("📈 " * 18)

    if quick:
        # Quick mode — just final signal
        from utils.signal_engine import get_combined_signal, print_signal_report
        result = get_combined_signal()
        print_signal_report(result)
    else:
        # Full mode — run each module separately first, then combined
        print("\n⏳ Running all technical indicators...")

        from utils.ema_signals        import get_ema_signal, print_ema_report
        from utils.vwap_signals       import get_vwap_signal, print_vwap_report
        from utils.rsi_signals        import get_rsi_signal, print_rsi_report
        from utils.macd_signals       import get_macd_signal, print_macd_report
        from utils.support_resistance import get_sr_levels, print_sr_report
        from utils.signal_engine      import get_combined_signal, print_signal_report

        print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  INDICATOR 1: EMA Signals")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        for interval in ["15m", "1h"]:
            result = get_ema_signal(interval)
            print_ema_report(result, interval)

        print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  INDICATOR 2: VWAP Signal")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        result = get_vwap_signal("15m")
        print_vwap_report(result)

        print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  INDICATOR 3: RSI Signal")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        result = get_rsi_signal("15m")
        print_rsi_report(result)

        print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  INDICATOR 4: MACD Signal")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        result = get_macd_signal("15m")
        print_macd_report(result)

        print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  INDICATOR 5: Support & Resistance")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        result = get_sr_levels("1h")
        print_sr_report(result)

        print("\n\n")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("  🧠 SIGNAL ENGINE: COMBINED RESULT")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        result = get_combined_signal()
        print_signal_report(result)

    print("\n" + "✅ " * 18)
    print("  PHASE 3 COMPLETE!")
    print()
    print("  Use the signal engine in your workflow:")
    print("    python utils/signal_engine.py         → Full combined signal")
    print("    python run_phase3.py --quick           → Quick recommendation only")
    print()
    print("  Ready for Phase 4? Build:")
    print("    AI model that learns from historical signal + outcome data")
    print("✅ " * 18 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="Show only final recommendation")
    args = parser.parse_args()
    run(quick=args.quick)

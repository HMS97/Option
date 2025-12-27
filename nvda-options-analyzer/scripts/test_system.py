#!/usr/bin/env python3
"""
Quick system test to verify all components are working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def test_imports():
    """Test that all imports work."""
    print("\n🔍 Testing imports...")

    try:
        from src.data.yahoo_provider import YahooFinanceProvider
        from src.data.data_store import OptionsDataStore
        from src.analysis.oi_calculator import OICalculator
        from src.analysis.predictor import PricePredictor
        from src.analysis.signals import SignalGenerator
        from src.strategy.butterfly import ButterflyBuilder
        from src.strategy.risk_manager import RiskManager

        print("✅ All imports successful")
        return True

    except ImportError as e:
        print(f"❌ Import error: {e}")
        return False


def test_data_provider():
    """Test Yahoo Finance provider."""
    print("\n🔍 Testing data provider...")

    try:
        from src.data.yahoo_provider import YahooFinanceProvider

        provider = YahooFinanceProvider()

        # Test spot price
        spot = provider.get_spot_price("NVDA")
        print(f"  NVDA spot price: ${spot:.2f}")

        # Test expirations
        expirations = provider.get_expiration_dates("NVDA")
        print(f"  Available expirations: {len(expirations)}")

        # Test weekly expiration
        weekly = provider.get_weekly_expiration("NVDA")
        print(f"  Weekly expiration: {weekly}")

        print("✅ Data provider working")
        return True

    except Exception as e:
        print(f"❌ Data provider error: {e}")
        return False


def test_database():
    """Test database connection."""
    print("\n🔍 Testing database...")

    try:
        from src.data.data_store import OptionsDataStore

        store = OptionsDataStore("data/test_db.db")
        print(f"  Database initialized at: {store.db_path}")

        print("✅ Database working")
        return True

    except Exception as e:
        print(f"❌ Database error: {e}")
        return False


def test_analysis():
    """Test analysis components."""
    print("\n🔍 Testing analysis components...")

    try:
        import pandas as pd
        import numpy as np
        from src.analysis.oi_calculator import OICalculator
        from src.analysis.predictor import PricePredictor
        from src.analysis.signals import SignalGenerator

        # Create sample data
        strikes = np.arange(130, 151, 1)
        spot = 140

        calls_df = pd.DataFrame({
            'strike': strikes,
            'open_interest': [int(10000 * np.exp(-0.02 * (s - spot)**2)) for s in strikes],
            'volume': [100] * len(strikes)
        })

        puts_df = pd.DataFrame({
            'strike': strikes,
            'open_interest': [int(12000 * np.exp(-0.02 * (s - spot)**2)) for s in strikes],
            'volume': [100] * len(strikes)
        })

        # Test OI calculator
        calc = OICalculator()
        oi_metrics = calc.analyze_oi_distribution(calls_df, puts_df, spot)
        print(f"  OI weighted avg: ${oi_metrics['all_wgt_avg']:.2f}")

        # Test predictor
        predictor = PricePredictor(calc)
        prediction = predictor.predict_weekly_close(oi_metrics, spot, '2025-01-17')
        print(f"  Predicted price: ${prediction['predicted_price']:.2f}")

        # Test signal generator
        generator = SignalGenerator()
        signal = generator.generate_signal(spot, prediction, '2025-01-17')
        print(f"  Signal: {signal['signal']}")

        print("✅ Analysis components working")
        return True

    except Exception as e:
        print(f"❌ Analysis error: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_strategy():
    """Test strategy components."""
    print("\n🔍 Testing strategy components...")

    try:
        from src.strategy.butterfly import ButterflyBuilder
        from src.strategy.risk_manager import RiskManager

        # Test butterfly builder
        builder = ButterflyBuilder()
        trade = builder.build_iron_butterfly(
            center_strike=140.0,
            wing_width=5.0,
            expiration='2025-01-17',
            symbol='NVDA'
        )
        print(f"  Butterfly trade: {trade.strategy_type} @ ${trade.center_strike}")

        # Test risk manager
        risk_mgr = RiskManager(account_size=10000)
        position_size = risk_mgr.calculate_position_size(trade)
        print(f"  Position size: {position_size['num_contracts']} contracts")

        print("✅ Strategy components working")
        return True

    except Exception as e:
        print(f"❌ Strategy error: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("="*60)
    print("NVDA OPTIONS ANALYZER - SYSTEM TEST")
    print("="*60)

    results = []

    results.append(("Imports", test_imports()))
    results.append(("Data Provider", test_data_provider()))
    results.append(("Database", test_database()))
    results.append(("Analysis", test_analysis()))
    results.append(("Strategy", test_strategy()))

    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)

    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {name:20} {status}")

    all_passed = all(passed for _, passed in results)

    if all_passed:
        print("\n🎉 All tests passed! System is ready to use.")
        print("\nNext steps:")
        print("  1. Configure config/settings.yaml with your API keys")
        print("  2. Run: python scripts/run_analysis.py")
    else:
        print("\n⚠️  Some tests failed. Please check the errors above.")

    print("="*60 + "\n")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Main daily analysis script for NVDA options trading.

Workflow:
1. Fetch options chain
2. Calculate OI metrics
3. Generate price prediction
4. Check for trading signals
5. Build suggested trades
6. Save data to database
7. Send notifications (if configured)
"""

import sys
import os
import argparse
import logging
from datetime import datetime
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
from src.data.yahoo_provider import YahooFinanceProvider
from src.data.data_store import OptionsDataStore
from src.analysis.oi_calculator import OICalculator
from src.analysis.predictor import PricePredictor
from src.analysis.signals import SignalGenerator
from src.strategy.butterfly import ButterflyBuilder
from src.strategy.risk_manager import RiskManager


def setup_logging(verbose: bool = False):
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO

    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('output/trading.log', mode='a')
        ]
    )


def load_config(config_path: str = 'config/settings.yaml') -> dict:
    """Load configuration from YAML file."""
    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        return config
    except FileNotFoundError:
        logging.error(f"Config file not found: {config_path}")
        logging.info("Using default configuration")
        return get_default_config()


def get_default_config() -> dict:
    """Return default configuration."""
    return {
        'trading': {
            'default_symbol': 'NVDA',
            'deviation_threshold': 0.02,
            'min_confidence': 0.6,
            'min_days_to_expiry': 2,
            'max_days_to_expiry': 7
        },
        'risk': {
            'account_size': 10000,
            'max_risk_per_trade_pct': 0.02,
            'max_total_risk_pct': 0.10
        },
        'strategy': {
            'target_reward_risk': 3.0,
            'default_wing_width': 5.0
        },
        'storage': {
            'db_path': 'data/options_data.db'
        }
    }


def run_analysis(symbol: str, config: dict, expiration: str = None,
                dry_run: bool = False, verbose: bool = False):
    """
    Run complete analysis workflow.

    Args:
        symbol: Stock ticker
        config: Configuration dictionary
        expiration: Specific expiration or 'weekly'
        dry_run: If True, don't save to DB or send notifications
        verbose: Enable verbose logging
    """
    logger = logging.getLogger(__name__)

    print("\n" + "="*70)
    print(f"NVDA OPTIONS ANALYSIS - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70 + "\n")

    # Initialize components
    logger.info("Initializing components...")

    data_provider = YahooFinanceProvider()
    data_store = OptionsDataStore(config['storage']['db_path'])
    oi_calculator = OICalculator()
    predictor = PricePredictor(oi_calculator)
    signal_generator = SignalGenerator(config['trading'])
    butterfly_builder = ButterflyBuilder()
    risk_manager = RiskManager(
        account_size=config['risk']['account_size'],
        max_risk_per_trade_pct=config['risk']['max_risk_per_trade_pct'],
        max_total_risk_pct=config['risk']['max_total_risk_pct']
    )

    # Step 1: Fetch options chain
    print(f"📊 Fetching options data for {symbol}...\n")

    try:
        spot_price = data_provider.get_spot_price(symbol)
        print(f"Current {symbol} Price: ${spot_price:.2f}\n")

        # Get expiration
        if expiration is None or expiration == 'weekly':
            expiration = data_provider.get_weekly_expiration(
                symbol,
                min_days=config['trading']['min_days_to_expiry'],
                max_days=config['trading']['max_days_to_expiry']
            )

        if not expiration:
            logger.error("No suitable expiration found")
            print("❌ No weekly expiration found in the specified range")
            return

        print(f"Target Expiration: {expiration}")

        # Fetch options chain
        chain = data_provider.get_chain(symbol, expiration)

        print(f"Options Chain: {len(chain.calls)} calls, {len(chain.puts)} puts\n")

    except Exception as e:
        logger.error(f"Error fetching data: {e}")
        print(f"❌ Error fetching options data: {e}")
        return

    # Step 2: Calculate OI metrics
    print("🔬 Calculating OI metrics...\n")

    try:
        oi_analysis = oi_calculator.analyze_oi_distribution(
            chain.calls,
            chain.puts,
            spot_price
        )

        print("OI-Weighted Averages:")
        print(f"  Call Weighted Avg: ${oi_analysis['call_wgt_avg']:.2f}")
        print(f"  Put Weighted Avg:  ${oi_analysis['put_wgt_avg']:.2f}")
        print(f"  All Weighted Avg:  ${oi_analysis['all_wgt_avg']:.2f}")
        print(f"  Max Pain:          ${oi_analysis['max_pain']:.2f}\n")

        print("Market Sentiment:")
        print(f"  Put/Call Ratio: {oi_analysis['put_call_ratio']['oi_ratio']:.2f} "
              f"({oi_analysis['put_call_ratio']['interpretation']})")
        print(f"  Total Call OI: {oi_analysis['total_call_oi']:,}")
        print(f"  Total Put OI:  {oi_analysis['total_put_oi']:,}\n")

    except Exception as e:
        logger.error(f"Error calculating OI metrics: {e}")
        print(f"❌ Error calculating OI metrics: {e}")
        return

    # Step 3: Generate prediction
    print("🎯 Generating price prediction...\n")

    try:
        prediction = predictor.predict_weekly_close(
            oi_analysis,
            spot_price,
            expiration
        )

        print(f"Predicted Close: ${prediction['predicted_price']:.2f}")
        print(f"Confidence: {prediction['confidence']*100:.0f}%")

        low, high = prediction['predicted_range']
        print(f"Expected Range: ${low:.2f} - ${high:.2f}")
        print(f"Days to Expiry: {prediction['days_to_expiry']}\n")

        print("Supporting Factors:")
        for i, factor in enumerate(prediction['supporting_factors'], 1):
            print(f"  {i}. {factor}")
        print()

    except Exception as e:
        logger.error(f"Error generating prediction: {e}")
        print(f"❌ Error generating prediction: {e}")
        return

    # Step 4: Generate signal
    print("🚦 Checking for trading signals...\n")

    try:
        signal = signal_generator.generate_signal(
            spot_price,
            prediction,
            expiration
        )

        # Display signal
        signal_emoji = {
            'STRONG_BULLISH': '🟢🟢',
            'BULLISH': '🟢',
            'NEUTRAL': '⚪',
            'BEARISH': '🔴',
            'STRONG_BEARISH': '🔴🔴'
        }

        print(f"Signal: {signal_emoji.get(signal['signal'], '⚪')} {signal['signal']}")
        print(f"Strength: {signal['strength']:.2f}")
        print(f"Deviation: {signal['deviation_pct']*100:+.2f}%\n")

        print("Rationale:")
        print(f"  {signal['entry_rationale']}\n")

        # Check if should enter trade
        should_enter, reasons = signal_generator.should_enter_trade(signal)

        print(f"Enter Trade: {'✅ YES' if should_enter else '❌ NO'}")
        for reason in reasons:
            print(f"  • {reason}")
        print()

    except Exception as e:
        logger.error(f"Error generating signal: {e}")
        print(f"❌ Error generating signal: {e}")
        return

    # Step 5: Build suggested trade (if signal exists)
    if should_enter and signal['suggested_strategy'] != 'none':
        print("💼 Building suggested trade...\n")

        try:
            # Build butterfly
            if signal['suggested_strategy'] == 'iron_butterfly':
                trade = butterfly_builder.build_iron_butterfly(
                    center_strike=prediction['predicted_price'],
                    wing_width=config['strategy']['default_wing_width'],
                    expiration=expiration,
                    symbol=symbol,
                    spot_price=spot_price
                )
            else:
                # Could implement iron condor here
                logger.info("Iron condor not yet implemented, using butterfly")
                trade = butterfly_builder.build_iron_butterfly(
                    center_strike=prediction['predicted_price'],
                    wing_width=config['strategy']['default_wing_width'],
                    expiration=expiration,
                    symbol=symbol,
                    spot_price=spot_price
                )

            # Calculate position size
            position_size = risk_manager.calculate_position_size(trade)

            # Display trade
            print(butterfly_builder.format_for_robinhood(trade))

            print("POSITION SIZING:")
            print(f"  Recommended Contracts: {position_size['num_contracts']}")
            print(f"  Total Risk: ${position_size['risk_amount']:.0f} "
                  f"({position_size['risk_pct']*100:.1f}% of account)")
            print(f"  Total Max Profit: ${position_size['max_profit']:.0f}")
            print(f"  Capital Required: ${position_size['capital_required']:.0f}\n")

            if position_size['warnings']:
                print("⚠️  WARNINGS:")
                for warning in position_size['warnings']:
                    print(f"  • {warning}")
                print()

            # Exit rules
            exit_rules = risk_manager.suggest_exit_rules(trade)
            print("EXIT RULES:")
            for rule_type, rule in exit_rules.items():
                print(f"  • {rule}")
            print()

            # Save signal to database
            if not dry_run:
                signal_data = {
                    'symbol': symbol,
                    'signal_date': datetime.now(),
                    'signal_type': signal['signal'],
                    'signal_strength': signal['strength'],
                    'spot_price': spot_price,
                    'predicted_price': prediction['predicted_price'],
                    'deviation_pct': signal['deviation_pct'],
                    'expiration_date': expiration,
                    'entry_rationale': signal['entry_rationale'],
                    'suggested_strategy': signal['suggested_strategy'],
                    'suggested_strikes': str(trade.legs),
                    'max_profit': trade.max_profit,
                    'max_loss': trade.max_loss,
                    'reward_risk_ratio': trade.reward_risk_ratio
                }

                signal_id = data_store.save_signal(signal_data)
                logger.info(f"Signal saved with ID: {signal_id}")

        except Exception as e:
            logger.error(f"Error building trade: {e}")
            print(f"❌ Error building trade: {e}")

    else:
        print("📊 No trade recommended at this time\n")

    # Step 6: Save snapshot
    if not dry_run:
        print("💾 Saving data to database...")

        try:
            # Save OI snapshot
            data_store.save_snapshot(
                symbol=symbol,
                expiration=expiration,
                calls_df=chain.calls,
                puts_df=chain.puts,
                spot_price=spot_price
            )

            # Save prediction
            prediction_data = {
                'symbol': symbol,
                'prediction_date': datetime.now(),
                'expiration_date': expiration,
                'spot_price': spot_price,
                'predicted_price': prediction['predicted_price'],
                'call_wgt_avg': oi_analysis['call_wgt_avg'],
                'put_wgt_avg': oi_analysis['put_wgt_avg'],
                'all_wgt_avg': oi_analysis['all_wgt_avg'],
                'max_pain': oi_analysis['max_pain'],
                'put_call_ratio': oi_analysis['put_call_ratio']['oi_ratio'],
                'total_call_oi': oi_analysis['total_call_oi'],
                'total_put_oi': oi_analysis['total_put_oi'],
                'confidence': prediction['confidence'],
                'predicted_range_low': prediction['predicted_range'][0],
                'predicted_range_high': prediction['predicted_range'][1]
            }

            pred_id = data_store.save_prediction(prediction_data)
            logger.info(f"Prediction saved with ID: {pred_id}")

            print("✅ Data saved successfully\n")

        except Exception as e:
            logger.error(f"Error saving data: {e}")
            print(f"⚠️  Warning: Could not save data: {e}\n")

    print("="*70)
    print("Analysis Complete")
    print("="*70 + "\n")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Run NVDA options analysis',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/run_analysis.py
  python scripts/run_analysis.py --symbol NVDA --verbose
  python scripts/run_analysis.py --expiration 2025-01-17 --dry-run
        """
    )

    parser.add_argument(
        '--symbol',
        default='NVDA',
        help='Stock ticker symbol (default: NVDA)'
    )

    parser.add_argument(
        '--expiration',
        default='weekly',
        help='Expiration date (YYYY-MM-DD) or "weekly" (default: weekly)'
    )

    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Run analysis without saving to database'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    parser.add_argument(
        '--config',
        default='config/settings.yaml',
        help='Path to config file (default: config/settings.yaml)'
    )

    args = parser.parse_args()

    # Setup logging
    os.makedirs('output', exist_ok=True)
    setup_logging(args.verbose)

    # Load config
    config = load_config(args.config)

    # Run analysis
    try:
        run_analysis(
            symbol=args.symbol,
            config=config,
            expiration=args.expiration if args.expiration != 'weekly' else None,
            dry_run=args.dry_run,
            verbose=args.verbose
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Analysis interrupted by user")
    except Exception as e:
        logging.error(f"Unexpected error: {e}", exc_info=True)
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

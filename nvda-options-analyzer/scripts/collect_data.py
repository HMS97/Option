#!/usr/bin/env python3
"""
Historical data collection script.

Collects OI snapshots for building historical database.
Run this daily to capture options data over time.
"""

import sys
import argparse
import logging
from datetime import datetime
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.yahoo_provider import YahooFinanceProvider
from src.data.data_store import OptionsDataStore


def setup_logging(verbose: bool = False):
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )


def collect_data(symbol: str, all_expirations: bool = False,
                specific_expiration: str = None, export_csv: bool = False):
    """
    Collect and store options chain data.

    Args:
        symbol: Stock ticker
        all_expirations: Collect all available expirations
        specific_expiration: Specific expiration to collect
        export_csv: Export data to CSV after collection
    """
    logger = logging.getLogger(__name__)

    print(f"\n📦 Collecting options data for {symbol}...")
    print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    # Initialize
    provider = YahooFinanceProvider()
    store = OptionsDataStore()

    # Get spot price
    try:
        spot_price = provider.get_spot_price(symbol)
        print(f"Current Price: ${spot_price:.2f}\n")
    except Exception as e:
        logger.error(f"Error fetching spot price: {e}")
        return

    # Determine which expirations to collect
    if specific_expiration:
        expirations = [specific_expiration]
    elif all_expirations:
        expirations = provider.get_expiration_dates(symbol)
        print(f"Found {len(expirations)} expirations\n")
    else:
        # Default: just weekly
        weekly = provider.get_weekly_expiration(symbol)
        expirations = [weekly] if weekly else []

    if not expirations:
        print("❌ No expirations to collect")
        return

    # Collect data
    total_rows = 0

    for i, expiration in enumerate(expirations, 1):
        try:
            print(f"[{i}/{len(expirations)}] Fetching {expiration}...", end=' ')

            chain = provider.get_chain(symbol, expiration, use_cache=False)

            # Save to database
            rows = store.save_snapshot(
                symbol=symbol,
                expiration=expiration,
                calls_df=chain.calls,
                puts_df=chain.puts,
                spot_price=spot_price
            )

            total_rows += rows
            print(f"✅ ({rows} options)")

            # Rate limiting
            if i < len(expirations):
                time.sleep(0.5)

        except Exception as e:
            logger.error(f"Error collecting {expiration}: {e}")
            print(f"❌ Error")
            continue

    print(f"\n✅ Collection complete: {total_rows} total options saved")

    # Export to CSV if requested
    if export_csv:
        print("\n📄 Exporting to CSV...")

        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            csv_path = f"data/exports/oi_snapshots_{symbol}_{timestamp}.csv"

            store.export_to_csv('oi_snapshots', csv_path)
            print(f"✅ Exported to {csv_path}")

        except Exception as e:
            logger.error(f"Error exporting CSV: {e}")
            print(f"❌ Export failed: {e}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Collect historical options data'
    )

    parser.add_argument(
        '--symbol',
        default='NVDA',
        help='Stock ticker symbol (default: NVDA)'
    )

    parser.add_argument(
        '--all-expirations',
        action='store_true',
        help='Collect all available expirations'
    )

    parser.add_argument(
        '--expiration',
        help='Specific expiration to collect (YYYY-MM-DD)'
    )

    parser.add_argument(
        '--export-csv',
        action='store_true',
        help='Export data to CSV after collection'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    setup_logging(args.verbose)

    try:
        collect_data(
            symbol=args.symbol,
            all_expirations=args.all_expirations,
            specific_expiration=args.expiration,
            export_csv=args.export_csv
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Collection interrupted by user")
    except Exception as e:
        logging.error(f"Error: {e}", exc_info=True)
        print(f"\n❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

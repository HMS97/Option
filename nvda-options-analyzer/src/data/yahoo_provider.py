"""
Yahoo Finance options data provider.

Fetches options chain data including strikes, Open Interest, volume, and Greeks.
"""

import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import time
import logging

logger = logging.getLogger(__name__)


@dataclass
class OptionsChain:
    """Container for options chain data."""
    symbol: str
    spot_price: float
    expiration_date: str
    fetch_time: datetime
    calls: pd.DataFrame
    puts: pd.DataFrame

    def __repr__(self) -> str:
        return (f"OptionsChain(symbol={self.symbol}, spot={self.spot_price:.2f}, "
                f"expiration={self.expiration_date}, calls={len(self.calls)}, puts={len(self.puts)})")


class YahooFinanceProvider:
    """
    Fetches options data from Yahoo Finance using yfinance library.

    Features:
    - Get options chain for specific expirations
    - Find weekly expirations (nearest Friday)
    - Caching to avoid rate limits
    - Error handling and retries
    """

    def __init__(self, cache_duration: int = 300):
        """
        Initialize Yahoo Finance data provider.

        Args:
            cache_duration: Cache duration in seconds (default: 5 minutes)
        """
        self.cache_duration = cache_duration
        self._cache: Dict[str, Tuple[datetime, OptionsChain]] = {}

    def get_spot_price(self, symbol: str) -> float:
        """
        Get current spot price for a symbol.

        Args:
            symbol: Stock ticker symbol

        Returns:
            Current stock price

        Raises:
            ValueError: If unable to fetch price
        """
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info

            # Try different price fields
            price = info.get('currentPrice') or info.get('regularMarketPrice')

            if price is None:
                # Fallback: get from history
                hist = ticker.history(period='1d')
                if not hist.empty:
                    price = hist['Close'].iloc[-1]

            if price is None:
                raise ValueError(f"Unable to fetch price for {symbol}")

            return float(price)

        except Exception as e:
            logger.error(f"Error fetching spot price for {symbol}: {e}")
            raise ValueError(f"Unable to fetch price for {symbol}: {e}")

    def get_expiration_dates(self, symbol: str) -> List[str]:
        """
        Get all available expiration dates for a symbol.

        Args:
            symbol: Stock ticker symbol

        Returns:
            List of expiration dates in YYYY-MM-DD format
        """
        try:
            ticker = yf.Ticker(symbol)
            expirations = ticker.options
            return list(expirations)

        except Exception as e:
            logger.error(f"Error fetching expiration dates for {symbol}: {e}")
            return []

    def get_weekly_expiration(self, symbol: str, min_days: int = 2, max_days: int = 7) -> Optional[str]:
        """
        Find the nearest weekly expiration (typically Friday).

        Args:
            symbol: Stock ticker symbol
            min_days: Minimum days to expiration (avoid very short-dated)
            max_days: Maximum days to expiration

        Returns:
            Expiration date string in YYYY-MM-DD format, or None if not found
        """
        expirations = self.get_expiration_dates(symbol)
        if not expirations:
            return None

        today = datetime.now().date()

        # Filter expirations within the date range
        valid_expirations = []
        for exp_str in expirations:
            exp_date = datetime.strptime(exp_str, '%Y-%m-%d').date()
            days_to_exp = (exp_date - today).days

            if min_days <= days_to_exp <= max_days:
                valid_expirations.append((days_to_exp, exp_str))

        if not valid_expirations:
            logger.warning(f"No weekly expirations found for {symbol} in range {min_days}-{max_days} days")
            return None

        # Return the nearest expiration
        valid_expirations.sort()
        return valid_expirations[0][1]

    def get_chain(self, symbol: str, expiration: str, use_cache: bool = True) -> OptionsChain:
        """
        Get options chain for a specific expiration date.

        Args:
            symbol: Stock ticker symbol
            expiration: Expiration date in YYYY-MM-DD format
            use_cache: Whether to use cached data if available

        Returns:
            OptionsChain object with calls and puts DataFrames

        Raises:
            ValueError: If unable to fetch options chain
        """
        cache_key = f"{symbol}_{expiration}"

        # Check cache
        if use_cache and cache_key in self._cache:
            cache_time, cached_chain = self._cache[cache_key]
            age = (datetime.now() - cache_time).total_seconds()

            if age < self.cache_duration:
                logger.debug(f"Using cached data for {cache_key} (age: {age:.1f}s)")
                return cached_chain

        # Fetch fresh data
        try:
            ticker = yf.Ticker(symbol)
            spot_price = self.get_spot_price(symbol)

            # Get options chain
            opt_chain = ticker.option_chain(expiration)

            # Process calls
            calls_df = self._process_options_df(opt_chain.calls, 'call')

            # Process puts
            puts_df = self._process_options_df(opt_chain.puts, 'put')

            # Create OptionsChain object
            chain = OptionsChain(
                symbol=symbol,
                spot_price=spot_price,
                expiration_date=expiration,
                fetch_time=datetime.now(),
                calls=calls_df,
                puts=puts_df
            )

            # Update cache
            self._cache[cache_key] = (datetime.now(), chain)

            logger.info(f"Fetched options chain for {symbol} exp {expiration}: "
                       f"{len(calls_df)} calls, {len(puts_df)} puts")

            return chain

        except Exception as e:
            logger.error(f"Error fetching options chain for {symbol} exp {expiration}: {e}")
            raise ValueError(f"Unable to fetch options chain: {e}")

    def _process_options_df(self, df: pd.DataFrame, option_type: str) -> pd.DataFrame:
        """
        Process and clean options DataFrame from yfinance.

        Args:
            df: Raw options DataFrame from yfinance
            option_type: 'call' or 'put'

        Returns:
            Cleaned DataFrame with standardized columns
        """
        # Select and rename columns
        columns_map = {
            'strike': 'strike',
            'bid': 'bid',
            'ask': 'ask',
            'lastPrice': 'last_price',
            'volume': 'volume',
            'openInterest': 'open_interest',
            'impliedVolatility': 'implied_volatility'
        }

        # Select available columns
        available_cols = [col for col in columns_map.keys() if col in df.columns]
        processed_df = df[available_cols].copy()
        processed_df.rename(columns=columns_map, inplace=True)

        # Add option type
        processed_df['option_type'] = option_type

        # Handle missing values
        processed_df['volume'] = processed_df.get('volume', 0).fillna(0).astype(int)
        processed_df['open_interest'] = processed_df.get('open_interest', 0).fillna(0).astype(int)
        processed_df['implied_volatility'] = processed_df.get('implied_volatility', 0).fillna(0)

        # Calculate mid price
        if 'bid' in processed_df.columns and 'ask' in processed_df.columns:
            processed_df['mid_price'] = (processed_df['bid'] + processed_df['ask']) / 2
        else:
            processed_df['mid_price'] = processed_df.get('last_price', 0)

        # Sort by strike
        processed_df.sort_values('strike', inplace=True)
        processed_df.reset_index(drop=True, inplace=True)

        return processed_df

    def get_multiple_chains(self, symbol: str, expirations: List[str]) -> List[OptionsChain]:
        """
        Fetch multiple options chains.

        Args:
            symbol: Stock ticker symbol
            expirations: List of expiration dates

        Returns:
            List of OptionsChain objects
        """
        chains = []

        for expiration in expirations:
            try:
                chain = self.get_chain(symbol, expiration)
                chains.append(chain)

                # Rate limiting: small delay between requests
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"Failed to fetch chain for {symbol} exp {expiration}: {e}")
                continue

        return chains

    def clear_cache(self):
        """Clear the data cache."""
        self._cache.clear()
        logger.info("Cache cleared")


def main():
    """Example usage of YahooFinanceProvider."""
    logging.basicConfig(level=logging.INFO)

    provider = YahooFinanceProvider()

    # Get NVDA data
    symbol = "NVDA"

    print(f"\n{'='*60}")
    print(f"Fetching options data for {symbol}")
    print(f"{'='*60}\n")

    # Get spot price
    spot = provider.get_spot_price(symbol)
    print(f"Spot Price: ${spot:.2f}\n")

    # Get available expirations
    expirations = provider.get_expiration_dates(symbol)
    print(f"Available expirations: {expirations[:5]}...\n")

    # Get weekly expiration
    weekly_exp = provider.get_weekly_expiration(symbol)
    print(f"Weekly expiration: {weekly_exp}\n")

    if weekly_exp:
        # Get options chain
        chain = provider.get_chain(symbol, weekly_exp)

        print(f"Options Chain: {chain}\n")
        print(f"Calls:\n{chain.calls.head()}\n")
        print(f"Puts:\n{chain.puts.head()}\n")

        # Show statistics
        total_call_oi = chain.calls['open_interest'].sum()
        total_put_oi = chain.puts['open_interest'].sum()
        print(f"Total Call OI: {total_call_oi:,}")
        print(f"Total Put OI: {total_put_oi:,}")
        print(f"Put/Call Ratio: {total_put_oi/total_call_oi:.2f}")


if __name__ == "__main__":
    main()

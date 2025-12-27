"""
Open Interest (OI) calculator for options analysis.

Calculates:
- OI-weighted average strike prices
- Max pain
- OI walls (support/resistance levels)
- Put/Call ratio
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional
import logging

logger = logging.getLogger(__name__)


class OICalculator:
    """
    Calculator for Open Interest based metrics.

    Uses OI distribution to identify key price levels and market expectations.
    """

    def __init__(self):
        """Initialize OI calculator."""
        pass

    def calculate_weighted_averages(self, calls_df: pd.DataFrame, puts_df: pd.DataFrame,
                                    spot_price: float,
                                    strike_range_pct: float = 0.20) -> Dict[str, float]:
        """
        Calculate OI-weighted average strike prices.

        The weighted average represents where the options market expects the price
        to settle, based on where traders have positioned their bets.

        Args:
            calls_df: DataFrame with call options (must have 'strike' and 'open_interest')
            puts_df: DataFrame with put options (must have 'strike' and 'open_interest')
            spot_price: Current stock price
            strike_range_pct: Only consider strikes within this % of spot (default: 20%)

        Returns:
            Dictionary with:
                - call_wgt_avg: Call-weighted average strike
                - put_wgt_avg: Put-weighted average strike
                - all_wgt_avg: Combined weighted average strike
                - total_call_oi: Total call open interest
                - total_put_oi: Total put open interest
                - strikes_analyzed: Number of strikes in range
        """
        # Calculate strike range
        lower_bound = spot_price * (1 - strike_range_pct)
        upper_bound = spot_price * (1 + strike_range_pct)

        # Filter strikes in range
        calls_filtered = calls_df[
            (calls_df['strike'] >= lower_bound) &
            (calls_df['strike'] <= upper_bound) &
            (calls_df['open_interest'] > 0)
        ].copy()

        puts_filtered = puts_df[
            (puts_df['strike'] >= lower_bound) &
            (puts_df['strike'] <= upper_bound) &
            (puts_df['open_interest'] > 0)
        ].copy()

        if calls_filtered.empty and puts_filtered.empty:
            logger.warning(f"No options with OI found in range ${lower_bound:.2f}-${upper_bound:.2f}")
            return {
                'call_wgt_avg': spot_price,
                'put_wgt_avg': spot_price,
                'all_wgt_avg': spot_price,
                'total_call_oi': 0,
                'total_put_oi': 0,
                'strikes_analyzed': 0
            }

        # Calculate call weighted average
        if not calls_filtered.empty:
            call_wgt_avg = (
                (calls_filtered['strike'] * calls_filtered['open_interest']).sum() /
                calls_filtered['open_interest'].sum()
            )
            total_call_oi = calls_filtered['open_interest'].sum()
        else:
            call_wgt_avg = spot_price
            total_call_oi = 0

        # Calculate put weighted average
        if not puts_filtered.empty:
            put_wgt_avg = (
                (puts_filtered['strike'] * puts_filtered['open_interest']).sum() /
                puts_filtered['open_interest'].sum()
            )
            total_put_oi = puts_filtered['open_interest'].sum()
        else:
            put_wgt_avg = spot_price
            total_put_oi = 0

        # Calculate combined weighted average
        total_oi = total_call_oi + total_put_oi
        if total_oi > 0:
            # Combine calls and puts
            all_options = pd.concat([calls_filtered, puts_filtered], ignore_index=True)
            all_wgt_avg = (
                (all_options['strike'] * all_options['open_interest']).sum() /
                all_options['open_interest'].sum()
            )
        else:
            all_wgt_avg = spot_price

        result = {
            'call_wgt_avg': float(call_wgt_avg),
            'put_wgt_avg': float(put_wgt_avg),
            'all_wgt_avg': float(all_wgt_avg),
            'total_call_oi': int(total_call_oi),
            'total_put_oi': int(total_put_oi),
            'strikes_analyzed': len(calls_filtered) + len(puts_filtered)
        }

        logger.info(f"Weighted averages: Call=${result['call_wgt_avg']:.2f}, "
                   f"Put=${result['put_wgt_avg']:.2f}, All=${result['all_wgt_avg']:.2f}")

        return result

    def find_max_pain(self, calls_df: pd.DataFrame, puts_df: pd.DataFrame) -> float:
        """
        Calculate max pain strike.

        Max pain is the strike price where option holders (buyers) experience
        maximum loss at expiration, which equals maximum profit for option
        writers (sellers).

        Theory: Market makers who sold options try to push price toward max pain
        to minimize their losses.

        Args:
            calls_df: DataFrame with call options
            puts_df: DataFrame with put options

        Returns:
            Max pain strike price
        """
        # Get all unique strikes
        all_strikes = sorted(set(calls_df['strike'].tolist() + puts_df['strike'].tolist()))

        if not all_strikes:
            logger.warning("No strikes available for max pain calculation")
            return 0.0

        max_pain_values = []

        for strike in all_strikes:
            # Calculate ITM call value
            itm_calls = calls_df[calls_df['strike'] < strike].copy()
            if not itm_calls.empty:
                itm_calls['value'] = (strike - itm_calls['strike']) * itm_calls['open_interest']
                call_value = itm_calls['value'].sum()
            else:
                call_value = 0

            # Calculate ITM put value
            itm_puts = puts_df[puts_df['strike'] > strike].copy()
            if not itm_puts.empty:
                itm_puts['value'] = (itm_puts['strike'] - strike) * itm_puts['open_interest']
                put_value = itm_puts['value'].sum()
            else:
                put_value = 0

            # Total value at this strike (what option holders gain)
            total_value = call_value + put_value
            max_pain_values.append((strike, total_value))

        # Max pain is where total value is MINIMUM (option writers win most)
        max_pain_strike = min(max_pain_values, key=lambda x: x[1])[0]

        logger.info(f"Max pain strike: ${max_pain_strike:.2f}")

        return float(max_pain_strike)

    def find_oi_walls(self, calls_df: pd.DataFrame, puts_df: pd.DataFrame,
                     threshold_pct: float = 0.10) -> Dict[str, List[Tuple[float, int]]]:
        """
        Find strikes with unusually high OI (support/resistance levels).

        High OI at a strike creates a "wall" - market makers who sold options
        at that strike have an incentive to defend it.

        Args:
            calls_df: DataFrame with call options
            puts_df: DataFrame with put options
            threshold_pct: Minimum % of total OI to qualify as a wall (default: 10%)

        Returns:
            Dictionary with:
                - call_walls: List of (strike, oi) tuples for call walls
                - put_walls: List of (strike, oi) tuples for put walls
        """
        total_call_oi = calls_df['open_interest'].sum()
        total_put_oi = puts_df['open_interest'].sum()

        # Find call walls
        call_threshold = total_call_oi * threshold_pct
        call_walls = calls_df[calls_df['open_interest'] >= call_threshold].copy()
        call_walls = call_walls.sort_values('open_interest', ascending=False)
        call_wall_list = list(zip(call_walls['strike'].values,
                                 call_walls['open_interest'].values))

        # Find put walls
        put_threshold = total_put_oi * threshold_pct
        put_walls = puts_df[puts_df['open_interest'] >= put_threshold].copy()
        put_walls = put_walls.sort_values('open_interest', ascending=False)
        put_wall_list = list(zip(put_walls['strike'].values,
                                put_walls['open_interest'].values))

        result = {
            'call_walls': [(float(s), int(oi)) for s, oi in call_wall_list],
            'put_walls': [(float(s), int(oi)) for s, oi in put_wall_list]
        }

        logger.info(f"Found {len(call_wall_list)} call walls and {len(put_wall_list)} put walls")

        return result

    def calculate_put_call_ratio(self, calls_df: pd.DataFrame,
                                 puts_df: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate put/call ratios.

        Interpretation:
        - Ratio > 1: More puts than calls (bearish sentiment)
        - Ratio < 1: More calls than puts (bullish sentiment)
        - Ratio ~ 1: Neutral sentiment

        Args:
            calls_df: DataFrame with call options
            puts_df: DataFrame with put options

        Returns:
            Dictionary with:
                - oi_ratio: Put OI / Call OI
                - volume_ratio: Put Volume / Call Volume
                - interpretation: Text interpretation
        """
        total_call_oi = calls_df['open_interest'].sum()
        total_put_oi = puts_df['open_interest'].sum()

        total_call_volume = calls_df['volume'].sum() if 'volume' in calls_df.columns else 0
        total_put_volume = puts_df['volume'].sum() if 'volume' in puts_df.columns else 0

        # Calculate ratios (avoid division by zero)
        oi_ratio = total_put_oi / total_call_oi if total_call_oi > 0 else 0
        volume_ratio = total_put_volume / total_call_volume if total_call_volume > 0 else 0

        # Interpretation
        if oi_ratio > 1.2:
            interpretation = "Bearish (High put interest)"
        elif oi_ratio < 0.8:
            interpretation = "Bullish (High call interest)"
        else:
            interpretation = "Neutral"

        result = {
            'oi_ratio': float(oi_ratio),
            'volume_ratio': float(volume_ratio),
            'total_call_oi': int(total_call_oi),
            'total_put_oi': int(total_put_oi),
            'total_call_volume': int(total_call_volume),
            'total_put_volume': int(total_put_volume),
            'interpretation': interpretation
        }

        logger.info(f"Put/Call ratio: {oi_ratio:.2f} ({interpretation})")

        return result

    def analyze_oi_distribution(self, calls_df: pd.DataFrame, puts_df: pd.DataFrame,
                                spot_price: float) -> Dict[str, any]:
        """
        Comprehensive OI analysis.

        Args:
            calls_df: DataFrame with call options
            puts_df: DataFrame with put options
            spot_price: Current stock price

        Returns:
            Dictionary with all OI metrics
        """
        # Calculate all metrics
        weighted_avgs = self.calculate_weighted_averages(calls_df, puts_df, spot_price)
        max_pain = self.find_max_pain(calls_df, puts_df)
        oi_walls = self.find_oi_walls(calls_df, puts_df)
        pc_ratio = self.calculate_put_call_ratio(calls_df, puts_df)

        # Combine results
        analysis = {
            'spot_price': float(spot_price),
            **weighted_avgs,
            'max_pain': max_pain,
            'oi_walls': oi_walls,
            'put_call_ratio': pc_ratio,
            'metrics_summary': self._generate_summary(
                spot_price, weighted_avgs, max_pain, pc_ratio
            )
        }

        return analysis

    def _generate_summary(self, spot_price: float, weighted_avgs: Dict,
                         max_pain: float, pc_ratio: Dict) -> str:
        """Generate human-readable summary of OI analysis."""
        summary_lines = []

        # Price expectations
        all_avg = weighted_avgs['all_wgt_avg']
        deviation = (all_avg - spot_price) / spot_price * 100

        if deviation > 2:
            summary_lines.append(f"Market expects price to move UP to ${all_avg:.2f} ({deviation:+.1f}%)")
        elif deviation < -2:
            summary_lines.append(f"Market expects price to move DOWN to ${all_avg:.2f} ({deviation:+.1f}%)")
        else:
            summary_lines.append(f"Market expects price near current levels (${all_avg:.2f})")

        # Sentiment
        summary_lines.append(f"Sentiment: {pc_ratio['interpretation']}")

        # Max pain
        pain_deviation = (max_pain - spot_price) / spot_price * 100
        summary_lines.append(f"Max pain at ${max_pain:.2f} ({pain_deviation:+.1f}% from spot)")

        return " | ".join(summary_lines)


def main():
    """Example usage of OICalculator."""
    logging.basicConfig(level=logging.INFO)

    # Create sample data
    strikes = np.arange(130, 151, 1)  # $130-$150 in $1 increments

    # Simulate OI distribution (higher OI near ATM)
    spot = 140
    calls_oi = [max(0, int(10000 * np.exp(-0.02 * (s - spot)**2))) for s in strikes]
    puts_oi = [max(0, int(12000 * np.exp(-0.02 * (s - spot)**2))) for s in strikes]

    calls_df = pd.DataFrame({
        'strike': strikes,
        'open_interest': calls_oi,
        'volume': [oi // 10 for oi in calls_oi]
    })

    puts_df = pd.DataFrame({
        'strike': strikes,
        'open_interest': puts_oi,
        'volume': [oi // 10 for oi in puts_oi]
    })

    # Run analysis
    calculator = OICalculator()

    print("\n" + "="*60)
    print("OI Analysis Example")
    print("="*60 + "\n")

    analysis = calculator.analyze_oi_distribution(calls_df, puts_df, spot)

    print(f"Spot Price: ${analysis['spot_price']:.2f}\n")

    print("Weighted Averages:")
    print(f"  Call Wgt Avg: ${analysis['call_wgt_avg']:.2f}")
    print(f"  Put Wgt Avg:  ${analysis['put_wgt_avg']:.2f}")
    print(f"  All Wgt Avg:  ${analysis['all_wgt_avg']:.2f}\n")

    print(f"Max Pain: ${analysis['max_pain']:.2f}\n")

    print("Put/Call Ratio:")
    print(f"  OI Ratio: {analysis['put_call_ratio']['oi_ratio']:.2f}")
    print(f"  Interpretation: {analysis['put_call_ratio']['interpretation']}\n")

    print("OI Walls:")
    print(f"  Call Walls: {analysis['oi_walls']['call_walls'][:3]}")
    print(f"  Put Walls:  {analysis['oi_walls']['put_walls'][:3]}\n")

    print("Summary:")
    print(f"  {analysis['metrics_summary']}")


if __name__ == "__main__":
    main()

"""
Butterfly spread strategy builder.

Constructs iron butterfly and broken wing butterfly spreads for
defined-risk options trading.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class ButterflyTrade:
    """Container for butterfly trade structure."""
    symbol: str
    expiration: str
    strategy_type: str  # 'iron_butterfly' or 'broken_wing_butterfly'
    center_strike: float
    legs: List[Dict]  # List of option legs
    max_profit: float
    max_loss: float
    breakeven_lower: float
    breakeven_upper: float
    credit_received: float
    reward_risk_ratio: float
    probability_of_profit: Optional[float] = None

    def __repr__(self) -> str:
        return (f"ButterflyTrade({self.strategy_type} on {self.symbol} "
                f"@ ${self.center_strike}, Max P/L: ${self.max_profit:.2f}/"
                f"${self.max_loss:.2f}, R:R={self.reward_risk_ratio:.2f})")


class ButterflyBuilder:
    """
    Constructs butterfly spread strategies.

    Strategies:
    - Iron Butterfly: Sell ATM straddle, buy OTM strangle
    - Broken Wing Butterfly: Asymmetric wings for directional bias
    """

    def __init__(self):
        """Initialize butterfly builder."""
        pass

    def build_iron_butterfly(self, center_strike: float, wing_width: float,
                            expiration: str, symbol: str = "NVDA",
                            spot_price: Optional[float] = None) -> ButterflyTrade:
        """
        Build an iron butterfly spread.

        Structure:
        - BUY 1 put at (center - wing_width)
        - SELL 1 put at center
        - SELL 1 call at center
        - BUY 1 call at (center + wing_width)

        Args:
            center_strike: Center strike (typically ATM or predicted price)
            wing_width: Distance from center to long strikes
            expiration: Expiration date (YYYY-MM-DD)
            symbol: Stock symbol
            spot_price: Current stock price (for probability calculation)

        Returns:
            ButterflyTrade object
        """
        # Define legs
        long_put_strike = center_strike - wing_width
        short_put_strike = center_strike
        short_call_strike = center_strike
        long_call_strike = center_strike + wing_width

        legs = [
            {
                'action': 'BUY',
                'type': 'PUT',
                'strike': long_put_strike,
                'quantity': 1
            },
            {
                'action': 'SELL',
                'type': 'PUT',
                'strike': short_put_strike,
                'quantity': 1
            },
            {
                'action': 'SELL',
                'type': 'CALL',
                'strike': short_call_strike,
                'quantity': 1
            },
            {
                'action': 'BUY',
                'type': 'CALL',
                'strike': long_call_strike,
                'quantity': 1
            }
        ]

        # Calculate max profit/loss (per contract, in dollars)
        # Max profit = credit received (occurs at center strike)
        # For iron butterfly, typical credit is ~30-40% of wing width
        # We'll estimate credit as 35% of wing width
        credit_received = wing_width * 0.35

        max_profit = credit_received
        max_loss = wing_width - credit_received

        # Breakevens
        breakeven_lower = center_strike - credit_received
        breakeven_upper = center_strike + credit_received

        # Reward:Risk ratio
        reward_risk = max_profit / max_loss if max_loss > 0 else 0

        # Probability of profit (if spot price provided)
        pop = None
        if spot_price is not None:
            pop = self._estimate_probability_of_profit(
                spot_price, breakeven_lower, breakeven_upper
            )

        trade = ButterflyTrade(
            symbol=symbol,
            expiration=expiration,
            strategy_type='iron_butterfly',
            center_strike=center_strike,
            legs=legs,
            max_profit=max_profit,
            max_loss=max_loss,
            breakeven_lower=breakeven_lower,
            breakeven_upper=breakeven_upper,
            credit_received=credit_received,
            reward_risk_ratio=reward_risk,
            probability_of_profit=pop
        )

        logger.info(f"Built iron butterfly: {trade}")

        return trade

    def build_broken_wing_butterfly(self, center: float, short_wing: float,
                                   long_wing: float, direction: str,
                                   expiration: str, symbol: str = "NVDA") -> ButterflyTrade:
        """
        Build a broken wing butterfly with directional bias.

        Asymmetric structure allows for:
        - Better reward:risk in favored direction
        - Lower probability of max loss

        Args:
            center: Center strike
            short_wing: Distance to short strike
            long_wing: Distance to long strike (wider for safety)
            direction: 'bullish' or 'bearish'
            expiration: Expiration date
            symbol: Stock symbol

        Returns:
            ButterflyTrade object
        """
        if direction == 'bullish':
            # Skew to upside (wider call wing)
            long_put_strike = center - short_wing
            short_put_strike = center
            short_call_strike = center
            long_call_strike = center + long_wing
        else:  # bearish
            # Skew to downside (wider put wing)
            long_put_strike = center - long_wing
            short_put_strike = center
            short_call_strike = center
            long_call_strike = center + short_wing

        legs = [
            {'action': 'BUY', 'type': 'PUT', 'strike': long_put_strike, 'quantity': 1},
            {'action': 'SELL', 'type': 'PUT', 'strike': short_put_strike, 'quantity': 1},
            {'action': 'SELL', 'type': 'CALL', 'strike': short_call_strike, 'quantity': 1},
            {'action': 'BUY', 'type': 'CALL', 'strike': long_call_strike, 'quantity': 1}
        ]

        # Estimate credit (slightly less than symmetric butterfly)
        avg_wing = (short_wing + long_wing) / 2
        credit_received = avg_wing * 0.30

        max_profit = credit_received
        max_loss = max(short_wing, long_wing) - credit_received

        breakeven_lower = center - credit_received
        breakeven_upper = center + credit_received

        reward_risk = max_profit / max_loss if max_loss > 0 else 0

        trade = ButterflyTrade(
            symbol=symbol,
            expiration=expiration,
            strategy_type=f'broken_wing_butterfly_{direction}',
            center_strike=center,
            legs=legs,
            max_profit=max_profit,
            max_loss=max_loss,
            breakeven_lower=breakeven_lower,
            breakeven_upper=breakeven_upper,
            credit_received=credit_received,
            reward_risk_ratio=reward_risk
        )

        logger.info(f"Built broken wing butterfly: {trade}")

        return trade

    def optimize_strikes(self, predicted_price: float, spot_price: float,
                        options_chain: Optional[pd.DataFrame] = None,
                        target_reward_risk: float = 3.0,
                        min_wing_width: float = 3.0,
                        max_wing_width: float = 10.0) -> Dict:
        """
        Find optimal butterfly strikes.

        Args:
            predicted_price: Predicted closing price
            spot_price: Current stock price
            options_chain: DataFrame with available strikes and liquidity
            target_reward_risk: Target reward:risk ratio
            min_wing_width: Minimum wing width
            max_wing_width: Maximum wing width

        Returns:
            Dictionary with optimal parameters
        """
        # Center strike should be near predicted price
        # Round to nearest strike (typically $1 or $0.50 increments)
        center = round(predicted_price * 2) / 2  # Round to nearest $0.50

        # Try different wing widths
        best_trade = None
        best_score = -float('inf')

        for wing_width in np.arange(min_wing_width, max_wing_width + 0.5, 0.5):
            # Build trade
            trade = self.build_iron_butterfly(
                center_strike=center,
                wing_width=wing_width,
                expiration='2025-01-17',  # Placeholder
                spot_price=spot_price
            )

            # Score based on multiple factors
            score = self._score_trade(trade, target_reward_risk, spot_price)

            if score > best_score:
                best_score = score
                best_trade = trade

        if best_trade is None:
            logger.warning("No optimal butterfly found, using default")
            best_trade = self.build_iron_butterfly(center, 5.0, '2025-01-17')

        optimal = {
            'center_strike': best_trade.center_strike,
            'wing_width': (best_trade.breakeven_upper - best_trade.center_strike) / \
                         best_trade.credit_received * best_trade.credit_received,
            'trade': best_trade,
            'score': best_score
        }

        logger.info(f"Optimal butterfly: center=${optimal['center_strike']:.2f}, "
                   f"wing=${optimal['wing_width']:.2f}")

        return optimal

    def _score_trade(self, trade: ButterflyTrade, target_reward_risk: float,
                    spot_price: float) -> float:
        """
        Score a trade based on multiple criteria.

        Factors:
        - Reward:risk ratio
        - Probability of profit
        - Distance from spot (prefer closer)
        """
        score = 0

        # Reward:risk component (prefer meeting target)
        rr_diff = abs(trade.reward_risk_ratio - target_reward_risk)
        rr_score = max(0, 1 - rr_diff / target_reward_risk)
        score += rr_score * 40  # 40% weight

        # Probability of profit
        if trade.probability_of_profit:
            score += trade.probability_of_profit * 30  # 30% weight

        # Distance from spot (prefer center near spot)
        distance_pct = abs(trade.center_strike - spot_price) / spot_price
        distance_score = max(0, 1 - distance_pct / 0.05)  # Penalize >5% away
        score += distance_score * 30  # 30% weight

        return score

    def _estimate_probability_of_profit(self, spot_price: float,
                                       breakeven_lower: float,
                                       breakeven_upper: float,
                                       implied_vol: float = 0.50,
                                       days_to_expiry: int = 5) -> float:
        """
        Estimate probability of profit using simplified Black-Scholes.

        Assumes price follows lognormal distribution.

        Args:
            spot_price: Current price
            breakeven_lower: Lower breakeven
            breakeven_upper: Upper breakeven
            implied_vol: Implied volatility (annualized)
            days_to_expiry: Days to expiration

        Returns:
            Probability (0-1)
        """
        from scipy.stats import norm

        # Time in years
        t = days_to_expiry / 365.0

        # Standard deviation of price movement
        std_dev = spot_price * implied_vol * np.sqrt(t)

        # Z-scores for breakevens
        if std_dev == 0:
            return 1.0 if breakeven_lower <= spot_price <= breakeven_upper else 0.0

        z_lower = (breakeven_lower - spot_price) / std_dev
        z_upper = (breakeven_upper - spot_price) / std_dev

        # Probability price stays between breakevens
        prob = norm.cdf(z_upper) - norm.cdf(z_lower)

        return float(prob)

    def format_for_robinhood(self, trade: ButterflyTrade) -> str:
        """
        Format trade for manual entry on Robinhood.

        Returns:
            Human-readable trade instructions
        """
        lines = []

        lines.append(f"\n{'='*60}")
        lines.append(f"{trade.strategy_type.upper().replace('_', ' ')} - {trade.symbol}")
        lines.append(f"Expiration: {trade.expiration}")
        lines.append(f"{'='*60}\n")

        lines.append("LEGS TO ENTER:")
        for i, leg in enumerate(trade.legs, 1):
            lines.append(f"  {i}. {leg['action']} {leg['quantity']} {trade.symbol} "
                        f"${leg['strike']:.2f} {leg['type']}")

        lines.append(f"\nNET CREDIT: ${trade.credit_received:.2f} (per contract)")

        lines.append("\nRISK/REWARD:")
        lines.append(f"  Max Profit: ${trade.max_profit:.2f}")
        lines.append(f"  Max Loss:   ${trade.max_loss:.2f}")
        lines.append(f"  Reward:Risk: {trade.reward_risk_ratio:.2f}:1")

        lines.append("\nBREAKEVENS:")
        lines.append(f"  Lower: ${trade.breakeven_lower:.2f}")
        lines.append(f"  Upper: ${trade.breakeven_upper:.2f}")

        if trade.probability_of_profit:
            lines.append(f"\nProbability of Profit: {trade.probability_of_profit*100:.1f}%")

        lines.append(f"\n{'='*60}\n")

        return "\n".join(lines)

    def calculate_pnl_at_price(self, trade: ButterflyTrade,
                              price_range: Optional[np.ndarray] = None) -> pd.DataFrame:
        """
        Calculate P&L at expiration for different prices.

        Args:
            trade: ButterflyTrade object
            price_range: Array of prices to calculate (default: ±20% from center)

        Returns:
            DataFrame with columns: price, pnl
        """
        if price_range is None:
            center = trade.center_strike
            price_range = np.linspace(center * 0.8, center * 1.2, 100)

        pnl_values = []

        for price in price_range:
            # Calculate value of each leg at expiration
            total_value = 0

            for leg in trade.legs:
                strike = leg['strike']
                quantity = leg['quantity']
                leg_type = leg['type']
                action = leg['action']

                # Calculate intrinsic value
                if leg_type == 'CALL':
                    intrinsic = max(0, price - strike)
                else:  # PUT
                    intrinsic = max(0, strike - price)

                # Apply action (BUY = pay, SELL = collect)
                if action == 'BUY':
                    total_value -= intrinsic
                else:  # SELL
                    total_value += intrinsic

            # Add credit received upfront
            pnl = total_value + trade.credit_received

            pnl_values.append({'price': price, 'pnl': pnl})

        df = pd.DataFrame(pnl_values)
        return df


def main():
    """Example usage of ButterflyBuilder."""
    logging.basicConfig(level=logging.INFO)

    builder = ButterflyBuilder()

    print("\n" + "="*60)
    print("Butterfly Strategy Examples")
    print("="*60)

    # Example 1: Iron Butterfly
    print("\n1. IRON BUTTERFLY")
    butterfly = builder.build_iron_butterfly(
        center_strike=142.0,
        wing_width=5.0,
        expiration='2025-01-17',
        symbol='NVDA',
        spot_price=140.0
    )

    print(builder.format_for_robinhood(butterfly))

    # Example 2: Optimized Butterfly
    print("\n2. OPTIMIZED BUTTERFLY")
    optimal = builder.optimize_strikes(
        predicted_price=142.0,
        spot_price=140.0,
        target_reward_risk=3.0
    )

    print(f"Optimal wing width: ${optimal['wing_width']:.2f}")
    print(builder.format_for_robinhood(optimal['trade']))

    # Example 3: Broken Wing Butterfly
    print("\n3. BROKEN WING BUTTERFLY (Bullish)")
    bwb = builder.build_broken_wing_butterfly(
        center=142.0,
        short_wing=5.0,
        long_wing=8.0,
        direction='bullish',
        expiration='2025-01-17'
    )

    print(builder.format_for_robinhood(bwb))


if __name__ == "__main__":
    main()

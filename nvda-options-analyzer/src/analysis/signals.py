"""
Trading signal generator based on price predictions and deviations.

Generates signals when spot price deviates significantly from predicted price.
"""

import pandas as pd
from typing import Dict, List, Optional
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class SignalGenerator:
    """
    Generates trading signals based on price predictions and market conditions.

    Signal logic:
    - When spot << predicted: BULLISH (stock is "cheap")
    - When spot >> predicted: BEARISH (stock is "expensive")
    - Small deviation: NEUTRAL (no edge)
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        Initialize signal generator.

        Args:
            config: Configuration dictionary with thresholds
        """
        # Default thresholds
        self.config = {
            'deviation_threshold': 0.02,  # 2%
            'strong_signal_threshold': 0.03,  # 3%
            'min_confidence': 0.6,
            'min_days_to_expiry': 2,
            'max_days_to_expiry': 7
        }

        # Update with provided config
        if config:
            self.config.update(config)

        logger.info(f"SignalGenerator initialized with config: {self.config}")

    def generate_signal(self, spot_price: float, prediction: Dict,
                       expiration_date: str) -> Dict:
        """
        Generate trading signal based on price deviation.

        Args:
            spot_price: Current stock price
            prediction: Prediction dictionary from PricePredictor
            expiration_date: Option expiration date

        Returns:
            Signal dictionary with:
                - signal: Signal type (STRONG_BULLISH, BULLISH, NEUTRAL, etc.)
                - strength: Signal strength (0-1)
                - deviation_pct: Deviation percentage
                - entry_rationale: Why to enter trade
                - suggested_strategy: Which strategy to use
                - timestamp: When signal was generated
        """
        predicted_price = prediction['predicted_price']
        confidence = prediction['confidence']
        days_to_expiry = prediction.get('days_to_expiry', 0)

        # Calculate deviation (negative = spot below predicted)
        deviation = spot_price - predicted_price
        deviation_pct = deviation / predicted_price

        # Determine signal type
        signal_type = self._classify_signal(deviation_pct)

        # Calculate signal strength (combines deviation and confidence)
        strength = self._calculate_strength(deviation_pct, confidence)

        # Determine suggested strategy
        suggested_strategy = self._suggest_strategy(
            signal_type, confidence, deviation_pct, days_to_expiry
        )

        # Generate entry rationale
        entry_rationale = self._generate_rationale(
            spot_price, predicted_price, deviation_pct, confidence, signal_type
        )

        signal = {
            'signal': signal_type,
            'strength': float(strength),
            'deviation_pct': float(deviation_pct),
            'spot_price': float(spot_price),
            'predicted_price': float(predicted_price),
            'confidence': float(confidence),
            'expiration_date': expiration_date,
            'days_to_expiry': days_to_expiry,
            'entry_rationale': entry_rationale,
            'suggested_strategy': suggested_strategy,
            'timestamp': datetime.now()
        }

        logger.info(f"Generated signal: {signal_type} (strength: {strength:.2f}, "
                   f"deviation: {deviation_pct*100:+.1f}%)")

        return signal

    def _classify_signal(self, deviation_pct: float) -> str:
        """
        Classify signal based on deviation.

        Args:
            deviation_pct: Deviation from predicted price (negative = below)

        Returns:
            Signal type
        """
        strong_threshold = self.config['strong_signal_threshold']
        threshold = self.config['deviation_threshold']

        if deviation_pct < -strong_threshold:
            return 'STRONG_BULLISH'
        elif deviation_pct < -threshold:
            return 'BULLISH'
        elif deviation_pct > strong_threshold:
            return 'STRONG_BEARISH'
        elif deviation_pct > threshold:
            return 'BEARISH'
        else:
            return 'NEUTRAL'

    def _calculate_strength(self, deviation_pct: float, confidence: float) -> float:
        """
        Calculate signal strength.

        Combines:
        1. Magnitude of deviation
        2. Prediction confidence

        Returns:
            Strength between 0 and 1
        """
        # Normalize deviation to 0-1 scale (0-10% deviation -> 0-1)
        deviation_component = min(abs(deviation_pct) / 0.10, 1.0)

        # Weight: 60% deviation, 40% confidence
        strength = 0.6 * deviation_component + 0.4 * confidence

        return min(max(strength, 0.0), 1.0)

    def _suggest_strategy(self, signal_type: str, confidence: float,
                         deviation_pct: float, days_to_expiry: int) -> str:
        """
        Suggest which options strategy to use.

        Args:
            signal_type: Type of signal
            confidence: Prediction confidence
            deviation_pct: Deviation from predicted
            days_to_expiry: Days until expiration

        Returns:
            Strategy name or 'none'
        """
        # No trade on neutral signals
        if signal_type == 'NEUTRAL':
            return 'none'

        # Need minimum confidence
        if confidence < self.config['min_confidence']:
            return 'none'

        # Need minimum time to expiry
        if days_to_expiry < self.config['min_days_to_expiry']:
            logger.warning(f"Too close to expiry ({days_to_expiry} days)")
            return 'none'

        # Choose strategy based on confidence and deviation
        if confidence >= 0.75 and abs(deviation_pct) >= 0.025:
            # High confidence + significant deviation = Iron Butterfly
            # (bet on specific price)
            return 'iron_butterfly'
        elif confidence >= 0.60:
            # Moderate confidence = Iron Condor
            # (bet on range)
            return 'iron_condor'
        else:
            # Low confidence = no trade
            return 'none'

    def _generate_rationale(self, spot_price: float, predicted_price: float,
                           deviation_pct: float, confidence: float,
                           signal_type: str) -> str:
        """Generate human-readable entry rationale."""
        lines = []

        # Price comparison
        if deviation_pct < 0:
            lines.append(f"Spot (${spot_price:.2f}) is {abs(deviation_pct)*100:.1f}% "
                        f"below predicted (${predicted_price:.2f})")
            lines.append("Market expects price to rise toward OI-weighted average")
        elif deviation_pct > 0:
            lines.append(f"Spot (${spot_price:.2f}) is {deviation_pct*100:.1f}% "
                        f"above predicted (${predicted_price:.2f})")
            lines.append("Market expects price to fall toward OI-weighted average")
        else:
            lines.append("Spot price aligned with predicted price")

        # Confidence
        lines.append(f"Prediction confidence: {confidence*100:.0f}%")

        # Signal assessment
        if signal_type in ['STRONG_BULLISH', 'STRONG_BEARISH']:
            lines.append(f"Strong {signal_type.split('_')[1].lower()} signal - significant edge")
        elif signal_type in ['BULLISH', 'BEARISH']:
            lines.append(f"{signal_type} signal - moderate edge")
        else:
            lines.append("No significant edge")

        return " | ".join(lines)

    def should_enter_trade(self, signal: Dict, current_positions: int = 0,
                          max_positions: int = 3) -> tuple[bool, List[str]]:
        """
        Determine if signal meets criteria for trade entry.

        Args:
            signal: Signal dictionary
            current_positions: Number of currently open positions
            max_positions: Maximum allowed positions

        Returns:
            Tuple of (should_enter, reasons)
        """
        reasons = []
        should_enter = True

        # Check signal type
        if signal['signal'] == 'NEUTRAL':
            should_enter = False
            reasons.append("Neutral signal - no edge")

        # Check strategy suggestion
        if signal['suggested_strategy'] == 'none':
            should_enter = False
            reasons.append("No strategy suggested")

        # Check confidence
        if signal['confidence'] < self.config['min_confidence']:
            should_enter = False
            reasons.append(f"Confidence too low ({signal['confidence']:.2f} "
                         f"< {self.config['min_confidence']})")

        # Check days to expiry
        if signal['days_to_expiry'] < self.config['min_days_to_expiry']:
            should_enter = False
            reasons.append(f"Too close to expiry ({signal['days_to_expiry']} days)")

        if signal['days_to_expiry'] > self.config['max_days_to_expiry']:
            should_enter = False
            reasons.append(f"Too far from expiry ({signal['days_to_expiry']} days)")

        # Check position limits
        if current_positions >= max_positions:
            should_enter = False
            reasons.append(f"Maximum positions reached ({current_positions}/{max_positions})")

        # If all checks passed
        if should_enter:
            reasons.append(f"{signal['signal']} signal with {signal['strength']:.2f} strength")
            reasons.append(f"Suggested strategy: {signal['suggested_strategy']}")

        return should_enter, reasons

    def calculate_edge(self, historical_signals: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate edge/performance metrics from historical signals.

        Args:
            historical_signals: DataFrame with signal history and outcomes

        Returns:
            Dictionary with performance metrics
        """
        if historical_signals.empty:
            logger.warning("No historical signals for edge calculation")
            return {}

        # Filter completed signals with outcomes
        completed = historical_signals[
            (historical_signals['outcome'].notna()) &
            (historical_signals['actual_pnl'].notna())
        ].copy()

        if len(completed) == 0:
            return {}

        # Win rate
        wins = completed[completed['actual_pnl'] > 0]
        win_rate = len(wins) / len(completed)

        # Average profit/loss
        avg_profit = wins['actual_pnl'].mean() if len(wins) > 0 else 0
        losses = completed[completed['actual_pnl'] < 0]
        avg_loss = abs(losses['actual_pnl'].mean()) if len(losses) > 0 else 0

        # Profit factor
        total_profit = wins['actual_pnl'].sum() if len(wins) > 0 else 0
        total_loss = abs(losses['actual_pnl'].sum()) if len(losses) > 0 else 1
        profit_factor = total_profit / total_loss if total_loss > 0 else 0

        # Expected value per trade
        expected_value = completed['actual_pnl'].mean()

        # Breakdown by signal type
        signal_types = {}
        for sig_type in completed['signal_type'].unique():
            sig_data = completed[completed['signal_type'] == sig_type]
            sig_wins = sig_data[sig_data['actual_pnl'] > 0]
            signal_types[sig_type] = {
                'count': len(sig_data),
                'win_rate': len(sig_wins) / len(sig_data),
                'avg_pnl': sig_data['actual_pnl'].mean()
            }

        metrics = {
            'total_signals': len(completed),
            'win_rate': float(win_rate),
            'avg_profit': float(avg_profit),
            'avg_loss': float(avg_loss),
            'profit_factor': float(profit_factor),
            'expected_value': float(expected_value),
            'signal_type_breakdown': signal_types
        }

        logger.info(f"Historical edge: Win rate {win_rate*100:.1f}%, "
                   f"Profit factor {profit_factor:.2f}, EV ${expected_value:.2f}")

        return metrics


def main():
    """Example usage of SignalGenerator."""
    logging.basicConfig(level=logging.INFO)

    # Create signal generator
    config = {
        'deviation_threshold': 0.02,
        'strong_signal_threshold': 0.03,
        'min_confidence': 0.6
    }

    generator = SignalGenerator(config)

    # Test scenarios
    scenarios = [
        {
            'name': 'Strong Bullish',
            'spot': 137.00,
            'prediction': {
                'predicted_price': 142.00,
                'confidence': 0.80,
                'days_to_expiry': 5
            }
        },
        {
            'name': 'Weak Bullish',
            'spot': 140.50,
            'prediction': {
                'predicted_price': 142.00,
                'confidence': 0.65,
                'days_to_expiry': 5
            }
        },
        {
            'name': 'Neutral',
            'spot': 141.80,
            'prediction': {
                'predicted_price': 142.00,
                'confidence': 0.75,
                'days_to_expiry': 5
            }
        },
        {
            'name': 'Strong Bearish',
            'spot': 147.00,
            'prediction': {
                'predicted_price': 142.00,
                'confidence': 0.78,
                'days_to_expiry': 5
            }
        }
    ]

    print("\n" + "="*60)
    print("Signal Generation Examples")
    print("="*60 + "\n")

    for scenario in scenarios:
        print(f"\n{scenario['name']}:")
        print(f"  Spot: ${scenario['spot']:.2f}")
        print(f"  Predicted: ${scenario['prediction']['predicted_price']:.2f}")

        signal = generator.generate_signal(
            scenario['spot'],
            scenario['prediction'],
            '2025-01-17'
        )

        print(f"  Signal: {signal['signal']}")
        print(f"  Strength: {signal['strength']:.2f}")
        print(f"  Strategy: {signal['suggested_strategy']}")

        should_enter, reasons = generator.should_enter_trade(signal)
        print(f"  Enter Trade: {should_enter}")
        print(f"  Reasons: {', '.join(reasons)}")


if __name__ == "__main__":
    main()

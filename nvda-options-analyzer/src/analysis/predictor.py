"""
Price predictor using OI-weighted averages.

Predicts weekly closing prices based on options market positioning.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import logging

from .oi_calculator import OICalculator

logger = logging.getLogger(__name__)


class PricePredictor:
    """
    Predicts stock prices based on OI distribution.

    The core hypothesis: The OI-weighted average strike represents where
    the options market collectively expects the price to settle.
    """

    def __init__(self, oi_calculator: Optional[OICalculator] = None,
                 historical_data: Optional[pd.DataFrame] = None):
        """
        Initialize price predictor.

        Args:
            oi_calculator: OICalculator instance (creates new if None)
            historical_data: Historical predictions for accuracy calibration
        """
        self.oi_calculator = oi_calculator or OICalculator()
        self.historical_data = historical_data
        self.accuracy_metrics = None

        if historical_data is not None:
            self.accuracy_metrics = self.calculate_historical_accuracy(historical_data)

    def predict_weekly_close(self, oi_metrics: Dict, spot_price: float,
                            expiration_date: str) -> Dict:
        """
        Predict weekly closing price using OI metrics.

        Args:
            oi_metrics: Dictionary from OICalculator.analyze_oi_distribution()
            spot_price: Current stock price
            expiration_date: Target expiration date

        Returns:
            Dictionary with:
                - predicted_price: Primary prediction
                - confidence: Confidence score (0-1)
                - predicted_range: (low, high) tuple
                - supporting_factors: List of reasons for prediction
                - days_to_expiry: Days until expiration
        """
        # Primary prediction is the all-weighted average
        predicted_price = oi_metrics['all_wgt_avg']

        # Calculate confidence based on multiple factors
        confidence = self._calculate_confidence(oi_metrics, spot_price)

        # Calculate prediction range
        predicted_range = self._calculate_range(predicted_price, oi_metrics, confidence)

        # Days to expiry
        exp_date = datetime.strptime(expiration_date, '%Y-%m-%d').date()
        days_to_expiry = (exp_date - datetime.now().date()).days

        # Supporting factors for the prediction
        supporting_factors = self._generate_supporting_factors(
            oi_metrics, spot_price, predicted_price, confidence
        )

        prediction = {
            'predicted_price': float(predicted_price),
            'confidence': float(confidence),
            'predicted_range': (float(predicted_range[0]), float(predicted_range[1])),
            'supporting_factors': supporting_factors,
            'days_to_expiry': days_to_expiry,
            'call_wgt_avg': float(oi_metrics['call_wgt_avg']),
            'put_wgt_avg': float(oi_metrics['put_wgt_avg']),
            'max_pain': float(oi_metrics['max_pain']),
            'put_call_ratio': float(oi_metrics['put_call_ratio']['oi_ratio']),
            'total_oi': oi_metrics['total_call_oi'] + oi_metrics['total_put_oi']
        }

        logger.info(f"Prediction: ${predicted_price:.2f} (confidence: {confidence:.2f}, "
                   f"range: ${predicted_range[0]:.2f}-${predicted_range[1]:.2f})")

        return prediction

    def _calculate_confidence(self, oi_metrics: Dict, spot_price: float) -> float:
        """
        Calculate confidence score for the prediction.

        Factors:
        1. Tightness of call/put weighted averages (tighter = higher confidence)
        2. Total OI volume (higher = more market consensus)
        3. Distance from spot (closer = higher confidence)
        4. Historical accuracy (if available)

        Returns:
            Confidence score between 0 and 1
        """
        confidence_factors = []

        # Factor 1: Tightness of call/put range
        call_avg = oi_metrics['call_wgt_avg']
        put_avg = oi_metrics['put_wgt_avg']
        range_spread = abs(call_avg - put_avg) / spot_price

        if range_spread < 0.02:  # Within 2%
            tightness_score = 1.0
        elif range_spread < 0.05:  # Within 5%
            tightness_score = 0.7
        else:
            tightness_score = 0.4

        confidence_factors.append(('tightness', tightness_score, 0.35))

        # Factor 2: Total OI volume (normalized)
        total_oi = oi_metrics['total_call_oi'] + oi_metrics['total_put_oi']

        # Rough normalization: 100k OI = high confidence
        if total_oi >= 100000:
            volume_score = 1.0
        elif total_oi >= 50000:
            volume_score = 0.8
        elif total_oi >= 25000:
            volume_score = 0.6
        else:
            volume_score = 0.4

        confidence_factors.append(('volume', volume_score, 0.25))

        # Factor 3: Prediction distance from spot
        predicted = oi_metrics['all_wgt_avg']
        deviation = abs(predicted - spot_price) / spot_price

        if deviation < 0.02:  # Within 2%
            proximity_score = 1.0
        elif deviation < 0.05:  # Within 5%
            proximity_score = 0.8
        elif deviation < 0.10:  # Within 10%
            proximity_score = 0.6
        else:
            proximity_score = 0.4

        confidence_factors.append(('proximity', proximity_score, 0.20))

        # Factor 4: Put/Call ratio balance (extreme ratios reduce confidence)
        pc_ratio = oi_metrics['put_call_ratio']['oi_ratio']

        if 0.8 <= pc_ratio <= 1.2:  # Balanced
            balance_score = 1.0
        elif 0.6 <= pc_ratio <= 1.5:
            balance_score = 0.7
        else:  # Extreme imbalance
            balance_score = 0.5

        confidence_factors.append(('balance', balance_score, 0.20))

        # Weighted average of all factors
        total_confidence = sum(score * weight for _, score, weight in confidence_factors)

        # Adjust based on historical accuracy if available
        if self.accuracy_metrics:
            historical_weight = 0.2
            accuracy_factor = self.accuracy_metrics.get('directional_accuracy', 0.5)
            total_confidence = (total_confidence * (1 - historical_weight) +
                              accuracy_factor * historical_weight)

        # Clamp to [0, 1]
        total_confidence = max(0.0, min(1.0, total_confidence))

        logger.debug(f"Confidence factors: {confidence_factors}, total: {total_confidence:.2f}")

        return total_confidence

    def _calculate_range(self, predicted_price: float, oi_metrics: Dict,
                        confidence: float) -> Tuple[float, float]:
        """
        Calculate predicted price range.

        Range width inversely proportional to confidence:
        - High confidence: Narrow range
        - Low confidence: Wide range

        Returns:
            (low, high) tuple
        """
        # Base range width based on call/put spread
        call_avg = oi_metrics['call_wgt_avg']
        put_avg = oi_metrics['put_wgt_avg']

        # Use the wider of: call/put spread or confidence-based range
        call_put_range = abs(call_avg - put_avg)

        # Confidence-based range (inversely proportional)
        confidence_range_pct = 0.15 * (1 - confidence)  # 0-15% based on confidence
        confidence_range = predicted_price * confidence_range_pct

        # Use the wider range for conservatism
        range_width = max(call_put_range, confidence_range)

        # Ensure minimum range of 1%
        min_range = predicted_price * 0.01
        range_width = max(range_width, min_range)

        low = predicted_price - range_width / 2
        high = predicted_price + range_width / 2

        return (low, high)

    def _generate_supporting_factors(self, oi_metrics: Dict, spot_price: float,
                                    predicted_price: float, confidence: float) -> List[str]:
        """Generate human-readable supporting factors for the prediction."""
        factors = []

        # Deviation from spot
        deviation_pct = (predicted_price - spot_price) / spot_price * 100

        if abs(deviation_pct) < 1:
            factors.append(f"Market expects price to hold near ${spot_price:.2f}")
        elif deviation_pct > 0:
            factors.append(f"Bullish bias: +{deviation_pct:.1f}% above current price")
        else:
            factors.append(f"Bearish bias: {deviation_pct:.1f}% below current price")

        # OI concentration
        total_oi = oi_metrics['total_call_oi'] + oi_metrics['total_put_oi']
        factors.append(f"Total OI: {total_oi:,} contracts")

        # Call/Put agreement
        call_avg = oi_metrics['call_wgt_avg']
        put_avg = oi_metrics['put_wgt_avg']
        spread_pct = abs(call_avg - put_avg) / spot_price * 100

        if spread_pct < 2:
            factors.append("Strong call/put agreement on target")
        elif spread_pct < 5:
            factors.append("Moderate call/put agreement")
        else:
            factors.append(f"Divergent call/put expectations (spread: {spread_pct:.1f}%)")

        # Sentiment
        pc_ratio = oi_metrics['put_call_ratio']['oi_ratio']
        interpretation = oi_metrics['put_call_ratio']['interpretation']
        factors.append(f"Sentiment: {interpretation} (P/C: {pc_ratio:.2f})")

        # Confidence level
        if confidence >= 0.75:
            factors.append("High confidence prediction")
        elif confidence >= 0.60:
            factors.append("Moderate confidence prediction")
        else:
            factors.append("Low confidence - use wider range")

        return factors

    def adjust_for_events(self, prediction: Dict, earnings_date: Optional[str] = None,
                         ex_div_date: Optional[str] = None) -> Dict:
        """
        Adjust prediction for known events.

        Args:
            prediction: Prediction dictionary
            earnings_date: Earnings announcement date (YYYY-MM-DD)
            ex_div_date: Ex-dividend date (YYYY-MM-DD)

        Returns:
            Adjusted prediction dictionary
        """
        adjusted = prediction.copy()
        adjustments = []

        # Check for earnings
        if earnings_date:
            earnings_dt = datetime.strptime(earnings_date, '%Y-%m-%d').date()
            exp_dt = datetime.strptime(prediction.get('expiration_date', '2099-12-31'),
                                      '%Y-%m-%d').date()

            # If earnings before expiration, widen range and reduce confidence
            if earnings_dt < exp_dt:
                # Widen range by 50%
                low, high = adjusted['predicted_range']
                center = (low + high) / 2
                width = high - low
                new_width = width * 1.5

                adjusted['predicted_range'] = (center - new_width/2, center + new_width/2)
                adjusted['confidence'] *= 0.7  # Reduce confidence

                adjustments.append("Range widened for earnings volatility")
                logger.warning("Earnings before expiration - reduced confidence")

        # Check for dividend
        if ex_div_date:
            # Could adjust predicted price down by dividend amount
            # (stock price typically drops by dividend on ex-date)
            adjustments.append("Consider dividend impact on ex-date")

        if adjustments:
            adjusted['adjustments'] = adjustments

        return adjusted

    def calculate_historical_accuracy(self, predictions_df: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate accuracy metrics from historical predictions.

        Args:
            predictions_df: DataFrame with columns:
                - predicted_price
                - actual_close
                - confidence

        Returns:
            Dictionary with accuracy metrics:
                - mae: Mean Absolute Error
                - rmse: Root Mean Squared Error
                - directional_accuracy: % of correct direction predictions
                - within_range_pct: % of actuals within predicted range
        """
        if predictions_df.empty or 'actual_close' not in predictions_df.columns:
            logger.warning("No historical data available for accuracy calculation")
            return {}

        # Filter rows with actual outcomes
        completed = predictions_df[predictions_df['actual_close'].notna()].copy()

        if len(completed) == 0:
            return {}

        # Mean Absolute Error
        mae = (completed['actual_close'] - completed['predicted_price']).abs().mean()

        # Root Mean Squared Error
        rmse = np.sqrt(((completed['actual_close'] - completed['predicted_price']) ** 2).mean())

        # Directional accuracy
        if 'spot_price' in completed.columns:
            predicted_direction = np.sign(completed['predicted_price'] - completed['spot_price'])
            actual_direction = np.sign(completed['actual_close'] - completed['spot_price'])
            directional_accuracy = (predicted_direction == actual_direction).mean()
        else:
            directional_accuracy = None

        # Within range percentage
        if 'predicted_range_low' in completed.columns and 'predicted_range_high' in completed.columns:
            within_range = (
                (completed['actual_close'] >= completed['predicted_range_low']) &
                (completed['actual_close'] <= completed['predicted_range_high'])
            ).mean()
        else:
            within_range = None

        metrics = {
            'mae': float(mae),
            'rmse': float(rmse),
            'directional_accuracy': float(directional_accuracy) if directional_accuracy is not None else None,
            'within_range_pct': float(within_range) if within_range is not None else None,
            'num_predictions': len(completed)
        }

        logger.info(f"Historical accuracy: MAE=${mae:.2f}, "
                   f"Directional: {directional_accuracy*100:.1f}%")

        return metrics

    def explain_prediction(self, prediction: Dict) -> str:
        """
        Generate plain English explanation of prediction.

        Args:
            prediction: Prediction dictionary

        Returns:
            Human-readable explanation
        """
        lines = []

        lines.append(f"**Price Prediction: ${prediction['predicted_price']:.2f}**")
        lines.append(f"Confidence: {prediction['confidence']*100:.0f}%")

        low, high = prediction['predicted_range']
        lines.append(f"Expected Range: ${low:.2f} - ${high:.2f}")

        lines.append(f"\nDays to Expiry: {prediction['days_to_expiry']}")

        lines.append("\nKey Factors:")
        for i, factor in enumerate(prediction['supporting_factors'], 1):
            lines.append(f"  {i}. {factor}")

        return "\n".join(lines)


def main():
    """Example usage of PricePredictor."""
    logging.basicConfig(level=logging.INFO)

    # Create sample OI metrics
    oi_metrics = {
        'call_wgt_avg': 142.5,
        'put_wgt_avg': 141.5,
        'all_wgt_avg': 142.0,
        'total_call_oi': 50000,
        'total_put_oi': 48000,
        'max_pain': 141.0,
        'put_call_ratio': {'oi_ratio': 0.96, 'interpretation': 'Neutral'}
    }

    spot_price = 140.50
    expiration_date = '2025-01-17'

    predictor = PricePredictor()

    print("\n" + "="*60)
    print("Price Prediction Example")
    print("="*60 + "\n")

    prediction = predictor.predict_weekly_close(oi_metrics, spot_price, expiration_date)

    print(predictor.explain_prediction(prediction))


if __name__ == "__main__":
    main()

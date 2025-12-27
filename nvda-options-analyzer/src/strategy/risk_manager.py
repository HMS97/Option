"""
Risk management for options trading.

Handles position sizing, risk limits, and trade validation.
"""

from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
import logging

from .butterfly import ButterflyTrade

logger = logging.getLogger(__name__)


@dataclass
class RiskMetrics:
    """Container for risk metrics."""
    total_risk: float
    risk_pct: float
    position_count: int
    available_risk: float
    max_position_size: int


class RiskManager:
    """
    Manages position sizing and risk limits.

    Key principles:
    - Never risk more than X% on a single trade
    - Never have more than Y% total portfolio risk
    - Limit number of concurrent positions
    """

    def __init__(self, account_size: float,
                 max_risk_per_trade_pct: float = 0.02,
                 max_total_risk_pct: float = 0.10):
        """
        Initialize risk manager.

        Args:
            account_size: Total account value
            max_risk_per_trade_pct: Max risk per trade (default: 2%)
            max_total_risk_pct: Max total portfolio risk (default: 10%)
        """
        self.account_size = account_size
        self.max_risk_per_trade_pct = max_risk_per_trade_pct
        self.max_total_risk_pct = max_total_risk_pct

        # Dollar amounts
        self.max_risk_per_trade = account_size * max_risk_per_trade_pct
        self.max_total_risk = account_size * max_total_risk_pct

        logger.info(f"RiskManager initialized: Account=${account_size:,.0f}, "
                   f"Max risk/trade=${self.max_risk_per_trade:,.0f}, "
                   f"Max total risk=${self.max_total_risk:,.0f}")

    def calculate_position_size(self, trade: ButterflyTrade,
                                current_risk: float = 0) -> Dict:
        """
        Calculate optimal position size for a trade.

        Args:
            trade: ButterflyTrade object
            current_risk: Current total risk from open positions

        Returns:
            Dictionary with:
                - num_contracts: Recommended number of contracts
                - risk_amount: Dollar risk
                - risk_pct: % of account at risk
                - capital_required: Capital needed
                - warnings: List of warnings
        """
        warnings = []

        # Max loss per contract (in dollars per contract, typically in hundreds)
        max_loss_per_contract = trade.max_loss * 100  # Convert to actual dollars

        # Calculate max contracts based on per-trade limit
        max_contracts_per_trade = int(self.max_risk_per_trade / max_loss_per_contract)

        # Calculate max contracts based on total portfolio limit
        available_risk = self.max_total_risk - current_risk
        if available_risk <= 0:
            logger.warning("No available risk capacity")
            return {
                'num_contracts': 0,
                'risk_amount': 0,
                'risk_pct': 0,
                'capital_required': 0,
                'warnings': ['No available risk capacity']
            }

        max_contracts_total = int(available_risk / max_loss_per_contract)

        # Take the minimum
        num_contracts = min(max_contracts_per_trade, max_contracts_total)

        # Ensure at least 1 contract (if there's any room)
        if num_contracts == 0 and available_risk > max_loss_per_contract:
            num_contracts = 1
            warnings.append("Position size less than 1 contract, using 1")

        # Calculate actual risk
        risk_amount = num_contracts * max_loss_per_contract
        risk_pct = risk_amount / self.account_size

        # Capital required (max loss in most cases for defined-risk spreads)
        # For iron butterfly: need to post max loss as collateral
        capital_required = risk_amount

        # Add warnings
        if num_contracts == 0:
            warnings.append(f"Trade risk (${max_loss_per_contract:.0f}) exceeds available risk")

        if risk_pct > self.max_risk_per_trade_pct:
            warnings.append(f"Risk ({risk_pct*100:.1f}%) exceeds per-trade limit "
                          f"({self.max_risk_per_trade_pct*100:.1f}%)")

        result = {
            'num_contracts': num_contracts,
            'risk_amount': risk_amount,
            'risk_pct': risk_pct,
            'capital_required': capital_required,
            'max_profit': num_contracts * trade.max_profit * 100,
            'reward_risk_ratio': trade.reward_risk_ratio,
            'warnings': warnings
        }

        logger.info(f"Position size: {num_contracts} contracts, "
                   f"risk=${risk_amount:.0f} ({risk_pct*100:.1f}%)")

        return result

    def check_trade_validity(self, trade: ButterflyTrade,
                            position_size: Dict,
                            current_positions: List[Dict]) -> Tuple[bool, List[str]]:
        """
        Validate if trade meets risk criteria.

        Args:
            trade: ButterflyTrade object
            position_size: Position size from calculate_position_size()
            current_positions: List of current open positions

        Returns:
            Tuple of (is_valid, list_of_reasons)
        """
        reasons = []
        is_valid = True

        # Check position size
        if position_size['num_contracts'] == 0:
            is_valid = False
            reasons.append("Position size is 0 - insufficient risk capacity")

        # Check reward:risk ratio
        if trade.reward_risk_ratio < 0.5:
            is_valid = False
            reasons.append(f"Poor reward:risk ratio: {trade.reward_risk_ratio:.2f}")

        # Check total risk
        current_risk = sum(p.get('risk_amount', 0) for p in current_positions)
        total_risk_after = current_risk + position_size['risk_amount']

        if total_risk_after > self.max_total_risk:
            is_valid = False
            reasons.append(f"Total risk ${total_risk_after:.0f} exceeds limit "
                         f"${self.max_total_risk:.0f}")

        # Check capital availability
        current_capital_used = sum(p.get('capital_required', 0) for p in current_positions)
        total_capital_needed = current_capital_used + position_size['capital_required']

        if total_capital_needed > self.account_size:
            is_valid = False
            reasons.append(f"Insufficient capital: need ${total_capital_needed:.0f}, "
                         f"have ${self.account_size:.0f}")

        # Check for position concentration (same symbol)
        same_symbol_positions = [p for p in current_positions
                                if p.get('symbol') == trade.symbol]

        if len(same_symbol_positions) >= 2:
            is_valid = False
            reasons.append(f"Already have {len(same_symbol_positions)} positions in {trade.symbol}")

        if is_valid:
            reasons.append("Trade passes all risk checks")

        return is_valid, reasons

    def calculate_portfolio_risk(self, positions: List[Dict]) -> RiskMetrics:
        """
        Calculate current portfolio risk metrics.

        Args:
            positions: List of position dictionaries

        Returns:
            RiskMetrics object
        """
        total_risk = sum(p.get('risk_amount', 0) for p in positions)
        risk_pct = total_risk / self.account_size
        position_count = len(positions)
        available_risk = max(0, self.max_total_risk - total_risk)

        # Max contracts for next trade (assuming average max loss)
        if positions:
            avg_risk_per_position = total_risk / position_count if position_count > 0 else 0
            if avg_risk_per_position > 0:
                max_position_size = int(available_risk / avg_risk_per_position)
            else:
                max_position_size = 999
        else:
            max_position_size = int(self.max_risk_per_trade / 100)  # Assume $100 risk per contract

        metrics = RiskMetrics(
            total_risk=total_risk,
            risk_pct=risk_pct,
            position_count=position_count,
            available_risk=available_risk,
            max_position_size=max_position_size
        )

        logger.info(f"Portfolio risk: ${total_risk:.0f} ({risk_pct*100:.1f}%), "
                   f"{position_count} positions")

        return metrics

    def suggest_exit_rules(self, trade: ButterflyTrade,
                          take_profit_pct: float = 0.50,
                          stop_loss_pct: float = 0.80,
                          dte_exit: int = 1) -> Dict[str, str]:
        """
        Suggest exit rules for the trade.

        Args:
            trade: ButterflyTrade object
            take_profit_pct: Take profit at X% of max profit (default: 50%)
            stop_loss_pct: Stop loss at X% of max loss (default: 80%)
            dte_exit: Close at X days to expiration (default: 1)

        Returns:
            Dictionary with exit rules
        """
        # Calculate exit prices
        take_profit_price = trade.credit_received * (1 - take_profit_pct)
        stop_loss_price = trade.credit_received * (1 + stop_loss_pct)

        exit_rules = {
            'take_profit': f"Close when position value drops to ${take_profit_price:.2f} "
                          f"({take_profit_pct*100:.0f}% of max profit)",

            'stop_loss': f"Close if position value rises to ${stop_loss_price:.2f} "
                        f"({stop_loss_pct*100:.0f}% of max loss)",

            'time_exit': f"Close at {dte_exit} DTE (day before expiration)",

            'breakeven_exit': f"Consider closing if underlying breaks ${trade.breakeven_lower:.2f} "
                             f"or ${trade.breakeven_upper:.2f}",

            'adjustment': "If position goes against you significantly before expiration, "
                         "consider rolling to next week or closing for loss"
        }

        return exit_rules

    def generate_risk_report(self, positions: List[Dict]) -> str:
        """
        Generate daily risk report.

        Args:
            positions: List of current positions

        Returns:
            Formatted risk report string
        """
        metrics = self.calculate_portfolio_risk(positions)

        lines = []
        lines.append("\n" + "="*60)
        lines.append("RISK REPORT")
        lines.append("="*60)

        lines.append(f"\nAccount Size: ${self.account_size:,.0f}")

        lines.append(f"\nCurrent Risk:")
        lines.append(f"  Total Risk: ${metrics.total_risk:,.0f} ({metrics.risk_pct*100:.1f}%)")
        lines.append(f"  Positions: {metrics.position_count}")
        lines.append(f"  Available Risk: ${metrics.available_risk:,.0f}")

        lines.append(f"\nRisk Limits:")
        lines.append(f"  Per Trade: ${self.max_risk_per_trade:,.0f} "
                    f"({self.max_risk_per_trade_pct*100:.1f}%)")
        lines.append(f"  Total Portfolio: ${self.max_total_risk:,.0f} "
                    f"({self.max_total_risk_pct*100:.1f}%)")

        # Risk utilization
        risk_utilization = (metrics.total_risk / self.max_total_risk * 100) \
                          if self.max_total_risk > 0 else 0

        lines.append(f"\nRisk Utilization: {risk_utilization:.1f}%")

        # Position details
        if positions:
            lines.append(f"\nOpen Positions:")
            for i, pos in enumerate(positions, 1):
                lines.append(f"  {i}. {pos.get('symbol', 'N/A')} "
                           f"{pos.get('strategy_type', 'N/A')} - "
                           f"Risk: ${pos.get('risk_amount', 0):,.0f}")

        # Warnings
        warnings = []
        if risk_utilization > 80:
            warnings.append("⚠️  High risk utilization (>80%)")

        if metrics.position_count >= 3:
            warnings.append("⚠️  At or near max position count")

        if warnings:
            lines.append("\nWarnings:")
            for warning in warnings:
                lines.append(f"  {warning}")

        lines.append("\n" + "="*60 + "\n")

        return "\n".join(lines)


def main():
    """Example usage of RiskManager."""
    logging.basicConfig(level=logging.INFO)

    from .butterfly import ButterflyBuilder

    # Create risk manager
    risk_mgr = RiskManager(
        account_size=10000,
        max_risk_per_trade_pct=0.02,
        max_total_risk_pct=0.10
    )

    # Create example trade
    builder = ButterflyBuilder()
    trade = builder.build_iron_butterfly(
        center_strike=142.0,
        wing_width=5.0,
        expiration='2025-01-17',
        symbol='NVDA'
    )

    print("\n" + "="*60)
    print("Risk Management Example")
    print("="*60)

    # Calculate position size
    position_size = risk_mgr.calculate_position_size(trade)

    print("\nPosition Sizing:")
    print(f"  Contracts: {position_size['num_contracts']}")
    print(f"  Risk: ${position_size['risk_amount']:.0f} "
          f"({position_size['risk_pct']*100:.1f}%)")
    print(f"  Max Profit: ${position_size['max_profit']:.0f}")
    print(f"  Capital Required: ${position_size['capital_required']:.0f}")

    if position_size['warnings']:
        print("\nWarnings:")
        for warning in position_size['warnings']:
            print(f"  - {warning}")

    # Check validity
    is_valid, reasons = risk_mgr.check_trade_validity(trade, position_size, [])

    print(f"\nTrade Valid: {is_valid}")
    print("Reasons:")
    for reason in reasons:
        print(f"  - {reason}")

    # Exit rules
    exit_rules = risk_mgr.suggest_exit_rules(trade)

    print("\nSuggested Exit Rules:")
    for rule_type, rule in exit_rules.items():
        print(f"  {rule_type}: {rule}")

    # Risk report
    example_positions = [
        {
            'symbol': 'NVDA',
            'strategy_type': 'iron_butterfly',
            'risk_amount': position_size['risk_amount'],
            'capital_required': position_size['capital_required']
        }
    ]

    print(risk_mgr.generate_risk_report(example_positions))


if __name__ == "__main__":
    main()

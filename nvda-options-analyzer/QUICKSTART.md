# Quick Start Guide

Get started with the NVDA Options Analyzer in 5 minutes!

## Prerequisites

- Python 3.10 or higher
- pip (Python package manager)

## Installation

### 1. Install Dependencies

```bash
cd nvda-options-analyzer
pip install -r requirements.txt
```

### 2. Test the System

Run the system test to verify everything is working:

```bash
python scripts/test_system.py
```

You should see all tests pass ✅

## First Analysis

### Run Your First Analysis

```bash
python scripts/run_analysis.py
```

This will:
- Fetch current NVDA options chain
- Calculate OI-weighted price prediction
- Generate trading signals
- Suggest butterfly trades (if signal exists)
- Save data to database

### Example Output

```
======================================================================
NVDA OPTIONS ANALYSIS - 2025-01-15 09:30:00
======================================================================

📊 Fetching options data for NVDA...

Current NVDA Price: $140.50
Target Expiration: 2025-01-17
Options Chain: 85 calls, 82 puts

🔬 Calculating OI metrics...

OI-Weighted Averages:
  Call Weighted Avg: $142.50
  Put Weighted Avg:  $141.50
  All Weighted Avg:  $142.00
  Max Pain:          $141.00

🎯 Generating price prediction...

Predicted Close: $142.00
Confidence: 75%
Expected Range: $140.50 - $143.50

🚦 Checking for trading signals...

Signal: 🟢 BULLISH
Strength: 0.72
Deviation: +1.07%

Enter Trade: ✅ YES

💼 Building suggested trade...

============================================================
IRON BUTTERFLY - NVDA
Expiration: 2025-01-17
============================================================

LEGS TO ENTER:
  1. BUY 1 NVDA $137.00 PUT
  2. SELL 1 NVDA $142.00 PUT
  3. SELL 1 NVDA $142.00 CALL
  4. BUY 1 NVDA $147.00 CALL

MAX PROFIT: $175 per contract
MAX LOSS: $325 per contract
Reward:Risk: 1.86:1

BREAKEVENS:
  Lower: $140.25
  Upper: $143.75
```

## Configuration

### Basic Settings

Edit `config/settings.yaml`:

```yaml
trading:
  default_symbol: "NVDA"
  deviation_threshold: 0.02  # 2% minimum deviation for signal

risk:
  account_size: 10000  # Your account size
  max_risk_per_trade_pct: 0.02  # Risk 2% per trade
```

### Advanced Options

- **Notifications**: Set up Telegram or Discord alerts
- **Tradier API**: Use Tradier for better real-time data
- **Backtesting**: Test strategies on historical data

See full documentation in `README.md`

## Daily Workflow

### Morning Routine (Before Market Open)

```bash
# 1. Run analysis
python scripts/run_analysis.py

# 2. If signal generated:
#    - Review suggested trade
#    - Check risk metrics
#    - Enter trade on Robinhood (manually)
```

### Data Collection (Optional)

Build historical database for backtesting:

```bash
# Collect daily snapshot
python scripts/collect_data.py

# Collect all expirations
python scripts/collect_data.py --all-expirations
```

## Command Line Options

### Run Analysis

```bash
# Basic analysis
python scripts/run_analysis.py

# Specific expiration
python scripts/run_analysis.py --expiration 2025-01-24

# Dry run (no database save)
python scripts/run_analysis.py --dry-run

# Verbose output
python scripts/run_analysis.py --verbose

# Different symbol
python scripts/run_analysis.py --symbol TSLA
```

### Collect Data

```bash
# Weekly expiration only
python scripts/collect_data.py

# All expirations
python scripts/collect_data.py --all-expirations

# Export to CSV
python scripts/collect_data.py --export-csv
```

## Understanding the Signals

### Signal Types

- **STRONG_BULLISH** 🟢🟢: Spot > 3% below predicted (strong buy)
- **BULLISH** 🟢: Spot 2-3% below predicted (buy)
- **NEUTRAL** ⚪: Spot within 2% of predicted (no trade)
- **BEARISH** 🔴: Spot 2-3% above predicted (sell)
- **STRONG_BEARISH** 🔴🔴: Spot > 3% above predicted (strong sell)

### When to Trade

A signal will suggest entering a trade when:
1. ✅ Deviation >= 2%
2. ✅ Confidence >= 60%
3. ✅ Days to expiry between 2-7
4. ✅ Suggested strategy available

## Risk Management

### Position Sizing

The system automatically calculates safe position sizes based on:
- Account size
- Maximum risk per trade (default: 2%)
- Maximum total portfolio risk (default: 10%)

### Exit Rules

Follow these rules for every trade:

1. **Take Profit**: Close at 50% of max profit
2. **Stop Loss**: Close at 80% of max loss
3. **Time Exit**: Close 1 day before expiration
4. **Breakeven Exit**: Exit if price breaks below/above breakevens

## Common Issues

### "No weekly expiration found"

- Markets are closed or no expirations in 2-7 day range
- Try: `python scripts/run_analysis.py --expiration 2025-XX-XX`

### "Error fetching options chain"

- Check internet connection
- Yahoo Finance may be rate-limiting
- Wait a few minutes and retry

### Import errors

- Make sure you're in the `nvda-options-analyzer` directory
- Reinstall requirements: `pip install -r requirements.txt`

## Next Steps

1. ✅ Run `test_system.py` - Verify installation
2. ✅ Run `run_analysis.py` - Get first signal
3. 📝 Configure `settings.yaml` - Set your account size
4. 📊 Run daily analysis - Build prediction history
5. 💼 Paper trade for 4 weeks - Verify edge before using real money
6. 🚀 Start live trading - Use real money (carefully!)

## Getting Help

- Check `README.md` for full documentation
- Review example outputs in `/notebooks`
- Open an issue on GitHub for bugs

---

**Remember**: This is for educational purposes. Options trading is risky. Start small and paper trade first!

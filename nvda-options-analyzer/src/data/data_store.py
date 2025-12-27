"""
SQLite data store for historical options data, predictions, and signals.

Stores:
- Options chain snapshots (OI, volume, prices)
- Price predictions
- Trading signals
- Trade outcomes
"""

import sqlite3
import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional, Any
from contextlib import contextmanager
import logging
import os

logger = logging.getLogger(__name__)


class OptionsDataStore:
    """
    SQLite database for storing options trading data.

    Tables:
    - oi_snapshots: Historical options chain snapshots
    - predictions: Price predictions based on OI
    - signals: Trading signals generated
    - trades: Actual trades executed (for tracking)
    """

    def __init__(self, db_path: str = "data/options_data.db"):
        """
        Initialize data store.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path

        # Ensure directory exists
        os.makedirs(os.path.dirname(db_path), exist_ok=True)

        # Initialize database
        self._initialize_database()

    @contextmanager
    def _get_connection(self):
        """Context manager for database connections."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row  # Access columns by name
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()

    def _initialize_database(self):
        """Create database tables if they don't exist."""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # OI Snapshots table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS oi_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    snapshot_date TIMESTAMP NOT NULL,
                    expiration_date DATE NOT NULL,
                    strike REAL NOT NULL,
                    option_type TEXT NOT NULL,
                    open_interest INTEGER,
                    volume INTEGER,
                    bid REAL,
                    ask REAL,
                    mid_price REAL,
                    last_price REAL,
                    implied_volatility REAL,
                    spot_price REAL NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(symbol, snapshot_date, expiration_date, strike, option_type)
                )
            """)

            # Predictions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS predictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    prediction_date TIMESTAMP NOT NULL,
                    expiration_date DATE NOT NULL,
                    spot_price REAL NOT NULL,
                    predicted_price REAL NOT NULL,
                    call_wgt_avg REAL,
                    put_wgt_avg REAL,
                    all_wgt_avg REAL,
                    max_pain REAL,
                    put_call_ratio REAL,
                    total_call_oi INTEGER,
                    total_put_oi INTEGER,
                    confidence REAL,
                    predicted_range_low REAL,
                    predicted_range_high REAL,
                    actual_close REAL,
                    deviation_pct REAL,
                    directional_correct BOOLEAN,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP,
                    UNIQUE(symbol, prediction_date, expiration_date)
                )
            """)

            # Signals table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    signal_date TIMESTAMP NOT NULL,
                    signal_type TEXT NOT NULL,
                    signal_strength REAL,
                    spot_price REAL NOT NULL,
                    predicted_price REAL NOT NULL,
                    deviation_pct REAL NOT NULL,
                    expiration_date DATE NOT NULL,
                    entry_rationale TEXT,
                    suggested_strategy TEXT,
                    suggested_strikes TEXT,
                    max_profit REAL,
                    max_loss REAL,
                    reward_risk_ratio REAL,
                    outcome TEXT,
                    actual_pnl REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP
                )
            """)

            # Trades table (for tracking actual execution)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    signal_id INTEGER,
                    symbol TEXT NOT NULL,
                    entry_date TIMESTAMP NOT NULL,
                    expiration_date DATE NOT NULL,
                    strategy_type TEXT NOT NULL,
                    strikes TEXT NOT NULL,
                    num_contracts INTEGER,
                    entry_credit REAL,
                    max_profit REAL,
                    max_loss REAL,
                    exit_date TIMESTAMP,
                    exit_debit REAL,
                    actual_pnl REAL,
                    pnl_pct REAL,
                    status TEXT DEFAULT 'open',
                    notes TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (signal_id) REFERENCES signals(id)
                )
            """)

            # Create indexes for faster queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_oi_symbol_date
                ON oi_snapshots(symbol, snapshot_date)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predictions_symbol_date
                ON predictions(symbol, prediction_date)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_signals_symbol_date
                ON signals(symbol, signal_date)
            """)

            logger.info(f"Database initialized at {self.db_path}")

    def save_snapshot(self, symbol: str, expiration: str, calls_df: pd.DataFrame,
                     puts_df: pd.DataFrame, spot_price: float,
                     snapshot_date: Optional[datetime] = None) -> int:
        """
        Save options chain snapshot to database.

        Args:
            symbol: Stock ticker
            expiration: Expiration date
            calls_df: DataFrame with call options
            puts_df: DataFrame with put options
            spot_price: Current stock price
            snapshot_date: When snapshot was taken (default: now)

        Returns:
            Number of rows inserted
        """
        if snapshot_date is None:
            snapshot_date = datetime.now()

        # Combine calls and puts
        all_options = pd.concat([calls_df, puts_df], ignore_index=True)

        # Add metadata
        all_options['symbol'] = symbol
        all_options['snapshot_date'] = snapshot_date
        all_options['expiration_date'] = expiration
        all_options['spot_price'] = spot_price

        # Select columns for database
        db_columns = [
            'symbol', 'snapshot_date', 'expiration_date', 'strike', 'option_type',
            'open_interest', 'volume', 'bid', 'ask', 'mid_price', 'last_price',
            'implied_volatility', 'spot_price'
        ]

        data_to_insert = all_options[db_columns]

        # Insert into database
        with self._get_connection() as conn:
            data_to_insert.to_sql('oi_snapshots', conn, if_exists='append',
                                 index=False, method='multi')

            rows_inserted = len(data_to_insert)
            logger.info(f"Saved {rows_inserted} option rows for {symbol} exp {expiration}")

            return rows_inserted

    def get_snapshots(self, symbol: str, start_date: Optional[str] = None,
                     end_date: Optional[str] = None,
                     expiration: Optional[str] = None) -> pd.DataFrame:
        """
        Retrieve historical snapshots.

        Args:
            symbol: Stock ticker
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            expiration: Filter by specific expiration

        Returns:
            DataFrame with snapshot data
        """
        query = "SELECT * FROM oi_snapshots WHERE symbol = ?"
        params = [symbol]

        if start_date:
            query += " AND snapshot_date >= ?"
            params.append(start_date)

        if end_date:
            query += " AND snapshot_date <= ?"
            params.append(end_date)

        if expiration:
            query += " AND expiration_date = ?"
            params.append(expiration)

        query += " ORDER BY snapshot_date DESC, strike"

        with self._get_connection() as conn:
            df = pd.read_sql_query(query, conn, params=params)

        logger.info(f"Retrieved {len(df)} snapshot rows for {symbol}")
        return df

    def save_prediction(self, prediction: Dict[str, Any]) -> int:
        """
        Save price prediction to database.

        Args:
            prediction: Dictionary with prediction data

        Returns:
            Prediction ID
        """
        required_fields = ['symbol', 'prediction_date', 'expiration_date',
                          'spot_price', 'predicted_price']

        for field in required_fields:
            if field not in prediction:
                raise ValueError(f"Missing required field: {field}")

        with self._get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                INSERT OR REPLACE INTO predictions
                (symbol, prediction_date, expiration_date, spot_price, predicted_price,
                 call_wgt_avg, put_wgt_avg, all_wgt_avg, max_pain, put_call_ratio,
                 total_call_oi, total_put_oi, confidence, predicted_range_low,
                 predicted_range_high, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                prediction['symbol'],
                prediction['prediction_date'],
                prediction['expiration_date'],
                prediction['spot_price'],
                prediction['predicted_price'],
                prediction.get('call_wgt_avg'),
                prediction.get('put_wgt_avg'),
                prediction.get('all_wgt_avg'),
                prediction.get('max_pain'),
                prediction.get('put_call_ratio'),
                prediction.get('total_call_oi'),
                prediction.get('total_put_oi'),
                prediction.get('confidence'),
                prediction.get('predicted_range_low'),
                prediction.get('predicted_range_high'),
                datetime.now()
            ))

            prediction_id = cursor.lastrowid
            logger.info(f"Saved prediction {prediction_id} for {prediction['symbol']}")

            return prediction_id

    def update_prediction_outcome(self, prediction_id: int, actual_close: float) -> bool:
        """
        Update prediction with actual outcome.

        Args:
            prediction_id: ID of prediction
            actual_close: Actual closing price

        Returns:
            True if updated successfully
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Get prediction
            cursor.execute("""
                SELECT predicted_price FROM predictions WHERE id = ?
            """, (prediction_id,))

            row = cursor.fetchone()
            if not row:
                logger.error(f"Prediction {prediction_id} not found")
                return False

            predicted_price = row[0]

            # Calculate deviation
            deviation_pct = (actual_close - predicted_price) / predicted_price

            # Check directional correctness (simplified)
            directional_correct = abs(deviation_pct) < 0.02  # Within 2%

            # Update prediction
            cursor.execute("""
                UPDATE predictions
                SET actual_close = ?,
                    deviation_pct = ?,
                    directional_correct = ?,
                    updated_at = ?
                WHERE id = ?
            """, (actual_close, deviation_pct, directional_correct, datetime.now(), prediction_id))

            logger.info(f"Updated prediction {prediction_id} with actual close ${actual_close:.2f}")
            return True

    def save_signal(self, signal: Dict[str, Any]) -> int:
        """
        Save trading signal to database.

        Args:
            signal: Dictionary with signal data

        Returns:
            Signal ID
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO signals
                (symbol, signal_date, signal_type, signal_strength, spot_price,
                 predicted_price, deviation_pct, expiration_date, entry_rationale,
                 suggested_strategy, suggested_strikes, max_profit, max_loss,
                 reward_risk_ratio)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                signal['symbol'],
                signal['signal_date'],
                signal['signal_type'],
                signal.get('signal_strength'),
                signal['spot_price'],
                signal['predicted_price'],
                signal['deviation_pct'],
                signal['expiration_date'],
                signal.get('entry_rationale'),
                signal.get('suggested_strategy'),
                signal.get('suggested_strikes'),
                signal.get('max_profit'),
                signal.get('max_loss'),
                signal.get('reward_risk_ratio')
            ))

            signal_id = cursor.lastrowid
            logger.info(f"Saved signal {signal_id}: {signal['signal_type']} for {signal['symbol']}")

            return signal_id

    def get_predictions(self, symbol: str, start_date: Optional[str] = None,
                       end_date: Optional[str] = None) -> pd.DataFrame:
        """Get historical predictions."""
        query = "SELECT * FROM predictions WHERE symbol = ?"
        params = [symbol]

        if start_date:
            query += " AND prediction_date >= ?"
            params.append(start_date)

        if end_date:
            query += " AND prediction_date <= ?"
            params.append(end_date)

        query += " ORDER BY prediction_date DESC"

        with self._get_connection() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_signals(self, symbol: str, start_date: Optional[str] = None,
                   end_date: Optional[str] = None) -> pd.DataFrame:
        """Get historical signals."""
        query = "SELECT * FROM signals WHERE symbol = ?"
        params = [symbol]

        if start_date:
            query += " AND signal_date >= ?"
            params.append(start_date)

        if end_date:
            query += " AND signal_date <= ?"
            params.append(end_date)

        query += " ORDER BY signal_date DESC"

        with self._get_connection() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def export_to_csv(self, table_name: str, output_path: str) -> bool:
        """
        Export table to CSV.

        Args:
            table_name: Name of table to export
            output_path: Path for CSV file

        Returns:
            True if successful
        """
        try:
            os.makedirs(os.path.dirname(output_path), exist_ok=True)

            with self._get_connection() as conn:
                df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
                df.to_csv(output_path, index=False)

            logger.info(f"Exported {table_name} to {output_path} ({len(df)} rows)")
            return True

        except Exception as e:
            logger.error(f"Error exporting {table_name}: {e}")
            return False


def main():
    """Example usage of OptionsDataStore."""
    logging.basicConfig(level=logging.INFO)

    # Initialize data store
    store = OptionsDataStore("data/test_options.db")

    print("\nDatabase initialized successfully!")
    print(f"Database location: {store.db_path}")

    # Example: Save a prediction
    prediction = {
        'symbol': 'NVDA',
        'prediction_date': datetime.now(),
        'expiration_date': '2025-01-17',
        'spot_price': 140.50,
        'predicted_price': 142.00,
        'call_wgt_avg': 142.50,
        'put_wgt_avg': 141.50,
        'all_wgt_avg': 142.00,
        'confidence': 0.75,
        'total_call_oi': 50000,
        'total_put_oi': 45000
    }

    pred_id = store.save_prediction(prediction)
    print(f"\nSaved prediction with ID: {pred_id}")

    # Retrieve predictions
    preds = store.get_predictions('NVDA')
    print(f"\nRetrieved {len(preds)} predictions")
    if not preds.empty:
        print(preds[['symbol', 'prediction_date', 'spot_price', 'predicted_price']].head())


if __name__ == "__main__":
    main()

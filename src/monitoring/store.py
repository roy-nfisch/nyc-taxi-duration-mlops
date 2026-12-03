"""Bounded SQLite storage of successful, artifact-identified API predictions."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pandas as pd

from src.fastapi.schemas import PredictionRequest


class PredictionStore:
    """Use short transactions and independent connections for concurrent requests.

    Only validated inputs, successful predictions, batch IDs and model identity
    are stored. No headers, raw URLs, request bodies or target values are kept.
    """

    def __init__(self, path: Path, retention_rows: int):
        if retention_rows < 5:
            raise ValueError('Prediction retention must allow at least five rows.')
        self.path, self.retention_rows = Path(path), retention_rows

    def initialize(self) -> None:
        """Create storage or refuse a legacy schema that loses zone precision."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, batch_id TEXT,
                model_sha256 TEXT NOT NULL, pickup TEXT NOT NULL, dropoff TEXT NOT NULL,
                distance REAL NOT NULL, prediction REAL NOT NULL)''')
            columns = {row[1]: row[2].upper() for row in connection.execute('PRAGMA table_info(predictions)')}
            if any(columns[name] != 'TEXT' for name in ('pickup', 'dropoff')):
                raise ValueError('Legacy prediction storage requires migration to TEXT zone IDs.')
            connection.execute('CREATE INDEX IF NOT EXISTS prediction_batch ON predictions(batch_id)')

    def append(self, trip: PredictionRequest, prediction: float, model_sha256: str, batch_id: str | None) -> None:
        """Insert one successful prediction and trim oldest rows in one transaction."""
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.execute('INSERT INTO predictions (created_at,batch_id,model_sha256,pickup,dropoff,distance,prediction) VALUES (?,?,?,?,?,?,?)',
                               (datetime.now(timezone.utc).isoformat(), batch_id, model_sha256,
                                str(trip.PULocationID), str(trip.DOLocationID), trip.trip_distance, prediction))
            connection.execute('DELETE FROM predictions WHERE id NOT IN (SELECT id FROM predictions ORDER BY id DESC LIMIT ?)',
                               (self.retention_rows,))

    def read_batch(self, batch_id: str) -> pd.DataFrame:
        """Read a bounded batch snapshot without creating a missing database."""
        with closing(sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True)) as connection:
            return pd.read_sql_query('''SELECT model_sha256, pickup AS PULocationID,
                dropoff AS DOLocationID, distance AS trip_distance,
                prediction AS predicted_duration_minutes FROM predictions WHERE batch_id=? ORDER BY id''',
                                     connection, params=(batch_id,))

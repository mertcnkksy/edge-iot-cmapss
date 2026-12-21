import sqlite3
import uuid
import os
import shutil

from pathlib import Path
from datetime import datetime, timezone


OUTPUT_DIR = Path("/app/output")

DB_PATH = OUTPUT_DIR / "edge_telemetry.db"

PARQUET_DIR = OUTPUT_DIR / "parquet" / "edge_rul"

RUN_ID = uuid.uuid4().hex


COLUMNS = [
    "session_id",
    "edge_device",
    "model_version",
    "unit_id",
    "latest_cycle",
    "window_start",
    "window_end",
    "avg_s4_temp",
    "avg_s9_rpm",
    "latest_predicted_rul",
    "avg_predicted_rul",
    "min_predicted_rul",
    "max_predicted_rul",
    "avg_inference_ms",
    "max_inference_ms",
    "avg_mqtt_latency_ms",
    "max_mqtt_latency_ms",
    "sample_count",
    "is_critical"
]


def initialize_database(db_path=DB_PATH):

    db_path = Path(db_path)

    db_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    conn = sqlite3.connect(
        db_path,
        timeout=30
    )

    try:

        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")

        conn.executescript("""
        CREATE TABLE IF NOT EXISTS engine_rul_predictions (

            session_id TEXT NOT NULL,
            edge_device TEXT NOT NULL,
            model_version TEXT NOT NULL,
            unit_id INTEGER NOT NULL,
            latest_cycle INTEGER NOT NULL,

            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,

            avg_s4_temp REAL NOT NULL,
            avg_s9_rpm REAL NOT NULL,

            latest_predicted_rul REAL NOT NULL,
            avg_predicted_rul REAL NOT NULL,
            min_predicted_rul REAL NOT NULL,
            max_predicted_rul REAL NOT NULL,

            avg_inference_ms REAL NOT NULL,
            max_inference_ms REAL NOT NULL,

            avg_mqtt_latency_ms REAL NOT NULL,
            max_mqtt_latency_ms REAL NOT NULL,

            sample_count INTEGER NOT NULL,
            is_critical INTEGER NOT NULL,

            batch_id INTEGER NOT NULL,
            updated_at TEXT NOT NULL,

            PRIMARY KEY (
                session_id,
                edge_device,
                model_version,
                unit_id,
                window_start
            )
        );

        CREATE INDEX IF NOT EXISTS idx_edge_motor
        ON engine_rul_predictions (
            unit_id,
            window_start
        );

        CREATE INDEX IF NOT EXISTS idx_edge_critical
        ON engine_rul_predictions (
            is_critical,
            window_start
        );

        CREATE INDEX IF NOT EXISTS idx_edge_updated
        ON engine_rul_predictions (
            updated_at
        );

        CREATE VIEW IF NOT EXISTS engine_rul_alerts AS

        SELECT *
        FROM engine_rul_predictions
        WHERE is_critical = 1;
        """)

        conn.commit()

    finally:
        conn.close()


def write_sqlite(rows, batch_id, db_path=DB_PATH):

    if not rows:
        return 0

    updated_at = datetime.now(
        timezone.utc
    ).isoformat()

    all_columns = COLUMNS + [
        "batch_id",
        "updated_at"
    ]

    key_columns = {
        "session_id",
        "edge_device",
        "model_version",
        "unit_id",
        "window_start"
    }

    placeholders = ", ".join(
        ["?"] * len(all_columns)
    )

    updates = ", ".join(
        f"{name}=excluded.{name}"
        for name in all_columns
        if name not in key_columns
    )

    sql = f"""
        INSERT INTO engine_rul_predictions
        ({", ".join(all_columns)})
        VALUES ({placeholders})

        ON CONFLICT (
            session_id,
            edge_device,
            model_version,
            unit_id,
            window_start
        )

        DO UPDATE SET {updates}

        WHERE excluded.sample_count
            >= engine_rul_predictions.sample_count
    """

    values = []

    for row in rows:

        record = [
            row[name] for name in COLUMNS
        ]

        record.extend([
            int(batch_id),
            updated_at
        ])

        values.append(record)

    conn = sqlite3.connect(
        db_path,
        timeout=30
    )

    try:

        with conn:
            conn.executemany(sql, values)

        return len(values)

    finally:
        conn.close()


def write_parquet(
    batch_df,
    batch_id,
    parquet_dir=PARQUET_DIR,
    run_id=RUN_ID
):

    directory = (
        Path(parquet_dir)
        / f"run_{run_id}"
    )

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    final_path = directory / f"batch_{batch_id:012d}"

    if (final_path / "_SUCCESS").exists():
        return

    temp_path = directory / (
        f".tmp_{batch_id}_{uuid.uuid4().hex}"
    )

    try:

        batch_df.coalesce(1).write.mode(
            "errorifexists"
        ).parquet(str(temp_path))

        if not (temp_path / "_SUCCESS").exists():
            raise RuntimeError("Parquet write incomplete")

        os.rename(temp_path, final_path)

    finally:

        if temp_path.exists():
            shutil.rmtree(temp_path)


def process_edge_batch(
    batch_df,
    batch_id,
    db_path=DB_PATH,
    parquet_dir=PARQUET_DIR,
    run_id=RUN_ID
):

    batch_df.persist()

    try:

        rows = [
            row.asDict()
            for row in batch_df.collect()
        ]

        if not rows:
            return

        write_parquet(batch_df, batch_id, parquet_dir, run_id)

        write_sqlite(rows, batch_id, db_path)

        critical = sum(
            bool(row["is_critical"])
            for row in rows
        )

        print(
            f"[BATCH {batch_id}] "
            f"Windows: {len(rows)} | "
            f"Critical: {critical} | "
            f"SQLite: OK | Parquet: OK",
            flush=True
        )

    finally:
        batch_df.unpersist()

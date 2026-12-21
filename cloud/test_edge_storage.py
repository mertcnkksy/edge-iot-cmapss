import sqlite3
import tempfile

from pathlib import Path

from edge_streaming import create_spark

from edge_storage import (
    initialize_database,
    write_sqlite,
    write_parquet
)


def main():

    spark = create_spark()

    print("=" * 65)
    print("EDGE STORAGE INTEGRATION TEST")
    print("=" * 65)

    try:

        with tempfile.TemporaryDirectory(
            dir="/app/output"
        ) as tmp:

            root = Path(tmp)

            db_path = root / "test.db"
            parquet_dir = root / "parquet"

            initialize_database(db_path)

            assert db_path.is_file()

            print("✓ 01 - SQLite database created")

            conn = sqlite3.connect(db_path)

            try:

                mode = conn.execute(
                    "PRAGMA journal_mode"
                ).fetchone()[0]

                assert mode.lower() == "wal"

                print("✓ 02 - WAL mode enabled")

                rows = []

                rul_values = [96.0, 71.0, 46.0, 21.0, 21.0]

                for i, rul in enumerate(rul_values):

                    rows.append({
                        "session_id": "a" * 32,
                        "edge_device": "raspberry-pi-5",
                        "model_version": "GBT-V1",
                        "unit_id": 1,
                        "latest_cycle": (i + 1) * 20,

                        "window_start":
                            f"2026-12-20 12:00:{i * 5:02d}",

                        "window_end":
                            f"2026-12-20 12:00:{i * 5 + 10:02d}",

                        "avg_s4_temp": 1400.50,
                        "avg_s9_rpm": 9045.20,

                        "latest_predicted_rul": rul,
                        "avg_predicted_rul": rul + 2,
                        "min_predicted_rul": rul,
                        "max_predicted_rul": rul + 5,

                        "avg_inference_ms": 0.114565,
                        "max_inference_ms": 0.16496,

                        "avg_mqtt_latency_ms": 29.882,
                        "max_mqtt_latency_ms": 67.051,

                        "sample_count": 25,
                        "is_critical": rul < 30
                    })

                df = spark.createDataFrame(rows)

                assert df.count() == 5

                print("✓ 03 - Spark DataFrame created")

                write_sqlite(rows, 1, db_path)

                count = conn.execute(
                    "SELECT COUNT(*) FROM engine_rul_predictions"
                ).fetchone()[0]

                assert count == 5

                print("✓ 04 - SQLite insert: 5 records")

                alerts = conn.execute(
                    "SELECT COUNT(*) FROM engine_rul_alerts"
                ).fetchone()[0]

                assert alerts == 2

                print("✓ 05 - Critical alert view: 2 records")

                write_sqlite(rows, 1, db_path)

                count = conn.execute(
                    "SELECT COUNT(*) FROM engine_rul_predictions"
                ).fetchone()[0]

                assert count == 5

                print("✓ 06 - SQLite duplicate prevention")

                updated = rows[0].copy()

                updated["sample_count"] = 50
                updated["latest_cycle"] = 45
                updated["min_predicted_rul"] = 25.0
                updated["latest_predicted_rul"] = 25.0
                updated["is_critical"] = True

                write_sqlite([updated], 2, db_path)

                result = conn.execute(
                    """
                    SELECT sample_count,
                           latest_cycle,
                           min_predicted_rul
                    FROM engine_rul_predictions
                    WHERE window_start = ?
                    """,
                    (updated["window_start"],)
                ).fetchone()

                assert result == (50, 45, 25.0)

                print("✓ 07 - Window UPSERT successful")

                alerts = conn.execute(
                    "SELECT COUNT(*) FROM engine_rul_alerts"
                ).fetchone()[0]

                assert alerts == 3

                print("✓ 08 - Dynamic alert view updated")

                write_sqlite([rows[0]], 1, db_path)

                result = conn.execute(
                    """
                    SELECT sample_count, latest_cycle
                    FROM engine_rul_predictions
                    WHERE window_start = ?
                    """,
                    (updated["window_start"],)
                ).fetchone()

                assert result == (50, 45)

                print("✓ 09 - Older smaller window rejected")

                write_parquet(
                    df,
                    1,
                    parquet_dir,
                    run_id="test"
                )

                batch_path = (
                    parquet_dir
                    / "run_test"
                    / "batch_000000000001"
                )

                assert (batch_path / "_SUCCESS").exists()

                print("✓ 10 - Parquet written successfully")

                restored = spark.read.parquet(
                    str(batch_path)
                )

                assert restored.count() == 5

                assert restored.exceptAll(df).count() == 0
                assert df.exceptAll(restored).count() == 0

                print("✓ 11 - Parquet data integrity")

                write_parquet(
                    df,
                    1,
                    parquet_dir,
                    run_id="test"
                )

                files = list(
                    batch_path.glob("*.parquet")
                )

                assert len(files) == 1

                print("✓ 12 - Parquet duplicate prevention")

                integrity = conn.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0]

                assert integrity == "ok"

                print("✓ 13 - SQLite integrity check")

                print("\n" + "=" * 65)
                print("FINAL STORAGE STATISTICS")
                print("=" * 65)

                print(
                    "SQLite records:",
                    conn.execute(
                        "SELECT COUNT(*) FROM engine_rul_predictions"
                    ).fetchone()[0]
                )

                print("Critical alerts:", alerts)
                print("Parquet records:", restored.count())
                print("Parquet files:", len(files))

                print(
                    "Parquet size:",
                    round(files[0].stat().st_size / 1024, 2),
                    "KB"
                )

                print("Database integrity:", integrity)

            finally:
                conn.close()

        print("\n✓ Temporary test files removed")
        print("✓ Production database preserved")

        print("\n" + "=" * 65)
        print("13/13 STORAGE INTEGRATION TESTS PASSED")
        print("=" * 65)

    finally:
        spark.stop()


if __name__ == "__main__":
    main()

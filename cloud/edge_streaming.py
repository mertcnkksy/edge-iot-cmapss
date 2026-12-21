import json
import sys
import tempfile

from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from pyspark.sql.types import (
    StructType,
    StructField,
    IntegerType,
    LongType,
    DoubleType,
    StringType
)


TCP_HOST = "127.0.0.1"
TCP_PORT = 9999

WINDOW_DURATION = "10 seconds"
SLIDE_DURATION = "5 seconds"
WATERMARK_DURATION = "10 seconds"

CRITICAL_RUL = 30.0


def create_spark():

    spark = (
        SparkSession.builder
        .appName("Edge-IoT-Live-RUL")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    return spark


def create_schema():

    sensors = [
        StructField(f"s{i}", DoubleType(), True)
        for i in range(1, 22)
    ]

    return StructType([
        StructField("unit_id", IntegerType(), True),
        StructField("cycle", IntegerType(), True),

        StructField("setting_1", DoubleType(), True),
        StructField("setting_2", DoubleType(), True),
        StructField("setting_3", DoubleType(), True),

        *sensors,

        StructField("event_time", StringType(), True),
        StructField("edge_device", StringType(), True),

        StructField("predicted_rul", DoubleType(), True),
        StructField("inference_ms", DoubleType(), True),
        StructField("model_version", StringType(), True),
        StructField("inference_device", StringType(), True),
        StructField("inference_timestamp", StringType(), True),

        StructField("session_id", StringType(), True),
        StructField("sequence_id", LongType(), True),

        StructField("publish_timestamp", StringType(), True),
        StructField("bridge_received_at", StringType(), True),

        StructField("mqtt_latency_ms", DoubleType(), True)
    ])


def parse_telemetry(raw):

    schema = create_schema()

    parsed = (
        raw
        .select(
            F.from_json(
                F.col("value"),
                schema
            ).alias("data")
        )
        .select("data.*")
        .withColumn(
            "event_ts",
            F.try_to_timestamp(F.col("event_time"))
        )
    )

    valid = (
        (F.col("unit_id") > 0)
        & (F.col("cycle") > 0)
        & (F.col("sequence_id") > 0)
        & F.col("event_ts").isNotNull()
        & F.col("session_id").rlike("^[0-9a-f]{32}$")
        & (F.col("model_version") == "GBT-V1")
        & (F.col("edge_device") == "raspberry-pi-5")
        & (F.col("inference_device") == "raspberry-pi-5")
        & (F.col("inference_ms") >= 0)
    )

    for name in [
        "predicted_rul",
        "inference_ms",
        "mqtt_latency_ms",
        "s4",
        "s9"
    ]:

        value = F.col(name)

        valid = (
            valid
            & value.isNotNull()
            & (~F.isnan(value))
            & (F.abs(value) < float("inf"))
        )

    return parsed.filter(valid)


def aggregate_telemetry(parsed):

    return (
        parsed
        .withWatermark(
            "event_ts",
            WATERMARK_DURATION
        )
        .groupBy(
            "session_id",
            "edge_device",
            "model_version",
            "unit_id",
            F.window(
                F.col("event_ts"),
                WINDOW_DURATION,
                SLIDE_DURATION
            )
        )
        .agg(
            F.max("cycle").alias("latest_cycle"),

            F.max_by(
                "predicted_rul",
                F.struct("cycle", "sequence_id")
            ).alias("latest_predicted_rul"),

            F.avg("s4").alias("avg_s4_temp"),
            F.avg("s9").alias("avg_s9_rpm"),

            F.avg("predicted_rul").alias(
                "avg_predicted_rul"
            ),

            F.min("predicted_rul").alias(
                "min_predicted_rul"
            ),

            F.max("predicted_rul").alias(
                "max_predicted_rul"
            ),

            F.avg("inference_ms").alias(
                "avg_inference_ms"
            ),

            F.max("inference_ms").alias(
                "max_inference_ms"
            ),

            F.avg("mqtt_latency_ms").alias(
                "avg_mqtt_latency_ms"
            ),

            F.max("mqtt_latency_ms").alias(
                "max_mqtt_latency_ms"
            ),

            F.count("*").cast("int").alias(
                "sample_count"
            )
        )
        .select(
            "session_id",
            "edge_device",
            "model_version",
            "unit_id",
            "latest_cycle",

            F.col("window.start")
            .cast("string")
            .alias("window_start"),

            F.col("window.end")
            .cast("string")
            .alias("window_end"),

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

            (
                F.col("min_predicted_rul") < CRITICAL_RUL
            ).alias("is_critical")
        )
    )


def create_live_stream(spark):

    raw = (
        spark.readStream
        .format("socket")
        .option("host", TCP_HOST)
        .option("port", TCP_PORT)
        .load()
    )

    parsed = parse_telemetry(raw)

    return aggregate_telemetry(parsed)


def run_offline_test(spark):

    print("=" * 65)
    print("EDGE SPARK OFFLINE TEST")
    print("=" * 65)

    records = []

    for i in range(100):

        timestamp = (
            f"2026-12-20T12:00:{i // 5:02d}."
            f"{(i % 5) * 200:03d}+00:00"
        )

        record = {
            "session_id": "a" * 32,
            "sequence_id": i + 1,
            "unit_id": 1,
            "cycle": i + 1,

            "setting_1": 0.0,
            "setting_2": 0.0,
            "setting_3": 100.0,

            "edge_device": "raspberry-pi-5",
            "inference_device": "raspberry-pi-5",
            "model_version": "GBT-V1",

            "event_time": timestamp,
            "inference_timestamp": timestamp,
            "publish_timestamp": timestamp,
            "bridge_received_at": timestamp,

            "predicted_rul": 120.0 - i,
            "inference_ms": 0.114565,
            "mqtt_latency_ms": 29.882,

            **{
                f"s{j}": float(j)
                for j in range(1, 22)
            }
        }

        records.append(record)

    with tempfile.TemporaryDirectory() as tmp:

        directory = Path(tmp)

        input_dir = directory / "input"
        input_dir.mkdir()

        with (input_dir / "test.json").open("w") as f:

            for record in records:
                f.write(json.dumps(record) + "\n")

        raw = spark.readStream.text(str(input_dir))

        parsed = parse_telemetry(raw)

        aggregated = aggregate_telemetry(parsed)

        captured = {}

        def capture_batch(batch, batch_id):

            for row in batch.collect():
                captured[row.window_start] = row.asDict()

        query = (
            aggregated.writeStream
            .outputMode("update")
            .foreachBatch(capture_batch)
            .option(
                "checkpointLocation",
                str(directory / "checkpoint")
            )
            .trigger(availableNow=True)
            .start()
        )

        query.awaitTermination()

        results = list(captured.values())

        assert len(results) == 5

        assert sorted(
            r["sample_count"] for r in results
        ) == [25, 25, 50, 50, 50]

        assert max(
            r["latest_cycle"] for r in results
        ) == 100

        assert min(
            r["min_predicted_rul"] for r in results
        ) == 21.0

        assert sum(
            r["is_critical"] for r in results
        ) == 2

        assert all(
            abs(r["avg_inference_ms"] - 0.114565) < 1e-9
            for r in results
        )

        assert all(
            abs(r["avg_mqtt_latency_ms"] - 29.882) < 1e-9
            for r in results
        )

        print("\nWINDOW RESULTS")

        for row in sorted(
            results,
            key=lambda r: r["window_start"]
        ):

            print(
                f"Window: {row['window_start']} | "
                f"Samples: {row['sample_count']} | "
                f"RUL: {row['min_predicted_rul']:.2f} | "
                f"Critical: {row['is_critical']}"
            )

        print("\n" + "=" * 65)
        print("VALIDATION RESULTS")
        print("=" * 65)

        print("Input packets: 100")
        print("Windows:", len(results))
        print("Critical windows: 2")
        print("Minimum RUL: 21.0")
        print("Latest cycle: 100")
        print("Average AI time: 0.114565 ms")
        print("Average MQTT latency: 29.882 ms")

        print("\nSPARK STRUCTURED STREAMING TEST PASSED")



def run_live_pipeline(spark):

    from edge_storage import (
        initialize_database,
        process_edge_batch,
        DB_PATH,
        PARQUET_DIR,
        RUN_ID
    )

    initialize_database()

    checkpoint = (
        Path("/app/output/checkpoints")
        / f"edge_rul_{RUN_ID}"
    )

    checkpoint.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 65)
    print("EDGE IOT LIVE STREAMING")
    print("=" * 65)

    print("Spark:", spark.version)
    print("Source: Raspberry Pi 5")
    print("Model: GBT-V1")
    print("TCP:", TCP_HOST, TCP_PORT)
    print("Window:", WINDOW_DURATION)
    print("Slide:", SLIDE_DURATION)
    print("Watermark:", WATERMARK_DURATION)
    print("SQLite:", DB_PATH)
    print("Parquet:", PARQUET_DIR)
    print("Checkpoint:", checkpoint)
    print("Run ID:", RUN_ID)

    print("\nConnecting to MQTT Bridge...", flush=True)

    aggregated = create_live_stream(spark)

    def save_batch(batch_df, batch_id):

        process_edge_batch(
            batch_df,
            batch_id,
            run_id=RUN_ID
        )

    query = (
        aggregated.writeStream
        .queryName("edge_rul_live")
        .outputMode("update")
        .foreachBatch(save_batch)
        .option(
            "checkpointLocation",
            str(checkpoint)
        )
        .trigger(processingTime="5 seconds")
        .start()
    )

    print("\nLIVE STREAMING STARTED", flush=True)

    try:
        query.awaitTermination()

    except KeyboardInterrupt:
        print("Graceful shutdown requested.")

    finally:
        if query.isActive:
            query.stop()


if __name__ == "__main__":

    spark = create_spark()

    try:

        if "--test" in sys.argv:
            run_offline_test(spark)

        elif "--live" in sys.argv:
            run_live_pipeline(spark)

        else:
            print("Select --test or --live")

    finally:
        spark.stop()

import json
import sys
import time
import math

from pathlib import Path
from datetime import datetime, timezone

from edge_mqtt_publisher import parse_line, DATA_PATH

BASE_DIR = Path(__file__).resolve().parent.parent

MODEL_DIR = BASE_DIR / "edge_gbt_v1"

sys.path.insert(0, str(MODEL_DIR))

from edge_inference import EdgeGBTRegressor

MODEL_PATH = MODEL_DIR / "rul_gbt_v1.json"

MODEL_VERSION = "GBT-V1"
DEVICE_NAME = "raspberry-pi-5"

model = EdgeGBTRegressor(MODEL_PATH)


def create_telemetry(line):

    record = parse_line(line)

    start = time.perf_counter_ns()

    prediction = model.predict(record)

    inference_ms = (
        time.perf_counter_ns() - start
    ) / 1_000_000

    if not math.isfinite(prediction):
        raise ValueError("Invalid RUL prediction")

    record.update({
        "predicted_rul": prediction,
        "inference_ms": round(inference_ms, 6),
        "model_version": MODEL_VERSION,
        "inference_device": DEVICE_NAME,
        "inference_timestamp": datetime.now(
            timezone.utc
        ).isoformat()
    })

    return record


def offline_test():

    print("=" * 65)
    print("RASPBERRY PI 5 - EDGE RUL TELEMETRY")
    print("=" * 65)

    print("Model version:", MODEL_VERSION)
    print("Features:", model.feature_count)
    print("Trees:", model.tree_count)
    print("MQTT publishing: DISABLED")

    records = []

    with DATA_PATH.open(encoding="utf-8") as f:

        for line in f:

            if not line.strip():
                continue

            record = create_telemetry(line)

            json.dumps(record, allow_nan=False)

            records.append(record)

            if len(records) == 100:
                break

    assert len(records) == 100

    print("\nFIRST TELEMETRY PACKET")

    print(json.dumps(
        records[0],
        indent=4,
        ensure_ascii=False,
        allow_nan=False
    ))

    print("\n" + "=" * 65)
    print("FIRST 10 PREDICTIONS")
    print("=" * 65)

    for record in records[:10]:

        print(
            f"Motor: {record['unit_id']:3d} | "
            f"Cycle: {record['cycle']:3d} | "
            f"RUL: {record['predicted_rul']:8.3f} | "
            f"Latency: {record['inference_ms']:.6f} ms"
        )

    latencies = [
        r["inference_ms"] for r in records
    ]

    predictions = [
        r["predicted_rul"] for r in records
    ]

    print("\n" + "=" * 65)
    print("OFFLINE TEST RESULTS")
    print("=" * 65)

    print("Generated packets:", len(records))

    print(
        f"Average inference: "
        f"{sum(latencies) / len(latencies):.6f} ms"
    )

    print(f"Minimum RUL: {min(predictions):.4f}")

    print(f"Maximum RUL: {max(predictions):.4f}")

    print(
        "JSON packet size:",
        len(json.dumps(records[0]).encode("utf-8")),
        "bytes"
    )

    print("\nOFFLINE TELEMETRY TEST PASSED")


if __name__ == "__main__":
    offline_test()

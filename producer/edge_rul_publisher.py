import json
import time
import uuid
import argparse
import threading

from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from edge_rul_telemetry import create_telemetry, DATA_PATH


import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as PORT, TELEMETRY as TOPIC
_sys.path.pop(0)

EVENTS_PER_SEC = 5

connected = threading.Event()


def on_connect(client, userdata, flags, reason_code, properties):

    if reason_code == 0:
        connected.set()
        print("[MQTT] Connected", flush=True)
    else:
        print("[MQTT] Connection failed:", reason_code)


def on_disconnect(client, userdata, flags, reason_code, properties):

    connected.clear()

    print("[MQTT] Disconnected:", reason_code)


def publish_telemetry(limit):

    session_id = uuid.uuid4().hex

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"rpi5-{session_id[:12]}"
    )

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    client.reconnect_delay_set(
        min_delay=1,
        max_delay=30
    )

    print("=" * 60)
    print("RASPBERRY PI 5 - EDGE AI MQTT PUBLISHER")
    print("=" * 60)

    print("Broker:", BROKER)
    print("Topic:", TOPIC)
    print("Session:", session_id)
    print("Rate:", EVENTS_PER_SEC, "events/sec")
    print("QoS: 1")
    print("Packet limit:", limit)

    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()

    sent = 0
    inference_total = 0.0

    try:

        if not connected.wait(timeout=15):
            raise ConnectionError("MQTT connection timeout")

        start = time.perf_counter()

        with DATA_PATH.open(encoding="utf-8") as f:

            for line in f:

                if not line.strip():
                    continue

                if sent >= limit:
                    break

                if not connected.wait(timeout=15):
                    raise ConnectionError("MQTT disconnected")

                packet_start = time.perf_counter()

                record = create_telemetry(line)

                record["session_id"] = session_id
                record["sequence_id"] = sent + 1

                record["publish_timestamp"] = (
                    datetime.now(timezone.utc).isoformat()
                )

                payload = json.dumps(
                    record,
                    allow_nan=False,
                    separators=(",", ":")
                )

                info = client.publish(
                    TOPIC,
                    payload,
                    qos=1,
                    retain=False
                )

                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    raise RuntimeError(
                        f"Publish error: {info.rc}"
                    )

                info.wait_for_publish(timeout=10)

                if not info.is_published():
                    raise TimeoutError("PUBACK timeout")

                sent += 1

                inference_total += record["inference_ms"]

                if sent == 1 or sent % 10 == 0:

                    print(
                        f"[{sent:04d}] "
                        f"Motor: {record['unit_id']} | "
                        f"Cycle: {record['cycle']} | "
                        f"RUL: {record['predicted_rul']:.3f} | "
                        f"AI: {record['inference_ms']:.5f} ms",
                        flush=True
                    )

                elapsed = time.perf_counter() - packet_start

                time.sleep(
                    max(0, 1.0 / EVENTS_PER_SEC - elapsed)
                )

        duration = time.perf_counter() - start

        print("\n" + "=" * 60)
        print("MQTT TEST RESULTS")
        print("=" * 60)

        print("Acknowledged packets:", sent)
        print(f"Duration: {duration:.3f} seconds")

        if sent:
            print(f"Actual rate: {sent/duration:.3f} packets/s")
            print(f"Average inference: {inference_total/sent:.6f} ms")

    except KeyboardInterrupt:
        print("\nPublication stopped.")

    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=100
    )

    args = parser.parse_args()

    if args.limit <= 0:
        parser.error("--limit must be positive")

    publish_telemetry(args.limit)

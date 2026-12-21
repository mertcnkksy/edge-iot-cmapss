import argparse
import json
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from edge_monitor import read_cpu, collect_metrics


import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as PORT, RESOURCES as TOPIC
_sys.path.pop(0)

connected = threading.Event()


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        connected.set()
        print("[MQTT] Connected", flush=True)
    else:
        print("[MQTT] Connection failed:", reason_code)


def on_disconnect(client, userdata, flags, reason_code, properties):
    connected.clear()
    print("[MQTT] Disconnected:", reason_code, flush=True)


def publish_resources(limit):

    session_id = uuid.uuid4().hex

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"pi5-res-{session_id[:12]}"
    )

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    client.reconnect_delay_set(
        min_delay=1,
        max_delay=30
    )

    print("=" * 65)
    print("RASPBERRY PI 5 - RESOURCE MQTT PUBLISHER")
    print("=" * 65)
    print("Topic:", TOPIC)
    print("Session:", session_id)
    print("Frequency: 1 Hz")
    print("QoS: 1")
    print("Limit:", limit if limit else "Unlimited")

    client.connect(BROKER, PORT, 60)
    client.loop_start()

    sent = 0

    try:
        if not connected.wait(15):
            raise TimeoutError("MQTT connection timeout")

        previous = read_cpu()
        start = time.monotonic()
        deadline = start

        while limit == 0 or sent < limit:

            deadline += 1.0
            time.sleep(max(0, deadline - time.monotonic()))

            if not connected.wait(30):
                raise TimeoutError("MQTT reconnect timeout")

            metrics, previous = collect_metrics(previous)

            metrics["resource_session_id"] = session_id
            metrics["sequence_id"] = sent + 1
            metrics["schema_version"] = 1

            payload = json.dumps(
                metrics,
                allow_nan=False,
                separators=(",", ":")
            )

            info = client.publish(
                TOPIC,
                payload,
                qos=1,
                retain=False
            )

            info.wait_for_publish(timeout=10)

            if not info.is_published():
                raise TimeoutError("MQTT acknowledgement timeout")

            sent += 1

            print(
                f"[{sent:04d}] "
                f"CPU: {metrics['cpu_percent']:5.2f}% | "
                f"RAM: {metrics['ram_used_mib']:7.2f} MiB | "
                f"Temp: {metrics['temperature_c']:.1f} C | "
                f"Freq: {metrics['cpu_frequency_mhz']:.0f} MHz | "
                f"Throttle: {metrics['throttle_flags']}",
                flush=True
            )

            if time.monotonic() > deadline + 1:
                deadline = time.monotonic()

        elapsed = time.monotonic() - start

        print("\nRESOURCE MQTT TEST RESULTS")
        print("Acknowledged packets:", sent)
        print(f"Duration: {elapsed:.3f} seconds")
        print(f"Rate: {sent / elapsed:.3f} packets/s")

    except KeyboardInterrupt:
        print("\nPublisher stopped.")

    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    if args.limit < 0:
        parser.error("Limit must be non-negative")

    publish_resources(args.limit)

import json
import math
import re
import threading
import time

from datetime import datetime, timezone
from statistics import mean

import paho.mqtt.client as mqtt


import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as PORT, RESOURCES as TOPIC
_sys.path.pop(0)

EXPECTED = 10

records = {}
session_id = None
duplicates = 0
invalid = 0
started = None

finished = threading.Event()


def on_connect(client, userdata, flags, reason_code, properties):

    if reason_code == 0:
        print("✓ MQTT broker connected", flush=True)
        client.subscribe(TOPIC, qos=1)
    else:
        print("Connection failed:", reason_code)
        finished.set()


def on_subscribe(client, userdata, mid, codes, properties):

    if any(code.is_failure for code in codes):
        print("Subscription failed")
        finished.set()
        return

    print("✓ Subscribed:", TOPIC)
    print("✓ Raspberry Pi bekleniyor...", flush=True)


def on_message(client, userdata, msg):

    global session_id, duplicates, invalid, started

    try:
        if msg.retain or len(msg.payload) > 16384:
            raise ValueError("Rejected packet")

        received = datetime.now(timezone.utc)
        data = json.loads(msg.payload)

        if not isinstance(data, dict):
            raise ValueError("Invalid payload")

        if data["edge_device"] != "raspberry-pi-5":
            raise ValueError("Invalid device")

        if data["schema_version"] != 1:
            raise ValueError("Invalid schema")

        sid = data["resource_session_id"]
        seq = data["sequence_id"]

        if not re.fullmatch(r"[0-9a-f]{32}", sid):
            raise ValueError("Invalid session")

        if type(seq) is not int or not 1 <= seq <= EXPECTED:
            raise ValueError("Invalid sequence")

        for key in [
            "cpu_percent",
            "ram_percent",
            "ram_used_mib",
            "temperature_c",
            "cpu_frequency_mhz"
        ]:
            value = data[key]

            if type(value) not in (int, float):
                raise ValueError(key)

            if not math.isfinite(value):
                raise ValueError(key)

        if not 0 <= data["cpu_percent"] <= 100:
            raise ValueError("CPU range")

        if not 0 <= data["ram_percent"] <= 100:
            raise ValueError("RAM range")

        if not re.fullmatch(
            r"0x[0-9a-f]{1,8}", data["throttle_flags"]
        ):
            raise ValueError("Invalid throttle flags")

        timestamp = datetime.fromisoformat(data["timestamp"])

        if timestamp.tzinfo is None:
            raise ValueError("Missing timezone")

        latency = (
            received - timestamp
        ).total_seconds() * 1000

        if session_id is None:
            session_id = sid
            started = time.monotonic()
            print("\nSession:", session_id)

        if sid != session_id:
            return

        if seq in records:
            duplicates += 1
            return

        data["latency_ms"] = latency
        records[seq] = data

        print(
            f"[{seq:02d}] "
            f"CPU: {data['cpu_percent']:5.2f}% | "
            f"RAM: {data['ram_used_mib']:7.2f} MiB | "
            f"Temp: {data['temperature_c']:.1f} C | "
            f"Freq: {data['cpu_frequency_mhz']:.0f} MHz | "
            f"MQTT: {latency:.2f} ms | "
            f"Throttle: {data['throttle_flags']}",
            flush=True
        )

        if len(records) == EXPECTED:
            finished.set()

    except (
        ValueError, TypeError, KeyError,
        OverflowError, RecursionError
    ) as exc:
        invalid += 1
        print("[INVALID]", exc, flush=True)


print("=" * 65)
print("UBUNTU - RASPBERRY PI RESOURCE LISTENER")
print("=" * 65)

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

client.on_connect = on_connect
client.on_subscribe = on_subscribe
client.on_message = on_message

client.connect(BROKER, PORT, 60)
client.loop_start()

try:
    while not finished.wait(0.25):
        if started is not None:
            if time.monotonic() - started > 25:
                break
except KeyboardInterrupt:
    pass
finally:
    client.disconnect()
    client.loop_stop()

missing = sorted(
    set(range(1, EXPECTED + 1)) - set(records)
)

print("\n" + "=" * 65)
print("RESOURCE MQTT TEST RESULTS")
print("=" * 65)

print("Received:", len(records))
print("Missing:", missing)
print("Duplicates:", duplicates)
print("Invalid:", invalid)
print(f"Delivery: {100 * len(records) / EXPECTED:.2f}%")

if records:
    values = list(records.values())

    for key in [
        "cpu_percent",
        "ram_used_mib",
        "temperature_c",
        "cpu_frequency_mhz",
        "latency_ms"
    ]:
        print(
            f"Average {key}: "
            f"{mean(r[key] for r in values):.3f}"
        )

    print(
        "Maximum latency:",
        round(max(r["latency_ms"] for r in values), 3),
        "ms"
    )

if not missing and not invalid and not duplicates:
    print("\nRESOURCE MQTT TEST PASSED")
else:
    print("\nRESOURCE MQTT TEST NEEDS REVIEW")

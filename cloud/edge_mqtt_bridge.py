import json
import math
import queue
import re
import socket
import threading

from collections import OrderedDict
from datetime import datetime, timezone

import paho.mqtt.client as mqtt


import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as MQTT_PORT, TELEMETRY as TOPIC
_sys.path.pop(0)

TCP_HOST = "127.0.0.1"
TCP_PORT = 9999

MAX_QUEUE = 5000
MAX_SEEN = 20000

messages = queue.Queue(maxsize=MAX_QUEUE)
seen = OrderedDict()

stats = {
    "received": 0,
    "forwarded": 0,
    "duplicates": 0,
    "invalid": 0,
    "dropped": 0
}


def validate_packet(data):

    if not isinstance(data, dict):
        raise ValueError("Invalid JSON object")

    if data.get("model_version") != "GBT-V1":
        raise ValueError("Unexpected model")

    if data.get("inference_device") != "raspberry-pi-5":
        raise ValueError("Unexpected device")

    if data.get("edge_device") != "raspberry-pi-5":
        raise ValueError("Invalid edge device")

    session = data["session_id"]

    if not isinstance(session, str) or not re.fullmatch(
        r"[0-9a-f]{32}", session
    ):
        raise ValueError("Invalid session")

    for key in ["unit_id", "cycle", "sequence_id"]:

        if type(data[key]) is not int or data[key] <= 0:
            raise ValueError(f"Invalid {key}")

    numeric_fields = [
        "predicted_rul",
        "inference_ms",
        "setting_1",
        "setting_2",
        "setting_3",
        *[f"s{i}" for i in range(1, 22)]
    ]

    for key in numeric_fields:

        value = data[key]

        if type(value) not in (int, float):
            raise ValueError(f"Invalid number: {key}")

        if not math.isfinite(value):
            raise ValueError(f"Non-finite: {key}")

    if data["inference_ms"] < 0:
        raise ValueError("Negative inference time")

    for key in [
        "event_time",
        "inference_timestamp",
        "publish_timestamp"
    ]:

        timestamp = datetime.fromisoformat(data[key])

        if timestamp.tzinfo is None:
            raise ValueError(f"Missing timezone: {key}")

    return data


def on_connect(client, userdata, flags, reason_code, properties):

    if reason_code == 0:

        print("[MQTT] Connected", flush=True)

        client.subscribe(TOPIC, qos=1)

    else:
        print("[MQTT] Connection failed:", reason_code)


def on_subscribe(client, userdata, mid, codes, properties):

    if any(code.is_failure for code in codes):
        print("[MQTT] Subscription failed", flush=True)
        return

    print("[MQTT] Subscribed:", TOPIC, flush=True)


def on_message(client, userdata, msg):

    stats["received"] += 1

    try:

        if msg.retain or len(msg.payload) > 16384:
            raise ValueError("Rejected packet")

        now = datetime.now(timezone.utc)

        data = validate_packet(
            json.loads(msg.payload)
        )

        key = (
            data["session_id"],
            data["sequence_id"]
        )

        if key in seen:
            stats["duplicates"] += 1
            return

        published = datetime.fromisoformat(
            data["publish_timestamp"]
        )

        data["bridge_received_at"] = now.isoformat()

        data["mqtt_latency_ms"] = round(
            (now - published).total_seconds() * 1000,
            6
        )

        payload = (
            json.dumps(
                data,
                allow_nan=False,
                separators=(",", ":")
            ) + "\n"
        ).encode("utf-8")

        messages.put_nowait(payload)

        seen[key] = True

        if len(seen) > MAX_SEEN:
            seen.popitem(last=False)

        if stats["received"] % 25 == 0:

            print(
                f"[BRIDGE] Received: {stats['received']} | "
                f"Forwarded: {stats['forwarded']} | "
                f"Queue: {messages.qsize()} | "
                f"Invalid: {stats['invalid']} | "
                f"Dropped: {stats['dropped']}",
                flush=True
            )

    except queue.Full:

        stats["dropped"] += 1
        print("[WARNING] Queue full", flush=True)

    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError
    ) as exc:

        stats["invalid"] += 1
        print("[INVALID]", exc, flush=True)


def tcp_worker(server):

    pending = None

    while True:

        conn, addr = server.accept()

        print("[TCP] Spark connected:", addr, flush=True)

        with conn:

            conn.settimeout(5)

            while True:

                if pending is None:
                    pending = messages.get()

                try:

                    conn.sendall(pending)

                    stats["forwarded"] += 1

                    messages.task_done()

                    pending = None

                except OSError:

                    print(
                        "[TCP] Spark disconnected",
                        flush=True
                    )

                    break


def main():

    print("=" * 65)
    print("EDGE AI MQTT TO SPARK BRIDGE")
    print("=" * 65)

    server = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    server.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1
    )

    server.bind((TCP_HOST, TCP_PORT))
    server.listen(2)

    threading.Thread(
        target=tcp_worker,
        args=(server,),
        daemon=True
    ).start()

    print(
        f"[TCP] Listening on {TCP_HOST}:{TCP_PORT}",
        flush=True
    )

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2
    )

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message

    client.reconnect_delay_set(
        min_delay=1,
        max_delay=30
    )

    try:

        client.connect(BROKER, MQTT_PORT, 60)

        client.loop_forever()

    except KeyboardInterrupt:

        print("\n[BRIDGE] Stopping...")

    finally:

        client.disconnect()
        server.close()

        print("\nFINAL STATISTICS")

        for key, value in stats.items():
            print(f"{key}: {value}")


if __name__ == "__main__":
    main()

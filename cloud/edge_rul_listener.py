import json
import time
import math
import statistics

from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as PORT, TELEMETRY as TOPIC
_sys.path.pop(0)

OUTPUT = Path(__file__).resolve().parent.parent / "output"
OUTPUT.mkdir(exist_ok=True)

received = {}
duplicates = 0
session_id = None


def on_connect(client, userdata, flags, reason_code, properties=None):

    if reason_code == 0:
        print("✓ MQTT broker bağlantısı başarılı.")
        client.subscribe(TOPIC, qos=1)
    else:
        print("Bağlantı hatası:", reason_code)


def on_subscribe(client, userdata, mid, codes, properties=None):

    if any(getattr(c, "is_failure", c == 128) for c in codes):
        print("Abonelik başarısız.")
        return

    print("✓ MQTT kanalına abone olundu.")
    print("✓ Raspberry Pi bekleniyor...\n", flush=True)


def on_message(client, userdata, msg):

    global session_id, duplicates

    try:

        if msg.retain or len(msg.payload) > 16384:
            return

        now = datetime.now(timezone.utc)

        data = json.loads(msg.payload)

        if data.get("model_version") != "GBT-V1":
            return

        if data.get("inference_device") != "raspberry-pi-5":
            return

        sid = data["session_id"]
        seq = int(data["sequence_id"])

        if not 1 <= seq <= 100:
            return

        if not isinstance(sid, str) or len(sid) != 32:
            return

        int(sid, 16)

        rul = float(data["predicted_rul"])
        inference = float(data["inference_ms"])

        if not math.isfinite(rul) or not math.isfinite(inference):
            return

        published = datetime.fromisoformat(
            data["publish_timestamp"]
        )

        latency = (now - published).total_seconds() * 1000

        if session_id is None:
            session_id = sid
            print("Session:", session_id)

        if sid != session_id:
            return

        if seq in received:
            duplicates += 1
            return

        received[seq] = {
            "sequence_id": seq,
            "unit_id": int(data["unit_id"]),
            "cycle": int(data["cycle"]),
            "predicted_rul": rul,
            "inference_ms": inference,
            "mqtt_latency_ms": latency
        }

        print(
            f"[{seq:03d}] "
            f"Motor: {received[seq]['unit_id']} | "
            f"Cycle: {received[seq]['cycle']} | "
            f"RUL: {rul:.3f} | "
            f"AI: {inference:.5f} ms | "
            f"MQTT: {latency:.2f} ms",
            flush=True
        )

        if len(received) == 100:
            client.disconnect()

    except (ValueError, KeyError, TypeError, AttributeError,
            OverflowError) as exc:
        print("Geçersiz paket:", exc)


def report():

    if not received:
        print("Henüz paket alınmadı.")
        return

    ai = [r["inference_ms"] for r in received.values()]
    network = [r["mqtt_latency_ms"] for r in received.values()]

    missing = sorted(set(range(1, 101)) - set(received))

    print("\n" + "=" * 60)
    print("EDGE AI MQTT TEST RESULTS")
    print("=" * 60)

    print("Received:", len(received))
    print("Missing:", len(missing))
    print("Duplicates:", duplicates)

    print(f"Delivery rate: %{len(received):.2f}")
    print(f"Average AI: {statistics.mean(ai):.6f} ms")
    print(f"Average MQTT: {statistics.mean(network):.3f} ms")
    print(f"Minimum MQTT: {min(network):.3f} ms")
    print(f"Maximum MQTT: {max(network):.3f} ms")

    if missing:
        print("Missing sequence IDs:", missing)

    path = OUTPUT / f"mqtt_test_{session_id}.json"

    with path.open("w", encoding="utf-8") as f:
        json.dump({
            "session_id": session_id,
            "received": len(received),
            "duplicates": duplicates,
            "missing": missing,
            "packets": [received[k] for k in sorted(received)]
        }, f, indent=4)

    print("Saved:", path)


try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
except AttributeError:
    client = mqtt.Client()

client.on_connect = on_connect
client.on_subscribe = on_subscribe
client.on_message = on_message

print("=" * 60)
print("UBUNTU EDGE AI MQTT LISTENER")
print("=" * 60)

print("Broker:", BROKER)
print("Topic:", TOPIC)

try:
    client.connect(BROKER, PORT, 60)
    client.loop_forever()

except KeyboardInterrupt:
    client.disconnect()

finally:
    report()

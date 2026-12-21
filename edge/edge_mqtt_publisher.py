import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import paho.mqtt.client as mqtt

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "train_FD001.txt"
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as PORT, LEGACY as TOPIC
_sys.path.pop(0)
EVENTS_PER_SEC = 5

COLUMNS = [
    "unit_id", "cycle", "setting_1", "setting_2", "setting_3",
    *[f"s{i}" for i in range(1, 22)]
]

def parse_line(line: str) -> dict:
    parts = line.strip().split()
    record = {"unit_id": int(parts[0]), "cycle": int(parts[1])}
    for idx, col in enumerate(COLUMNS[2:], start=2):
        record[col] = float(parts[idx])

    now = datetime.now(timezone.utc)
    if random.random() < 0.10:
        now -= timedelta(seconds=random.randint(3, 8))

    record["event_time"] = now.isoformat()
    record["edge_device"] = "raspberry-pi-5"
    return record

def start_publishing():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except AttributeError:
        client = mqtt.Client()

    print(f"[Edge-Pi] {BROKER}:{PORT} adresine baglaniliyor...")
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()
    print(f"[Edge-Pi] Baglandi! Kanal: {TOPIC}")

    sent = 0
    try:
        while True:
            for line in lines:
                payload = json.dumps(parse_line(line))
                client.publish(TOPIC, payload, qos=0)
                sent += 1
                if sent % 25 == 0:
                    print(f"[Edge-Pi] {sent} telemetri paketi gonderildi (Motor #{line.split()[0]})")
                time.sleep(1.0 / EVENTS_PER_SEC)
    except KeyboardInterrupt:
        print("\n[Edge-Pi] Yayin durduruldu.")
    finally:
        client.loop_stop()
        client.disconnect()

if __name__ == "__main__":
    start_publishing()

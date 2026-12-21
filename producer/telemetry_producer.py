import json
import random
import socket
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "train_FD001.txt"
HOST = "0.0.0.0"
PORT = 9999
EVENTS_PER_SEC = 10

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
    # Watermarking testi icin %10 oraninda 3-8 sn gecikmeli paket uret
    if random.random() < 0.10:
        now -= timedelta(seconds=random.randint(3, 8))

    record["event_time"] = now.isoformat()
    return record

def start_server():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(1)
    print(f"[Producer] {HOST}:{PORT} uzerinde Spark baglantisi bekleniyor...")

    conn, addr = server.accept()
    print(f"[Producer] Spark baglandi: {addr}")

    sent = 0
    try:
        for line in lines:
            payload = json.dumps(parse_line(line)) + "\n"
            conn.sendall(payload.encode("utf-8"))
            sent += 1
            if sent % 50 == 0:
                print(f"[Producer] {sent} paket gonderildi...")
            time.sleep(1.0 / EVENTS_PER_SEC)
    except (BrokenPipeError, ConnectionResetError):
        print("[Producer] Spark baglantiyi kapatti.")
    finally:
        conn.close()
        server.close()
        print("[Producer] Sunucu kapatildi.")

if __name__ == "__main__":
    start_server()

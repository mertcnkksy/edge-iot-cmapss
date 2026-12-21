"""Run on Ubuntu in the project root. No clock changes. Uses Paho 2.x."""

import argparse
import json
import math
import re
import select
import shlex
import sqlite3
import statistics
import subprocess
import time
import threading
from datetime import datetime, timezone
from pathlib import Path

from mqtt_settings import BROKER, PORT as PORT, RESOURCES as TOPIC
DB = Path(__file__).resolve().parent / "output" / "edge_resources.db"
PROBE = """
import sys, time
for line in sys.stdin:
    a = time.time_ns()
    print(a, time.time_ns(), flush=True)
"""


def calibrate(proc):
    samples = []
    for _ in range(7):
        mono = time.monotonic_ns()
        a = time.time_ns()
        proc.stdin.write(b"ping\n")
        proc.stdin.flush()
        if not select.select([proc.stdout], [], [], 2)[0]:
            raise TimeoutError("SSH zaman aşımı")
        line = proc.stdout.readline()
        d = time.time_ns()
        elapsed = time.monotonic_ns() - mono
        b, c = map(int, line.split())
        rtt = (d - a - (c - b)) / 1e6
        if 0 <= rtt <= 10 and c >= b and abs(d - a - elapsed) < 1_000_000:
            samples.append((rtt, ((b - a) + (c - d)) / 2e6))
        time.sleep(0.025)
    if len(samples) < 3:
        return None
    best = sorted(samples)[:3]
    offsets = [x[1] for x in best]
    if max(offsets) - min(offsets) > 5:
        return None
    return (statistics.median(offsets), best[-1][0], time.monotonic(), time.time())


def init(db):
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS resource_samples(
        resource_session_id TEXT, sequence_id INTEGER, edge_device TEXT,
        measured_at TEXT, received_at TEXT, cpu_percent REAL,
        ram_used_mib REAL, ram_percent REAL, temperature_c REAL,
        cpu_frequency_mhz REAL, throttle_flags TEXT,
        raw_ms REAL, offset_ms REAL, corrected_ms REAL,
        probe_rtt_max_ms REAL, calibration_age_s REAL, payload TEXT,
        PRIMARY KEY(resource_session_id,sequence_id))""")


def save(db, payload, now, tick, clock, limit, session):
    if len(payload) > 4096:
        raise ValueError("Boyut")
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON")
    sid, seq = data["resource_session_id"], data["sequence_id"]
    if (
        not re.fullmatch("[a-f0-9]{32}", sid)
        or type(seq) is not int
        or not 1 <= seq < 2**63
    ):
        raise ValueError("Kimlik")
    if session and session != sid:
        return None
    if limit and seq > limit:
        raise ValueError("Sıra numarası test sınırını aşıyor")
    if (
        data["edge_device"] != "raspberry-pi-5"
        or type(data["schema_version"]) is not int
        or data["schema_version"] != 1
    ):
        raise ValueError("Şema")
    flags = data["throttle_flags"]
    if not re.fullmatch("0x[0-9a-f]{1,8}", flags):
        raise ValueError("Bayrak")
    for key, high in [
        ("cpu_percent", 100),
        ("ram_used_mib", 65536),
        ("ram_percent", 100),
        ("temperature_c", 150),
        ("cpu_frequency_mhz", 10000),
    ]:
        v = data[key]
        low = -50 if key == "temperature_c" else 0
        if type(v) not in (float, int) or not math.isfinite(v) or not low <= v <= high:
            raise ValueError(key)
    stamp = datetime.fromisoformat(data["timestamp"])
    if stamp.tzinfo is None:
        raise ValueError("Saat dilimi")
    raw = (now - stamp).total_seconds() * 1000
    offset = corrected = rtt = age = None
    if clock:
        delta = tick - clock[2]
        if 0 <= delta <= 5 and abs(now.timestamp() - clock[3] - delta) < 0.005:
            offset, rtt, age = clock[0], clock[1], delta
            corrected = raw + offset  # offset = Pi clock minus Ubuntu clock
    with db:
        changed = db.execute(
            """INSERT INTO resource_samples VALUES
            (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(resource_session_id,sequence_id) DO NOTHING""",
            (
                sid,
                seq,
                data["edge_device"],
                stamp.isoformat(),
                now.isoformat(),
                data["cpu_percent"],
                data["ram_used_mib"],
                data["ram_percent"],
                data["temperature_c"],
                data["cpu_frequency_mhz"],
                flags,
                raw,
                offset,
                corrected,
                rtt,
                age,
                json.dumps(data, allow_nan=False),
            ),
        ).rowcount
    return sid, seq, changed, raw, corrected


def main():
    import paho.mqtt.client as mqtt

    parser = argparse.ArgumentParser()
    parser.add_argument("--pi", required=True)
    parser.add_argument("--limit", type=int, default=10, help="0 = sürekli")
    args = parser.parse_args()
    if not 0 <= args.limit <= 100000 or not re.fullmatch(r"[\w.]+@[\w.-]+", args.pi):
        parser.error("Kullanım: --pi kullanıcı@adres --limit 10")
    DB.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB)
    init(db)
    print("SQLite", DB)
    proc = subprocess.Popen(
        [
            "ssh",
            "-T",
            "-o",
            "ConnectTimeout=10",
            args.pi,
            "python3 -u -c " + shlex.quote(PROBE),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    session = clock = None
    ready = False
    n = duplicates = invalid = 0
    until = float("inf")

    def connected(c, userdata, flags, reason, props):
        if reason.is_failure or c.subscribe(TOPIC, qos=1)[0] != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("MQTT bağlantısı veya abonelik başarısız")

    def subscribed(c, userdata, mid, codes, props):
        nonlocal ready
        if not codes or any(x.is_failure for x in codes):
            raise RuntimeError("Abonelik reddedildi")
        ready = True
        print("HAZIR — Raspberry Pi yayınını başlat.")

    def message(c, userdata, msg):
        nonlocal session, n, duplicates, invalid, until
        if msg.retain or msg.topic != TOPIC:
            return
        try:
            result = save(
                db,
                msg.payload,
                datetime.now(timezone.utc),
                time.monotonic(),
                clock,
                args.limit,
                session,
            )
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            invalid += 1
            return
        if result is None:
            return
        sid, seq, changed, raw, corrected = result
        if not changed:
            duplicates += 1
            return
        if session is None:
            session = sid
            print("Oturum", sid)
            if args.limit:
                until = time.monotonic() + args.limit + 15
        n += 1
        estimate = "yok" if corrected is None else f"{corrected:.3f}"
        print(f"[{seq}] Ham {raw:.3f} ms | Düzeltilmiş tahmin {estimate} ms")

    client.on_connect, client.on_subscribe, client.on_message = (
        connected,
        subscribed,
        message,
    )
    try:
        # Authenticate and discard the first probe before subscribing.
        proc.stdin.write(b"start\n")
        proc.stdin.flush()
        if not proc.stdout.readline():
            raise RuntimeError("SSH bağlantısı kurulamadı")
        client.connect(BROKER, PORT, 60)

        def monitor_clock():
            nonlocal clock
            while proc.poll() is None:
                try:
                    clock = calibrate(proc)
                except (ValueError, OSError):
                    clock = None
                    print("SSH ölçümü kesildi. Yalnızca ham süre kaydedilecek.")
                    return
                print(
                    "Saat farkı ölçülemedi"
                    if not clock
                    else f"Pi − Ubuntu {clock[0]:+.3f} ms"
                )
                time.sleep(2)

        threading.Thread(target=monitor_clock, daemon=True).start()
        start = time.monotonic()
        while time.monotonic() < until and (not args.limit or n < args.limit):
            if not ready and time.monotonic() - start > 30:
                raise TimeoutError("MQTT abonelik zaman aşımı")
            if client.loop(timeout=0.15) != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError("MQTT bağlantısı kesildi")
    except KeyboardInterrupt:
        print("Durduruldu")
    finally:
        client.disconnect()
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        row = db.execute(
            """SELECT count(*),count(corrected_ms),avg(raw_ms),
            avg(corrected_ms),sum(CASE WHEN corrected_ms<0 THEN 1 ELSE 0 END)
            FROM resource_samples WHERE resource_session_id=?""",
            (session,),
        ).fetchone()
        print(
            f"SQLite kayıt {row[0]} | Düzeltilebilen {row[1]} | Tekrar {duplicates} | Geçersiz {invalid}"
        )
        print(
            "Ortalama ham ms",
            row[2],
            "| Ortalama düzeltilmiş ms",
            row[3],
            "| Negatif",
            row[4],
        )
        if args.limit:
            ids = {
                x[0]
                for x in db.execute(
                    "SELECT sequence_id FROM resource_samples WHERE resource_session_id=?",
                    (session,),
                )
            }
            print("Eksik", sorted(set(range(1, args.limit + 1)) - ids))
        db.close()


if __name__ == "__main__":
    main()

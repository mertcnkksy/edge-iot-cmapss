"""Raspberry Pi RUL publisher stability measurement. Standard library only."""
import argparse
import csv
import fcntl
import json
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMP = Path("/sys/class/thermal/thermal_zone0/temp")
SESSION = "af151cb2dda148da9f4cc3a36bfa3068"


def check_archive():
    folder = ROOT / "output/benchmarks/20261220T223620_800667Z"
    report = json.loads((folder / "report.json").read_text())
    log = (folder / "publisher.log").read_text()
    if not (report.get("status") == "PASS" and report.get("exit_code") == 0
            and report.get("requested") == report.get("broker_acks") == 300
            and report.get("session_id") == SESSION
            and f"Session: {SESSION}" in log.splitlines()
            and "Acknowledged packets: 300" in log.splitlines()):
        raise SystemExit("Arşiv oturumu veya paket sayısı uyuşmuyor.")
    print("Arşiv doğrulandı · report.json ve publisher.log · 300/300")


def rss(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except (FileNotFoundError, ProcessLookupError):
        pass
    return None


def temperature():
    try:
        return int(TEMP.read_text()) / 1000
    except (ValueError, OSError):
        return None


def flags():
    try:
        value = subprocess.check_output(["vcgencmd", "get_throttled"],
                                        timeout=1, text=True, stderr=subprocess.DEVNULL)
        return hex(int(value.strip().split("=")[-1], 16))
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def phase_stats(rows, field, lo, hi):
    values = [r[field] for r in rows if lo <= r["elapsed_s"] < hi and r[field] is not None]
    return round(statistics.median(values), 3) if values else None


def run(limit):
    publisher = ROOT / "producer/edge_rul_publisher.py"
    if not publisher.is_file():
        raise SystemExit(f"Yayıncı bulunamadı: {publisher}")
    base = ROOT / "logs/stability"
    base.mkdir(exist_ok=True, parents=True)
    lock = (base / ".lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Başka bir kararlılık testi çalışıyor.")
    stamp = datetime.now(timezone.utc)
    out = base / stamp.strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir()
    print("Deney klasörü", out, flush=True)
    log = out / "publisher.log"
    rows, points = [], []
    cmd = [sys.executable, "-u", str(publisher), "--limit", str(limit)]
    reason = None
    with log.open("w") as writer, log.open("r") as reader, (out / "samples.csv").open("w", newline="") as sample:
        csvout = csv.DictWriter(sample, fieldnames=["elapsed_s", "rss_mib", "temp_c", "flags", "last_progress"])
        csvout.writeheader()
        start = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=writer, stderr=subprocess.STDOUT)
        print("Yayıncı PID", proc.pid, flush=True)
        pending = ""
        next_read = 0
        last = 0
        try:
            while True:
                ended = proc.poll() is not None
                elapsed = time.monotonic() - start
                pending += reader.read()
                *lines, pending = pending.split("\n")
                for line in lines:
                    match = re.match(r"^\[(\d+)\]\s+Motor:", line)
                    if match:
                        last = int(match[1])
                        points.append((last, elapsed))
                if ended:
                    break
                if elapsed > 90 + limit * 0.3:
                    reason = "timeout"
                    break
                if elapsed >= next_read:
                    row = dict(elapsed_s=round(elapsed, 3), rss_mib=rss(proc.pid),
                               temp_c=temperature(), flags=flags(), last_progress=last)
                    rows.append(row)
                    csvout.writerow(row)
                    sample.flush()
                    if len(rows) % 30 == 0:
                        print(f"{elapsed:.0f} sn · son ilerleme {last}/{limit} · RSS {row['rss_mib']} MiB · {row['temp_c']} °C", flush=True)
                    next_read = int(elapsed) + 1
                time.sleep(0.1)
        except KeyboardInterrupt:
            reason = "interrupted"
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    wall = time.monotonic() - start
    text = log.read_text(errors="replace")

    def read(label, pattern, cast):
        match = re.search("^" + re.escape(label) + r":\s*(" + pattern + r")\b", text, re.M)
        return cast(match[1]) if match else None

    sid = read("Session", "[0-9a-f]{32}", str)
    ack = read("Acknowledged packets", r"\d+", int)
    rate = read("Actual rate", r"\d+\.\d+", float)
    duration = read("Duration", r"\d+\.\d+", float)
    infer = read("Average inference", r"\d+\.\d+", float)
    ok = not reason and proc.returncode == 0 and ack == limit and all([sid,rate,duration,infer])
    blocks = []
    for i in range(0,len(points),30):
        block = points[i:i+30]
        if len(block) >= 2:
            (a,t0),(b,t1) = block[0], block[-1]
            if t1>t0:
                blocks.append(dict(first=a,last=b,approx_hz=round((b-a)/(t1-t0),3)))
    data = [r for r in rows if r["last_progress"] > 0]
    temps = [r["temp_c"] for r in data if r["temp_c"] is not None]
    times = [r["elapsed_s"] for r in data]
    stats = {}
    if times and times[-1]-times[0] >= 150:
        for key in ["rss_mib","temp_c"]:
            first = phase_stats(data,key,times[0]+30,times[0]+90)
            final = phase_stats(data,key,times[-1]-60,times[-1])
            stats[key] = dict(early_median=first,late_median=final,
                              delta=round(final-first,3) if None not in (first,final) else None)
    result = dict(started_utc=stamp.isoformat(), session_id=sid, requested=limit,
                  publication="PASS" if ok else "INCOMPLETE", exit_code=proc.returncode,
                  stop_reason=reason, broker_acks=ack, publisher_duration_s=duration,
                  packets_per_s=rate, average_inference_ms=infer, wall_s=round(wall,3),
                  active_samples=len(data), missing_rss=sum(r["rss_mib"] is None for r in data),
                  missing_temp=len(data)-len(temps), peak_sampled_rss_mib=max(
                      (r["rss_mib"] for r in data if r["rss_mib"] is not None),default=None),
                  max_temp_c=max(temps,default=None),
                  missing_flags=sum(r["flags"] is None for r in data),
                  nonzero_flag_samples=sum(r["flags"] not in (None,"0x0") for r in data),
                  comparison=stats, progress_blocks=blocks)
    summary = json.dumps(result,ensure_ascii=False,indent=2)
    (out / "report.json").write_text(summary+"\n")
    print(summary)
    if not ok:
        print(text[-700:])
    print("Rapor",out/"report.json")
    return 0 if ok else 1


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-archive",action="store_true")
    mode.add_argument("--run",action="store_true",help="Mevcut yayıncıyı çalıştırır, 3000 MQTT paketi gönderir.")
    args=parser.parse_args()
    if args.check_archive:
        check_archive()
    else:
        sys.exit(run(3000))

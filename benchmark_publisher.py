"""Linux: measure one fresh Python MQTT publisher per invocation."""
import argparse
import json
import os
import re
import resource
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="RUL MQTT yayıncısı süreç ölçümü")
    parser.add_argument("--limit", type=int, default=300)
    args = parser.parse_args()
    if args.limit <= 0:
        parser.error("--limit pozitif olmalı")
    root = Path(__file__).resolve().parent
    publisher = root / "producer" / "edge_rul_publisher.py"
    if not publisher.is_file():
        parser.error(f"Yayıncı bulunamadı: {publisher}")
    now = datetime.now(timezone.utc)
    out = root / "logs" / "benchmarks" / now.strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True, exist_ok=False)
    log = out / "publisher.log"
    command = [sys.executable, "-u", str(publisher), "--limit", str(args.limit)]
    print(f"Yayın başladı. Kayıt dosyası {log}", flush=True)
    with log.open("w", encoding="utf-8") as f:
        start = time.perf_counter()
        try:
            proc = subprocess.run(command, cwd=root, stdout=f, stderr=subprocess.STDOUT,
                                  timeout=max(120, args.limit * 0.6 + 60))
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        except KeyboardInterrupt:
            code = "interrupted"
        wall = time.perf_counter() - start
        # This script starts exactly one child and waits for it before sampling.
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    text = log.read_text(encoding="utf-8", errors="replace")

    def read(label, pattern, convert):
        match = re.search(r"^" + re.escape(label) + r":[ \t]+(" + pattern + r")(?=[ \t]|$)",
                          text, re.MULTILINE)
        return convert(match[1]) if match else None

    ack = read("Acknowledged packets", r"\d+", int)
    session = read("Session", r"[a-f0-9]{32}", str)
    rate = read("Actual rate", r"\d+\.\d+", float)
    duration = read("Duration", r"\d+\.\d+", float)
    inference = read("Average inference", r"\d+\.\d+", float)
    ok = (code == 0 and ack == args.limit and
          None not in (session, rate, duration, inference))
    cpu = usage.ru_utime + usage.ru_stime
    cores = os.cpu_count() or 1
    report = dict(
        status="PASS" if ok else "INCOMPLETE", started_utc=now.isoformat(),
        session_id=session, exit_code=code, requested=args.limit, broker_acks=ack,
        publisher_duration_s=duration, packets_per_s=rate, average_inference_ms=inference,
        wall_s=round(wall, 6), user_cpu_s=usage.ru_utime, system_cpu_s=usage.ru_stime,
        total_cpu_s=round(cpu, 6), logical_cpus=cores,
        cpu_percent_one_core=round(100 * cpu / wall, 5),
        cpu_percent_machine_capacity=round(100 * cpu / (wall * cores), 5),
        peak_rss_mib=round(usage.ru_maxrss / 1024, 3))
    summary = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    (out / "report.json").write_text(summary + "\n", encoding="utf-8")
    if not ok:
        print(text[-1200:])
    print(summary)
    print("Rapor", out / "report.json")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

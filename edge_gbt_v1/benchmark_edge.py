import json
import time
import statistics
import platform
import os
import subprocess
import resource

from pathlib import Path
from datetime import datetime, timezone
from edge_inference import EdgeGBTRegressor

BASE = Path(__file__).resolve().parent

WARMUP = 2000
ITERATIONS = 100000

def temperature():
    path = Path("/sys/class/thermal/thermal_zone0/temp")

    if path.exists():
        return float(path.read_text().strip()) / 1000

    return None


def memory_mb():
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024


def throttling():
    try:
        return subprocess.check_output(
            ["vcgencmd", "get_throttled"],
            text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


print("=" * 65)
print("RASPBERRY PI 5 EDGE GBT BENCHMARK")
print("=" * 65)

print("Architecture:", platform.machine())
print("Python:", platform.python_version())
print("CPU cores:", os.cpu_count())
print("Warmup:", WARMUP)
print("Iterations:", ITERATIONS)

temp_start = temperature()
throttle_start = throttling()

with open(BASE / "test_vectors.json") as f:
    vectors = json.load(f)

records = [item["sensors"] for item in vectors]

assert len(records) == 100

ram_before = memory_mb()

start = time.perf_counter_ns()

model = EdgeGBTRegressor(
    BASE / "rul_gbt_v1.json"
)

load_ms = (
    time.perf_counter_ns() - start
) / 1_000_000

ram_after = memory_mb()

print(f"\nModel loading: {load_ms:.4f} ms")
print(f"RAM before model: {ram_before:.3f} MB")
print(f"RAM after model: {ram_after:.3f} MB")
print(f"RAM difference: {ram_after - ram_before:.3f} MB")

print("\nWarmup running...", flush=True)

predict = model.predict

for i in range(WARMUP):
    predict(records[i % len(records)])

ram_warm = memory_mb()

print("Warmup completed.")
print("\nBenchmark running...", flush=True)

latencies = [0] * ITERATIONS

cpu_start = time.process_time()
wall_start = time.perf_counter()

for i in range(ITERATIONS):

    record = records[i % len(records)]

    t0 = time.perf_counter_ns()

    prediction = predict(record)

    latencies[i] = time.perf_counter_ns() - t0

wall_time = time.perf_counter() - wall_start
cpu_time = time.process_time() - cpu_start

temp_end = temperature()
throttle_end = throttling()

ram_end = memory_mb()

peak_ram = (
    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    / 1024
)

latencies.sort()

def percentile(p):
    index = round((len(latencies) - 1) * p / 100)
    return latencies[index] / 1_000_000

avg_ms = statistics.mean(latencies) / 1_000_000

throughput = ITERATIONS / wall_time

cpu_percent = cpu_time / wall_time * 100

results = {
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "architecture": platform.machine(),
    "python_version": platform.python_version(),
    "cpu_cores": os.cpu_count(),
    "iterations": ITERATIONS,
    "warmup": WARMUP,
    "model_load_ms": load_ms,
    "total_seconds": wall_time,
    "average_ms": avg_ms,
    "min_ms": min(latencies) / 1_000_000,
    "p50_ms": percentile(50),
    "p95_ms": percentile(95),
    "p99_ms": percentile(99),
    "max_ms": max(latencies) / 1_000_000,
    "predictions_per_second": throughput,
    "process_cpu_percent": cpu_percent,
    "ram_before_model_mb": ram_before,
    "ram_after_model_mb": ram_after,
    "model_ram_delta_mb": ram_after - ram_before,
    "ram_after_warmup_mb": ram_warm,
    "ram_after_benchmark_mb": ram_end,
    "peak_process_ram_mb": peak_ram,
    "temperature_start_c": temp_start,
    "temperature_end_c": temp_end,
    "throttling_start": throttle_start,
    "throttling_end": throttle_end
}

print("\n" + "=" * 65)
print("INFERENCE PERFORMANCE")
print("=" * 65)

print(f"Total predictions : {ITERATIONS}")
print(f"Total time        : {wall_time:.4f} seconds")
print(f"Average latency   : {avg_ms:.6f} ms")
print(f"Minimum latency   : {results['min_ms']:.6f} ms")
print(f"P50 latency       : {percentile(50):.6f} ms")
print(f"P95 latency       : {percentile(95):.6f} ms")
print(f"P99 latency       : {percentile(99):.6f} ms")
print(f"Maximum latency   : {results['max_ms']:.6f} ms")
print(f"Throughput        : {throughput:.2f} predictions/s")

print("\n" + "=" * 65)
print("RESOURCE USAGE")
print("=" * 65)

print(f"Process CPU       : {cpu_percent:.2f}%")
print(f"RAM after warmup  : {ram_warm:.3f} MB")
print(f"RAM after test    : {ram_end:.3f} MB")
print(f"Peak process RAM  : {peak_ram:.3f} MB")
print(f"Temperature start : {temp_start} C")
print(f"Temperature end   : {temp_end} C")
print(f"Throttling start  : {throttle_start}")
print(f"Throttling end    : {throttle_end}")

print("\n" + "=" * 65)
print("MQTT INFERENCE CAPACITY")
print("=" * 65)

print("Target event rate : 5 events/s")

print(
    f"Inference capacity ratio: "
    f"{throughput / 5:.2f}x"
)

output = BASE / "benchmark_results.json"

with output.open("w", encoding="utf-8") as f:
    json.dump(results, f, indent=4)

print("\nResults saved:", output)
print("\nBENCHMARK COMPLETED")

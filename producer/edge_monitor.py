import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def read_cpu():
    with open("/proc/stat") as f:
        values = list(map(int, f.readline().split()[1:9]))

    idle = values[3] + values[4]
    total = sum(values)

    return total, idle


def cpu_usage(previous, current):
    total_delta = current[0] - previous[0]
    idle_delta = current[1] - previous[1]

    if total_delta <= 0:
        return 0.0

    return round(
        100 * (1 - idle_delta / total_delta), 2
    )


def read_memory():
    memory = {}

    with open("/proc/meminfo") as f:
        for line in f:
            key, value = line.split(":", 1)
            memory[key] = int(value.split()[0])

    total = memory["MemTotal"]
    available = memory["MemAvailable"]
    used = total - available

    return {
        "ram_total_mib": round(total / 1024, 2),
        "ram_used_mib": round(used / 1024, 2),
        "ram_available_mib": round(available / 1024, 2),
        "ram_percent": round(100 * used / total, 2)
    }


def read_temperature():
    path = Path("/sys/class/thermal/thermal_zone0/temp")
    return round(int(path.read_text().strip()) / 1000, 2)


def vcgencmd(*args):
    return subprocess.check_output(
        ["vcgencmd", *args],
        text=True,
        timeout=2
    ).strip().split("=")[-1]


def read_frequency():
    return round(
        int(vcgencmd("measure_clock", "arm")) / 1_000_000,
        2
    )


def read_throttling():
    value = int(vcgencmd("get_throttled"), 16)

    return {
        "throttle_flags": hex(value),
        "under_voltage": bool(value & 1),
        "frequency_capped": bool(value & 2),
        "throttled": bool(value & 4),
        "soft_temp_limit": bool(value & 8)
    }


def collect_metrics(previous_cpu):
    current_cpu = read_cpu()

    metrics = {
        "edge_device": "raspberry-pi-5",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cpu_percent": cpu_usage(previous_cpu, current_cpu),
        "cpu_frequency_mhz": read_frequency(),
        "temperature_c": read_temperature(),
        **read_memory(),
        **read_throttling()
    }

    return metrics, current_cpu


if __name__ == "__main__":
    print("=" * 60)
    print("RASPBERRY PI 5 - EDGE RESOURCE MONITOR")
    print("=" * 60)

    previous = read_cpu()

    for i in range(10):
        time.sleep(1)

        metrics, previous = collect_metrics(previous)

        print(
            f"[{i+1:02d}] "
            f"CPU: {metrics['cpu_percent']:6.2f}% | "
            f"RAM: {metrics['ram_used_mib']:7.2f} MiB | "
            f"Temp: {metrics['temperature_c']:.1f} C | "
            f"Freq: {metrics['cpu_frequency_mhz']:.0f} MHz | "
            f"Throttle: {metrics['throttle_flags']}",
            flush=True
        )

    print("\nJSON PAYLOAD")
    print(json.dumps(metrics, indent=4))

    print("\nRESOURCE MONITOR TEST COMPLETED")

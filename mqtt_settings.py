"""MQTT options for the Edge IoT experiment, standard library only."""
import os
import re
from pathlib import Path


def read_settings():
    file = Path(__file__).resolve().with_name(".env")
    values = {}
    if file.exists():
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key.strip() in ("MQTT_BROKER", "MQTT_PORT", "MQTT_TOPIC_PREFIX"):
                key = key.strip()
                if key in values:
                    raise ValueError("Repeated option: " + key)
                values[key] = value.strip()

    def option(key, default=""):
        return os.environ.get(key, values.get(key, default)).strip()

    host = option("MQTT_BROKER", "broker.hivemq.com")
    port = option("MQTT_PORT", "1883")
    prefix = option("MQTT_TOPIC_PREFIX")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
        raise ValueError("MQTT_BROKER requires a hostname or IPv4 address")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("Invalid MQTT_PORT")
    if (len(prefix) > 180 or "your-project-id" in prefix
            or not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", prefix)):
        raise ValueError("Set a unique MQTT_TOPIC_PREFIX in .env")
    return {"MQTT_BROKER": host, "MQTT_PORT": str(int(port)), "MQTT_TOPIC_PREFIX": prefix}


OPTIONS = read_settings()
BROKER = OPTIONS["MQTT_BROKER"]
PORT = int(OPTIONS["MQTT_PORT"])
PREFIX = OPTIONS["MQTT_TOPIC_PREFIX"]
TELEMETRY = PREFIX + "/telemetry/v1"
RESOURCES = PREFIX + "/resources/v1"
LEGACY = PREFIX + "/telemetry"

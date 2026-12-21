"""Ubuntu controller for the Edge IoT demo. Run via start/status/demo/stop.sh."""

import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess as sp
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
RUN = ROOT / "output" / "control"
RUN.mkdir(parents=True, exist_ok=True)
STATE = RUN / "state.json"
PY = str(ROOT / ".venv/bin/python")
SERVICE = "spark-streaming"
COMPOSE = ["docker", "compose", "-f", "docker-compose.edge.yml"]
def load_pi_address():
    """Read the SSH target without executing configuration files."""
    address = os.environ.get("EDGE_PI", "").strip()

    if address:
        return address

    config = ROOT / ".env"

    if config.is_file():
        for line in config.read_text(encoding="utf-8").splitlines():
            line = line.strip()

            if not line or line.startswith("#"):
                continue

            key, separator, value = line.partition("=")

            if separator and key.strip() == "EDGE_PI":
                return value.strip()

    return ""


PI = load_pi_address()
URL = "http://127.0.0.1:8503"
os.environ.update(HOST_UID=str(os.getuid()), HOST_GID=str(os.getgid()))
state = json.loads(STATE.read_text()) if STATE.exists() else {}


def save():
    tmp = RUN / "state.tmp"
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


def lock(name):
    handle = (RUN / (name + ".lock")).open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError("Başka bir işlem sürüyor: " + name)
    return handle


def cmd(args, timeout=30):
    return sp.check_output(args, text=True, timeout=timeout).strip()


def ident(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
        if fields[0] not in ("Z", "X"):
            return fields[19]
    except (OSError, IndexError):
        pass
    return None


def alive(name):
    item = state.get(name)
    return bool(item and item[1] and ident(item[0]) == item[1])


def remember(name, pid):
    state[name] = [pid, ident(pid)]
    save()


def wait(test, timeout, label):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return
        time.sleep(0.4)
    raise RuntimeError(label + " zaman aşımı. Günlükler: " + str(RUN))


def logs(name):
    return (RUN / (name + ".log")).read_text(errors="replace")


def launch(name, argv, **kwargs):
    with (RUN / (name + ".log")).open("w") as out:
        child = sp.Popen(
            argv, stdout=out, stderr=sp.STDOUT, start_new_session=True, **kwargs
        )
    remember(name, child.pid)
    return child


def stop_process(name):
    for sig, delay in [(signal.SIGINT, 5), (signal.SIGTERM, 3), (signal.SIGKILL, 2)]:
        if not alive(name):
            break
        try:
            os.kill(state[name][0], sig)
        except ProcessLookupError:
            break
        end = time.monotonic() + delay
        while alive(name) and time.monotonic() < end:
            time.sleep(0.15)
    if alive(name):
        raise RuntimeError("Kapanmadı: " + name)
    state.pop(name, None)
    save()


def spark():
    return cmd(COMPOSE + ["ps", "-q", "--status", "running", SERVICE])


def healthy():
    try:
        with urllib.request.urlopen(URL + "/_stcore/health", timeout=2) as page:
            return page.read().strip() == b"ok"
    except OSError:
        return False


def connected():
    if not alive("bridge"):
        return False
    text = logs("bridge")
    return text.rfind("[TCP] Spark connected") > text.rfind("[TCP] Spark disconnected")


def local_ready():
    return (
        alive("dash")
        and healthy()
        and connected()
        and bool(state.get("spark"))
        and spark() == state["spark"]
    )


def check():
    from mqtt_settings import read_settings
    read_settings()
    for file in [
        PY,
        "dashboard_edge_v3.py",
        "cloud/edge_mqtt_bridge.py",
        "cloud/edge_storage.py",
        "cloud/edge_streaming.py",
        "edge_resource_collector.py",
        "docker-compose.edge.yml",
        "docker/spark/Dockerfile",
    ]:
        if not Path(file).is_file():
            raise RuntimeError("Eksik dosya: " + file)
    cmd(
        [
            PY,
            "-c",
            "import paho.mqtt.client as m,streamlit,pandas,plotly; m.CallbackAPIVersion.VERSION2; streamlit.fragment",
        ]
    )
    cmd(COMPOSE + ["config", "--quiet"])
    cmd(["docker", "info", "--format", "{{.ServerVersion}}"])
    print("Yerel dosyalar, Python bağımlılıkları ve Docker Compose hazır.")


def shutdown():
    managed = state.get("spark")
    if managed:
        if spark() == managed:
            cmd(["docker", "stop", "-t", "30", managed], timeout=50)
        state.pop("spark", None)
        save()
    for name in ("bridge", "dash"):
        stop_process(name)


def start():
    check()
    if local_ready():
        print("Sistem zaten hazır.", URL)
        return
    if alive("bridge") or alive("dash") or spark():
        raise RuntimeError(
            "Kısmen çalışan servis var. ./status.sh ile kontrol et. Harici süreçlere dokunulmadı."
        )
    for port in (9999, 8503):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
    for sub in ("checkpoints", "parquet"):
        (ROOT / "output" / sub).mkdir(exist_ok=True)
    state.pop("spark", None)
    save()
    try:
        launch("bridge", [PY, "-u", "cloud/edge_mqtt_bridge.py"], stdin=sp.DEVNULL)
        wait(
            lambda: alive("bridge") and "[MQTT] Subscribed:" in logs("bridge"),
            40,
            "MQTT aboneliği",
        )
        print("MQTT aboneliği hazır. Spark başlıyor.", flush=True)
        sp.run(COMPOSE + ["up", "-d", "--no-deps", SERVICE], check=True)
        sid = spark()
        if not sid:
            raise RuntimeError("Spark çalışmıyor. docker logs --tail 60 edge-iot-spark")
        state["spark"] = sid
        save()
        wait(connected, 100, "Spark TCP bağlantısı")
        if spark() != sid:
            raise RuntimeError("Spark kapandı.")
        launch(
            "dash",
            [
                PY,
                "-m",
                "streamlit",
                "run",
                "dashboard_edge_v3.py",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                "8503",
                "--server.headless",
                "true",
                "--theme.base",
                "dark",
            ],
            stdin=sp.DEVNULL,
        )
        wait(lambda: alive("dash") and healthy(), 35, "Dashboard")
        print("Panel hazır.", URL, flush=True)
    except BaseException:
        shutdown()
        raise


# stdin is a lifetime channel. EOF stops both children on normal SSH disconnect.
REMOTE = """
import os,signal,select,subprocess as sp,sys,time
from pathlib import Path
os.chdir(Path.home()/"edge-iot-cmapss")
children=[]
def stop(*args):
    raise SystemExit(130)
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGHUP,stop)
def run(name,n):
    p=sp.Popen([sys.executable,"-u","producer/"+name+".py","--limit",str(n)],stdin=sp.DEVNULL)
    children.append(p)
    return p
def tick():
    if select.select([sys.stdin],[],[],.25)[0] and not sys.stdin.readline():
        raise SystemExit(130)
try:
    hw=run("edge_resource_publisher",0)
    while True:
        if hw.poll() is not None: raise SystemExit(2)
        if select.select([sys.stdin],[],[],.25)[0]:
            if sys.stdin.readline().strip()!="GO": raise SystemExit(130)
            break
    ai=run("edge_rul_publisher",int(sys.argv[1]))
    while ai.poll() is None:
        if hw.poll() is not None: raise SystemExit(3)
        tick()
    raise SystemExit(ai.returncode)
finally:
    for p in children:
        if p.poll() is None: p.terminate()
    for p in children:
        try: p.wait(3)
        except sp.TimeoutExpired: p.kill();p.wait()
"""


def mqtt_command(command):
    from mqtt_settings import OPTIONS
    pairs = [key + "=" + value for key, value in OPTIONS.items()]
    return shlex.join(["env", *pairs]) + " " + command


def preflight(ssh):
    code = """cd "$HOME/edge-iot-cmapss" && test -r mqtt_settings.py && test -r producer/edge_resource_publisher.py &&
    test -r producer/edge_rul_publisher.py && test -r data/raw/train_FD001.txt &&
    command -v vcgencmd >/dev/null && cd producer &&
    python3 -c 'import edge_monitor,edge_rul_telemetry,paho.mqtt.client'"""
    code = code.replace("python3 -c ", mqtt_command("python3 -c "))
    code = code.replace("import edge_monitor,", "import edge_rul_publisher,edge_resource_publisher,edge_monitor,")
    sp.run(ssh + [code], check=True, timeout=25)
    print("Pi erişimi ve yayıncı bağımlılıkları hazır.", flush=True)


def rows(file, sql, args):
    db = ROOT / "output" / file
    if not db.is_file():
        return None
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        return con.execute(sql, args).fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


def demo(args):
    if not re.fullmatch(r"[\w.]+@[\w.-]+", PI):
        raise RuntimeError("EDGE_PI kullanıcı@adres biçiminde olmalı.")
    ssh_path = shutil.which("ssh")
    if not ssh_path:
        raise RuntimeError("OpenSSH istemcisi bulunamadı.")
    guard = lock("demo")
    if args.check:
        check()
    else:
        with lock("services"):
            if alive("demo") or alive("collector") or alive("publish"):
                raise RuntimeError("Önce ./stop.sh çalıştır.")
            start()
            remember("demo", os.getpid())
    with tempfile.TemporaryDirectory(prefix="edge-ssh-", dir="/tmp") as tmp:
        sock = tmp + "/mux"
        shared = [ssh_path, "-S", sock, "-o", "BatchMode=yes"]
        ssh = shared + ["-T", PI]
        try:
            sp.run(
                [
                    ssh_path,
                    "-M",
                    "-S",
                    sock,
                    "-o",
                    "ControlPersist=90",
                    "-o",
                    "ConnectTimeout=10",
                    "-o",
                    "ServerAliveInterval=10",
                    "-o",
                    "ServerAliveCountMax=3",
                    "-fN",
                    PI,
                ],
                check=True,
            )
            preflight(ssh)
            if args.check:
                if not Path(sock).exists():
                    raise RuntimeError("Geçici SSH soketi bulunamadı.")
                print("ÖN KONTROL BAŞARILI · MQTT yayını başlatılmadı.")
                return
            wrapper = Path(tmp) / "ssh"
            wrapper.write_text("#!/bin/sh\nexec " + shlex.join(shared) + ' "$@"\n')
            wrapper.chmod(0o700)
            env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"])
            collector = launch(
                "collector",
                [PY, "-u", "edge_resource_collector.py", "--pi", PI, "--limit", "0"],
                env=env,
                stdin=sp.DEVNULL,
            )
            wait(
                lambda: alive("collector") and "HAZIR" in logs("collector"),
                40,
                "Donanım aboneliği",
            )
            remote = launch(
                "publish",
                ssh + [mqtt_command("python3 -u -c " + shlex.quote(REMOTE) + " " + str(args.limit))],
                stdin=sp.PIPE,
            )

            def first():
                if remote.poll() is not None or collector.poll() is not None:
                    raise RuntimeError(
                        "Donanım yayını kesildi. output/control günlüklerini kontrol et."
                    )
                ids = re.findall(r"^Session: ([0-9a-f]{32})", logs("publish"), re.M)
                return (
                    ids
                    and "Oturum " + ids[0] in logs("collector")
                    and "] Ham " in logs("collector")
                )

            wait(first, 40, "Pi donanım oturumu eşleşmesi")
            print("Donanım paketi kaydedildi. RUL yayını başlıyor.", URL, flush=True)
            remote.stdin.write(b"GO\n")
            remote.stdin.flush()
            deadline = time.monotonic() + 90 + args.limit * 0.45
            last = ""
            while remote.poll() is None:
                if (
                    not alive("collector")
                    or not connected()
                    or time.monotonic() > deadline
                ):
                    raise RuntimeError("Akış kesildi veya süre aşıldı.")
                progress = re.findall(r"^\[\d+\] Motor: .*", logs("publish"), re.M)
                if progress and last != progress[-1]:
                    last = progress[-1]
                    print(last, flush=True)
                time.sleep(1)
            text = logs("publish")
            ids = re.findall(r"^Session: ([0-9a-f]{32})", text, re.M)
            if (
                remote.returncode
                or len(ids) != 2
                or f"Acknowledged packets: {args.limit}" not in text.splitlines()
            ):
                raise RuntimeError(
                    "Yayın eksik. output/control/publish.log dosyasına bak."
                )
            print("Broker onayı", args.limit, "· RUL oturumu", ids[1], flush=True)

            def match():
                row = rows(
                    "edge_telemetry.db",
                    "SELECT count(*),sum(sample_count) FROM engine_rul_predictions WHERE session_id=?",
                    (ids[1],),
                )
                return row and row[1] == 2 * args.limit

            wait(match, 50, "Spark pencere örnek toplamı")
            hw = rows(
                "edge_resources.db",
                "SELECT count(*),count(corrected_ms) FROM resource_samples WHERE resource_session_id=?",
                (ids[0],),
            )
            if not hw or not hw[0]:
                raise RuntimeError("Donanım kaydı bulunamadı.")
            print(
                "Pencere örnekleri",
                2 * args.limit,
                "· Donanım kayıtları",
                hw[0],
                "· Saat düzeltmeli",
                hw[1],
            )
            print("Demo bitti. Yerel servisler açık.", URL)
        finally:
            if not args.check:
                if "remote" in locals():
                    try:
                        remote.stdin.close()
                    except OSError:
                        pass
                    try:
                        remote.wait(timeout=6)
                    except sp.TimeoutExpired:
                        pass
                stop_process("publish")
                stop_process("collector")
                state.pop("demo", None)
                save()
            if Path(sock).exists():
                sp.run(shared + ["-O", "exit", PI], timeout=8, check=False)


def main():
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "status", "stop", "demo"])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--limit", type=int, default=300)
    args = parser.parse_args()
    if args.check and args.action not in ["demo", "start"]:
        parser.error("--check sadece demo ve start için geçerli")
    if not 1 <= args.limit <= 20631:
        parser.error("Paket sınırı 1–20631")
    if args.action == "status":
        for name in ("bridge", "dash", "demo", "collector", "publish"):
            print(name, "aktif" if alive(name) else "kapalı")
        print("Dashboard HTTP", healthy(), URL)
        print("Spark TCP son bağlantı kaydı", connected())
        sp.run(COMPOSE + ["ps", "-a", SERVICE], check=True)
    elif args.action == "demo":
        demo(args)
    elif args.action == "start":
        with lock("services"):
            check() if args.check else start()
    else:
        with lock("services"):
            if alive("demo"):
                os.kill(state["demo"][0], signal.SIGINT)
                wait(lambda: not alive("demo"), 25, "Demo kapanışı")
                state.clear()
                state.update(json.loads(STATE.read_text()))
            for name in ("publish", "collector"):
                stop_process(name)
            state.pop("demo", None)
            shutdown()
            print("Yönetilen servisler durduruldu. Veriler korundu.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("İşlem durduruldu. Servisler için ./status.sh")
        sys.exit(130)
    except (OSError, RuntimeError, sp.SubprocessError, sqlite3.Error) as exc:
        print("Hata:", exc, file=sys.stderr)
        sys.exit(1)

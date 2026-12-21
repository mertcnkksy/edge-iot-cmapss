import socket
import threading
import paho.mqtt.client as mqtt

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from mqtt_settings import BROKER, PORT as MQTT_PORT, LEGACY as TOPIC
_sys.path.pop(0)
TCP_HOST = "127.0.0.1"
TCP_PORT = 9999

clients = []
clients_lock = threading.Lock()

def accept_spark_clients(server_sock):
    while True:
        conn, addr = server_sock.accept()
        print(f"[Bridge] Spark baglandi: {addr}")
        with clients_lock:
            clients.append(conn)

def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[Bridge] MQTT Broker baglandi! Pi dinleniyor: {TOPIC}")
    client.subscribe(TOPIC)

def on_message(client, userdata, msg):
    data = (msg.payload.decode("utf-8").strip() + "\n").encode("utf-8")
    with clients_lock:
        dead = []
        for conn in clients:
            try:
                conn.sendall(data)
            except OSError:
                dead.append(conn)
        for conn in dead:
            clients.remove(conn)
            conn.close()

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind((TCP_HOST, TCP_PORT))
server.listen(5)
threading.Thread(target=accept_spark_clients, args=(server,), daemon=True).start()
print(f"[Bridge] Yerel soket hazir ({TCP_HOST}:{TCP_PORT}), Spark bekleniyor...")

try:
    mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
except AttributeError:
    mqtt_client = mqtt.Client()

mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message
mqtt_client.connect(BROKER, MQTT_PORT, keepalive=60)
mqtt_client.loop_forever()

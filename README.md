# End-to-End Edge-IoT Predictive Maintenance Pipeline (NASA C-MAPSS)

Real-time turbofan engine telemetry ingestion, stream processing, and Remaining Useful Life (RUL) prediction pipeline built with **Raspberry Pi 5**, **MQTT**, **Apache Spark Structured Streaming**, and **Spark MLlib**.

## Architecture

```text
+-------------------+       MQTT (JSON)       +--------------------+     TCP Socket     +-----------------------------+
|  Raspberry Pi 5   | ----------------------> |  MQTT-TCP Bridge   | -----------------> | Apache Spark Streaming      |
| (Edge Producer)   |   broker.hivemq.com     |  (paho-mqtt)       |   127.0.0.1:9999   | - 10s Watermark & Windowing |
+-------------------+                         +--------------------+                    | - GBTRegressor RUL Scoring  |
                                                                                        +--------------+--------------+
                                                                                                       |
                                                                                        +--------------v--------------+
                                                                                        | Dual-Sink Persistence       |
                                                                                        | - Apache Parquet (Archive)  |
                                                                                        | - SQLite (Live Predictions  |
                                                                                        |   & RUL < 30 Alerts)        |
                                                                                        +-----------------------------+
```

## Key Technical Highlights

* **Edge Telemetry Simulation (`edge/edge_mqtt_publisher.py`):** Streams multi-engine turbofan sensor measurements (`s1`–`s21`) and operational settings from the NASA C-MAPSS `FD001` dataset on a Raspberry Pi 5 with ISO-8601 event timestamps.
* **Event-Time Stream Processing (`notebooks/01_streaming_etl.ipynb`):** Consumes live JSON streams via Structured Streaming, applies a **10-second watermark** to handle out-of-order network packets, and aggregates sensor metrics over **10-second sliding windows (5-second slide)**.
* **Predictive RUL Modeling (`notebooks/02_rul_model_training.ipynb`):** Trains a Spark MLlib `GBTRegressor` using piecewise linear RUL capping (`max_rul = 125`) across 100 turbofan units:
  * **Test RMSE:** `19.62 cycles`
  * **Test R2:** `0.7742`
* **Automated Maintenance Alerting:** Scores incoming micro-batches in real time, persists window aggregations to **Parquet** and **SQLite**, and triggers critical maintenance alerts in `engine_rul_alerts` whenever `min_predicted_rul < 30.0`.

## Live Output Sample

![Live RUL Predictions and Critical Alerts](assets/live_rul_alerts.png)

## Quick Start

1. **Train & Save the RUL Model:**
   Run `notebooks/02_rul_model_training.ipynb` on the NASA C-MAPSS `FD001` dataset to export the `PipelineModel` artifact.
2. **Start the Ingestion Bridge:**
   ```bash
   python3 cloud/mqtt_bridge.py
   ```
3. **Start Live Streaming Inference:**
   Execute `notebooks/01_streaming_etl.ipynb` to open the TCP socket stream and begin scoring micro-batches.
4. **Launch the Edge Publisher (Raspberry Pi 5):**
   ```bash
   python3 edge/edge_mqtt_publisher.py
   ```

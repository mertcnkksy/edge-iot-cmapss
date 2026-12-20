# End-to-End Edge-IoT Predictive Maintenance Pipeline (NASA C-MAPSS)

Real-time turbofan engine telemetry ingestion, stream processing, Remaining Useful Life (RUL) prediction, and interactive cockpit visualization pipeline built with **Raspberry Pi 5**, **MQTT**, **Apache Spark Structured Streaming**, **Spark MLlib**, and **Streamlit**.

## Architecture

```text
+-------------------+       MQTT (JSON)       +--------------------+     TCP Socket     +-----------------------------+
|  Raspberry Pi 5   | ----------------------> |  MQTT-TCP Bridge   | -----------------> | Apache Spark Streaming      |
| (Edge Producer)   |   broker.hivemq.com     |  (paho-mqtt)       |   127.0.0.1:9999   | - 10s Watermark & Windowing |
+-------------------+                         +--------------------+                    | - GBTRegressor RUL Scoring  |
                                                                                        +--------------+--------------+
                                                                                                       |
+-----------------------------------+        SQLite Query        +-------------------------------------v--------------+
| Interactive Telemetry Cockpit     | <------------------------- | Dual-Sink Persistence                              |
| (dashboard.py - Streamlit/Plotly) |                            | - Apache Parquet (Historical Archive)              |
| - Live RUL Gauge & XAI Insights   |                            | - SQLite (Live Predictions & RUL < 30 Alerts)      |
+-----------------------------------+                            +----------------------------------------------------+
```

## Key Technical Highlights

* **Edge Telemetry Simulation (`edge/edge_mqtt_publisher.py`):** Streams multi-engine turbofan sensor measurements (`s1`–`s21`) and operational settings from the NASA C-MAPSS `FD001` dataset on a Raspberry Pi 5 with ISO-8601 event timestamps.
* **Event-Time Stream Processing (`notebooks/01_streaming_etl.ipynb`):** Consumes live JSON streams via Structured Streaming, applies a **10-second watermark** to handle out-of-order network packets, and aggregates sensor metrics over **10-second sliding windows (5-second slide)**.
* **Predictive RUL Modeling (`notebooks/02_rul_model_training.ipynb`):** Trains a Spark MLlib `GBTRegressor` using piecewise linear RUL capping (`max_rul = 125`) across 100 turbofan units:
  * **Test RMSE:** `19.62 cycles`
  * **Test R2:** `0.7742`
* **Automated Maintenance Alerting:** Scores incoming micro-batches in real time, persists window aggregations to **Parquet** and **SQLite**, and triggers critical maintenance alerts in `engine_rul_alerts` whenever `min_predicted_rul < 30.0`.
* **Interactive Telemetry & RUL Cockpit (`dashboard.py`):** Real-time **Streamlit & Plotly** control center featuring single-engine RUL gauge diagnostics, multi-unit degradation curves, Explainable AI (XAI) feature importance analysis, fleet health distribution, and a standalone simulation player.

## Telemetry & Predictive Maintenance Cockpit

![Cockpit Overview](assets/cockpit-hero.png)

| Multi-Engine RUL & Sensor Curves | Explainable AI (XAI) Feature Importance |
| :---: | :---: |
| ![RUL and Temperature Curves](assets/cockpit-curves.png) | ![GBTRegressor Feature Importance](assets/xai-importance.png) |

| Fleet Health & Critical Alerts | Live Spark Micro-Batch Stream |
| :---: | :---: |
| ![Fleet Health and Alerts](assets/fleet-alerts.png) | ![Live Micro-Batch Stream](assets/stream-batches.png) |

## Quick Start

## Quick Start

### Option A: Standalone Dashboard Demo (No Hardware Required)
`dashboard.py` automatically falls back to an embedded NASA C-MAPSS `FD001` degradation dataset when `output/telemetry.db` is not present. Anyone cloning this repository can launch the cockpit locally in under a minute:

1. **Clone the repository and create a virtual environment:**
   ```bash
   git clone [https://github.com/mertcnkksy/edge-iot-cmapss.git](https://github.com/mertcnkksy/edge-iot-cmapss.git)
   cd edge-iot-cmapss
   python3 -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   ```
2. **Install dashboard dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
3. **Launch the Streamlit cockpit:**
   ```bash
   streamlit run dashboard.py
   ```
4. **Explore in your browser:**
   Open `http://localhost:8501` (opens automatically) and toggle **Canlı Simülasyon Oynatıcı** in the left sidebar to watch live engine cycles and RUL alerts stream in real time.

### Option B: Full End-to-End Edge-IoT Pipeline
1. **Train & Save the RUL Model:** Run `notebooks/02_rul_model_training.ipynb` on the NASA C-MAPSS `FD001` dataset to export the `PipelineModel` artifact.
2. **Start the Ingestion Bridge:** `python3 cloud/mqtt_bridge.py`
3. **Start Live Streaming Inference:** Execute `notebooks/01_streaming_etl.ipynb` to open the TCP socket stream and persist predictions to `output/telemetry.db`.
4. **Launch the Edge Publisher (Raspberry Pi 5):** `python3 edge/edge_mqtt_publisher.py`
5. **Open Live Telemetry Cockpit:** Run `streamlit run dashboard.py` to monitor real-time SQLite micro-batches.


---

## Proje Özeti ve Teknik Mimari (Türkçe)

### Projenin Amacı ve Endüstriyel Karşılığı
Endüstriyel tesislerde ve havacılık sistemlerinde kritik ekipmanların bakımında iki temel sorun bulunur: arıza gerçekleşene kadar beklemek (yüksek duruş maliyeti) veya parça henüz sağlamken sabit takvime göre değişim yapmak (yedek parça israfı). 

Bu proje, **Kestirimci Bakım (Predictive Maintenance)** yaklaşımıyla turbofan jet motorlarından gelen çok kanallı sensör verilerini uç cihazdan (Edge) başlayarak gerçek zamanlı işler; motorun arızalanmasına kaç çalışma döngüsü kaldığını (**RUL — Remaining Useful Life**) canlı olarak tahmin eder, kritik eşik (`RUL < 30` döngü) aşıldığında otomatik bakım alarmı üretir ve tüm akışı etkileşimli bir kokpit arayüzünde görselleştirir.

### Kullanılan Eğitim Veri Seti (NASA C-MAPSS `FD001`)
Model eğitimi ve canlı telemetri simülasyonu için NASA'nın ticari turbofan motor bozulma simülasyonundan elde edilen **C-MAPSS (Commercial Modular Aero-Propulsion System Simulation)** veri setinin `FD001` alt kümesi kullanılmıştır:

* **Veri Hacmi:** 100 farklı turbofan motoruna ait arızaya kadar geçen toplam **20.631** çalışma döngüsü (*run-to-failure*) kaydı.
* **Özellik Seti:** Motor kimliği (`unit_id`), döngü sayacı (`cycle`), 3 operasyonel uçuş ayarı (`setting_1`–`setting_3`) ve türbin çıkış sıcaklıkları, kompresör basınçları ile fan/çekirdek devir hızlarını kapsayan **21 fiziksel sensör** (`s1`–`s21`) ölçümü.
* **Hedef Değişken Mühendisliği:** Motorların ilk çalışma evrelerinde fiziksel aşınma henüz başlamadığı için RUL hedef değeri **125 döngü** ile sınırlandırılmıştır (*piecewise linear RUL capping*). Veri seti motor bazında %80 eğitim (80 motor) ve %20 test (20 motor) olarak bölünmüş; Spark MLlib `GBTRegressor` modeliyle hiç görülmemiş test motorlarında **19.62 döngü RMSE** ve **0.7742 $R^2$** başarımı elde edilmiştir.

### Donanım ve Sistem Altyapısı

| Katman | Donanım / Platform | Yazılım Yığını ve Teknik Özellikler | Sistemdeki Rolü |
| :--- | :--- | :--- | :--- |
| **Uç Katman (Edge Node)** | **Raspberry Pi 5** (ARM64, Ubuntu Linux) | Python 3, `paho-mqtt`, JSON serileştirme, ISO-8601 zaman damgaları | Sensör verilerini sahadan okuyup düşük bant genişliği tüketen **MQTT** protokolü üzerinden yayınlar. |
| **Veri Köprüsü (Ingestion)** | Linux Sunucu / Konteyner Ortamı | Python `socket` & `paho-mqtt` (`cloud/mqtt_bridge.py`) | MQTT broker'ından (`broker.hivemq.com`) gelen telemetri akışını yerel TCP soketine (`127.0.0.1:9999`) aktarır. |
| **İşleme ve ML Katmanı** | **JupyterLab & Apache Spark** (~30 GB RAM, OpenJDK, Python 3) | PySpark Structured Streaming, Spark MLlib (`GBTRegressor`), Pandas, PyArrow | **10 sn Watermark** ve **10 sn kayan pencereler (5 sn adım)** ile geç gelen paketleri yönetir, canlı RUL tahmini üretir. |
| **Depolama ve Alarm** | Çift Hedefli Kalıcılık (Dual-Sink) | **Apache Parquet** & **SQLite** (`telemetry.db`) | Ham pencere özetlerini Parquet olarak arşivler; anlık RUL tahminlerini ve `RUL < 30` kritik alarmlarını SQLite tablolarına yazar. |
| **Görselleştirme ve Kokpit** | Yerel Web Arayüzü (`dashboard.py`) | **Streamlit**, **Plotly**, Pandas, NumPy | Tek motor RUL kadranı, çoklu motor bozulma eğrileri, XAI özellik önem analizi, filo sağlık dağılımı ve canlı simülasyon oynatıcısı sunar. |

### Kurulum ve Streamlit Arayüzünü Çalıştırma

Projeyi bilgisayarınıza indirdikten sonra Raspberry Pi veya Spark kümesi kurulu olmasa dahi yerleşik simülasyon veri setiyle arayüzü doğrudan başlatabilirsiniz:

```bash
git clone [https://github.com/mertcnkksy/edge-iot-cmapss.git](https://github.com/mertcnkksy/edge-iot-cmapss.git)
cd edge-iot-cmapss
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run dashboard.py
```

Komut çalıştırıldığında tarayıcınızda **`http://localhost:8501`** adresi otomatik olarak açılır. Sol menüdeki **Canlı Simülasyon Oynatıcı** anahtarını aktif hale getirerek motor döngülerinin ve kritik RUL alarmlarının canlı akışını test edebilirsiniz.


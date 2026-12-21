# Raspberry Pi 5 ile kestirimci bakım · NASA C-MAPSS

**Bir motorun kaç çalışma döngüsü kaldığını Raspberry Pi 5 tahmin ediyor.** Ubuntu’daki Spark akışı bu tahminleri zaman pencerelerinde birleştiriyor. Streamlit paneli motorların kalan ömrünü, alarm geçmişini ve Pi’nin kaynak kullanımını birlikte gösteriyor.

[Paneli çalıştır](#calistir) · [Mimari](#mimari) · [Deney sonuçları](#deneyler) · [Testler](#testler) · [English](#english)

![V3 filo görünümü. Beş motorun kalan ömür eğrileri, 30 döngü eşiği ve son tahminler](assets/dashboard-v3/fleet.png)

**Ekrandaki oturum** · 1.000 kayıttan 5 motor izlendi. Dördünün son tahmini 30 döngünün altına indi. Spark, 52 kayan pencerenin 16’sında eşik altında en az bir tahmin buldu. Örtüşen pencereler aynı olayı içerebilir.

> Motor verileri NASA C-MAPSS FD001 simülasyonundan sırayla oynatılır. CPU, bellek, sıcaklık ve frekans ölçümleri fiziksel Raspberry Pi 5’ten gelir. Bu çalışma bir araştırma demosudur.

<a id="calistir"></a>
## Hangi demoyu çalıştırmalıyım?

| Amaç | Gerekenler | Başlatma |
|---|---|---|
| V3’te kayıtlı deneyleri incelemek | Ubuntu, Python ve daha önce oluşturulan SQLite dosyaları | [Kayıtlı oturum](#kayitli) |
| Pi üzerinde tahmin üretip V3’te izlemek | Raspberry Pi 5, Ubuntu, SSH, MQTT ve Docker Compose | [Canlı deney](#canli) |
| Pi olmadan örnek kokpiti denemek | Python | [Bağımsız simülasyon](#simulasyon) |

### Ubuntu kurulumu

Yeni bir kopya için aşağıdaki komutları kullanın. Proje zaten bilgisayarınızdaysa proje kökünden başlayın. Deneyde Ubuntu tarafında Python 3.14.4, Raspberry Pi tarafında Python 3.13.5 kullanıldı.

```bash
git clone https://github.com/mertcnkksy/edge-iot-cmapss.git
cd edge-iot-cmapss
python3 -m venv .venv
source .venv/bin/activate
python -I -m pip install -r requirements.txt
python -I -m pip check
```

<a id="kayitli"></a>
### V3 · Kayıtlı oturumu açma

Motor kayıtları `output/edge_telemetry.db`, donanım ölçümleri `output/edge_resources.db` dosyasındadır. Bu yerel veritabanları Git deposuna dahil edilmez. Yeni kurulumda önce bir canlı deney çalıştırın veya aşağıdaki bağımsız simülasyonu kullanın.

```bash
.venv/bin/python -E -s -m streamlit run dashboard_edge_v3.py \
  --server.address 127.0.0.1 --server.port 8503
```

[Motor izleme panelini açın](http://127.0.0.1:8503). **Yayın oturumu** menüsünden kaydı seçin. **Tüm motorlar** filo eğrilerini, **Kokpit** seçili motorun son tahminini gösterir. **Raspberry Pi 5 · Donanım** sekmesinde oturum ayrıca seçilir. İki sekmedeki son kayıtlar farklı deneylere ait olabilir.

Paneli bu komutla başlattıysanız canlı demoya geçmeden önce terminalde Ctrl+C ile kapatın.

<a id="canli"></a>
### V3 · Raspberry Pi 5 ile canlı deney

**1. Pi’yi hazırlayın.** Denetleyici SSH kullanarak Pi’deki `~/edge-iot-cmapss` dizininden yayıncıları çalıştırır. İki cihazda da V3 kodunu içeren aynı sürümü kullanın. Pi’de proje yoksa ev dizininde yukarıdaki git clone komutunu çalıştırın. Pi üzerinde aşağıdaki dosyalar bulunmalıdır.

| Yol | İşlev |
|---|---|
| `producer/` | RUL ve donanım yayıncıları |
| `edge_gbt_v1/` | GBT-V1 modeli, Python çıkarım kodu ve referans girdileri |
| `mqtt_settings.py` ve `.env` | Ortak MQTT yapılandırması |
| `data/raw/train_FD001.txt` | NASA C-MAPSS FD001 oynatma verisi |

[Veri kümesini NASA kataloğunda bulun](https://data.nasa.gov/dataset/cmapss-jet-engine-simulated-data). FD001 eğitim dosyasını yukarıdaki konuma yerleştirin. Pi’de SSH üzerinden çalıştırılan `python3` yorumlayıcısının [Pi bağımlılıklarını](requirements-edge.txt) görebildiğini ve modelin doğrulandığını kontrol edin.

```bash
cd ~/edge-iot-cmapss
test -s data/raw/train_FD001.txt
python3 -c 'import paho.mqtt.client as mqtt; print(mqtt.CallbackAPIVersion.VERSION2)'
(cd edge_gbt_v1 && sha256sum -c SHA256SUMS && python3 verify_model.py)
```

Pi’de Paho eksikse işletim sisteminizin paket yöneticisiyle uyumlu sürümü kurun veya denetleyicinin kullandığı Python ortamına `python3 -m pip install -r requirements-edge.txt` ile yükleyin. Ayrı bir sanal ortamın yalnızca etkileşimli terminalde etkin olması SSH komutunu değiştirmez.

**2. İki cihazı aynı MQTT konularına bağlayın.** Her cihazın proje kökünde, mevcut ayarları koruyarak örnek yapılandırmayı oluşturun.

```bash
test -f .env || cp .env.example .env
chmod 600 .env
```

| Değişken | Değer |
|---|---|
| `EDGE_PI` | Ubuntu’da Pi’nin SSH hedefi, örneğin `kullanici@raspberrypi.local` |
| `MQTT_BROKER` | İki cihazın erişebildiği aynı broker adresi |
| `MQTT_PORT` | Deneyde kullanılan TCP portu `1883` |
| `MQTT_TOPIC_PREFIX` | İki cihazda aynı, deneye özgü önek. Örnekteki `your-project-id` kısmını değiştirin. |

Ortam değişkenleri dosyadaki değerlerden önce gelir. SSH parolası kaydetmeyin. Ortak broker üzerinde yalnızca paylaşılabilir deney verileri kullanın. Bu demo bağlantısı TLS kullanmaz.

**3. Ubuntu’da deneyi başlatın.** Docker çalışır durumda olmalı. Pi’ye ilk SSH bağlantısını önceden kurun. `--check` bağımlılıkları ve Pi erişimini kontrol eder, MQTT yayını başlatmaz.

```bash
source .venv/bin/activate
docker compose -f docker-compose.edge.yml config --quiet
./demo.sh --check
./demo.sh --limit 300
```

[Canlı V3 paneli](http://127.0.0.1:8503) açıldığında **Son oturumu izle** seçeneğini ve otomatik yenilemeyi etkinleştirin. 5 Hz hedef hızında 300 kayıt yaklaşık bir dakika sürer. Yayın tamamlandığında yerel servisler açık kalır.

| Komut | İşlev |
|---|---|
| `./start.sh` | Yerel servisleri başlatır |
| `./status.sh` | Süreçleri, panel erişimini ve Spark bağlantı kaydını gösterir |
| `./demo.sh --limit 1000` | Beş motoru kapsayan daha uzun bir yayın başlatır |
| `./stop.sh` | Yönetilen servisleri durdurur ve kayıtları korur |

Ayrıntılar için [deney kılavuzuna](EDGE_DEMO.md) bakın.

<a id="simulasyon"></a>
### Bağımsız simülasyon · Pi ve Spark gerektirmez

```bash
.venv/bin/python -E -s -m streamlit run dashboard.py \
  --server.address 127.0.0.1 --server.port 8501
```

[Örnek kokpiti açın](http://127.0.0.1:8501). `telemetry.db` yoksa bu arayüz yerleşik örnek verileri açar. Sol menüden **Canlı Simülasyon Oynatıcı** seçilebilir. V3 ekran görüntüleri ve fiziksel Pi ölçümleri yukarıdaki 8503 portundaki uygulamaya aittir.

<a id="mimari"></a>
## Bir tahminin izlediği yol

```mermaid
flowchart TD
    A[FD001 kayıtları] --> B[Pi 5 üzerinde GBT-V1]
    B -->|RUL · 5 Hz| C[MQTT broker]
    D[Pi 5 donanım ölçümleri] -->|Kaynaklar · 1 Hz| C
    C -->|telemetry/v1| E[MQTT ve TCP köprüsü]
    E -->|127.0.0.1 port 9999| F[Spark Structured Streaming]
    F --> G[(Motor ve alarm kayıtları)]
    F --> H[Parquet]
    C -->|resources/v1| I[Donanım toplayıcısı]
    D -.->|SSH saat farkı| I
    I --> J[(Donanım kayıtları)]
    G --> K[Streamlit V3]
    J --> K
```

FD001 eğitim dosyasında 100 motora ait 20.631 döngü bulunur. Her satır motor kimliği, döngü, üç çalışma ayarı ve 21 sensör ölçümü içerir. [Python çıkarım kodu](edge_gbt_v1/edge_inference.py) modelin beklediği 14 girdiyi sıralar ve 60 ağacın ağırlıklı toplamından kalan faydalı ömrü (RUL) hesaplar.

[Motor yayıncısı](producer/edge_rul_publisher.py) tahmini MQTT QoS 1 ile gönderir. [Köprü](cloud/edge_mqtt_bridge.py) tahminleri [Spark akışına](cloud/edge_streaming.py) aktarır. Spark 10 saniyelik pencereleri 5 saniye arayla hesaplar. [Depolama katmanı](cloud/edge_storage.py) pencere sonuçlarını SQLite ve Parquet’e yazar.

**Alarm nasıl okunur?** Spark bir penceredeki en düşük tahmin 30 döngünün altına indiğinde alarm kaydeder. Paneldeki ayarlanabilir eşik ise motorun son tahminine uygulanır. Kaydırıcıyı değiştirmek geçmiş Spark alarmlarını değiştirmez.

![Motor 1’in 192. döngüdeki 4,3 döngülük RUL tahmini ve S4 sıcaklık eğrileri](assets/dashboard-v3/cockpit.png)

<details>
<summary>Alarm geçmişi, pencere kayıtları ve oturum kontrolü</summary>

![Dört motorun alarm pencerelerinden örnekler](assets/dashboard-v3/alerts.png)

![Spark pencere kayıtları ve CSV indirme seçeneği](assets/dashboard-v3/windows.png)

![Motor bazında pencere toplamları ve bağımsız FD001 testi](assets/dashboard-v3/model.png)

1.000 paketlik deneyde 2.000 pencere örneği gözlendi. Pencereler örtüştüğü için bu toplam tekil paket teslimatını kanıtlamaz. Broker onayları da yayıncının broker ile iletişimini ölçer.

</details>

### Donanım paneli

[Donanım toplayıcısı](edge_resource_collector.py) Pi’nin saatinden Ubuntu saatini çıkararak tahmini saat farkını hesaplar. Bu farkı ham süreye ekler. 90 kaydın tamamına düzeltme uygulandı. Ortalama 82,642 ms’den 74,475 ms’ye değişti. Bu fark saat düzeltmesinden kaynaklanır.

![Pi üzerindeki son donanım ölçümü ve 90 kaydın özeti](assets/dashboard-v3/hardware.png)

![Ham ve düzeltilmiş süreler, CPU, RAM, sıcaklık ve frekans](assets/dashboard-v3/metrics.png)

[Tüm V3 görselleri](DASHBOARD_V3.md)

<a id="deneyler"></a>
## Deney sonuçları

| Deney | Ölçüm | Sonuç |
|---|---|---|
| [100 motorun son gözlemi](reports/model/equivalence_report.json) | RMSE · MAE · R² | 19,8058 döngü · 14,1809 döngü · 0,7728 |
| [Spark ve Python karşılaştırması](reports/model/equivalence_results.csv) | 10⁻⁶ döngü toleransı | 100/100 eşleşme |
| [Pi’de 100.000 saf tahmin](reports/benchmarks/inference_benchmark.json) | Ortalama · P95 · P99 | 0,0658 · 0,0672 · 0,0684 ms |
| [300 paketlik yayıncı süreci](reports/benchmarks/process_benchmark.json) | Tepe RSS · toplam CPU kapasitesi | 24,312 MiB · %0,1147 |
| [10 dakikalık yayın](reports/benchmarks/stability_report.json) | Broker onayı · hız · en yüksek sıcaklık | 3.000/3.000 · 4,994 paket/sn · 50,15 °C |
| [Spark akışı](reports/experiments/end_to_end_1000_report.json) | Motor · pencere · alarm penceresi | 5 · 52 · 16 |
| [90 donanım paketi](reports/experiments/resource_experiment_90.csv) | Düzeltilmiş medyan · P95 | 57,378 · 159,726 ms |

Saf tahmin testi, veri iletimi olmadan saniyede yaklaşık **15.089 tahmin** ölçtü. Canlı yayıncı ise sensör kaydını hazırlayıp broker onayını bekler ve yayın hızını 5 Hz ile sınırlar.

### Tahmin hatası neden iki farklı değer alıyor?

[İlk Spark eğitim defteri](notebooks/02_rul_model_training.ipynb) eğitim için 1–80 numaralı motorları kullandı. 81–100 numaralı motorların tüm döngülerinde hedefi 125 ile sınırlayarak **19,62 RMSE** ve **0,7742 R²** raporladı. GBT-V1 değerlendirmesi 100 motorun son gözlemlerini ve üst sınır uygulanmamış gerçek RUL değerlerini kullandı. Sonuçları farklı test protokolleri olarak yorumlamak gerekir.

![100 motor için tahmin edilen ve gerçek kalan ömür](assets/experiments/02-rul.png)

<details>
<summary>Uygulama eşdeğerliği, bellek, sıcaklık, kaynak kullanımı ve gecikme grafikleri</summary>

JupyterHub karşılaştırmasında en büyük Spark–Python farkı 5,68 × 10⁻¹⁴ döngüydü. Bu test iki uygulamanın çıktılarının tutarlılığını ölçer.

![Spark ile Python arasındaki mutlak fark](assets/experiments/01-equivalence.png)

Kararlılık deneyinde 600 aktif örneğin tamamında yayıncı RSS değeri 24,828125 MiB ölçüldü. Bu gözlem yalnızca deney süresini ve örnekleme anlarını kapsar.

![Yayıncı sürecinin bellek ölçümleri](assets/experiments/03-memory.png)

![İşlemci sıcaklığının on dakika içindeki değişimi](assets/experiments/04-temperature.png)

Ayrı bir deneyde tüm cihaz için yayın öncesi 10, yayın sırasında 61, yayın sonrasında 19 ölçüm alındı. Bu değerler Pi’deki diğer süreçleri de içerir.

![Üç aşamada cihazın CPU, RAM ve sıcaklık ortalamaları](assets/experiments/05-resources.png)

![Pi üzerinde ölçüm başlangıcından Ubuntu üzerinde alıma kadar geçen süre](assets/experiments/06-latency.png)

</details>

[Deney yöntemleri](EXPERIMENTS.md) · [Altı grafik içeren PDF](reports/figures/edge-experiments.pdf) · [CSV ve JSON raporları](reports/README.md) · [Grafik üretim kodu](tools/plot_experiments.py)

<a id="testler"></a>
## Doğrulama

Proje kökünde MQTT bağlantısı veya Pi gerektirmeden birim testlerini ve referans tahminleri denetleyin.

```bash
python3 -I -m unittest discover -s tests -p 'test_*.py' -v
(cd edge_gbt_v1 && sha256sum -c SHA256SUMS && python3 -E -s verify_model.py)
```

Spark, SQLite ve Parquet entegrasyon testi için Docker kullanın. Test geçici bir veritabanında tekrarlı kayıtları, pencere güncellemelerini, alarm görünümünü ve veri bütünlüğünü denetler.

```bash
mkdir -p output
export HOST_UID="$(id -u)"
export HOST_GID="$(id -g)"
docker compose -f docker-compose.edge.yml build spark-streaming
docker compose -f docker-compose.edge.yml run --rm --no-deps -T spark-streaming \
  --master 'local[2]' --driver-memory 2g \
  --conf spark.ui.enabled=false --conf spark.sql.shuffle.partitions=4 \
  /app/cloud/test_edge_storage.py
```

[CI iş akışı](.github/workflows/edge-ci.yml) çevrimdışı kontrolleri ve Docker entegrasyon testini tanımlar. Fiziksel Pi deneyleri ayrı yürütülür. [Rapor üreticisi](build_reports.py) yerel ham arşivleri gerektirir. Depodaki özet CSV ve JSON dosyalarıyla grafikler [yeniden üretilebilir](EXPERIMENTS.md).

### Sorun giderme

| Belirti | Kontrol |
|---|---|
| V3 ekranında oturum yok | Proje kökündeki output dizinini kontrol edin. İlk deney için `./demo.sh --limit 300` çalıştırın. |
| Pi erişimi başarısız | Ubuntu’dan SSH bağlantısını, `EDGE_PI` değerini ve Pi’deki proje yolunu doğrulayın. |
| Yayın var, panel güncellenmiyor | İki cihazda broker, port ve konu önekini karşılaştırın. `./status.sh` çıktısını ve seçili oturumu kontrol edin. |
| Port kullanımda | Elle başlatılan Streamlit’i kendi terminalinde kapatın. Yönetilen servisler için `./stop.sh` kullanın. |

<a id="english"></a>
## English overview

A Raspberry Pi 5 replays NASA C-MAPSS FD001 records and estimates turbofan remaining useful life locally with a 60-tree gradient-boosted model. MQTT carries predictions at 5 Hz and device measurements at 1 Hz. Spark aggregates predictions into overlapping windows on Ubuntu. Streamlit V3 displays fleet trends, alerts and physical device metrics.

After [setup](#calistir), run `./demo.sh --check` and `./demo.sh --limit 300` for the [live dashboard](http://127.0.0.1:8503). To explore a separate simulation without hardware, run `streamlit run dashboard.py` and open [port 8501](http://127.0.0.1:8501). The [experiment report](reports/figures/edge-experiments.pdf) includes prediction errors, device stability and timing distributions.

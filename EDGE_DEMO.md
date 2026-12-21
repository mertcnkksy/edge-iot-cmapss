# Edge IoT sunum komutları

Dosyaları Ubuntu'da docker-compose.edge.yml ile aynı dizine yerleştir. Proje sanal ortamında paho-mqtt 2.1.0, Streamlit 1.68, pandas ve Plotly kullanıldı. SSH ile daha önce bağlandığın Pi'nin adresi değiştiyse ilgili terminalde örneğin `export EDGE_PI=your_username@raspberrypi.local` çalıştır.

- `./demo.sh --check` yerel bağımlılıkları, Compose yapılandırmasını, Docker erişimini ve Pi dosyalarını sınar. Servis başlatmaz, MQTT yayını yapmaz.
- `./demo.sh` yerel servisleri başlatır. Geçici SSH bağlantısı açar. Donanım verisini bekler, 300 telemetri paketi yayınlar ve iki SQLite kaydını denetler. Panel [8503](http://127.0.0.1:8503) adresindedir. Tarayıcıdan aç. Demo sırasında terminali açık tut. Önce kısa deneme için `./demo.sh --limit 50` kullanabilirsin.
- `./start.sh` yalnızca yerel köprü, Spark ve paneli başlatır. Öncesinde ayrıca çalıştırmak gerekmez.
- `./status.sh` çalışma durumunu gösterir. TCP satırı köprünün son bağlantı mesajına dayanır.
- `./stop.sh` yönetilen demoyu ve yerel servisleri kapatır. Pi'de ayrıca başlatılmış yayıncılara müdahale etmez.

Pi dosyaları ~/edge-iot-cmapss/producer altında olmalı. Parola SSH terminal istemine girilir. Betik parola kaydetmez. Geçici SSH bağlantısı demo sonunda kapatılır. Varsayılan Pi adresini paylaşmadan önce gözden geçir.

Aynı konulara yayın yapan diğer denemeleri önce sonlandır. Mevcut yayıncılar herkese açık HiveMQ konularını kullanıyor. Yalnızca deney verileriyle kullan. Broker onayı ve kayan pencere sayımı tekil teslim kanıtı sağlamaz. Donanım ve tahmin oturumları ayrıdır. Donanım toplayıcısı ilk geçerli oturuma bağlanır.

Demo sonunda yerel servisler açık kalır. Ctrl+C ile demo kesilirse ./status.sh ile kontrol et. Gerekirse ./stop.sh çalıştır. Hata durumunda output/control/ dosyalarına ve `docker logs --tail 60 edge-iot-spark` çıktısına bak. Kontrol günlükleri yeni başlatmada yenilenir. Deney veritabanları ve arşivler korunur.

## Cihaz yapılandırması

Örnek yapılandırmayı kopyalayın.

```bash
cp .env.example .env
chmod 600 .env
.env dosyasındaki EDGE_PI değerini kendi Raspberry Pi
kullanıcı adınız ve cihaz adresiniz ile güncelleyin.

Terminalde tanımlanan EDGE_PI değişkeni önceliklidir.
SSH parolalarını yapılandırma dosyasına kaydetmeyin.

## MQTT yapılandırması

Proje kökündeki .env dosyasında MQTT_BROKER, MQTT_PORT ve MQTT_TOPIC_PREFIX
kullanılır. Öncelik terminal değişkenlerindedir. Değerleri tırnaksız yazın.
Her kurulum için benzersiz bir önek seçin. Öneke /telemetry/v1, /resources/v1
ve eski sürüm için /telemetry eklenir. TCP 9999, Spark köprüsüne aittir.
Bu örnek kimlik doğrulamasız ve TLS olmadan çalışır. Yalnızca deney verileri
gönderin. Önek erişim kontrolü sağlamaz.

Demo, üç MQTT seçeneğini SSH üzerinden yayıncılara iletir. Pi üzerinde
bağımsız çalıştırma için aynı üç değeri Pi proje kökündeki .env dosyasına
yazın. SSH bilgilerini Pi'ye kopyalamayın. Ayar değişince ./stop.sh ardından
./demo.sh kullanın. Yeni kurulumda mqtt_settings.py kökte bulunmalıdır.

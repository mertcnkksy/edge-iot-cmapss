## Raspberry Pi 5 ile motor ömrü ve filo izleme

![Beş motorun kalan ömür eğrileri ve son tahminleri](assets/dashboard-v3/fleet.png)

NASA C-MAPSS FD001 kayıtlarının Raspberry Pi 5 üzerinde yeniden oynatıldığı 1.000 paketlik oturumda, beş motorun dördünün son tahmini 30 döngünün altında kaldı. Grafik her pencerenin son döngüsünü gösterir.

### Motor 1 ve sensörleri

![Motor 1 için kalan ömür kadranı ve beş motorun S4 ölçümleri](assets/dashboard-v3/cockpit.png)

Motor 1 için 192. döngüde tahmin edilen kalan ömür 4,3 döngüydü. Sağdaki grafik, beş motorun türbin çıkış sıcaklıklarını karşılaştırır.

<details>
<summary>Spark alarm geçmişi ve pencere kayıtları</summary>

Spark, 52 kayan pencerenin 16’sında 30 döngünün altında bir tahmin kaydetti. Pencereler örtüştüğü için aynı olay birden fazla alarm penceresinde görünebilir.

![Spark alarm geçmişinden örnek satırlar](assets/dashboard-v3/alerts.png)

![Pencere kayıtlarından örnek satırlar ve CSV indirme seçeneği](assets/dashboard-v3/windows.png)

</details>

<details>
<summary>Oturum kontrolü ve bağımsız FD001 testi</summary>

1.000 paketlik oturum için beklenen ve gözlenen pencere örneği sayısı 2.000’di. Modelin doğruluğu ayrı bir değerlendirmede 100 motorun son gözlemiyle ölçüldü. RMSE 19,8058 döngü, MAE 14,1809 döngü ve R² 0,7728 bulundu.

![Motor bazında pencere toplamları ve GBT-V1 test sonuçları](assets/dashboard-v3/model.png)

</details>

### Raspberry Pi 5 donanım ölçümleri

Ayrı bir deneyde 90 donanım kaydının tamamına saat farkı düzeltmesi uygulandı. Pi’de ölçüm başlangıcından Ubuntu’da alıma kadar geçen ortalama süre ham veride 82,642 ms, düzeltme sonrasında 74,475 ms olarak hesaplandı.

![Son cihaz ölçümü ve 90 paketlik oturumun özeti](assets/dashboard-v3/hardware.png)

![Ham ve düzeltilmiş süreler, CPU ve RAM kullanımı, sıcaklık ve işlemci frekansı](assets/dashboard-v3/metrics.png)

[Deney sonuçlarını ve ölçüm yöntemlerini inceleyin](reports/README.md)

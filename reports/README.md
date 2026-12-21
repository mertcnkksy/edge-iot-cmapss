# Edge IoT deney sonuçları

NASA C-MAPSS FD001 kayıtları Raspberry Pi 5 üzerinde sırayla oynatıldı. Aşağıdaki deneyler ayrı oturumlarda yapıldı.

## Tahmin doğruluğu

100 motor için Python tahminlerini CSV'deki gerçek kalan ömürlerle karşılaştırdık. RMSE 19.8058 döngü, MAE 14.1809 döngü ve R² 0.7728 çıktı. Spark ve Python tahminlerinin 100'ü de 1e-06 döngü toleransı içinde eşleşti. Bu eşleşme iki uygulamanın aynı sonuçları ürettiğini gösterir.

[Motor bazlı karşılaştırma](model/equivalence_results.csv) · [Eşdeğerlik özeti](model/equivalence_report.json)

## Raspberry Pi 5 performansı

| Deney | Bulgular |
|---|---|
| [Saf tahmin](benchmarks/inference_benchmark.json) | 100.000 tahmin, 15089.0 tahmin/sn, P95 0.067203 ms |
| [Yayıncı süreci](benchmarks/process_benchmark.json) | 300 broker onayı, 4.998 paket/sn, tepe RSS 24.312 MiB, toplam CPU kapasitesinin %0.1147 kadarı |
| [Kararlılık](benchmarks/stability_report.json) | 3.000 broker onayı, 600.689 sn, 4.994 paket/sn, en yüksek sıcaklık 50.15 °C |

Saf tahmin deneyinde son RAM ölçümü (17.84375 MB) raporlanan tepe değerinden (17.81250 MB) yüksek. Ölçüm yöntemi doğrulanana kadar bu deneyin bellek alanları özet JSON'a alınmadı.

[600 aktif ölçüm](benchmarks/stability_samples.csv) için ilk 30 saniyeden sonraki 60 saniye ile son 60 saniyenin RSS medyanları arasındaki fark 0.0 MiB. Sıcaklık medyanı farkı 0.55 °C. İlerleme sayacı son gözlenen günlük satırına dayanır. Son broker onayı toplamı ayrı kaydedilir.

## Akış ve donanım

[1.000 paketlik deneyde](experiments/end_to_end_1000_report.json) 5 motor için 52 pencere ve 16 kritik pencere kaydedildi. Spark her 5 saniyede bir 10 saniyelik pencere oluşturdu. 2.000 pencere örneği beklenen toplamla eşleşti. Bu sayı ve broker onayları tekil paketlerin alıcıda eksiksiz işlendiğini kanıtlamaz. MQTT süreleri bu deneyde saat düzeltmesi içermiyor.

[90 donanım kaydında](experiments/resource_experiment_90.csv) model öncesi, yayın sırası ve sonrası için sırasıyla 10, 61 ve 19 örnek var. [Aşama ortalamaları](experiments/resource_impact_analysis.csv) tüm cihazı kapsar. Düzeltilmiş süre, Pi'de ölçüm başlangıcı ile Ubuntu'da alım arasındaki ham süreye Pi ile Ubuntu arasındaki tahmini saat farkı eklenerek hesaplandı.

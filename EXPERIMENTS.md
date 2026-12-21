# Edge GBT-V1 deneyleri

## Tahmin hatası ve uygulamaların karşılaştırılması

100 motorun son gözlemlerinde Python tahminleri için RMSE **19,8058 döngü**, MAE **14,1809 döngü** ve R² **0,7728** bulundu. Gerçek kalan ömür değerlerinin 11’i 125 döngüyü aştı. Değerlendirmede bu değerler korundu.

![Gerçek RUL ve Python tahminleri](assets/experiments/02-rul.png)

JupyterHub’da Spark ve Python çıktıları aynı 100 örnekte karşılaştırıldı. En büyük mutlak fark 5,68 × 10⁻¹⁴ döngüydü. Tüm sonuçlar 10⁻⁶ döngülük tolerans içinde kaldı.

![Motor başına Spark ve Python tahmin farkı](assets/experiments/01-equivalence.png)

### Önceki sonuçlarla karşılaştırma

[İlk eğitim defteri](notebooks/02_rul_model_training.ipynb) train_FD001 içindeki 81–100 numaralı motorların tüm döngülerini kullanarak hedefi 125 ile sınırladı. Bu protokolde RMSE 19,62 ve R² 0,7742 olarak raporlandı. İki değerlendirmede kullanılan gözlemler ve hedef tanımları farklı olduğundan performans değişimi bu sayılardan çıkarılamaz.

Kontrol amacıyla, 100 motorluk CSV’deki tahminleri sabit tutup yalnızca gerçek RUL değerlerine 125 üst sınırı uygulayınca RMSE 18,9967 oldu. Bu hesap, önceki eğitim deneyini yeniden üretmez.

## Raspberry Pi 5 üzerinde 10 dakikalık yayın

3.000 paket için broker onayı alındı. 600 aktif örnekte yayıncı sürecinin RSS değeri 24,828125 MiB olarak kaydedildi. Bu gözlem yalnızca örnekleme anlarını ve deney süresini kapsar.

![Yayıncı sürecinin RSS ölçümleri](assets/experiments/03-memory.png)

İşlemci sıcaklığı en fazla 50,15 °C oldu. Başlangıç ve bitiş aralıklarının medyanları arasındaki fark 0,55 °C idi. 600 ölçümde donanım uyarı bayrağı görülmedi.

![İşlemci sıcaklığı](assets/experiments/04-temperature.png)

## 90 paketlik ayrı donanım deneyi

Yayın öncesine göre yayın sırasında ortalama cihaz RAM kullanımı 10,37 MiB, CPU kullanımı 0,0514 yüzde puan ve sıcaklık 0,20 °C daha yüksekti. Bu ölçümler cihazdaki diğer işlemleri de kapsar.

![Üç aşamada ortalama CPU, RAM ve sıcaklık](assets/experiments/05-resources.png)

Ölçüm başlangıcından Ubuntu’da alıma kadar geçen ham süreye SSH ile tahmin edilen Pi − Ubuntu saat farkı eklendi. Ortalama 82,642 ms’den 74,475 ms’ye değişti. Bu değişim saat düzeltmesinden kaynaklanır. Düzeltilmiş medyan 57,378 ms, doğrusal enterpolasyonla hesaplanan 95. yüzdelik 159,726 ms idi.

![Ham ve düzeltilmiş sürelerin birikimli dağılımı](assets/experiments/06-latency.png)

## Yeniden üretim

[Deney verileri](reports/README.md) proje kökündeki reports klasöründe olmalıdır. Python 3.11 veya üstüyle proje kökünden çalıştırın.

```bash
python3 -m venv output/plot-venv
output/plot-venv/bin/python -m pip install matplotlib==3.10.8
output/plot-venv/bin/python -I tools/plot_experiments.py
```

Betik her çalıştırmada output altında ayrı bir klasör oluşturur. Daha önce kaydedilmiş PNG dosyaları farklıysa bunları korur ve yeni arşivin yolunu bildirir.

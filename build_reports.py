"""Build public reports from the local Edge IoT experiment archives. Python 3.11+."""

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics as stats
import sys

MODEL = Path("edge_gbt_v1")
OUT = Path("output")
PHASES = ["ONCESI", "CALISIYOR", "SONRASI"]


def check(test, msg):
    if not test:
        raise ValueError(msg)


def close(a, b, label, tol=1e-7):
    check(
        math.isclose(a, b, rel_tol=1e-8, abs_tol=tol), f"{label} uyuşmuyor: {a} / {b}"
    )


def number(v):
    check(type(v) in (int, float, str), "Sayısal alan geçersiz")
    n = float(v)
    check(math.isfinite(n), "Sonlu olmayan sayı")
    return v if type(v) is int else n


def numeric(row, keys):
    return {k: number(row[k]) for k in keys.split()}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def csvtext(rows):
    f = io.StringIO()
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue()


def dump(v):
    return json.dumps(v, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def verify_model_files():
    names = set()
    for line in (MODEL / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.removeprefix("*").removeprefix("./")
        check(
            Path(name).name == name and name not in names, "Geçersiz SHA256SUMS girdisi"
        )
        check(
            hashlib.sha256((MODEL / name).read_bytes()).hexdigest() == digest,
            "Dosya değişmiş: " + name,
        )
        names.add(name)
    check(
        {
            "equivalence_report.json",
            "equivalence_results.csv",
            "rul_gbt_v1.json",
            "test_vectors.json",
            "edge_inference.py",
            "verify_model.py",
        }
        <= names,
        "Model manifesti eksik",
    )


def run(proc_dir, stab_dir):
    verify_model_files()
    files = {}
    src = read(MODEL / "equivalence_report.json")
    eq = numeric(
        src,
        "total_predictions passed failed tolerance max_absolute_difference mean_absolute_difference equivalence_rate inference_time_ms average_inference_ms",
    )
    check(src["environment"] == "JupyterHub", "Eşdeğerlik ortamını kontrol et")
    eq["environment"] = "JupyterHub"
    rows = []
    for r in table(MODEL / "equivalence_results.csv"):
        d = numeric(r, "unit_id cycle true_rul Spark Python difference abs_difference")
        d.update(unit_id=int(r["unit_id"]), cycle=int(r["cycle"]))
        close(d["abs_difference"], abs(d["Python"] - d["Spark"]), "Tahmin farkı", 1e-12)
        check(
            r["passed"].lower() == "true"
            and abs(d["Python"] - d["Spark"]) <= eq["tolerance"],
            "Eşdeğerlik testi geçmedi",
        )
        rows.append(dict(d, passed=True))
    check(
        len(rows)
        == len({r["unit_id"] for r in rows})
        == eq["passed"]
        == eq["total_predictions"]
        == 100
        and eq["failed"] == 0,
        "100 benzersiz motor bekleniyor",
    )
    close(
        max(r["abs_difference"] for r in rows),
        eq["max_absolute_difference"],
        "Maksimum fark",
        1e-15,
    )
    ys = [r["true_rul"] for r in rows]
    errors = [r["Python"] - r["true_rul"] for r in rows]
    sse = sum(e * e for e in errors)
    avg = stats.mean(ys)
    eq["python_metrics"] = {
        "rmse": math.sqrt(sse / len(rows)),
        "mae": stats.mean(map(abs, errors)),
        "r2": 1 - sse / sum((v - avg) ** 2 for v in ys),
    }
    files["model/equivalence_report.json"] = dump(eq)
    files["model/equivalence_results.csv"] = csvtext(rows)

    ref = read(MODEL / "benchmark_results.json")
    bench = numeric(
        ref,
        "cpu_cores iterations warmup model_load_ms total_seconds average_ms min_ms p50_ms p95_ms p99_ms max_ms predictions_per_second process_cpu_percent temperature_start_c temperature_end_c",
    )
    check(
        bench["iterations"] == 100000 and ref["architecture"] == "aarch64",
        "Saf tahmin deneyi farklı",
    )
    close(
        bench["iterations"] / bench["total_seconds"],
        bench["predictions_per_second"],
        "Tahmin hızı",
        0.01,
    )
    check(
        re.fullmatch(r"\d+\.\d+\.\d+", ref["python_version"]), "Python sürümü geçersiz"
    )
    bench.update(
        architecture="aarch64",
        python_version=ref["python_version"],
        memory_metrics_included=False,
    )
    files["benchmarks/inference_benchmark.json"] = dump(bench)

    raw = read(proc_dir / "report.json")
    proc = numeric(
        raw,
        "exit_code requested broker_acks publisher_duration_s packets_per_s average_inference_ms wall_s user_cpu_s system_cpu_s total_cpu_s logical_cpus cpu_percent_one_core cpu_percent_machine_capacity peak_rss_mib",
    )
    check(
        raw["status"] == "PASS"
        and proc["exit_code"] == 0
        and proc["requested"] == proc["broker_acks"] == 300,
        "Süreç testi eksik",
    )
    close(
        proc["user_cpu_s"] + proc["system_cpu_s"],
        proc["total_cpu_s"],
        "CPU süresi",
        2e-6,
    )
    files["benchmarks/process_benchmark.json"] = dump(dict(proc, status="PASS"))

    raw = read(stab_dir / "report.json")
    st = numeric(
        raw,
        "exit_code requested broker_acks publisher_duration_s packets_per_s average_inference_ms wall_s active_samples missing_rss missing_temp missing_flags peak_sampled_rss_mib max_temp_c nonzero_flag_samples",
    )
    check(
        raw["publication"] == "PASS"
        and st["exit_code"] == 0
        and st["broker_acks"] == st["requested"] == 3000,
        "Kararlılık yayını eksik",
    )
    samples = []
    for r in table(stab_dir / "samples.csv"):
        if int(r["last_progress"]) <= 0:
            continue
        item = numeric(r, "elapsed_s rss_mib temp_c")
        check(re.fullmatch(r"0x[0-9a-fA-F]+", r["flags"]), "Donanım kodu geçersiz")
        samples.append(
            dict(item, flags=r["flags"], last_progress=int(r["last_progress"]))
        )
    check(
        len(samples) == st["active_samples"] == 600
        and not any(st[k] for k in ["missing_rss", "missing_temp", "missing_flags"]),
        "600 tam aktif ölçüm bekleniyor",
    )
    check(
        sum(int(r["flags"], 16) != 0 for r in samples) == st["nonzero_flag_samples"],
        "Bayrak toplamı farklı",
    )
    close(max(r["rss_mib"] for r in samples), st["peak_sampled_rss_mib"], "RSS")
    close(max(r["temp_c"] for r in samples), st["max_temp_c"], "Sıcaklık")
    st["publication"] = "PASS"
    st["comparison"] = {}
    start, end = samples[0]["elapsed_s"], samples[-1]["elapsed_s"]
    for k in ("rss_mib", "temp_c"):
        a, b = [
            round(stats.median(r[k] for r in samples if lo <= r["elapsed_s"] < hi), 3)
            for lo, hi in [(start + 30, start + 90), (end - 60, end)]
        ]
        comparison = dict(early_median=a, late_median=b, delta=round(b - a, 3))
        for field, v in comparison.items():
            close(v, raw["comparison"][k][field], field)
        st["comparison"][k] = comparison
    st["progress_blocks"] = [
        numeric(r, "first last approx_hz") for r in raw["progress_blocks"]
    ]
    files["benchmarks/stability_report.json"] = dump(st)
    files["benchmarks/stability_samples.csv"] = csvtext(samples)

    raw = read(OUT / "end_to_end_1000_report.json")
    endtest = numeric(raw, "expected_packets expected_window_samples")
    summary = numeric(
        raw["summary"],
        "motor_sayisi pencere_sayisi pencere_ornekleri kritik_pencere minimum_rul maksimum_rul ortalama_ai_ms maksimum_ai_ms ortalama_mqtt_ms maksimum_mqtt_ms",
    )
    motors = [
        numeric(r, "unit_id son_dongu pencere ornek alarm min_rul")
        for r in raw["motors"]
    ]
    check(
        len(motors)
        == len({m["unit_id"] for m in motors})
        == summary["motor_sayisi"]
        == 5,
        "Motor sayısı farklı",
    )
    check(
        endtest["expected_packets"] == 1000
        and endtest["expected_window_samples"] == summary["pencere_ornekleri"] == 2000,
        "Pencere sayımı farklı",
    )
    for key, field in [
        ("pencere", "pencere_sayisi"),
        ("alarm", "kritik_pencere"),
        ("ornek", "pencere_ornekleri"),
    ]:
        check(
            sum(m[key] for m in motors) == summary[field],
            "Motor toplamı farklı: " + key,
        )
    check(
        all(m["ornek"] == 2 * m["son_dongu"] for m in motors), "Motor örnekleri farklı"
    )
    files["experiments/end_to_end_1000_report.json"] = dump(
        dict(endtest, summary=summary, motors=motors)
    )

    fields = "cpu_percent ram_used_mib temperature_c cpu_frequency_mhz corrected_ms"
    rows = []
    for i, r in enumerate(table(OUT / "resource_experiment_90.csv"), 1):
        check(
            int(r["sequence_id"]) == i and r["phase"] in PHASES,
            "Örnek sırası veya aşaması geçersiz",
        )
        d = numeric(
            r,
            fields + " ram_percent raw_ms offset_ms probe_rtt_max_ms calibration_age_s",
        )
        close(d["raw_ms"] + d["offset_ms"], d["corrected_ms"], "Saat düzeltmesi", 1e-5)
        rows.append(
            dict(
                sequence_id=i,
                phase=r["phase"],
                **d,
                throttle_flags=hex(int(r["throttle_flags"], 16)),
            )
        )
    check(len(rows) == 90, "90 paket bekleniyor")
    original = {r["phase"]: r for r in table(OUT / "resource_impact_analysis.csv")}
    phases = []
    for phase, n in zip(PHASES, [10, 61, 19]):
        group = [r for r in rows if r["phase"] == phase]
        check(len(group) == n, "Aşama sayısı farklı: " + phase)
        means = {k: stats.mean(r[k] for r in group) for k in fields.split()}
        for k, v in means.items():
            close(v, number(original[phase][k]), phase + " " + k)
        phases.append(dict(phase=phase, samples=n, **means))
    files["experiments/resource_experiment_90.csv"] = csvtext(rows)
    files["experiments/resource_impact_analysis.csv"] = csvtext(phases)
    metrics = eq["python_metrics"]
    files["README.md"] = f"""# Edge IoT deney sonuçları

NASA C-MAPSS FD001 kayıtları Raspberry Pi 5 üzerinde sırayla oynatıldı. Aşağıdaki deneyler ayrı oturumlarda yapıldı.

## Tahmin doğruluğu

100 motor için Python tahminlerini CSV'deki gerçek kalan ömürlerle karşılaştırdık. RMSE {metrics['rmse']:.4f} döngü, MAE {metrics['mae']:.4f} döngü ve R² {metrics['r2']:.4f} çıktı. Spark ve Python tahminlerinin 100'ü de {eq['tolerance']:g} döngü toleransı içinde eşleşti. Bu eşleşme iki uygulamanın aynı sonuçları ürettiğini gösterir.

[Motor bazlı karşılaştırma](model/equivalence_results.csv) · [Eşdeğerlik özeti](model/equivalence_report.json)

## Raspberry Pi 5 performansı

| Deney | Bulgular |
|---|---|
| [Saf tahmin](benchmarks/inference_benchmark.json) | 100.000 tahmin, {bench['predictions_per_second']:.1f} tahmin/sn, P95 {bench['p95_ms']:.6f} ms |
| [Yayıncı süreci](benchmarks/process_benchmark.json) | 300 broker onayı, {proc['packets_per_s']} paket/sn, tepe RSS {proc['peak_rss_mib']} MiB, toplam CPU kapasitesinin %{proc['cpu_percent_machine_capacity']} kadarı |
| [Kararlılık](benchmarks/stability_report.json) | 3.000 broker onayı, {st['publisher_duration_s']} sn, {st['packets_per_s']} paket/sn, en yüksek sıcaklık {st['max_temp_c']} °C |

Saf tahmin deneyinde son RAM ölçümü ({ref['ram_after_benchmark_mb']:.5f} MB) raporlanan tepe değerinden ({ref['peak_process_ram_mb']:.5f} MB) yüksek. Ölçüm yöntemi doğrulanana kadar bu deneyin bellek alanları özet JSON'a alınmadı.

[600 aktif ölçüm](benchmarks/stability_samples.csv) için ilk 30 saniyeden sonraki 60 saniye ile son 60 saniyenin RSS medyanları arasındaki fark {st['comparison']['rss_mib']['delta']} MiB. Sıcaklık medyanı farkı {st['comparison']['temp_c']['delta']} °C. İlerleme sayacı son gözlenen günlük satırına dayanır. Son broker onayı toplamı ayrı kaydedilir.

## Akış ve donanım

[1.000 paketlik deneyde](experiments/end_to_end_1000_report.json) 5 motor için {summary['pencere_sayisi']} pencere ve {summary['kritik_pencere']} kritik pencere kaydedildi. Spark her 5 saniyede bir 10 saniyelik pencere oluşturdu. 2.000 pencere örneği beklenen toplamla eşleşti. Bu sayı ve broker onayları tekil paketlerin alıcıda eksiksiz işlendiğini kanıtlamaz. MQTT süreleri bu deneyde saat düzeltmesi içermiyor.

[90 donanım kaydında](experiments/resource_experiment_90.csv) model öncesi, yayın sırası ve sonrası için sırasıyla 10, 61 ve 19 örnek var. [Aşama ortalamaları](experiments/resource_impact_analysis.csv) tüm cihazı kapsar. Düzeltilmiş süre, Pi'de ölçüm başlangıcı ile Ubuntu'da alım arasındaki ham süreye Pi ile Ubuntu arasındaki tahmini saat farkı eklenerek hesaplandı.
"""
    return files


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    p.add_argument(
        "--process", type=Path, default=OUT / "benchmarks/20261220T223620_800667Z"
    )
    p.add_argument(
        "--stability", type=Path, default=OUT / "stability/20261220T224314_750902Z"
    )
    args = p.parse_args()
    files = run(args.process, args.stability)
    targets = []
    for name, content in files.items():
        path = Path("reports") / name
        check(
            not path.is_symlink()
            and path.resolve().is_relative_to(Path.cwd() / "reports"),
            "Hedef yolu geçersiz",
        )
        check(
            not re.search(
                r"session_id|/home/|192\.168\.|@|payload|[0-9a-f]{32}", content, re.I
            ),
            "Beklenmeyen tanımlayıcı: " + name,
        )
        if path.exists():
            check(
                path.read_bytes() == content.encode(),
                "Mevcut dosya korundu, içeriği farklı: " + name,
            )
        else:
            targets.append((path, content))
    print(
        "Model 100/100 · Süreç 300/300 · Kararlılık 600 örnek · Donanım 90 örnek · Pencere 2000/2000"
    )
    if not args.write:
        print("Ön kontrol tamamlandı. Dosya yazılmadı.")
        return
    for path, content in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(content.encode())
    for name, content in files.items():
        path = Path("reports") / name
        check(path.read_bytes() == content.encode(), "Yazma hatası: " + name)
        print("OK", path)
    print(f"Doğrulanan {len(files)} dosya, yeni {len(targets)} dosya.")


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        IndexError,
        ArithmeticError,
    ) as exc:
        sys.exit(f"Kontrol durdu: {exc}")

"""Run from the repository root with Python 3.11+ and matplotlib."""
import csv
import json
import math
import statistics as stat
import tempfile
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.ticker import MaxNLocator, FuncFormatter

R = Path("reports")
DEST = Path("assets/experiments")
BLUE, GREEN, GOLD, TEXT, MUTED = "#1956A5", "#00796C", "#B44516", "#122945", "#49617A"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
    "axes.labelcolor": TEXT, "text.color": TEXT, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#B6C7D8", "axes.axisbelow": True, "legend.frameon": False,
    "axes.labelpad": 8, "pdf.fonttype": 42, "figure.facecolor": "white"})


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def rows(name, n):
    with (R / name).open(encoding="utf-8-sig", newline="") as f:
        data = list(csv.DictReader(f))
    require(len(data) == n, f"{name} için {n} satır bekleniyor")
    return data


def col(data, key):
    values = [float(r[key]) for r in data]
    require(all(map(math.isfinite, values)), key + " geçersiz")
    return values


def check(a, b, key, tol=1e-7):
    require(math.isclose(a, float(b), abs_tol=tol, rel_tol=1e-9), f"{key} farklı: {a} / {b}")


def fmt(v, n=2):
    return f"{v:.{n}f}".replace(".", ",")


def read(name):
    return json.loads((R / name).read_text(encoding="utf-8"))


def figure(num, title, detail, note, count=1):
    f, axes = plt.subplots(1, count, figsize=(12, 6.75), squeeze=False)
    f.subplots_adjust(left=.10, right=.955, bottom=.21, top=(.69 if count==3 else .745), wspace=.38)
    f.text(.055, .927, "EDGE IoT     /     NASA C-MAPSS FD001",
           color=GREEN, size=11, weight="bold")
    f.text(.955,.927,f"{'GBT-V1' if num <= 2 else 'RASPBERRY PI 5'}    ·    {num:02d} / 06",ha="right",color=MUTED,weight="bold")
    f.text(.055, .842, title, size=22, weight="bold")
    f.text(.055, .785, detail, size=12, color=MUTED)
    f.text(.055, .047, note, size=10, color=MUTED)
    for ax in axes[0]:
        ax.grid(axis="y", color="#DCE6EF", lw=.8)
        ax.yaxis.set_major_locator(MaxNLocator(6))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}".replace(".", ",")))
    return f, axes[0]


def main():
    eq = sorted(rows("model/equivalence_results.csv", 100), key=lambda r: int(r["unit_id"]))
    ids = col(eq, "unit_id")
    require(len(set(ids)) == 100, "Tekrarlanan motor")
    real, pred, spark, diff = [col(eq, k) for k in ("true_rul", "Python", "Spark", "abs_difference")]
    report = read("model/equivalence_report.json")
    for a, b, d in zip(pred, spark, diff):
        check(abs(a-b), d, "Spark/Python", 1e-16)
        require(0 <= d <= report["tolerance"] and abs(a-b) <= report["tolerance"], "Eşdeğerlik sınırı aşıldı")
    check(report["tolerance"],1e-6,"Tolerans",1e-16)
    check(max(diff), report["max_absolute_difference"], "Maksimum fark", 1e-16)
    errors = [a-b for a,b in zip(real,pred)]
    mse = stat.mean(x*x for x in errors)
    scores = dict(rmse=math.sqrt(mse), mae=stat.mean(map(abs,errors)), r2=1-mse/stat.pvariance(real))
    for key, val in scores.items():
        check(val, report["python_metrics"][key], key)
    stable = rows("benchmarks/stability_samples.csv", 600)
    sr = read("benchmarks/stability_report.json")
    t, rss, temp = [col(stable, k) for k in ("elapsed_s","rss_mib","temp_c")]
    require(all(a < b for a,b in zip(t,t[1:])), "Zaman sırası bozuk")
    check(max(rss), sr["peak_sampled_rss_mib"], "RSS")
    check(max(temp), sr["max_temp_c"], "Sıcaklık")
    data = rows("experiments/resource_experiment_90.csv",90)
    require(col(data,"sequence_id") == list(range(1,91)), "Paket sırası bozuk")
    raw, offset, corrected = [col(data,k) for k in ("raw_ms","offset_ms","corrected_ms")]
    for a,b,c in zip(raw,offset,corrected):
        check(a+b,c,"Saat düzeltmesi",1e-5)
    phases = ["ONCESI","CALISIYOR","SONRASI"]
    impact = {r["phase"]:r for r in rows("experiments/resource_impact_analysis.csv",3)}
    groups = [[r for r in data if r["phase"]==p] for p in phases]
    require(list(map(len,groups)) == [10,61,19], "Aşama sayıları farklı")
    fields = ["cpu_percent","ram_used_mib","temperature_c"]
    means = {}
    for key in fields:
        means[key] = [stat.mean(col(g,key)) for g in groups]
        for p,v in zip(phases,means[key]):
            check(v, impact[p][key], key)
    print("Girdi kontrolü geçti. Model 100 · Kararlılık 600 · Donanım 90")
    Path("output").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir="output",prefix="figures-"))
    pdfpath = folder/"edge-experiments.pdf"
    names = []

    with PdfPages(pdfpath) as pdf:
        def save(fig, name):
            file = folder/(name+".png")
            fig.savefig(file, dpi=180)
            pdf.savefig(fig)
            plt.close(fig)
            names.append(file)

        f,(ax,) = figure(1,"Spark ve Python tahminleri ne kadar yakın?",
            f"100/100 eşleşme  •  En büyük mutlak fark {fmt(max(diff)*1e14,3)} × 10⁻¹⁴ döngü  •  Tolerans 10⁻⁶ döngü",
            "Her nokta bir motoru gösterir. Bu karşılaştırma, iki uygulamanın aynı girdiler için ne kadar yakın sonuç verdiğini ölçer.")
        ax.scatter(ids,[x*1e14 for x in diff],s=32,color=BLUE)
        ax.set(xlabel="Motor numarası",ylabel="Mutlak fark (10⁻¹⁴ döngü)")
        ax.set_ylim(-.25,6.1)
        ax.set_yticks(range(7))
        save(f,"01-equivalence")

        f,(ax,) = figure(2,"Gerçek ve tahmin edilen kalan ömür",
            f"100 motor  •  RMSE {fmt(scores['rmse'],4)} döngü  •  MAE {fmt(scores['mae'],4)} döngü  •  R² {fmt(scores['r2'],4)}",
            "Kesikli çizgi tam eşleşmeyi gösterir. Üstündeki noktalar fazla, altındakiler eksik tahmindir.")
        lo,hi = min(0,min(real+pred))-3,max(real+pred)+5
        ax.plot([lo,hi],[lo,hi],"--",color=MUTED)
        ax.scatter(real,pred,s=39,color=GREEN,alpha=.76,edgecolor="white",lw=.5)
        ax.axvline(125,ls=":",lw=1.5,color=GOLD)
        ax.text(122,hi-6,f"125 döngünün üzerinde {sum(v>125 for v in real)} gerçek değer",ha="right",color=GOLD)
        ax.set(xlim=(lo,hi),ylim=(lo,hi),xlabel="Gerçek RUL (döngü)",ylabel="Python tahmini (döngü)")
        save(f,"02-rul")

        for i,key,series,title,unit,color,file in [
            (3,"rss_mib",rss,"Yayıncı sürecinin bellek kullanımı","MiB",BLUE,"03-memory"),
            (4,"temp_c",temp,"Raspberry Pi 5 işlemci sıcaklığı","°C",GOLD,"04-temperature")]:
            medians = [round(stat.median(y for x,y in zip(t,series) if a<=x<b),3)
                       for a,b in [(t[0]+30,t[0]+90),(t[-1]-60,t[-1])]]
            delta = round(medians[1]-medians[0],3)
            check(delta,sr["comparison"][key]["delta"],"Medyan farkı")
            f,(ax,) = figure(i,title,
                f"600 aktif ölçüm  •  En yüksek {fmt(max(series),3)} {unit}  •  Medyan değişimi {fmt(delta,3)} {unit}",
                "Gölgeli alanlar, ilk aktif ölçümden 30 saniye sonra başlayan 60 saniyeyi ve son 60 saniyeyi gösterir.")
            for a,b in [(t[0]+30,t[0]+90),(t[-1]-60,t[-1])]:
                ax.axvspan(a/60,b/60,color="#E5EFF6")
            ax.text(.5,.96,f"İlk medyan  {fmt(medians[0],3)} {unit}     /     Son medyan  {fmt(medians[1],3)} {unit}",transform=ax.transAxes,ha="center",va="top",color=color,weight="bold",bbox=dict(facecolor="white",edgecolor="none",alpha=.95))
            ax.plot([x/60 for x in t],series,color=color,lw=1.5)
            pad=max(.5,(max(series)-min(series))*.12)
            ax.set(xlabel="Geçen süre (dakika)",ylabel=("RSS" if i==3 else "Sıcaklık")+f" ({unit})",
                   ylim=(min(series)-pad,max(series)+pad*2),xlim=(0,max(t)/60))
            save(f,file)

        f,axes = figure(5,"Model yayını boyunca cihaz kaynakları",
            "Aşama ortalamaları  •  Yayın öncesi 10, yayın sırasında 61, yayın sonrası 19 ölçüm",
            "Ölçümler tüm cihaza aittir. Aşama farkları tek başına modelin neden olduğu ek yükü göstermez.",3)
        for ax,key,title in zip(axes,fields,["CPU (%)","RAM (MiB)","Sıcaklık (°C)"]):
            y = means[key]
            ax.set_title(title,weight="bold")
            ax.bar(range(3),y,color=[BLUE,GREEN,BLUE],width=.64)
            ax.set_ylim(0,max(y)*1.18)
            ax.set_xticks(range(3),["Önce","Yayında","Sonra"],fontsize=10)
            for j,v in enumerate(y):
                ax.text(j,v+.025*max(y),fmt(v,3 if key==fields[0] else 2),ha="center",size=10)
        save(f,"05-resources")

        f,(ax,) = figure(6,"Ölçümden alıma geçen sürelerin dağılımı",
            f"90 paket  •  Ham ortalama {fmt(stat.mean(raw),3)} ms  •  Düzeltilmiş ortalama {fmt(stat.mean(corrected),3)} ms",
            "Dikey eksen belirtilen sürede veya daha kısa sürede alınan paketlerin oranıdır. Saat farkı SSH ile tahmin edildi.")
        for y,label,color,style in [(raw,"Ham",BLUE,"-"),(corrected,"Saat farkı düzeltilmiş",GOLD,"--")]:
            ax.step([min(raw+corrected)-5]+sorted(y),[100*j/len(y) for j in range(len(y)+1)],
                    where="post",label=label,color=color,ls=style,lw=2)
        ax.set(xlabel="Süre (ms)",ylabel="Birikimli oran (%)",ylim=(0,104))
        ax.legend(loc="lower right")
        p95=stat.quantiles(corrected,n=100,method="inclusive")[94]
        ax.text(.48,.48,f"Düzeltilmiş süre\nMedyan   {fmt(stat.median(corrected),3)} ms\nP95          {fmt(p95,3)} ms", transform=ax.transAxes, color=TEXT, fontsize=13,linespacing=1.6)
        save(f,"06-latency")

    archive = folder/"experiment-figures.zip"
    with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
        for path in names+[pdfpath]:
            z.write(path,path.name)
    with zipfile.ZipFile(archive) as z:
        require(z.testzip() is None and len(z.namelist())==7,"ZIP hatası")
    DEST.mkdir(parents=True, exist_ok=True)
    for path in names:
        target = DEST/path.name
        require(not target.exists() or target.read_bytes()==path.read_bytes(),
                f"Mevcut dosya korundu: {target}. Yeni çıktı: {archive}")
    for path in names:
        target = DEST/path.name
        if not target.exists():
            with target.open("xb") as stream:
                stream.write(path.read_bytes())
        print("OK",target)
    print("PDF ve 6 PNG:",archive)


if __name__=="__main__":
    main()

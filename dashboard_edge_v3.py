"""FD001 izleme paneli. SQLite dosyasını yalnızca okur."""

import html
import math
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

DB = Path(__file__).resolve().parent / "output" / "edge_telemetry.db"
st.set_page_config(
    page_title="Motor izleme · Edge IoT",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(
    """
<style>
.stApp, [data-testid="stHeader"] {background:#090f19}
[data-testid="stHeader"]{height:2.65rem}
[data-testid="stSidebar"]{background:#101927;border-right:1px solid #253143}
.block-container{padding:3.2rem 2.8rem 3rem;max-width:1640px}
[data-testid="stSidebarUserContent"]{padding-top:2.2rem}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.75rem}
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stLayoutWrapper"]{border-color:#273548}
div[data-baseweb="select"]>div{background:#121e2d;border-color:#2b3a4f}
div[data-baseweb="tab-list"]{gap:22px}
button[data-baseweb="tab"] p{font-size:14px;font-weight:600}
button[data-baseweb="tab"][aria-selected="true"] p{color:#60dbca}
div[data-baseweb="tab-highlight"]{background:#60dbca}
.logo,.head,.line{display:flex;align-items:center;gap:12px}
.logo{font-size:19px;color:#e9f4ff;font-weight:750;margin-bottom:22px}
.head,.line{justify-content:space-between;flex-wrap:wrap}
.head{margin-bottom:4px}.head b{display:block;font-size:clamp(25px,2vw,34px);line-height:1.2;letter-spacing:-.9px}
.small,.flag{font:600 11px/1.6 monospace;letter-spacing:1.3px;text-transform:uppercase}
.small{color:#63dace}.flag{border:1px solid currentColor;padding:4px 11px;border-radius:22px;letter-spacing:.7px}
.muted,.foot{color:#a3b4c9;font-size:13px;line-height:1.45}
.cards{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}
.tile{background:linear-gradient(120deg,#142032,#101a29);border:1px solid #26364a;border-radius:12px;padding:14px 16px}
.value{font-size:clamp(22px,1.8vw,31px);font-weight:660;letter-spacing:-.8px;line-height:1.6;font-variant-numeric:tabular-nums}
.value small{font-size:14px;color:#abbad0;font-weight:500;letter-spacing:0}
.foot{font-size:12px}.sec{color:#f0f5fe;font-size:17px;font-weight:650}
.row{border-bottom:1px solid #263446;padding:11px 0 12px}
.track{height:5px;border-radius:6px;background:#273548;overflow:hidden;margin-top:8px}
.mono{font:600 13px monospace}.row strong{font-weight:600;font-size:14px}
@media(max-width:1150px){.cards{grid-template-columns:repeat(3,1fr)}.block-container{padding:3.3rem 1.3rem 2rem}}
@media(max-width:640px){.cards{grid-template-columns:repeat(2,1fr)}.tile{padding:10px}}
</style>""",
    unsafe_allow_html=True,
)


def markup(s):
    st.markdown(s, unsafe_allow_html=True)


def fmt(x, n=0):
    return f"{x:,.{n}f}".translate(str.maketrans(",.", ".,"))


def local_time(x):
    return (
        pd.to_datetime(x, utc=True)
        .tz_convert("Europe/Istanbul")
        .strftime("%d.%m.%Y %H:%M:%S")
    )


def cards(items):
    markup(
        '<div class="cards">'
        + "".join(
            f'<div class="tile"><div class="muted">{k}</div><div class="value" style="color:{color}">{v} <small>{unit}</small></div><div class="foot">{hint}</div></div>'
            for k, v, unit, hint, color in items
        )
        + "</div>"
    )


mint, red, amber, blue, white = "#53dfc4", "#ff8089", "#f5bf6b", "#7ab9ff", "#ecf4ff"
palette = [blue, mint, amber, "#b69bff", "#fa91c6", "#9fd076", "#fe926b"]
with st.sidebar:
    blades = "".join(
        f'<path d="M20 16 Q15 9 22 3 Q27 9 22 16Z" transform="rotate({i*30} 20 20)" fill="#57dfc7"/>'
        for i in range(12)
    )
    markup(
        f'<div class="logo"><svg width="40" height="40" viewBox="0 0 40 40"><circle cx="20" cy="20" r="19" stroke="#48767a" fill="#102a34"/>{blades}<circle cx="20" cy="20" r="3" fill="#bffff2"/></svg>Edge IoT</div>'
    )
    markup('<div class="small">İzleme ayarları</div>')
    auto = st.toggle("Otomatik yenile", value=True)
    interval = st.select_slider(
        "Yenileme aralığı (sn)", [2, 5, 10, 15, 30], value=5, disabled=not auto
    )
    threshold = st.slider("Panel eşiği (döngü)", 10, 60, 30, 5)
    st.caption(
        "Panel eşiği son tahminlere uygulanır. Spark, pencere minimumu 30 döngünün altına indiğinde alarm kaydeder."
    )
    st.button("Şimdi yenile", width="stretch")
    st.divider()
    markup(
        '<div class="small">Deney düzeneği</div><p>Raspberry Pi 5 · GBT-V1<br>MQTT → Spark → SQLite</p>'
    )
    st.caption(
        "Pi, NASA C-MAPSS FD001 kayıtlarını sırayla işler. Bu panel deney verilerini gösterir."
    )
    st.caption("Ekrandaki saatler Türkiye saatidir. CSV dosyaları UTC kullanır.")


def frame(data):
    names = {
        "unit_id": "Motor",
        "latest_cycle": "Son döngü",
        "latest_predicted_rul": "Son RUL",
        "min_predicted_rul": "En düşük RUL",
        "window_start": "Başlangıç (TR)",
        "sample_count": "Örnek",
        "avg_inference_ms": "Tahmin (ms)",
        "avg_mqtt_latency_ms": "MQTT (ms)",
        "is_critical": "Spark alarmı",
        "avg_s4_temp": "S4 (°R)",
        "avg_s9_rpm": "S9 (RPM)",
        "avg_predicted_rul": "Ort. RUL",
        "max_predicted_rul": "En yüksek RUL",
        "max_inference_ms": "En uzun tahmin (ms)",
        "max_mqtt_latency_ms": "En uzun MQTT (ms)",
        "batch_id": "Parti",
    }
    show = data[[k for k in names if k in data]].copy()
    show["window_start"] = show.window_start.map(local_time)
    show["is_critical"] = show.is_critical.map({1: "Evet", 0: "Hayır"})
    st.dataframe(show.rename(columns=names).round(4), hide_index=True, width="stretch")


def graph(data, field, label, units):
    fig = go.Figure()
    for uid, g in data.groupby("unit_id"):
        fig.add_trace(
            go.Scatter(
                x=g.latest_cycle,
                y=g[field],
                mode="lines+markers",
                name=f"Motor {uid}",
                line=dict(color=palette[units.index(uid) % len(palette)], width=2.4),
                marker=dict(size=6),
                hovertemplate="Döngü %{x} · %{y:.2f}<extra>%{fullData.name}</extra>",
            )
        )
    if field == "latest_predicted_rul":
        fig.add_hrect(
            y0=0, y1=threshold, line_width=0, fillcolor="rgba(255,105,119,.08)"
        )
        fig.add_hline(
            y=threshold,
            line_color=red,
            line_dash="dot",
            annotation_text=f"Eşik {threshold}",
            annotation_font_color=red,
        )
    fig.update_layout(
        height=360,
        margin=dict(l=82, r=26, t=48, b=62),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#acbed4"),
        legend=dict(orientation="h", y=1.03, yanchor="bottom"),
        separators=",.",
        xaxis=dict(
            title=dict(text="Motor döngüsü", standoff=12),
            automargin=True,
            gridcolor="#1b2a3b",
            zeroline=False,
        ),
        yaxis=dict(
            title=dict(text=label, standoff=12),
            automargin=True,
            gridcolor="#273549",
            zeroline=False,
        ),
    )
    st.plotly_chart(
        fig,
        width="stretch",
        theme=None,
        key=field,
        config={"displaylogo": False, "displayModeBar": False},
    )


@st.fragment(run_every=interval if auto else None)
def render():
    if not DB.is_file():
        st.warning(
            "Edge veritabanı bekleniyor. Paneli output klasörünün yanına yerleştir ve Spark yazıcısını kontrol et."
        )
        return
    try:
        with closing(
            sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=3)
        ) as conn:
            conn.execute("BEGIN")
            sessions = conn.execute(
                """SELECT session_id,MAX(updated_at) AS stamp FROM engine_rul_predictions
                WHERE edge_device='raspberry-pi-5' AND model_version='GBT-V1'
                GROUP BY session_id ORDER BY stamp DESC,session_id"""
            ).fetchall()
            if not sessions:
                st.info("İlk GBT-V1 penceresi bekleniyor.")
                return
            labels = {s: f"{local_time(t)} · {s[:10]}" for s, t in sessions}
            header = st.empty()
            c1, c2 = st.columns([1, 1.8])
            selection = c1.selectbox(
                "Yayın oturumu",
                ["Son oturumu izle", *labels],
                format_func=lambda s: labels.get(s, s),
                key="session_choice",
            )
            sid = selection if selection in labels else sessions[0][0]
            df = pd.read_sql_query(
                """SELECT * FROM engine_rul_predictions
                WHERE session_id=? AND edge_device='raspberry-pi-5' AND model_version='GBT-V1'
                ORDER BY window_start DESC,latest_cycle DESC""",
                conn,
                params=(sid,),
            )
    except (sqlite3.Error, pd.errors.DatabaseError, ValueError) as exc:
        st.error(f"SQLite verisi okunamadı · {exc}")
        return
    required = {
        "latest_predicted_rul",
        "unit_id",
        "window_start",
        "latest_cycle",
        "min_predicted_rul",
        "avg_s4_temp",
        "avg_s9_rpm",
        "sample_count",
        "avg_inference_ms",
        "avg_mqtt_latency_ms",
        "is_critical",
    }
    if not required.issubset(df) or df.empty or df.sample_count.sum() <= 0:
        st.error("Pencere verileri eksik. Edge depolama şemasını kontrol et.")
        return
    stamp = pd.to_datetime(df.updated_at, utc=True, format="mixed").max()
    fresh = 0 <= (pd.Timestamp.now(tz="UTC") - stamp).total_seconds() <= 20
    status = "SON 20 SN İÇİNDE YAZILDI" if fresh else "KAYITLI OTURUM"
    header.markdown(
        f'<div class="head"><div><div class="small">FD001 &nbsp; / &nbsp; Kestirimci bakım</div><b>Motor ömrü ve filo izleme</b></div><div style="text-align:right"><span class="flag" style="color:{mint if fresh else blue}">● {status}</span><div class="muted" style="margin-top:9px">Son kayıt {local_time(stamp)} · {html.escape(sid[:10])}</div></div></div>',
        unsafe_allow_html=True,
    )
    units = sorted(df.unit_id.unique().tolist())
    chosen = c2.multiselect(
        "Grafikler ve kayıtlar",
        units,
        format_func=lambda u: f"Motor {u}",
        placeholder="Tüm motorlar",
        key="selected_motors",
    )
    selected = [u for u in chosen if u in units] or units
    filtered = df[df.unit_id.isin(selected)]
    curves = df.sort_values(
        ["unit_id", "latest_cycle", "window_start"]
    ).drop_duplicates(["unit_id", "latest_cycle"], keep="last")
    current = curves.drop_duplicates("unit_id", keep="last").sort_values(
        "latest_predicted_rul"
    )
    focus = curves[curves.unit_id.isin(selected)]
    critical = int((current.latest_predicted_rul < threshold).sum())
    weights = df.sample_count
    avg = lambda key: (df[key] * weights).sum() / weights.sum()
    cards(
        [
            ("Oturumdaki motorlar", len(units), "", f"{len(df)} kayan pencere", white),
            (
                "En düşük son RUL",
                fmt(current.latest_predicted_rul.min(), 1),
                "döngü",
                f"Motor {int(current.iloc[0].unit_id)}",
                red if critical else mint,
            ),
            (
                "Eşik altındaki motorlar",
                critical,
                "",
                f"{int(df.is_critical.sum())} Spark alarm penceresi",
                red if critical else mint,
            ),
            (
                "Pi tahmin süresi",
                fmt(avg("avg_inference_ms"), 4),
                "ms",
                "Ağırlıklı ortalama",
                mint,
            ),
            (
                "MQTT gecikmesi (ham)",
                fmt(avg("avg_mqtt_latency_ms"), 2),
                "ms",
                "Ağırlıklı ortalama",
                blue,
            ),
        ]
    )
    overview, alarm, records, model = st.tabs(
        ["Filo ve kokpit", "Alarm geçmişi", "Pencere kayıtları", "Model ve doğrulama"]
    )
    with overview:
        left, right = st.columns([1.85, 1])
        with left:
            with st.container(border=True):
                markup('<div class="sec">Kalan ömür tahminleri</div>')
                graph(focus, "latest_predicted_rul", "RUL (döngü)", units)
                st.caption(
                    "Her nokta bir pencerenin son döngüsüdür. Örtüşen döngülerde daha geç başlayan pencere kullanılır."
                )
        with right:
            with st.container(border=True, height=469):
                markup(
                    '<div class="sec">Son tahminler</div><div class="foot">Tüm motorlar · düşük RUL önce</div>'
                )
                for r in current.itertuples():
                    v = r.latest_predicted_rul
                    col = (
                        red if v < threshold else amber if v < threshold + 25 else mint
                    )
                    state = (
                        "Kritik"
                        if v < threshold
                        else "İzle" if v < threshold + 25 else "Eşik üstü"
                    )
                    markup(
                        f'<div class="row"><div class="line"><strong>Motor {r.unit_id} <span class="foot">· {r.latest_cycle}. döngü</span></strong><span style="color:{col}" class="mono">{state} · {fmt(v,1)}</span></div><div class="track"><div style="width:{max(0,min(100,100*v/130))}%;height:5px;background:{col}"></div></div></div>'
                    )
        with st.container(border=True):
            a, b = st.columns([1, 1.85])
            with a:
                uid = st.selectbox(
                    "Kokpit",
                    selected,
                    format_func=lambda u: f"Motor {u}",
                    key="cockpit",
                )
                if uid not in selected:
                    uid = selected[0]
                r = current[current.unit_id.eq(uid)].iloc[0]
                v = float(r.latest_predicted_rul)
                gauge = go.Figure(
                    go.Indicator(
                        mode="gauge+number",
                        value=v,
                        number=dict(
                            suffix=" döngü",
                            valueformat=".1f",
                            font=dict(size=23, color=white),
                        ),
                        gauge=dict(
                            axis=dict(
                                range=[min(v, 0), max(130, v)],
                                tickfont=dict(color="#b4c6d8"),
                            ),
                            bar=dict(color=red if v < threshold else mint),
                            bgcolor="#293646",
                            borderwidth=0,
                            threshold=dict(
                                line=dict(color=red, width=3), value=threshold
                            ),
                        ),
                    )
                )
                gauge.update_layout(
                    height=165,
                    margin=dict(t=25, b=6, l=30, r=30),
                    paper_bgcolor="rgba(0,0,0,0)",
                    separators=",.",
                )
                st.plotly_chart(
                    gauge, theme=None, width="stretch", config={"displayModeBar": False}
                )
                st.caption(
                    f"Döngü {int(r.latest_cycle)} · Pencere minimumu {fmt(r.min_predicted_rul,2)}"
                )
                x, y = st.columns(2)
                x.metric("S4 · °R", fmt(r.avg_s4_temp, 1))
                y.metric("S9 · RPM", fmt(r.avg_s9_rpm, 1))
            with b:
                sensor = st.radio(
                    "Sensör",
                    ["S4 · Türbin çıkış sıcaklığı", "S9 · Çekirdek hızı"],
                    horizontal=True,
                    label_visibility="collapsed",
                )
                graph(
                    focus,
                    "avg_s4_temp" if sensor.startswith("S4") else "avg_s9_rpm",
                    "Sıcaklık (°R)" if sensor.startswith("S4") else "Hız (RPM)",
                    units,
                )
    with alarm:
        st.subheader("Spark alarm geçmişi")
        alerts = df[df.is_critical.eq(1)]
        st.caption(
            f"{len(alerts)} pencere · {alerts.unit_id.nunique()} motor · sabit 30 döngü sınırı. Örtüşen pencereler aynı olayı içerebilir."
        )
        if alerts.empty:
            st.info("Bu oturumda kayıtlı alarm yok.")
        else:
            frame(alerts)
        with st.expander(f"Panel eşiğiyle geçmişi incele · {threshold} döngü"):
            frame(df[df.min_predicted_rul < threshold])
    with records:
        st.subheader("Spark pencere kayıtları")
        st.caption(
            "CSV, seçilen motorların ham sütun adlarını ve UTC zamanlarını korur."
        )
        st.download_button(
            "CSV indir",
            filtered.to_csv(index=False).encode("utf-8-sig"),
            "edge_pencereler.csv",
            "text/csv",
        )
        frame(filtered)
        st.caption(
            "MQTT süresi iki cihazın saat farkından etkilenir. Süre ortalamaları pencere örnek sayılarıyla ağırlıklandırılır."
        )
    with model:
        st.subheader("Oturum kontrolü")
        counts = df.groupby("unit_id").agg(
            son=("latest_cycle", "max"),
            pencere=("unit_id", "size"),
            ornek=("sample_count", "sum"),
            alarm=("is_critical", "sum"),
            minimum=("min_predicted_rul", "min"),
        )
        counts["fark"] = counts.ornek - 2 * counts.son
        st.write(
            f"Örnek toplamı **{fmt(counts.ornek.sum())}** · Beklenen **{fmt(2*counts.son.sum())}** · Fark **{fmt(counts.fark.sum())}**"
        )
        st.caption(
            "Her motorun 1. döngüden başlayıp her döngüyü bir kez gönderdiği varsayılır. 10 saniyelik pencere 5 saniyede bir kayar. Sıfır fark tekil paket teslimini kanıtlamaz."
        )
        counts.index.name = "Motor"
        counts.columns = ["Son döngü", "Pencere", "Örnek", "Alarm", "Min. RUL", "Fark"]
        st.dataframe(counts.round(3), width="stretch")
        st.subheader("GBT-V1 · bağımsız FD001 testi")
        st.caption(
            "Sabit test sonuçları · 100 motorun son gözlemi · üst sınır uygulanmamış gerçek RUL"
        )
        for c, k, v in zip(
            st.columns(3), ["RMSE", "MAE", "R²"], ["19,8058", "14,1809", "0,7728"]
        ):
            c.metric(k, v)
        st.write(
            "60 karar ağacı · 14 sensör · 100/100 örnekte Spark ve Raspberry Pi tahminleri arasındaki mutlak fark 0,000001 döngünün altında."
        )
        st.caption(
            "Girdiler · s2, s3, s4, s7, s8, s9, s11, s12, s13, s14, s15, s17, s20, s21"
        )


RESOURCE_DB = DB.with_name("edge_resources.db")


def trend(data, series, unit, title):
    with st.container(border=True):
        markup(f'<div class="sec">{title}</div>')
        graph = go.Figure()
        for field, name, color in series:
            graph.add_trace(
                go.Scatter(
                    x=data.sequence_id,
                    y=data[field],
                    name=name,
                    mode="lines+markers",
                    line=dict(color=color, width=2),
                    marker=dict(size=5),
                    connectgaps=False,
                    hovertemplate="Paket %{x} · %{y:.2f} "
                    + unit
                    + "<extra>"
                    + name
                    + "</extra>",
                )
            )
        graph.update_layout(
            height=288,
            margin=dict(l=70, r=26, t=48, b=60),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#acbed4"),
            separators=",.",
            legend=dict(orientation="h", y=1.03, yanchor="bottom"),
            xaxis=dict(
                title="Paket sırası",
                automargin=True,
                gridcolor="#1b2a3b",
                tickformat="d",
                dtick=(
                    1 if data.sequence_id.max() - data.sequence_id.min() < 12 else None
                ),
            ),
            yaxis=dict(
                title=unit,
                automargin=True,
                gridcolor="#273549",
                zerolinecolor="#536479",
                rangemode="tozero" if unit == "%" else "normal",
            ),
        )
        st.plotly_chart(
            graph,
            theme=None,
            width="stretch",
            key="pi_" + series[0][0],
            config={"displayModeBar": False},
        )


def resource_panel():
    if not RESOURCE_DB.is_file():
        st.info(
            "Donanım verisi bekleniyor. Ubuntu’da edge_resource_collector.py çalıştığında output/edge_resources.db okunacak."
        )
        return
    with closing(
        sqlite3.connect(RESOURCE_DB.as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as con:
        con.execute("BEGIN")
        sessions = con.execute("""SELECT resource_session_id, MAX(rowid)
          FROM resource_samples WHERE edge_device='raspberry-pi-5'
          GROUP BY resource_session_id ORDER BY MAX(rowid) DESC""").fetchall()
        if not sessions:
            st.info("İlk donanım paketi bekleniyor.")
            return
        ids = [s[0] for s in sessions]
        head = st.empty()
        a, b = st.columns([2, 1])
        follow = "Son donanım oturumunu izle"
        choice = a.selectbox("Donanım oturumu", [follow] + ids, key="resource_session")
        sid = ids[0] if choice == follow else choice
        limit = b.selectbox(
            "Grafik ve tablo için son paketler",
            [30, 60, 300, 1000],
            index=1,
            key="resource_history",
        )
        total, last_seq, valid, raw_avg, corrected_avg, negative = con.execute(
            """
            SELECT count(*),max(sequence_id),count(corrected_ms),avg(raw_ms),
                   avg(corrected_ms),sum(CASE WHEN corrected_ms<0 THEN 1 ELSE 0 END)
            FROM resource_samples WHERE resource_session_id=?""",
            (sid,),
        ).fetchone()
        data = pd.read_sql_query(
            """SELECT sequence_id,received_at,measured_at,cpu_percent,
            ram_used_mib,ram_percent,temperature_c,cpu_frequency_mhz,throttle_flags,
            raw_ms,offset_ms,corrected_ms,probe_rtt_max_ms,calibration_age_s
            FROM resource_samples WHERE resource_session_id=? ORDER BY sequence_id DESC LIMIT ?""",
            con,
            params=(sid, limit),
        )
    data = data.sort_values("sequence_id").reset_index(drop=True)
    for key in ("corrected_ms", "offset_ms", "probe_rtt_max_ms", "calibration_age_s"):
        data[key] = pd.to_numeric(data[key], errors="coerce")
    row = data.iloc[-1]
    age = (
        pd.Timestamp.now(tz="UTC") - pd.to_datetime(row.received_at, utc=True)
    ).total_seconds()
    fresh = 0 <= age <= 6 and sid == ids[0]
    state = (
        "SON 6 SN İÇİNDE VERİ GELDİ"
        if fresh
        else ("SAATİ KONTROL ET" if age < 0 else "KAYITLI OTURUM")
    )
    head.markdown(
        f'<div class="head"><div><div class="small">CİHAZ TELEMETRİSİ &nbsp; / &nbsp; 1 Hz</div><b>Raspberry Pi 5</b></div><span class="flag" style="color:{mint if fresh else blue}">● {state}</span></div>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"Son paket #{last_seq} · Ubuntu alım zamanı {local_time(row.received_at)} · {sid} · Donanım ve motor oturumları bağımsızdır."
    )
    flags = int(row.throttle_flags, 16)
    cards(
        [
            ("CPU kullanımı", fmt(row.cpu_percent, 2), "%", "Tüm cihaz", blue),
            (
                "Kullanılan RAM",
                fmt(row.ram_used_mib, 1),
                "MiB",
                fmt(row.ram_percent, 2) + " %",
                mint,
            ),
            ("İşlemci sıcaklığı", fmt(row.temperature_c, 1), "°C", "Son ölçüm", amber),
            ("CPU frekansı", fmt(row.cpu_frequency_mhz), "MHz", "ARM", white),
            (
                "Throttling",
                "Etkin" if flags & 4 else "Yok",
                "",
                f"Durum kodu {flags:#x}",
                red if flags & 4 else (amber if flags else mint),
            ),
        ]
    )
    if flags:
        active = [
            name
            for i, name in enumerate(
                ["düşük voltaj", "frekans sınırı", "throttling", "sıcaklık sınırı"]
            )
            if flags & (1 << i)
        ]
        st.warning(
            "Etkin uyarılar · "
            + (", ".join(active) or "yok")
            + (" · Geçmiş uyarı kaydı var" if flags & 0xF0000 else "")
            + f" · Kod {flags:#x}"
        )
    st.subheader("Oturum özeti")

    def ms(value):
        return "—" if pd.isna(value) else fmt(value, 3) + " ms"

    cols = st.columns(4)
    cols[0].metric("Kayıtlı paket", fmt(total))
    cols[1].metric("Saat düzeltmesi olan", f"{valid} / {total}")
    cols[2].metric("Ham süre ortalaması", ms(raw_avg))
    cols[3].metric("Düzeltilmiş ortalama", ms(corrected_avg))
    st.caption(
        f"1–{last_seq} aralığında eksik {last_seq-total} · Negatif tahmin {negative} · Son saat farkı (Pi − Ubuntu) {ms(row.offset_ms)}"
    )
    if valid < total or negative or last_seq != total:
        st.warning(
            "Sıra boşluklarını ve saat ölçümlerini incele. Düzeltilmiş ortalama yalnızca saat farkı ölçülen paketleri içerir. Negatif değerler korunur."
        )
    st.caption(
        "Süre, Pi’de ölçümün başlamasından Ubuntu’da paketin alınmasına kadar geçen zamanı kapsar. Düzeltilmiş tahmin, ham süreye SSH ile ölçülen saat farkını ekler."
    )
    left, right = st.columns(2)
    with left:
        trend(
            data,
            [("raw_ms", "Ham", blue), ("corrected_ms", "Düzeltilmiş", mint)],
            "ms",
            "Ölçümden alıma geçen süre",
        )
        trend(
            data, [("temperature_c", "CPU sıcaklığı", amber)], "°C", "İşlemci sıcaklığı"
        )
    with right:
        trend(
            data,
            [("cpu_percent", "CPU", blue), ("ram_percent", "RAM", mint)],
            "%",
            "Sistem kullanımı",
        )
        trend(data, [("cpu_frequency_mhz", "ARM", blue)], "MHz", "İşlemci frekansı")
    with st.expander("Paket kayıtları ve CSV"):
        export = data.copy()
        export.insert(0, "resource_session_id", sid)
        st.download_button(
            f"{len(data)} paketi indir",
            export.to_csv(index=False).encode("utf-8-sig"),
            f"pi_{sid}.csv",
            "text/csv",
        )
        for key in ("received_at", "measured_at"):
            data[key] = data[key].map(local_time)
        st.dataframe(data.iloc[::-1].round(3), hide_index=True, width="stretch")


@st.fragment(run_every=interval if auto else None)
def hardware():
    try:
        resource_panel()
    except (
        sqlite3.Error,
        pd.errors.DatabaseError,
        ValueError,
        TypeError,
        KeyError,
    ) as error:
        st.error(
            f"Donanım kaydı okunamadı. edge_resources.db şemasını kontrol et. {error}"
        )


fleet_tab, pi_tab = st.tabs(["Motor izleme", "Raspberry Pi 5 · Donanım"])
with fleet_tab:
    render()
with pi_tab:
    hardware()

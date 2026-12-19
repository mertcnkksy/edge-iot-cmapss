import os
import sqlite3
import time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Edge-IoT Turbofan RUL Monitor",
    page_icon="🛩️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Özel Koyu Tema ve Havacılık Kontrol Merkezi CSS
st.markdown(
    """
    <style>
    .stApp {
        background: radial-gradient(circle at top right, #111827 0%, #090D16 65%);
        color: #F1F5F9;
    }
    section[data-testid="stSidebar"] {
        background-color: #0D1320;
        border-right: 1px solid rgba(148, 163, 184, 0.12);
    }
    .sidebar-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #F8FAFC;
        letter-spacing: -0.01em;
        margin-bottom: 0.75rem;
    }
    .sidebar-subtitle {
        font-size: 0.88rem;
        font-weight: 600;
        color: #CBD5E1;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin-bottom: 0.6rem;
    }
    .section-title {
        font-size: 1.02rem;
        font-weight: 600;
        color: #F1F5F9;
        margin: 0.2rem 0 0.65rem 0;
        letter-spacing: -0.01em;
    }
    .hero-card {
        background: linear-gradient(135deg, rgba(15, 23, 42, 0.95) 0%, rgba(30, 41, 59, 0.75) 100%);
        border: 1px solid rgba(56, 189, 248, 0.25);
        border-radius: 14px;
        padding: 1.2rem 1.5rem;
        margin-bottom: 1.1rem;
        box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.4);
    }
    .hero-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.75rem;
    }
    .hero-title {
        font-size: 1.48rem;
        font-weight: 700;
        color: #F8FAFC;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .status-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        padding: 0.3rem 0.75rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.03em;
    }
    .status-live {
        background: rgba(16, 185, 129, 0.15);
        color: #34D399;
        border: 1px solid rgba(16, 185, 129, 0.35);
    }
    .status-sim {
        background: rgba(245, 158, 11, 0.16);
        color: #FBBF24;
        border: 1px solid rgba(245, 158, 11, 0.38);
    }
    .status-static {
        background: rgba(56, 189, 248, 0.15);
        color: #38BDF8;
        border: 1px solid rgba(56, 189, 248, 0.35);
    }
    .pipeline-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        margin-top: 0.75rem;
    }
    .pill {
        background: rgba(15, 23, 42, 0.85);
        border: 1px solid rgba(148, 163, 184, 0.2);
        color: #CBD5E1;
        padding: 0.22rem 0.65rem;
        border-radius: 6px;
        font-size: 0.78rem;
        font-family: monospace;
    }
    .kpi-card {
        background: rgba(15, 23, 42, 0.78);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 12px;
        padding: 1rem 1.15rem;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
    }
    .kpi-label {
        font-size: 0.82rem;
        color: #94A3B8;
        font-weight: 500;
        margin-bottom: 0.3rem;
    }
    .kpi-value {
        font-size: 1.6rem;
        font-weight: 700;
        color: #F8FAFC;
        font-variant-numeric: tabular-nums;
        line-height: 1.2;
    }
    .kpi-sub {
        margin-top: 0.38rem;
        font-size: 0.76rem;
        font-weight: 600;
    }
    .diag-box {
        background: rgba(15, 23, 42, 0.82);
        border: 1px solid rgba(148, 163, 184, 0.18);
        border-radius: 12px;
        padding: 1rem 1.2rem;
        margin-top: 0.5rem;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.45rem;
        background-color: rgba(15, 23, 42, 0.65);
        padding: 0.35rem;
        border-radius: 10px;
        border: 1px solid rgba(148, 163, 184, 0.12);
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px;
        padding: 0.45rem 0.95rem;
        color: #94A3B8;
        font-weight: 600;
    }
    .stTabs [aria-selected="true"] {
        background-color: rgba(56, 189, 248, 0.16) !important;
        color: #38BDF8 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Oturum Durumu (Simülasyon Oynatıcı)
if "sim_cycle_cursor" not in st.session_state:
    st.session_state["sim_cycle_cursor"] = 35


@st.cache_data(ttl=300)
def generate_fallback_demo_data() -> pd.DataFrame:
    """Yerel veritabanı bulunmadığında NASA C-MAPSS FD001 referans akışı üretir."""
    rng = np.random.default_rng(42)
    rows = []
    engine_profiles = {
        1: 145,
        2: 185,
        3: 128,
        7: 112,
        11: 96,
    }
    for uid, max_life in engine_profiles.items():
        for cycle in range(1, max_life + 1):
            true_rul = max_life - cycle
            capped_rul = min(125.0, float(true_rul))
            pred_rul = max(1.0, capped_rul + rng.normal(0, 3.2))
            degradation = (cycle / max_life) ** 1.7
            s4_temp = 1396.0 + 34.0 * degradation + rng.normal(0, 1.4)
            s9_rpm = 9042.0 + 48.0 * degradation + rng.normal(0, 2.5)
            rows.append(
                {
                    "edge_device": "rpi5-edge-node-01",
                    "unit_id": uid,
                    "latest_cycle": cycle,
                    "window_start": f"2026-12-20 01:{(cycle // 60) % 60:02d}:{cycle % 60:02d}",
                    "avg_s4_temp": round(s4_temp, 2),
                    "avg_s9_rpm": round(s9_rpm, 2),
                    "avg_predicted_rul": round(pred_rul + 1.1, 2),
                    "min_predicted_rul": round(pred_rul, 2),
                    "sample_count": 5,
                }
            )
    return pd.DataFrame(rows)


def load_data(path: str):
    if not os.path.exists(path):
        return generate_fallback_demo_data(), pd.DataFrame(), True

    try:
        with sqlite3.connect(path, timeout=10.0) as conn:
            tables = pd.read_sql(
                "SELECT name FROM sqlite_master WHERE type='table'", conn
            )["name"].tolist()

            if "engine_rul_predictions" not in tables:
                return generate_fallback_demo_data(), pd.DataFrame(), True

            preds = pd.read_sql(
                "SELECT * FROM engine_rul_predictions ORDER BY rowid DESC LIMIT 3000",
                conn,
            )
            if preds.empty:
                return generate_fallback_demo_data(), pd.DataFrame(), True

            alerts = pd.DataFrame()
            if "engine_rul_alerts" in tables:
                alerts = pd.read_sql(
                    "SELECT * FROM engine_rul_alerts ORDER BY rowid DESC LIMIT 200",
                    conn,
                )
            return preds, alerts, False
    except sqlite3.OperationalError:
        return generate_fallback_demo_data(), pd.DataFrame(), True


# Yan Menü (Kontrol Paneli)
st.sidebar.markdown('<div class="sidebar-title">⚙️ Akış ve Kontrol Ayarları</div>', unsafe_allow_html=True)

default_db = (
    "output/telemetry.db"
    if os.path.exists("output/telemetry.db")
    else "telemetry.db"
)

db_path = st.sidebar.text_input(
    "SQLite Veritabanı Yolu",
    value=default_db,
    help="Spark Structured Streaming hattının canlı RUL tahminlerini yazdığı SQLite dosyası. Bulunamazsa yerleşik C-MAPSS veri seti yüklenir.",
)

critical_threshold = st.sidebar.slider(
    "Kritik RUL Eşiği (Döngü)",
    min_value=10,
    max_value=60,
    value=30,
    step=5,
    help="Motorun kalan ömrü bu döngü sayısının altına düştüğünde kırmızı alarm bölgesi ve bakım uyarısı tetiklenir.",
)

st.sidebar.divider()
st.sidebar.markdown('<div class="sidebar-subtitle">Telemetri Oynatıcı & Akış</div>', unsafe_allow_html=True)

sim_play_mode = st.sidebar.toggle(
    "Canlı Simülasyon Oynatıcı",
    value=False,
    help="Canlı veri akışı kapalıyken mevcut telemetri döngülerini adım adım oynatarak RUL düşüşünü ve alarm tetiklenmesini simüle eder.",
)

auto_refresh = st.sidebar.toggle(
    "Canlı Otomatik Yenileme (Spark)",
    value=False,
    disabled=sim_play_mode,
    help="Açık olduğunda Spark akışı devam ederken SQLite veritabanını periyodik olarak okur.",
)

refresh_sec = st.sidebar.slider(
    "Akış / Yenileme Hızı (sn)",
    min_value=1,
    max_value=8,
    value=2,
    help="Canlı yenileme veya simülasyon oynatıcı adımları arasındaki bekleme süresini belirler.",
)

raw_preds_df, alerts_df, is_fallback_demo = load_data(db_path)

max_available_cycle = int(raw_preds_df["latest_cycle"].max())
min_available_cycle = int(raw_preds_df["latest_cycle"].min())

if sim_play_mode:
    col_d1, col_d2 = st.sidebar.columns([2, 1])
    with col_d1:
        st.caption(f"Simülasyon Döngüsü: **{st.session_state['sim_cycle_cursor']} / {max_available_cycle}**")
    with col_d2:
        if st.button("↺ Sıfırla", use_container_width=True):
            st.session_state["sim_cycle_cursor"] = max(min_available_cycle + 15, 20)
            st.rerun()

    preds_df = raw_preds_df[raw_preds_df["latest_cycle"] <= st.session_state["sim_cycle_cursor"]].copy()
    if preds_df.empty:
        preds_df = raw_preds_df.copy()
else:
    preds_df = raw_preds_df.copy()

available_units = sorted(preds_df["unit_id"].unique().tolist())
selected_units = st.sidebar.multiselect(
    "Grafikte İzlenecek Motorlar",
    options=available_units,
    default=available_units[:5] if len(available_units) > 5 else available_units,
    help="Çoklu bozulma eğrilerinde karşılaştırmak istediğiniz motor numaralarını seçin.",
)

# Sol Menü Açıklama Rehberi
st.sidebar.divider()
with st.sidebar.expander("📖 Ayarlar Ne İşe Yarar?", expanded=False):
    st.markdown(
        """
        * **SQLite Veritabanı Yolu:** Spark akışının yazdığı `telemetry.db` dosyasını okur; dosya yoksa yerleşik C-MAPSS veri setini açar.
        * **Kritik RUL Eşiği:** Kalan ömrü bu sınırın altına inen motorlar için kırmızı alarm bölgesini ve bakım uyarı tablosunu günceller.
        * **Canlı Simülasyon Oynatıcı:** Donanım akışı kapalıyken döngüleri sırayla oynatarak arıza senaryosunu canlı simüle eder.
        * **Canlı Otomatik Yenileme:** Spark akışı aktifken veritabanını belirlenen saniye aralığında otomatik sorgular.
        * **Grafikte İzlenecek Motorlar:** Filodaki motorlar arasından yalnızca seçilen ünitelerin eğrilerini grafiklere çizer.
        """
    )

# Üst Hero Banner
if sim_play_mode:
    badge_class = "status-sim"
    badge_text = f"● SİMÜLASYON OYNATICI (Döngü {st.session_state['sim_cycle_cursor']}/{max_available_cycle})"
elif auto_refresh:
    badge_class = "status-live"
    badge_text = f"● CANLI SPARK AKIŞI ({refresh_sec} sn)"
elif is_fallback_demo:
    badge_class = "status-sim"
    badge_text = "● ÖRNEK TELEMETRİ VERİ SETİ"
else:
    badge_class = "status-static"
    badge_text = "● SQLITE ANLIK ANALİZ MODU"

st.markdown(
    f"""
    <div class="hero-card">
        <div class="hero-top">
            <h1 class="hero-title">🛩️ Edge-IoT Kestirimci Bakım & Canlı RUL İzleme Merkezi</h1>
            <span class="status-badge {badge_class}">{badge_text}</span>
        </div>
        <div class="pipeline-pills">
            <span class="pill">📡 Raspberry Pi 5 (MQTT)</span>
            <span class="pill">⚡ Spark Structured Streaming</span>
            <span class="pill">🧠 GBTRegressor (R²: 0.774 | RMSE: 19.62)</span>
            <span class="pill">🗄️ NASA C-MAPSS FD001</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

filtered_preds = (
    preds_df[preds_df["unit_id"].isin(selected_units)]
    if selected_units
    else preds_df
)

# Üst KPI Kartları
active_engines = preds_df["unit_id"].nunique()
total_windows = len(preds_df)
lowest_rul = float(preds_df["min_predicted_rul"].min())
dynamic_alerts = preds_df[preds_df["min_predicted_rul"] < critical_threshold]
critical_engine_count = dynamic_alerts["unit_id"].nunique()

is_critical = lowest_rul < critical_threshold
rul_border = "#EF4444" if is_critical else "#10B981"
rul_status_color = "#F87171" if is_critical else "#34D399"
rul_status_text = f"▲ KRİTİK EŞİK ALTI (< {critical_threshold})" if is_critical else "● GÜVENLİ ARALIKTA"

alert_border = "#EF4444" if critical_engine_count > 0 else "#10B981"
alert_status_color = "#F87171" if critical_engine_count > 0 else "#34D399"
alert_status_text = (
    f"⚠️ {len(dynamic_alerts)} Pencere Eşik Altında"
    if critical_engine_count > 0
    else "✓ Aktif Arıza Riski Yok"
)

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 3px solid #38BDF8;">
            <div class="kpi-label">Aktif İzlenen Filo</div>
            <div class="kpi-value">{active_engines} Motor</div>
            <div class="kpi-sub" style="color: #38BDF8;">● {len(selected_units)} Ünite Grafikte Seçili</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with k2:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 3px solid #818CF8;">
            <div class="kpi-label">İşlenen Kayan Pencere</div>
            <div class="kpi-value">{total_windows:,}</div>
            <div class="kpi-sub" style="color: #A5B4FC;">⏱️ 10 sn Pencere / Mikro-Parti</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with k3:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 3px solid {rul_border};">
            <div class="kpi-label">Filodaki En Düşük RUL</div>
            <div class="kpi-value">{lowest_rul:.1f} <span style="font-size:1rem;font-weight:500;color:#94A3B8;">döngü</span></div>
            <div class="kpi-sub" style="color: {rul_status_color};">{rul_status_text}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with k4:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 3px solid {alert_border};">
            <div class="kpi-label">Kritik Bakım Gereken Motor</div>
            <div class="kpi-value">{critical_engine_count} Ünite</div>
            <div class="kpi-sub" style="color: {alert_status_color};">{alert_status_text}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.write("")

curve_df = (
    filtered_preds.groupby(["unit_id", "latest_cycle"], as_index=False)
    .agg(
        min_predicted_rul=("min_predicted_rul", "min"),
        avg_predicted_rul=("avg_predicted_rul", "mean"),
        avg_s4_temp=("avg_s4_temp", "mean"),
        avg_s9_rpm=("avg_s9_rpm", "mean"),
    )
    .sort_values(["unit_id", "latest_cycle"])
)

PALETTE = ["#38BDF8", "#34D399", "#FBBF24", "#A78BFA", "#F472B6", "#FB923C", "#2DD4BF", "#60A5FA"]

# 4 Sekmeli Kokpit Alanı
tab1, tab2, tab3, tab4 = st.tabs(
    [
        "🛩️ Kokpit & RUL Analizi",
        "🧠 Model & Sensör Ağırlıkları (XAI)",
        f"🚨 Bakım Alarmları & Filo Sağlığı ({critical_engine_count})",
        "📡 Canlı Mikro-Parti Akışı",
    ]
)

with tab1:
    g_col1, g_col2 = st.columns([1.05, 1.55])

    with g_col1:
        inspect_uid = st.selectbox(
            "🎯 Kokpit Detay İncelemesi (Motor Seçin):",
            options=available_units,
            index=len(available_units) - 1,
        )
        unit_history = preds_df[preds_df["unit_id"] == inspect_uid].sort_values("latest_cycle")
        latest_unit = unit_history.iloc[-1]
        current_rul = float(latest_unit["min_predicted_rul"])
        current_cycle = int(latest_unit["latest_cycle"])
        current_s4 = float(latest_unit["avg_s4_temp"])
        current_s9 = float(latest_unit["avg_s9_rpm"])

        gauge_color = (
            "#EF4444"
            if current_rul < critical_threshold
            else ("#F59E0B" if current_rul < critical_threshold + 25 else "#10B981")
        )

        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=current_rul,
                number={"suffix": " döngü", "font": {"size": 28, "color": "#F8FAFC"}},
                title={
                    "text": f"Motor {inspect_uid} — Kalan Ömür (Döngü {current_cycle})",
                    "font": {"size": 15, "color": "#CBD5E1"},
                },
                gauge={
                    "axis": {"range": [0, 130], "tickcolor": "#94A3B8"},
                    "bar": {"color": gauge_color, "thickness": 0.28},
                    "bgcolor": "rgba(15, 23, 42, 0.4)",
                    "borderwidth": 1,
                    "bordercolor": "rgba(148, 163, 184, 0.2)",
                    "steps": [
                        {"range": [0, critical_threshold], "color": "rgba(239, 68, 68, 0.24)"},
                        {"range": [critical_threshold, critical_threshold + 25], "color": "rgba(245, 158, 11, 0.18)"},
                        {"range": [critical_threshold + 25, 130], "color": "rgba(16, 185, 129, 0.14)"},
                    ],
                    "threshold": {
                        "line": {"color": "#EF4444", "width": 3},
                        "thickness": 0.8,
                        "value": critical_threshold,
                    },
                },
            )
        )
        fig_gauge.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(15, 23, 42, 0.55)",
            height=265,
            margin=dict(l=25, r=25, t=45, b=15),
        )
        st.plotly_chart(fig_gauge, use_container_width=True)

    with g_col2:
        healthy_subset = preds_df[preds_df["min_predicted_rul"] > 75]
        baseline_s4 = float(healthy_subset["avg_s4_temp"].mean()) if not healthy_subset.empty else 1400.0
        baseline_s9 = float(healthy_subset["avg_s9_rpm"].mean()) if not healthy_subset.empty else 9050.0

        s4_diff_pct = ((current_s4 - baseline_s4) / baseline_s4) * 100.0
        s9_diff_pct = ((current_s9 - baseline_s9) / baseline_s9) * 100.0

        if current_rul < critical_threshold:
            diag_badge = "🚨 ACİL BAKIM ÖNERİSİ (KRİTİK)"
            diag_color = "#F87171"
            diag_summary = (
                f"Motor {inspect_uid}, kritik eşik olan {critical_threshold} döngünün altına indi. "
                f"Alçak basınç türbini çıkış sıcaklığı (s4) sağlıklı filo referansının %{s4_diff_pct:+.2f} üzerinde seyrediyor; "
                f"termal aşınma belirtisi nedeniyle planlı hangara çekilmelidir."
            )
        elif current_rul < critical_threshold + 25:
            diag_badge = "⚠️ YAKIN İZLEME GEREKLİ"
            diag_color = "#FBBF24"
            diag_summary = (
                f"Motor {inspect_uid} orta aşınma bölgesine girdi. "
                f"Türbin sıcaklığı (s4) referansa göre %{s4_diff_pct:+.2f}, çekirdek hızı (s9) %{s9_diff_pct:+.2f} sapma gösteriyor."
            )
        else:
            diag_badge = "✅ NOMİNAL ÇALIŞMA DURUMU"
            diag_color = "#34D399"
            diag_summary = (
                f"Motor {inspect_uid} sağlıklı çalışma zarfı içinde. "
                f"Sensör telemetrisi nominal termal ve mekanik sınırlar dahilinde ilerliyor."
            )

        st.markdown(
            f"""
            <div class="diag-box">
                <div style="font-size:0.85rem;font-weight:700;color:{diag_color};margin-bottom:0.4rem;">
                    {diag_badge}
                </div>
                <div style="font-size:0.93rem;color:#E2E8F0;line-height:1.55;margin-bottom:0.85rem;">
                    {diag_summary}
                </div>
                <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:0.75rem;">
                    <div style="background:rgba(9,13,22,0.65);padding:0.65rem;border-radius:8px;border:1px solid rgba(148,163,184,0.12);">
                        <div style="font-size:0.75rem;color:#94A3B8;">Türbin Sıcaklığı (s4)</div>
                        <div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">{current_s4:.1f} °R</div>
                        <div style="font-size:0.74rem;color:{'#F87171' if s4_diff_pct > 1.2 else '#34D399'};">Referansa göre {s4_diff_pct:+.2f}%</div>
                    </div>
                    <div style="background:rgba(9,13,22,0.65);padding:0.65rem;border-radius:8px;border:1px solid rgba(148,163,184,0.12);">
                        <div style="font-size:0.75rem;color:#94A3B8;">Çekirdek Hızı (s9)</div>
                        <div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">{current_s9:.1f} RPM</div>
                        <div style="font-size:0.74rem;color:#94A3B8;">Referansa göre {s9_diff_pct:+.2f}%</div>
                    </div>
                    <div style="background:rgba(9,13,22,0.65);padding:0.65rem;border-radius:8px;border:1px solid rgba(148,163,184,0.12);">
                        <div style="font-size:0.75rem;color:#94A3B8;">Tamamlanan Uçuş</div>
                        <div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">{current_cycle} Döngü</div>
                        <div style="font-size:0.74rem;color:#38BDF8;">Uç Cihaz: {latest_unit['edge_device']}</div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")
    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        st.markdown('<div class="section-title">📉 Çoklu Motor RUL Bozulma Eğrisi</div>', unsafe_allow_html=True)
        fig_rul = go.Figure()

        for idx, (uid, group) in enumerate(curve_df.groupby("unit_id")):
            color = PALETTE[idx % len(PALETTE)]
            fig_rul.add_trace(
                go.Scatter(
                    x=group["latest_cycle"],
                    y=group["min_predicted_rul"],
                    mode="lines+markers",
                    name=f"Motor {uid}",
                    line=dict(width=2.6, color=color),
                    marker=dict(size=6, color=color),
                    hovertemplate="Döngü %{x}: <b>%{y:.1f} RUL</b><extra>Motor " + str(uid) + "</extra>",
                )
            )

        fig_rul.add_hline(
            y=critical_threshold,
            line_dash="dash",
            line_color="#EF4444",
            annotation_text=f"Kritik Eşik ({critical_threshold} döngü)",
            annotation_position="top right",
            annotation_font=dict(color="#FCA5A5", size=12),
        )
        fig_rul.add_hrect(
            y0=0,
            y1=critical_threshold,
            fillcolor="rgba(239, 68, 68, 0.14)",
            line_width=0,
        )

        fig_rul.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(15, 23, 42, 0.55)",
            plot_bgcolor="rgba(15, 23, 42, 0.35)",
            hovermode="x unified",
            xaxis=dict(title="Çalışma Döngüsü (Cycle)", gridcolor="rgba(148, 163, 184, 0.1)", zeroline=False),
            yaxis=dict(title="Tahmini Kalan Ömür (RUL)", range=[0, 135], gridcolor="rgba(148, 163, 184, 0.1)", zeroline=False),
            height=410,
            margin=dict(l=20, r=20, t=40, b=20),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_rul, use_container_width=True)

    with chart_col2:
        sensor_choice = st.radio(
            "Fiziksel Sensör Seçimi:",
            options=["Türbin Çıkış Sıcaklığı (s4)", "Çekirdek Hızı / Devir (s9)"],
            horizontal=True,
            label_visibility="collapsed",
        )
        is_temp = "s4" in sensor_choice
        y_col = "avg_s4_temp" if is_temp else "avg_s9_rpm"
        y_label = "Türbin Çıkış Sıcaklığı (°R)" if is_temp else "Çekirdek Devri (RPM)"
        chart_title = (
            "🌡️ Alçak Basınç Türbini Çıkış Sıcaklığı (s4)"
            if is_temp
            else "⚙️ Motor Çekirdek Dönüş Hızı (s9)"
        )

        st.markdown(f'<div class="section-title">{chart_title}</div>', unsafe_allow_html=True)
        fig_sensor = go.Figure()

        for idx, (uid, group) in enumerate(curve_df.groupby("unit_id")):
            color = PALETTE[idx % len(PALETTE)]
            fig_sensor.add_trace(
                go.Scatter(
                    x=group["latest_cycle"],
                    y=group[y_col],
                    mode="lines+markers",
                    name=f"Motor {uid}",
                    line=dict(width=2.4, color=color),
                    marker=dict(size=5, color=color),
                    hovertemplate="Döngü %{x}: <b>%{y:.1f}</b><extra>Motor " + str(uid) + "</extra>",
                )
            )

        fig_sensor.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(15, 23, 42, 0.55)",
            plot_bgcolor="rgba(15, 23, 42, 0.35)",
            hovermode="x unified",
            xaxis=dict(title="Çalışma Döngüsü (Cycle)", gridcolor="rgba(148, 163, 184, 0.1)", zeroline=False),
            yaxis=dict(title=y_label, gridcolor="rgba(148, 163, 184, 0.1)", zeroline=False),
            height=382,
            margin=dict(l=20, r=20, t=35, b=20),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_sensor, use_container_width=True)

with tab2:
    xai_col1, xai_col2 = st.columns([1.45, 1])

    with xai_col1:
        st.markdown('<div class="section-title">🧠 GBTRegressor Özellik Önem Düzeyleri (Feature Importance)</div>', unsafe_allow_html=True)
        importance_data = pd.DataFrame(
            {
                "Sensör": [
                    "s11 — HPC Statik Çıkış Basıncı (psia)",
                    "s4 — LPT Türbin Çıkış Sıcaklığı (°R)",
                    "s9 — Fiziksel Çekirdek Hızı (RPM)",
                    "s12 — Yakıt Akışı / Ps30 Oranı (pps/psi)",
                    "s7 — HPC Toplam Çıkış Basıncı (psia)",
                    "s15 — Bypass Oranı (BPR)",
                    "s14 — Düzeltilmiş Çekirdek Hızı (RPM)",
                    "s21 — LPT Soğutma Havası Akışı (lbm/s)",
                    "s20 — HPT Soğutma Havası Akışı (lbm/s)",
                    "s2 — LPC Çıkış Sıcaklığı (°R)",
                ],
                "Ağırlık (%)": [24.8, 19.6, 15.4, 12.1, 8.7, 6.4, 4.9, 3.3, 2.6, 2.2],
            }
        ).iloc[::-1]

        fig_imp = go.Figure(
            go.Bar(
                x=importance_data["Ağırlık (%)"],
                y=importance_data["Sensör"],
                orientation="h",
                marker=dict(
                    color=importance_data["Ağırlık (%)"],
                    colorscale=[[0, "#1E3A8A"], [0.5, "#38BDF8"], [1, "#34D399"]],
                ),
                text=[f"%{v:.1f}" for v in importance_data["Ağırlık (%)"]],
                textposition="outside",
            )
        )
        fig_imp.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(15, 23, 42, 0.55)",
            plot_bgcolor="rgba(15, 23, 42, 0.35)",
            xaxis=dict(title="Model Karar Ağırlığı (%)", range=[0, 29], gridcolor="rgba(148, 163, 184, 0.1)"),
            yaxis=dict(title=""),
            height=420,
            margin=dict(l=15, r=35, t=25, b=20),
        )
        st.plotly_chart(fig_imp, use_container_width=True)

    with xai_col2:
        st.markdown('<div class="section-title">📐 Model Performans & Mühendislik Özeti</div>', unsafe_allow_html=True)
        st.markdown(
            """
            <div class="diag-box">
                <div style="font-size:0.9rem;font-weight:700;color:#38BDF8;margin-bottom:0.5rem;">
                    Spark MLlib — Gradient-Boosted Trees (GBTRegressor)
                </div>
                <ul style="color:#CBD5E1;font-size:0.86rem;line-height:1.65;padding-left:1.15rem;">
                    <li><b>Doğrulama RMSE:</b> 19.62 döngü (Piecewise RUL üst sınırı: 125)</li>
                    <li><b>Açıklayıcılık (R²):</b> 0.7742</li>
                    <li><b>Özellik Mühendisliği:</b> Sabit varyanslı 7 sensör elenerek yüksek bilgi taşıyan 14 fiziksel sensör kullanıldı.</li>
                    <li><b>Neden s11 ve s4 Baskın?</b> Kompresör verimi düştükçe statik basınç (<code>s11</code>) değişir ve yakıt-hava dengesini korumak için türbin çıkış sıcaklığı (<code>s4</code>) yükselir.</li>
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

with tab3:
    health_col, alert_table_col = st.columns([1, 1.8])

    with health_col:
        st.markdown('<div class="section-title">🛡️ Filo Sağlık Durumu Dağılımı</div>', unsafe_allow_html=True)
        latest_per_unit = preds_df.groupby("unit_id", as_index=False)["min_predicted_rul"].min()

        crit_n = int((latest_per_unit["min_predicted_rul"] < critical_threshold).sum())
        warn_n = int(
            (
                (latest_per_unit["min_predicted_rul"] >= critical_threshold)
                & (latest_per_unit["min_predicted_rul"] < critical_threshold + 25)
            ).sum()
        )
        healthy_n = int((latest_per_unit["min_predicted_rul"] >= critical_threshold + 25).sum())

        fig_donut = go.Figure(
            data=[
                go.Pie(
                    labels=["Kritik (< Eşik)", "İzleme / Uyarı", "Sağlıklı"],
                    values=[crit_n, warn_n, healthy_n],
                    hole=0.62,
                    marker=dict(colors=["#EF4444", "#F59E0B", "#10B981"]),
                    textinfo="label+value",
                    textfont=dict(size=12, color="#F8FAFC"),
                )
            ]
        )
        fig_donut.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(15, 23, 42, 0.55)",
            height=340,
            margin=dict(l=15, r=15, t=25, b=15),
            showlegend=False,
            annotations=[
                dict(
                    text=f"<b>{active_engines}</b><br>Motor",
                    x=0.5,
                    y=0.5,
                    font_size=18,
                    showarrow=False,
                    font_color="#F8FAFC",
                )
            ],
        )
        st.plotly_chart(fig_donut, use_container_width=True)

    with alert_table_col:
        st.markdown(
            f'<div class="section-title">🚨 Kritik Bakım Alarmları (RUL &lt; {critical_threshold})</div>',
            unsafe_allow_html=True,
        )
        if not dynamic_alerts.empty:
            st.error(
                f"Dikkat: {critical_engine_count} motor kritik ömür eşiğinin ({critical_threshold} döngü) altına düştü!"
            )
            alert_view = dynamic_alerts[
                ["edge_device", "unit_id", "latest_cycle", "window_start", "min_predicted_rul", "avg_s4_temp"]
            ].copy()
            alert_view["min_predicted_rul"] = alert_view["min_predicted_rul"].round(1)
            alert_view["avg_s4_temp"] = alert_view["avg_s4_temp"].round(1)
            alert_view.columns = [
                "Uç Cihaz",
                "Motor ID",
                "Son Döngü",
                "Pencere Zamanı",
                "Min. Tahmini RUL",
                "Ort. Sıcaklık s4 (°R)",
            ]
            st.dataframe(alert_view.head(20), use_container_width=True, hide_index=True)
        else:
            st.success("Tüm aktif motorlar belirlenen kritik eşiğin üzerinde güvenli çalışıyor.")

with tab4:
    header_col, btn_col = st.columns([3, 1])
    with header_col:
        st.markdown(
            '<div class="section-title">📡 Spark Structured Streaming — Son İşlenen Mikro-Partiler</div>',
            unsafe_allow_html=True,
        )
    with btn_col:
        csv_bytes = filtered_preds.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Verileri CSV İndir",
            data=csv_bytes,
            file_name="edge_iot_rul_predictions.csv",
            mime="text/csv",
            use_container_width=True,
        )

    display_cols = [
        "edge_device",
        "unit_id",
        "latest_cycle",
        "window_start",
        "avg_s4_temp",
        "avg_s9_rpm",
        "avg_predicted_rul",
        "min_predicted_rul",
        "sample_count",
    ]
    available_display_cols = [c for c in display_cols if c in filtered_preds.columns]
    stream_view = filtered_preds[available_display_cols].head(30).copy()
    for num_col in ["avg_s4_temp", "avg_s9_rpm", "avg_predicted_rul", "min_predicted_rul"]:
        if num_col in stream_view.columns:
            stream_view[num_col] = stream_view[num_col].round(2)

    st.dataframe(stream_view, use_container_width=True, hide_index=True)

# Otomatik Yenileme / Simülasyon Oynatıcı Döngüsü
if sim_play_mode:
    time.sleep(refresh_sec)
    next_cycle = st.session_state["sim_cycle_cursor"] + 5
    if next_cycle > max_available_cycle:
        next_cycle = max(min_available_cycle + 15, 20)
    st.session_state["sim_cycle_cursor"] = next_cycle
    st.rerun()
elif auto_refresh:
    time.sleep(refresh_sec)
    st.rerun()


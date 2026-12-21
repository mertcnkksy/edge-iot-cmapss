import time
import subprocess
import zipfile
import socket

from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path.cwd()
URL = "http://127.0.0.1:8503"

OUTPUT = ROOT / "output" / (
    "v3-preview-" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

OUTPUT.mkdir(parents=True, exist_ok=True)

CSS = """
header[data-testid="stHeader"],
[data-testid="stToolbar"],
[data-testid="stStatusWidget"],
[data-testid="stElementToolbar"],
.modebar {
    visibility: hidden !important;
}

* {
    scrollbar-width: none !important;
}
"""


def capture(page, name):

    page.mouse.move(1, 1)
    page.wait_for_timeout(1500)

    path = OUTPUT / f"{name}.png"

    page.screenshot(
        path=str(path),
        animations="disabled",
        style=CSS
    )

    print("✓", path.name)


def select_tab(page, name):

    page.get_by_role(
        "tab",
        name=name,
        exact=True
    ).click(timeout=15000)

    page.wait_for_timeout(1500)


def top(page):

    page.evaluate("""
        () => {
            window.scrollTo(0, 0);
            document.querySelectorAll(
                'main, [data-testid="stMain"], .main'
            ).forEach(e => e.scrollTop = 0);
        }
    """)


def focus(page, text):

    try:
        element = page.get_by_text(
            text,
            exact=False
        ).filter(visible=True).first

        element.wait_for(timeout=5000)

        element.evaluate("""
            e => e.scrollIntoView({
                block: 'start',
                behavior: 'instant'
            })
        """)

    except Exception:

        print("Elle konumlandır:", text)
        input("Hazır olduğunda Enter'a bas: ")


with socket.socket() as sock:
    if sock.connect_ex(("127.0.0.1", 8503)) == 0:
        raise SystemExit("8503 portu kullanımda.")


print("=== DASHBOARD V3 SCREENSHOT TOOL ===")
print("Kayıt klasörü:", OUTPUT)

process = subprocess.Popen(
    [
        str(ROOT / ".venv/bin/python"),
        "-m",
        "streamlit",
        "run",
        "dashboard_edge_v3.py",
        "--server.port=8503",
        "--server.address=127.0.0.1",
        "--server.headless=true",
        "--theme.base=dark",
        "--browser.gatherUsageStats=false"
    ]
)

try:

    for _ in range(60):

        if process.poll() is not None:
            raise RuntimeError("Streamlit başlatılamadı.")

        with socket.socket() as sock:
            if sock.connect_ex(
                ("127.0.0.1", 8503)
            ) == 0:
                break

        time.sleep(0.5)

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=False
        )

        page = browser.new_page(
            viewport={
                "width": 1600,
                "height": 970
            },
            device_scale_factor=1.5,
            locale="tr-TR",
            timezone_id="Europe/Istanbul",
            color_scheme="dark"
        )

        page.goto(URL)

        page.get_by_role(
            "tab",
            name="Motor izleme",
            exact=True
        ).wait_for(timeout=45000)

        print()
        print("=== DASHBOARD HAZIR ===")
        print("Otomatik yenilemeyi kapat.")
        print("Motor ve donanım oturumlarını seç.")
        print("Motor izleme sekmesine geri dön.")
        print()

        input("Çekimi başlatmak için Enter'a bas: ")

        select_tab(page, "Motor izleme")
        select_tab(page, "Filo ve kokpit")

        top(page)
        capture(page, "01-fleet")

        focus(page, "Kokpit")
        capture(page, "02-cockpit")

        select_tab(page, "Alarm geçmişi")
        top(page)
        capture(page, "03-alerts")

        select_tab(page, "Pencere kayıtları")
        top(page)
        capture(page, "04-windows")

        select_tab(page, "Model ve doğrulama")
        top(page)
        capture(page, "05-model")

        select_tab(page, "Raspberry Pi 5 · Donanım")
        top(page)
        capture(page, "06-hardware")

        focus(page, "Ölçümden alıma geçen süre")
        capture(page, "07-metrics")

        browser.close()

    archive = OUTPUT / "dashboard-v3.zip"

    with zipfile.ZipFile(
        archive,
        "w",
        zipfile.ZIP_DEFLATED
    ) as z:

        for image in sorted(OUTPUT.glob("*.png")):
            z.write(image, image.name)

    print()
    print("=== CAPTURE COMPLETED ===")
    print("ZIP:", archive)

finally:

    if process.poll() is None:

        process.terminate()

        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

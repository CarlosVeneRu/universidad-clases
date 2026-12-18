"""
Visita la app de Streamlit con un navegador para que no se duerma.
Streamlit Community Cloud duerme las apps que pasan 12 horas sin visitas y muestra
"Zzzz... This app has gone to sleep". Si la encuentra dormida, da clic en el botón para despertarla.
Uso: python scripts/despertar_app.py https://universidad-clases-uvm.streamlit.app
"""
import sys
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://universidad-clases-uvm.streamlit.app"

with sync_playwright() as p:
    navegador = p.chromium.launch()
    pagina = navegador.new_page()
    pagina.goto(URL, wait_until="domcontentloaded", timeout=90_000)
    pagina.wait_for_timeout(8_000)
    boton = pagina.get_by_role("button", name="Yes, get this app back up!")
    if boton.count() > 0:
        print("La app estaba dormida: despertándola...")
        boton.first.click()
        pagina.wait_for_timeout(60_000)
    else:
        print("La app está despierta.")
    navegador.close()

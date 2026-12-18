"""
Respaldo completo de la base (solo administrador).
Descarga en un ZIP todas las tablas en CSV (listas para importar en otro Supabase),
la lista de usuarios SIN contraseñas y la descripción técnica de la base (esquema OpenAPI),
que sirve para reconstruirla en un proyecto nuevo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import io
import json
import os
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado

encabezado("Respaldo completo", "Descarga todos los datos para pasarlos a otra base", "💾")

if st.session_state.get("rol") != "admin":
    st.error("🔒 Esta sección solo está disponible para el Administrador.")
    st.stop()

# Orden pensado para importar: primero catálogos, luego lo que depende de ellos.
TABLAS = [
    "campus", "niveles_academicos", "programas", "carreras", "periodos",
    "maestros", "materias", "salones", "clases", "horarios", "clases_archivadas",
    "bitacora", "prefecto_edificios",
]
# Columnas que nunca se exportan (contraseñas cifradas).
SENSIBLES = {"password", "password_hash", "hash", "contrasena", "contraseña"}

client = get_client()


def _leer(tabla):
    filas, inicio = [], 0
    while True:
        lote = client.table(tabla).select("*").range(inicio, inicio + 999).execute().data or []
        filas.extend(lote)
        if len(lote) < 1000:
            return filas
        inicio += 1000


def _esquema():
    """Descripción de tablas, columnas, llaves y funciones que publica la base (OpenAPI)."""
    url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_ANON_KEY")
    if not url or not key:
        return None
    try:
        r = requests.get(f"{url}/rest/v1/", headers={"apikey": key, "Authorization": f"Bearer {key}"},
                         timeout=30)
        return r.json() if r.ok else None
    except Exception:
        return None


st.info(
    "Este respaldo descarga **todos los datos** de la base actual en un archivo ZIP: "
    "una hoja CSV por tabla, los usuarios **sin contraseñas** y la descripción técnica de la base. "
    "Sirve para pasar el sistema a otro Supabase. No modifica nada."
)
st.warning("🔐 El archivo contiene datos institucionales (docentes, clases, usuarios). Guárdalo en un lugar seguro y no lo compartas.")

if st.button("📦 Preparar respaldo completo", type="primary"):
    buf = io.BytesIO()
    resumen = []
    with st.spinner("Leyendo la base..."), zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for t in TABLAS:
            try:
                filas = _leer(t)
            except Exception as e:
                resumen.append({"Tabla": t, "Filas": None, "Nota": f"No se pudo leer ({str(e)[:60]})"})
                continue
            df = pd.DataFrame(filas)
            for c in list(df.columns):
                if c.lower() in SENSIBLES:
                    df = df.drop(columns=c)
            # Las columnas JSON/listas se guardan como JSON para que Supabase las importe bien.
            for c in df.columns:
                if df[c].map(lambda v: isinstance(v, (dict, list))).any():
                    df[c] = df[c].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
            zf.writestr(f"datos/{t}.csv", df.to_csv(index=False))
            resumen.append({"Tabla": t, "Filas": len(df), "Nota": ""})

        try:
            usuarios = client.rpc("listar_usuarios").execute().data or []
            dfu = pd.DataFrame(usuarios)
            dfu = dfu.drop(columns=[c for c in dfu.columns if c.lower() in SENSIBLES])
            zf.writestr("usuarios_sin_contrasena.csv", dfu.to_csv(index=False))
            resumen.append({"Tabla": "usuarios (sin contraseñas)", "Filas": len(dfu), "Nota": ""})
        except Exception as e:
            resumen.append({"Tabla": "usuarios", "Filas": None, "Nota": f"No se pudo leer ({str(e)[:60]})"})

        esquema = _esquema()
        if esquema:
            zf.writestr("esquema_openapi.json", json.dumps(esquema, ensure_ascii=False, indent=1))
        resumen.append({"Tabla": "esquema (descripción técnica)", "Filas": None,
                        "Nota": "Incluido" if esquema else "No disponible"})
        zf.writestr("LEEME.txt",
                    "Respaldo del Sistema de Gestión de Clases UVM.\n"
                    "datos/*.csv: una tabla por archivo, para importar en Supabase (Table editor > Import data from CSV)\n"
                    "en el mismo orden de la lista TABLAS.\n"
                    "usuarios_sin_contrasena.csv: cuentas a volver a crear (las contraseñas no se pueden copiar).\n"
                    "esquema_openapi.json: tablas, columnas y funciones de la base original.\n")
    ahora = datetime.now(ZoneInfo("America/Mexico_City")).strftime("%Y%m%d_%H%M")
    st.session_state["_resp_zip"] = (buf.getvalue(), f"respaldo_completo_{ahora}.zip")
    st.session_state["_resp_resumen"] = resumen

if st.session_state.get("_resp_zip"):
    datos, nombre = st.session_state["_resp_zip"]
    st.dataframe(pd.DataFrame(st.session_state["_resp_resumen"]).astype({"Filas": "Int64"}), hide_index=True, width="stretch")
    st.download_button("⬇️ Descargar respaldo (ZIP)", datos, file_name=nombre,
                       mime="application/zip", type="primary")

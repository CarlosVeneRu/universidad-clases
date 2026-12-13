"""
Bitácora de cambios (solo administrador): quién agregó, modificó, archivó o eliminó y cuándo.
- Movimientos registrados: tabla 'bitacora' (incluye eliminaciones). Requiere crear la tabla una vez.
- Historial desde los datos: lo que ya guardan las clases (creado_por, modificado_por, archivado_por).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date, timedelta
from io import BytesIO
import pandas as pd
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.bitacora import SQL_BITACORA

encabezado("Bitácora de cambios", "Quién agrega, modifica, archiva o elimina, y cuándo", "📋")

if st.session_state.get("rol") != "admin":
    st.error("🔒 Esta sección solo está disponible para el Administrador.")
    st.stop()

client = get_client()
ICONOS = {"AGREGAR": "➕ Agregar", "MODIFICAR": "✏️ Modificar", "ELIMINAR": "🗑️ Eliminar",
          "ARCHIVAR": "📦 Archivar", "RECUPERAR": "♻️ Recuperar"}


def _paginado(tabla, columnas, filtro_col=None, desde=None, hasta=None, no_nulo=None):
    out, inicio = [], 0
    while True:
        q = client.table(tabla).select(columnas)
        if no_nulo:
            q = q.not_.is_(no_nulo, "null")
        if filtro_col and desde:
            q = q.gte(filtro_col, desde)
        if filtro_col and hasta:
            q = q.lt(filtro_col, hasta)
        lote = (q.order(filtro_col or columnas.split(",")[0].strip(), desc=True)
                .range(inicio, inicio + 999).execute().data) or []
        out.extend(lote)
        if len(lote) < 1000:
            return out
        inicio += 1000


@st.cache_data(ttl=60)
def cargar_bitacora(desde, hasta):
    try:
        return _paginado("bitacora", "fecha, usuario, rol, accion, objeto, crn, periodo_id, detalle",
                         "fecha", desde, hasta)
    except Exception:
        return None


@st.cache_data(ttl=120)
def cargar_historial_datos(desde, hasta):
    materias = {m["id"]: m["descripcion"] for m in
                (client.table("materias").select("id, descripcion").execute().data or [])}
    filas = []
    for r in _paginado("clases", "crn, periodo_id, materia_id, creado_por, creado_en",
                       "creado_en", desde, hasta, no_nulo="creado_por"):
        filas.append({"fecha": r["creado_en"], "usuario": r["creado_por"], "accion": "AGREGAR", "objeto": "CLASE",
                      "crn": r["crn"], "periodo_id": r["periodo_id"],
                      "detalle": materias.get(r.get("materia_id"), r.get("materia_id"))})
    for r in _paginado("clases", "crn, periodo_id, materia_id, modificado_por, modificado_en, creado_en",
                       "modificado_en", desde, hasta, no_nulo="modificado_por"):
        if r.get("modificado_en") and r.get("modificado_en") != r.get("creado_en"):
            filas.append({"fecha": r["modificado_en"], "usuario": r["modificado_por"], "accion": "MODIFICAR",
                          "objeto": "CLASE", "crn": r["crn"], "periodo_id": r["periodo_id"],
                          "detalle": materias.get(r.get("materia_id"), r.get("materia_id"))})
    try:
        for r in _paginado("clases_archivadas", "crn, periodo_id, materia_id, archivado_por, archivado_en",
                           "archivado_en", desde, hasta, no_nulo="archivado_por"):
            filas.append({"fecha": r["archivado_en"], "usuario": r["archivado_por"], "accion": "ARCHIVAR",
                          "objeto": "CLASE", "crn": r["crn"], "periodo_id": r["periodo_id"],
                          "detalle": materias.get(r.get("materia_id"), r.get("materia_id"))})
    except Exception:
        pass
    return filas


# ---------------------------------------------------------------- filtros
c1, c2 = st.columns(2)
with c1:
    rango = st.date_input("Periodo de consulta", value=(date.today() - timedelta(days=30), date.today()),
                          key="bit_rango", format="DD/MM/YYYY")
if not isinstance(rango, (list, tuple)) or len(rango) != 2:
    st.info("Elige fecha de inicio y de fin.")
    st.stop()
desde, hasta = rango[0].isoformat(), (rango[1] + timedelta(days=1)).isoformat()

registros = cargar_bitacora(desde, hasta)
tab_mov, tab_hist = st.tabs(["📋 Movimientos registrados", "🗂️ Historial desde los datos de las clases"])


def mostrar(filas, clave, nota_vacia):
    if not filas:
        st.info(nota_vacia)
        return
    df = pd.DataFrame(filas)
    df["fecha"] = pd.to_datetime(df["fecha"], utc=True, errors="coerce").dt.tz_convert("America/Mexico_City")
    df["usuario"] = df["usuario"].fillna("(sistema)")
    f1, f2, f3 = st.columns(3)
    with f1:
        usu = st.multiselect("Usuario", sorted(df["usuario"].unique()), key=f"{clave}_usu")
    with f2:
        acc = st.multiselect("Acción", sorted(df["accion"].unique()), key=f"{clave}_acc",
                             format_func=lambda a: ICONOS.get(a, a))
    with f3:
        obj = st.multiselect("Sobre qué", sorted(df["objeto"].unique()), key=f"{clave}_obj")
    if usu:
        df = df[df["usuario"].isin(usu)]
    if acc:
        df = df[df["accion"].isin(acc)]
    if obj:
        df = df[df["objeto"].isin(obj)]

    st.markdown("#### Resumen por usuario")
    resumen = pd.crosstab(df["usuario"], df["accion"].map(lambda a: ICONOS.get(a, a)))
    resumen["Total"] = resumen.sum(axis=1)
    st.dataframe(resumen.sort_values("Total", ascending=False), use_container_width=True)

    st.markdown(f"#### Detalle ({len(df)} movimientos)")
    vista = df.sort_values("fecha", ascending=False).copy()
    vista["Fecha"] = vista["fecha"].dt.strftime("%d/%m/%Y %H:%M")
    vista["Acción"] = vista["accion"].map(lambda a: ICONOS.get(a, a))
    columnas = {"Fecha": "Fecha", "usuario": "Usuario", "rol": "Rol", "Acción": "Acción",
                "objeto": "Sobre qué", "crn": "CRN", "periodo_id": "Periodo", "detalle": "Detalle"}
    for c in ("crn", "periodo_id"):
        if c in vista.columns:
            vista[c] = pd.to_numeric(vista[c], errors="coerce").astype("Int64")
    vista = vista[[c for c in columnas if c in vista.columns]].rename(columns=columnas)
    st.dataframe(vista, use_container_width=True, hide_index=True, height=420)

    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        vista.to_excel(xw, sheet_name="Detalle", index=False)
        resumen.to_excel(xw, sheet_name="Resumen por usuario")
    st.download_button("📥 Descargar en Excel", buf.getvalue(), key=f"{clave}_xls",
                       file_name=f"bitacora_{rango[0].isoformat()}_{rango[1].isoformat()}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


with tab_mov:
    if registros is None:
        st.warning("La bitácora completa (que incluye **eliminaciones** de clases, periodos, maestros, materias, "
                   "escenarios y usuarios) necesita una tabla nueva en la base de datos. Quien administre "
                   "Supabase debe ejecutar esto una sola vez en **SQL Editor**:")
        st.code(SQL_BITACORA, language="sql")
        st.caption("Mientras tanto, la pestaña de al lado muestra lo que ya guardan las clases "
                   "(altas, modificaciones y archivados), pero no las eliminaciones.")
    else:
        mostrar(registros, "mov", "No hay movimientos en ese periodo.")

with tab_hist:
    st.caption("Se arma con los campos que ya guarda cada clase: quién la creó, quién la modificó por última "
               "vez y quién la archivó. No incluye eliminaciones (una clase borrada ya no existe) ni cambios "
               "anteriores al último de cada clase.")
    mostrar(cargar_historial_datos(desde, hasta), "hist", "No hay altas, cambios ni archivados en ese periodo.")

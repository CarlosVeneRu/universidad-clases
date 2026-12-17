"""
Apertura de escenarios (módulo para prefectos).
Muestra con anticipación qué salones hay que abrir, para qué clase y a qué hora,
con hora de Querétaro (America/Mexico_City). Se actualiza sola cada minuto y abre
una ventana de aviso cuando se acercan clases que aún no se han marcado como "enterado".
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.ocupacion import edificio_de

ZONA = ZoneInfo("America/Mexico_City")
DIAS = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"]
NOMBRE_DIA = dict(zip(DIAS, ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]))

encabezado("Apertura de escenarios", "Para prefectos: qué salones abrir y a qué hora", "🔑")
client = get_client()


def ahora_mx():
    return datetime.now(ZONA)


def _min(txt):
    h, m = str(txt)[:5].split(":")
    return int(h) * 60 + int(m)


def _hhmm(minutos):
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


@st.cache_data(ttl=300)
def cargar_dia(fecha_iso, dia):
    """Clases con salón físico que tocan ese día de la semana y cuyas fechas incluyen la fecha."""
    out, inicio, tam = [], 0, 1000
    while True:
        lote = (client.table("horarios")
                .select("crn, periodo_id, dia_semana, hora_inicio, hora_fin, salon_codigo, es_virtual, "
                        "clases!inner(grupo, fecha_inicio, fecha_fin, materias(descripcion), "
                        "maestros(nombre_completo))")
                .eq("dia_semana", dia)
                .not_.is_("salon_codigo", "null")
                .lte("clases.fecha_inicio", fecha_iso)
                .gte("clases.fecha_fin", fecha_iso)
                .order("hora_inicio").order("crn")
                .range(inicio, inicio + tam - 1)
                .execute().data) or []
        out.extend(lote)
        if len(lote) < tam:
            break
        inicio += tam
    filas = []
    for h in out:
        if h.get("es_virtual") or not h.get("salon_codigo"):
            continue
        c = h.get("clases") or {}
        filas.append({
            "ini": _min(h["hora_inicio"]),
            "fin": _min(h["hora_fin"]) + (1 if str(h["hora_fin"])[3:5] in ("59", "29") else 0),
            "Salón": h["salon_codigo"],
            "Edificio": edificio_de(h["salon_codigo"]),
            "Materia / evento": ((c.get("materias") or {}).get("descripcion") or "—"),
            "Grupo": c.get("grupo") or "—",
            "CRN": h["crn"],
            "Docente": ((c.get("maestros") or {}).get("nombre_completo") or "Sin docente"),
        })
    return filas


def tabla(filas, ref_min=None):
    if not filas:
        return pd.DataFrame()
    df = pd.DataFrame(filas).sort_values(["ini", "Edificio", "Salón"])
    df.insert(0, "Abrir a las", df["ini"].map(_hhmm))
    df.insert(1, "Termina", df["fin"].map(_hhmm))
    if ref_min is not None:
        df.insert(2, "Faltan (min)", (df["ini"] - ref_min).clip(lower=0))
    return df.drop(columns=["ini", "fin"])


# ---------------- Controles ----------------
hoy = ahora_mx()
c1, c2, c3 = st.columns(3)
with c1:
    fecha = st.date_input("Fecha", value=hoy.date(), key="ap_fecha", format="DD/MM/YYYY")
with c2:
    anticipacion = st.selectbox("Avisar con anticipación de", [15, 30, 45, 60, 90, 120], index=3,
                                format_func=lambda m: f"{m} minutos", key="ap_anticipacion")
with c3:
    es_hoy = fecha == hoy.date()
    usar_ahora = st.toggle("Usar la hora actual", value=True, key="ap_ahora", disabled=not es_hoy,
                           help="Apágalo para ver qué habrá que abrir a otra hora.")
    if es_hoy and usar_ahora:
        ref = hoy.hour * 60 + hoy.minute
        st.caption(f"🕒 Hora actual (Querétaro): **{hoy.strftime('%H:%M')}**")
    else:
        t = st.time_input("Hora de referencia", value=datetime(2000, 1, 1, 7, 0).time(), step=1800, key="ap_hora")
        ref = t.hour * 60 + t.minute

dia = DIAS[fecha.weekday()]
try:
    filas = cargar_dia(fecha.isoformat(), dia)
except Exception as e:
    st.error(f"No se pudo consultar la programación: {e}")
    st.stop()

if st.session_state.get("rol") == "prefecto":
    # El prefecto solo ve sus edificios asignados
    asignados = st.session_state.get("edificios") or []
    st.info("🏢 Tus edificios: **" + (", ".join(asignados) or "ninguno asignado") + "**")
    filas = [f for f in filas if f["Edificio"] in asignados]
else:
    edificios = sorted({f["Edificio"] for f in filas})
    sel_edif = st.multiselect("Edificios (vacío = todos)", edificios, key="ap_edificios")
    if sel_edif:
        filas = [f for f in filas if f["Edificio"] in sel_edif]

proximas = [f for f in filas if ref <= f["ini"] <= ref + anticipacion]
en_curso = [f for f in filas if f["ini"] < ref < f["fin"]]

# ---------------- Ventana de aviso ----------------
claves_prox = {(fecha.isoformat(), f["CRN"], f["Salón"], f["ini"]) for f in proximas}
avisados = st.session_state.setdefault("_ap_avisados", set())
pendientes = [f for f in proximas if (fecha.isoformat(), f["CRN"], f["Salón"], f["ini"]) not in avisados]


@st.dialog("🔑 Escenarios que hay que abrir", width="large")
def ventana_aviso(lista):
    horas = sorted({f["ini"] for f in lista})
    st.markdown(f"**{NOMBRE_DIA[dia].capitalize()} {fecha.strftime('%d/%m/%Y')}** · próximas clases a las "
                + ", ".join(_hhmm(h) for h in horas))
    st.dataframe(tabla(lista, ref), use_container_width=True, hide_index=True)
    if st.button("✅ Enterado", type="primary", use_container_width=True):
        st.session_state["_ap_avisados"] |= {(fecha.isoformat(), f["CRN"], f["Salón"], f["ini"]) for f in lista}
        st.rerun()


if pendientes and (es_hoy and usar_ahora):
    ventana_aviso(pendientes)

# ---------------- Resumen ----------------
m1, m2, m3 = st.columns(3)
m1.metric(f"Por abrir en {anticipacion} min", len({f['Salón'] for f in proximas}))
m2.metric("Salones en uso ahora", len({f['Salón'] for f in en_curso}))
m3.metric(f"Clases del {NOMBRE_DIA[dia]}", len(filas))

st.subheader(f"🔑 Por abrir entre {_hhmm(ref)} y {_hhmm(min(ref + anticipacion, 24 * 60 - 1))}")
if not proximas:
    st.success("🟢 No hay salones por abrir en este rango.")
else:
    urgentes = [f for f in proximas if f["ini"] - ref <= 15]
    if urgentes:
        st.error("⏰ **Abrir ya** (inician en 15 minutos o menos): "
                 + ", ".join(sorted({f'{f["Salón"]} ({_hhmm(f["ini"])})' for f in urgentes})))
    st.dataframe(tabla(proximas, ref), use_container_width=True, hide_index=True)

with st.expander(f"🟢 En uso ahora ({len(en_curso)})"):
    if en_curso:
        st.dataframe(tabla(en_curso), use_container_width=True, hide_index=True)
    else:
        st.caption("Ningún salón en uso a esta hora.")

with st.expander(f"📋 Todo el {NOMBRE_DIA[dia]} {fecha.strftime('%d/%m/%Y')} ({len(filas)} clases)"):
    df_dia = tabla(filas)
    if df_dia.empty:
        st.caption("No hay clases presenciales programadas ese día.")
    else:
        st.dataframe(df_dia, use_container_width=True, hide_index=True)
        buf = BytesIO()
        df_dia.to_excel(buf, index=False, sheet_name="Apertura")
        st.download_button("📥 Descargar en Excel", buf.getvalue(),
                           file_name=f"apertura_escenarios_{fecha.isoformat()}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------- Actualización automática ----------------
@st.fragment(run_every=60)
def _reloj():
    """Cada minuto vuelve a calcular la lista (y abre el aviso si se acercan clases nuevas)."""
    minuto = ahora_mx().strftime("%H:%M")
    anterior = st.session_state.get("_ap_minuto")
    st.session_state["_ap_minuto"] = minuto
    if anterior and anterior != minuto and es_hoy and usar_ahora:
        st.rerun(scope="app")
    st.caption(f"🔄 Se actualiza sola cada minuto · última revisión {minuto}")


_reloj()

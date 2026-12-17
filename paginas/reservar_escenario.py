"""
Reservar un escenario (salón) sin clase: juntas, exámenes, eventos.
Admin y moderador reservan; solo el admin cancela (igual que eliminar clases).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.bitacora import registrar
from app.utils.capacidades import completar_capacidades
from app.utils.reservas import crear_reserva, GRUPO_RESERVA

encabezado("Reservar escenario", "Aparta un salón para juntas, exámenes o eventos, sin crear una clase", "📅")

rol = st.session_state.get("rol")
if rol not in ("admin", "moderador"):
    st.error("🔒 Solo el administrador y el moderador pueden reservar escenarios.")
    st.stop()

client = get_client()
usuario = st.session_state.get("usuario", "editor_web")
DIAS = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"]
HORAS = [f"{h:02d}:{m:02d}" for h in range(7, 22) for m in (0, 30)] + ["22:00"]
MOTIVOS = ["Junta", "Examen", "Evento", "Capacitación", "Otro"]


@st.cache_data(ttl=300)
def catalogos():
    sal = client.table("salones").select("codigo, descripcion, capacidad").order("codigo").execute().data or []
    per = (client.table("periodos_con_estado").select("id, descripcion, estado")
           .eq("estado", "activo").order("id", desc=True).execute().data) or []
    return completar_capacidades(sal), per


salones, periodos = catalogos()
cap = {s["codigo"]: (int(s["capacidad"]) if s.get("capacidad") else None) for s in salones}
desc = {s["codigo"]: s.get("descripcion") or "" for s in salones}
if not periodos:
    st.warning("No hay periodos activos para registrar la reserva.")
    st.stop()

if "_rsv_ok" in st.session_state:
    st.success(st.session_state.pop("_rsv_ok"))

st.subheader("1️⃣ Datos de la reserva")
c1, c2, c3 = st.columns(3)
with c1:
    motivo = st.selectbox("Motivo *", MOTIVOS, key="rsv_motivo")
    nombre = st.text_input("Descripción *", placeholder="Ej. Junta de academia de Ingeniería", key="rsv_nombre").strip()
    responsable = st.text_input("Responsable *", key="rsv_resp").strip()
with c2:
    hoy = datetime.now(ZoneInfo("America/Mexico_City")).date()
    fecha = st.date_input("Fecha *", value=hoy, min_value=hoy, key="rsv_fecha", format="DD/MM/YYYY")
    h1, h2 = st.columns(2)
    hora_ini = h1.selectbox("Inicio *", HORAS[:-1], index=HORAS.index("09:00"), key="rsv_ini")
    hora_fin = h2.selectbox("Fin *", HORAS[1:], index=HORAS[1:].index("10:00"), key="rsv_fin")
    asistentes = st.number_input("Asistentes *", min_value=1, step=1, value=None, key="rsv_asist")
with c3:
    salon = st.selectbox("Salón *", [None] + list(cap), key="rsv_salon",
                         format_func=lambda c: "— Elige salón —" if c is None
                         else f"{c} · {desc.get(c, '')[:28]} ({cap.get(c) or 's/c'})")
    periodo = st.selectbox("Periodo al que se asigna", [p["id"] for p in periodos], key="rsv_periodo",
                           help="Solo para organizarla; no cambia la fecha de la reserva.")

# Disponibilidad del salón ese día
if salon:
    try:
        ocup = client.rpc("disponibilidad_de_salon", {"p_salon": salon, "p_fecha_ini": fecha.isoformat(),
                                                      "p_fecha_fin": fecha.isoformat()}).execute().data or []
    except Exception:
        ocup = []
    del_dia = sorted([o for o in ocup if o.get("dia_semana") == DIAS[fecha.weekday()]], key=lambda o: o["hora_inicio"])
    st.markdown(f"**🔎 {salon} el {fecha.strftime('%d/%m/%Y')}** · capacidad: {cap.get(salon) or 'sin registrar'}")
    if del_dia:
        st.dataframe(pd.DataFrame([{"De": o["hora_inicio"][:5], "A": o["hora_fin"][:5],
                                    "Ocupado por": o.get("materia_nombre") or o.get("materia") or f"CRN {o.get('crn')}"}
                                   for o in del_dia]), width="stretch", hide_index=True)
    else:
        st.success("🟢 Libre todo el día.")

if st.button("📅 Reservar", type="primary", key="rsv_btn"):
    problemas = []
    if not nombre:
        problemas.append("Escribe la descripción.")
    if not responsable:
        problemas.append("Escribe el responsable.")
    if not salon:
        problemas.append("Elige el salón.")
    if not asistentes:
        problemas.append("Escribe cuántos asistentes habrá.")
    if hora_fin <= hora_ini:
        problemas.append("La hora de fin debe ser después de la de inicio.")
    if salon and asistentes:
        if cap.get(salon) is None:
            problemas.append(f"{salon} no tiene capacidad registrada; regístrala en Agregar Escenario.")
        elif cap[salon] < int(asistentes):
            problemas.append(f"{salon} tiene {cap[salon]} lugares y la reserva es para {int(asistentes)}.")
    if salon and hora_fin > hora_ini and not problemas:
        choques = client.rpc("choques_de_horario", {
            "p_salon": salon, "p_dia": DIAS[fecha.weekday()], "p_ini": f"{hora_ini}:00", "p_fin": f"{hora_fin}:00",
            "p_periodo": periodo, "p_fecha_ini": fecha.isoformat(), "p_fecha_fin": fecha.isoformat(),
            "p_excluir_crn": None,
        }).execute().data or []
        for o in choques:
            problemas.append(f"{salon} ya está ocupado {o['hora_inicio'][:5]}–{o['hora_fin'][:5]} "
                             f"por CRN {o['crn']} · {o.get('materia', '')}.")
    if problemas:
        st.error("No se reservó:\n\n" + "\n".join(f"- {p}" for p in problemas))
    else:
        try:
            crn = crear_reserva(client, periodo_id=periodo, salon=salon, fecha=fecha, hora_ini=hora_ini,
                                hora_fin=hora_fin, nombre=f"{motivo.upper()}: {nombre}", responsable=responsable,
                                asistentes=asistentes, usuario=usuario)
            registrar(client, "AGREGAR", "RESERVA",
                      f"{salon} {fecha.isoformat()} {hora_ini}-{hora_fin} · {motivo}: {nombre} · resp. {responsable}",
                      crn=crn, periodo_id=periodo)
            st.cache_data.clear()
            st.session_state["_rsv_ok"] = (f"✅ {salon} reservado el {fecha.strftime('%d/%m/%Y')} de {hora_ini} a "
                                           f"{hora_fin} (folio {crn}).")
            st.rerun()
        except Exception as e:
            st.error(f"❌ No se pudo reservar: {e}")

# ---------------- Próximas reservas ----------------
st.divider()
st.subheader("2️⃣ Próximas reservas")
try:
    res = (client.table("clases")
           .select("crn, periodo_id, fecha_inicio, capacidad_materia, creado_por, materias(descripcion), "
                   "horarios(dia_semana, hora_inicio, hora_fin, salon_codigo)")
           .eq("grupo", GRUPO_RESERVA).gte("fecha_inicio", hoy.isoformat())
           .order("fecha_inicio").execute().data) or []
except Exception as e:
    res = []
    st.error(f"No se pudieron leer las reservas: {e}")
if not res:
    st.caption("No hay reservas próximas.")
else:
    filas = []
    for r in res:
        for h in (r.get("horarios") or [{}]):
            filas.append({"Folio": r["crn"], "Fecha": r["fecha_inicio"], "Salón": h.get("salon_codigo"),
                          "De": str(h.get("hora_inicio", ""))[:5], "A": str(h.get("hora_fin", ""))[:5],
                          "Reserva": (r.get("materias") or {}).get("descripcion"),
                          "Asistentes": r.get("capacidad_materia"), "Registró": r.get("creado_por"),
                          "_per": r["periodo_id"]})
    df = pd.DataFrame(filas)
    st.dataframe(df.drop(columns=["_per"]), width="stretch", hide_index=True)
    if rol == "admin":
        with st.expander("🗑️ Cancelar una reserva"):
            folio = st.selectbox("Folio", df["Folio"].tolist(), key="rsv_cancel_folio",
                                 format_func=lambda f: " · ".join(str(x) for x in
                                                                  df[df["Folio"] == f][["Folio", "Fecha", "Salón", "De"]].iloc[0]))
            if st.button("Cancelar reserva", key="rsv_cancel_btn"):
                per = df[df["Folio"] == folio]["_per"].iloc[0]
                client.table("clases").delete().eq("crn", int(folio)).eq("periodo_id", per).execute()
                registrar(client, "ELIMINAR", "RESERVA", f"folio {folio}", crn=int(folio), periodo_id=per)
                st.cache_data.clear()
                st.session_state["_rsv_ok"] = f"🗑️ Reserva {folio} cancelada."
                st.rerun()
    else:
        st.caption("Para cancelar una reserva, pídeselo al administrador.")

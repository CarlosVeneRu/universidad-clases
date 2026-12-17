"""
Página para dar de alta un escenario (salón) manualmente, sin tener que
volver a subir el Excel de escenarios. Solo admin y moderador (ver streamlit_app.py).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.escenarios import formulario_salon_nuevo
from app.utils.capacidades import cargar_capacidades_archivo, completar_capacidades
from app.utils.bitacora import registrar

encabezado("Agregar escenario", "Da de alta un salón para poder programar clases en él", "🏫")

# Solo administrador y moderador pueden usar esta página (además del filtro del menú)
if st.session_state.get("rol") not in ("admin", "moderador"):
    st.error("🔒 Solo el administrador y el moderador pueden usar esta página.")
    st.stop()

client = get_client()


@st.cache_data(ttl=300)
def cargar_salones():
    return (client.table("salones")
            .select("codigo, descripcion, capacidad, tipo_uso_codigo, tipo_uso_descripcion")
            .order("codigo").execute().data) or []


salones_bd = cargar_salones()
salones = completar_capacidades(salones_bd)
codigos = set(s["codigo"] for s in salones)
tipos_uso = sorted(set(s["tipo_uso_descripcion"] for s in salones if s.get("tipo_uso_descripcion")))

if "_escenario_creado" in st.session_state:
    st.success(f"✅ Escenario {st.session_state.pop('_escenario_creado')} guardado. "
               "Ya puedes asignarlo en **Agregar Clase** o **Editar Clases**.")

if "_cap_ok" in st.session_state:
    st.success(f"✅ Capacidad guardada en {st.session_state.pop('_cap_ok')} escenario(s).")

st.subheader("1️⃣ Datos del escenario")
creado = formulario_salon_nuevo(client, {s["codigo"]: s for s in salones}, key_prefix="esc_nuevo")
if creado:
    st.session_state["_escenario_creado"] = creado
    for k in ["esc_nuevo_codigo", "esc_nuevo_desc", "esc_nuevo_cap", "esc_nuevo_tipo"]:
        st.session_state.pop(k, None)
    st.rerun()

st.divider()
st.subheader("2️⃣ Escenarios registrados")
filtro = st.text_input("Buscar por código o descripción", key="esc_filtro").strip().upper()
df = pd.DataFrame(salones, columns=["codigo", "descripcion", "capacidad", "tipo_uso_descripcion"])
if filtro:
    df = df[df["codigo"].str.upper().str.contains(filtro, na=False, regex=False)
            | df["descripcion"].fillna("").str.upper().str.contains(filtro, regex=False)]
st.caption(f"{len(df)} escenario(s)")
st.dataframe(df.rename(columns={"codigo": "Código", "descripcion": "Descripción",
                                "capacidad": "Capacidad", "tipo_uso_descripcion": "Tipo de uso"}),
             use_container_width=True, hide_index=True)


# ---------------- Capacidades del reporte de Banner ----------------
st.divider()
st.subheader("3️⃣ Capacidad de los escenarios")
_cat = cargar_capacidades_archivo()
_sin_cap = [x for x in salones_bd if not (x.get("capacidad") or 0) and x["codigo"].upper() in _cat]
_distintas = [x for x in salones_bd if (x.get("capacidad") or 0) and x["codigo"].upper() in _cat
              and int(x["capacidad"]) != _cat[x["codigo"].upper()]]
_sin_dato = [x["codigo"] for x in salones_bd if not (x.get("capacidad") or 0) and x["codigo"].upper() not in _cat]
st.caption(f"El catálogo del Reporte Integral por Escenario Académico trae la capacidad de {len(_cat)} escenarios. "
           "Si un escenario no tiene capacidad en la base, el sistema usa la del reporte.")
c1, c2, c3 = st.columns(3)
c1.metric("Sin capacidad en la base (la toma del reporte)", len(_sin_cap))
c2.metric("Capacidad diferente al reporte", len(_distintas))
c3.metric("Sin capacidad en ningún lado", len(_sin_dato))
if _distintas:
    with st.expander("Ver escenarios con capacidad diferente al reporte"):
        st.dataframe(pd.DataFrame([{"Código": x["codigo"], "En la base": x["capacidad"],
                                    "En el reporte": _cat[x["codigo"].upper()]} for x in _distintas]),
                     use_container_width=True, hide_index=True)
if _sin_dato:
    st.caption("⚠️ Sin capacidad registrada (no se podrán asignar hasta que la captures arriba): "
               + ", ".join(sorted(_sin_dato)[:30]) + ("…" if len(_sin_dato) > 30 else ""))

if st.session_state.get("rol") == "admin" and (_sin_cap or _distintas):
    reemplazar = st.checkbox("También reemplazar las que son diferentes al reporte", key="esc_cap_reemplazar")
    pendientes = _sin_cap + (_distintas if reemplazar else [])
    if st.button(f"💾 Guardar en la base la capacidad del reporte ({len(pendientes)} escenarios)",
                 disabled=not pendientes, key="esc_cap_guardar"):
        n_ok, errs = 0, []
        for x in pendientes:
            try:
                client.table("salones").update({"capacidad": _cat[x["codigo"].upper()]}).eq("codigo", x["codigo"]).execute()
                n_ok += 1
            except Exception as e:
                errs.append(f"{x['codigo']}: {str(e)[:60]}")
        registrar(client, "MODIFICAR", "ESCENARIO", f"Capacidad desde reporte Banner en {n_ok} escenarios")
        st.cache_data.clear()
        if errs:
            st.error("; ".join(errs[:5]))
        st.session_state["_cap_ok"] = n_ok
        st.rerun()

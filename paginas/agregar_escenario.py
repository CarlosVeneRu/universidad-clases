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


salones = cargar_salones()
codigos = set(s["codigo"] for s in salones)
tipos_uso = sorted(set(s["tipo_uso_descripcion"] for s in salones if s.get("tipo_uso_descripcion")))

if "_escenario_creado" in st.session_state:
    st.success(f"✅ Escenario {st.session_state.pop('_escenario_creado')} guardado. "
               "Ya puedes asignarlo en **Agregar Clase** o **Editar Clases**.")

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

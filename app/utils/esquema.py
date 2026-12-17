"""Detecta si la base ya tiene columnas o tablas opcionales (que Carlos agrega con SQL)."""
import streamlit as st


@st.cache_data(ttl=600)
def existe(_client, tabla, columna="*"):
    """True si se puede leer esa tabla/columna. Así el código funciona antes y después del SQL."""
    try:
        _client.table(tabla).select(columna).limit(1).execute()
        return True
    except Exception:
        return False

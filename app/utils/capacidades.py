"""
Capacidad de cada escenario (salón).
- La base (tabla salones, columna capacidad) manda cuando tiene un valor mayor a 0.
- Si en la base está vacía o en 0, se usa el catálogo incluido en el código
  (app/utils/capacidad_escenarios.csv, tomado del "Reporte Integral por Escenario Académico" de Banner).
"""
import csv
from pathlib import Path

import streamlit as st

CATALOGO_CAPACIDAD_CSV = Path(__file__).resolve().parent / "capacidad_escenarios.csv"


@st.cache_data(ttl=3600)
def cargar_capacidades_archivo():
    """{codigo: capacidad} del catálogo incluido en el código."""
    out = {}
    try:
        with open(CATALOGO_CAPACIDAD_CSV, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    cap = int(row.get("capacidad") or 0)
                except ValueError:
                    continue
                cod = (row.get("codigo") or "").strip().upper()
                if cod and cap > 0:
                    out[cod] = cap
    except FileNotFoundError:
        pass
    return out


def capacidad_de(salon, catalogo=None):
    """Capacidad efectiva de un salón (dict con codigo/capacidad). None si no se conoce."""
    if not salon:
        return None
    try:
        cap_bd = int(salon.get("capacidad") or 0)
    except (TypeError, ValueError):
        cap_bd = 0
    if cap_bd > 0:
        return cap_bd
    cat = catalogo if catalogo is not None else cargar_capacidades_archivo()
    return cat.get(str(salon.get("codigo") or "").strip().upper())


def completar_capacidades(salones):
    """Devuelve la lista de salones con 'capacidad' llenada desde el catálogo cuando la base no la tiene."""
    cat = cargar_capacidades_archivo()
    out = []
    for s in salones or []:
        s2 = dict(s)
        cap = capacidad_de(s2, cat)
        if cap is not None:
            s2["capacidad"] = cap
        out.append(s2)
    return out


def problemas_capacidad(filas, capacidad_requerida, capacidad_por_salon):
    """Lista de (qué está mal, cómo arreglarlo) para horarios en salones con menos lugares de los requeridos."""
    out = []
    if not capacidad_requerida:
        return out
    vistos = set()
    for f in filas:
        cod = f.get("salon_codigo")
        if not cod or f.get("es_virtual") or cod in vistos:
            continue
        vistos.add(cod)
        cap = capacidad_por_salon.get(cod)
        if cap is None:
            out.append((f"El salón {cod} no tiene capacidad registrada.",
                        "Regístrala en '➕ Escenario (salón)' o elige otro salón."))
        elif cap < int(capacidad_requerida):
            out.append((f"El salón {cod} tiene capacidad para {cap} y la clase requiere {int(capacidad_requerida)}.",
                        "Elige un salón con capacidad igual o mayor a la requerida."))
    return out

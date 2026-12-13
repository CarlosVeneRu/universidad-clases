"""
Bitácora de movimientos: quién agregó, modificó, archivó o eliminó qué y cuándo.
Escribe en la tabla 'bitacora' de Supabase. Si la tabla aún no existe, no hace nada
(la app sigue funcionando igual) y el reporte usa los datos que ya guardan las clases.
"""
from datetime import datetime
import streamlit as st

SQL_BITACORA = """create table if not exists bitacora (
  id bigint generated always as identity primary key,
  fecha timestamptz not null default now(),
  usuario text,
  rol text,
  accion text not null,      -- AGREGAR, MODIFICAR, ELIMINAR, ARCHIVAR, RECUPERAR
  objeto text not null,      -- CLASE, PERIODO, ESCENARIO, MAESTRO, MATERIA, USUARIO...
  crn integer,
  periodo_id integer,
  detalle text
);
create index if not exists bitacora_fecha_idx on bitacora (fecha desc);"""


def registrar(client, accion, objeto, detalle="", crn=None, periodo_id=None):
    """Guarda un movimiento. Nunca rompe la operación principal si falla."""
    try:
        client.table("bitacora").insert({
            "fecha": datetime.now().astimezone().isoformat(),
            "usuario": st.session_state.get("usuario"),
            "rol": st.session_state.get("rol"),
            "accion": accion, "objeto": objeto,
            "crn": int(crn) if crn is not None else None,
            "periodo_id": int(periodo_id) if periodo_id is not None else None,
            "detalle": str(detalle)[:500] if detalle else None,
        }).execute()
    except Exception:
        pass

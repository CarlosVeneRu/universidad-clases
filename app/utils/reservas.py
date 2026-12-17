"""
Reservas de escenarios sin clase (juntas, exámenes, eventos).
Se guardan como una "clase" de un solo día con materia EVT#### y grupo RSV,
para que bloqueen el salón en choques, disponibilidad, ocupación y prefectos,
sin necesitar tablas nuevas en la base.
"""
from datetime import datetime

GRUPO_RESERVA = "RSV"


def obtener_materia_evento(client, nombre, semanas=None):
    """Clave EVT#### con el nombre del evento (se reutiliza si ya existe uno igual)."""
    nombre = nombre.strip().upper()
    existentes = client.table("materias").select("id, descripcion").like("id", "EVT%").execute().data or []
    for m in existentes:
        if (m.get("descripcion") or "").strip().upper() == nombre:
            return m["id"]
    ocupados = {m["id"].upper() for m in existentes if m.get("id")}
    for num in range(1, 10000):
        clave = f"EVT{num:04d}"
        if clave not in ocupados:
            client.table("materias").insert({"id": clave, "descripcion": nombre, "semanas_curso": semanas}).execute()
            return clave
    raise RuntimeError("No hay claves de evento disponibles.")


def generar_crn_unico(client):
    """CRN del 1 al 9999 que no exista (los de Banner son mayores)."""
    usados = set()
    for tabla in ("clases", "clases_archivadas"):
        ini = 0
        while True:
            lote = client.table(tabla).select("crn").lt("crn", 10000).range(ini, ini + 999).execute().data or []
            usados.update(r["crn"] for r in lote)
            if len(lote) < 1000:
                break
            ini += 1000
    for c in range(1, 10000):
        if c not in usados:
            return c
    return None


def crear_reserva(client, *, periodo_id, salon, fecha, hora_ini, hora_fin, nombre, responsable,
                  asistentes, usuario):
    """Crea la reserva. hora_ini/hora_fin 'HH:MM'. Devuelve el CRN."""
    materia = obtener_materia_evento(client, f"{nombre} (RESP. {responsable})", 0)
    crn = generar_crn_unico(client)
    if crn is None:
        raise RuntimeError("No se pudo generar un número para la reserva.")
    ahora = datetime.now().isoformat()
    hoy = datetime.now().date()
    from app.utils.esquema import existe
    extra = {"tipo_alta": "Reserva de escenario"} if existe(client, "clases", "tipo_alta") else {}
    client.table("clases").insert({
        **extra,
        "crn": crn, "periodo_id": periodo_id, "grupo": GRUPO_RESERVA,
        "materia_id": materia, "maestro_clave": None, "carrera_id": None,
        "status": "A" if fecha == hoy else "R",
        "capacidad_materia": int(asistentes), "inscritos": 0, "vacantes": int(asistentes),
        "fecha_inicio": fecha.isoformat(), "fecha_fin": fecha.isoformat(), "semanas_curso": 0,
        "creado_por": usuario, "creado_en": ahora, "modificado_por": usuario, "modificado_en": ahora,
    }).execute()
    dias = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"]
    client.table("horarios").insert({
        "crn": crn, "periodo_id": periodo_id, "dia_semana": dias[fecha.weekday()],
        "hora_inicio": f"{hora_ini}:00", "hora_fin": f"{hora_fin}:00",
        "salon_codigo": salon, "es_virtual": False,
    }).execute()
    return crn

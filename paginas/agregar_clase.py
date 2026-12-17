"""
Página para agregar una clase nueva manualmente.
- Conserva lo escrito si cambias de página y regresas (widgets con key).
- Permite crear materia/maestro nuevos al vuelo.
- Muestra el horario del salón para ver qué está libre.
- Bloquea si el salón ya está ocupado a esa hora (choque real).
Nota: el bloqueo por rol (Admin/Moderador) se aplica en el paso del login.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime, date
import pandas as pd
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.bitacora import registrar
from app.utils.ocupacion import cargar_requisitos, codigos_de_salon, problemas_tipo_salon
from app.utils.horarios import construir_horario_cuadricula
from app.utils.escenarios import formulario_salon_nuevo
from app.utils.capacidades import completar_capacidades, problemas_capacidad
from app.utils.esquema import existe

# Tipo de alta de la clase. Solo "Nueva materia" exige CRN.
TIPO_NUEVA_MATERIA = "Nueva materia"
TIPO_EVENTO = "Eventos u otros"
TIPO_REPOSICION = "Reposición / adelanto (Desarrollo Académico)"
TIPOS_ALTA = [TIPO_NUEVA_MATERIA, TIPO_REPOSICION, "Cambio interno TyL", TIPO_EVENTO]

DIAS = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"]

# Opciones de horario: cada 30 minutos, de 07:00 a 22:00
HORAS_OPCIONES = []
for _h in range(7, 22):
    HORAS_OPCIONES.append(f"{_h:02d}:00")
    HORAS_OPCIONES.append(f"{_h:02d}:30")
HORAS_OPCIONES.append("22:00")

NIVELES_LEGIBLES = {
    "LX": "Licenciatura Ejecutiva", "NC": "Ciencias de la Salud",
    "PT": "Posgrado / Maestría", "L6": "Licenciatura", "LS": "Licenciatura",
    "B6": "Bachillerato", "6B": "Bachillerato",
}


def etiqueta_periodo(periodo_id, descripcion):
    codigos = []
    hay_desconocidos = False
    for clave in str(descripcion or "").split(","):
        clave = clave.strip().upper()
        if not clave:
            continue
        encontrado = None
        for cod in NIVELES_LEGIBLES:
            if cod in clave:
                encontrado = cod
                break
        if encontrado:
            if encontrado not in codigos:
                codigos.append(encontrado)
        else:
            hay_desconocidos = True

    if not codigos and not hay_desconocidos:
        return str(periodo_id)
    if not codigos and hay_desconocidos:
        return f"{periodo_id} · Otros"
    nombre = NIVELES_LEGIBLES[codigos[0]]
    if hay_desconocidos:
        codigos.append("Otros")
    return f"{periodo_id} · {nombre} ({', '.join(codigos)})"


def _texto(v):
    """Devuelve texto seguro de una celda del editor (maneja None y NaN)."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def _check(v):
    """Devuelve True/False seguro para una casilla (maneja NaN)."""
    return bool(v) and pd.notna(v)


def _valida_hora(txt):
    try:
        h, m = str(txt).strip().split(":")
        return 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        return False


def _minutos(txt):
    h, m = str(txt).strip().split(":")
    return int(h) * 60 + int(m)


def _norm(txt):
    h, m = str(txt).strip().split(":")
    return f"{int(h):02d}:{int(m):02d}:00"



def generar_crn_unico(client, periodo_id):
    """Genera un CRN del 1 al 9999 que no exista en la base.
    Los CRNs reales de Banner son >= 101 y suelen ser de 5 dígitos (100+), así que dejamos
    los primeros 9999 para uso manual."""
    todos_r1 = client.table("clases").select("crn").execute().data or []
    todos_r2 = client.table("clases_archivadas").select("crn").execute().data or []
    todos_usados = set(r["crn"] for r in todos_r1) | set(r["crn"] for r in todos_r2)

    candidato = 1
    while candidato < 10000:
        if candidato not in todos_usados:
            return candidato
        candidato += 1
    return None


def generar_grupo_unico(client, periodo_id):
    """Genera un grupo formato 'NNL' (dos dígitos + una letra) que no exista para el periodo.
    Va probando 01A, 02A, 03A..., 01B, 02B..."""
    r_a = client.table("clases").select("grupo").eq("periodo_id", periodo_id).execute().data or []
    r_b = client.table("clases_archivadas").select("grupo").eq("periodo_id", periodo_id).execute().data or []
    ocupados = set()
    for r in r_a + r_b:
        g = (r.get("grupo") or "").strip().upper()
        if g:
            ocupados.add(g)

    for letra in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        for num in range(1, 100):
            candidato = f"{num:02d}{letra}"
            if candidato not in ocupados:
                return candidato
    return None


def calcular_status(fecha_ini, fecha_fin):
    """Devuelve 'A' si hoy cae dentro del rango de fechas, 'R' en otro caso.
    Si no hay fechas, asume 'A'."""
    if not fecha_ini or not fecha_fin:
        return "A"
    hoy = date.today()
    if isinstance(fecha_ini, str):
        try:
            fecha_ini = date.fromisoformat(fecha_ini)
        except Exception:
            return "A"
    if isinstance(fecha_fin, str):
        try:
            fecha_fin = date.fromisoformat(fecha_fin)
        except Exception:
            return "A"
    return "A" if fecha_ini <= hoy <= fecha_fin else "R"


def generar_clave_materia_unica(client):
    """Genera una clave de materia formato 'MAN0000A' (MAN + 4 dígitos + una letra)."""
    existentes = client.table("materias").select("id").like("id", "MAN%").execute().data or []
    ocupados = set(m["id"].upper() for m in existentes if m.get("id"))

    for letra in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        for num in range(0, 10000):
            candidato = f"MAN{num:04d}{letra}"
            if candidato not in ocupados:
                return candidato
    return None


def generar_clave_maestro_unica(client):
    """Genera una clave de maestro (número). Empieza en 1 y va subiendo.
    Los maestros reales de Banner empiezan en 13,000+ así que 1-9999 son seguros para manuales."""
    existentes = client.table("maestros").select("clave").execute().data or []
    ocupados = set(m["clave"] for m in existentes if m.get("clave") is not None)

    candidato = 1
    while candidato < 10000:
        if candidato not in ocupados:
            return candidato
        candidato += 1
    return None


def obtener_materia_evento(client, nombre, semanas=None):
    """Los eventos no tienen materia, pero cada clase necesita una. Se usa una clave EVT####
    con el nombre del evento (se reutiliza si ya existe un evento con el mismo nombre)."""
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


def calcular_semanas(fecha_ini, fecha_fin):
    """Calcula semanas del curso a partir de las fechas. None si falta alguna."""
    if not fecha_ini or not fecha_fin:
        return None
    from datetime import date as _date
    if isinstance(fecha_ini, str):
        try:
            fecha_ini = _date.fromisoformat(fecha_ini)
        except Exception:
            return None
    if isinstance(fecha_fin, str):
        try:
            fecha_fin = _date.fromisoformat(fecha_fin)
        except Exception:
            return None
    dias = (fecha_fin - fecha_ini).days
    if dias <= 0:
        return None
    return round(dias / 7)


encabezado("Agregar clase", "Crea una clase nueva manualmente", "➕")

# Solo administrador y moderador pueden usar esta página (además del filtro del menú)
if st.session_state.get("rol") not in ("admin", "moderador"):
    st.error("🔒 Solo el administrador y el moderador pueden usar esta página.")
    st.stop()

client = get_client()
usuario_actual = st.session_state.get("usuario", "editor_web")


@st.cache_data(ttl=300)
def cargar_catalogos():
    maestros = client.table("maestros").select("clave, nombre_completo").order("nombre_completo").execute().data
    salones = client.table("salones").select("codigo, descripcion, capacidad, tipo_uso_codigo, tipo_uso_descripcion").order("codigo").execute().data
    materias = client.table("materias").select("id, descripcion, semanas_curso").execute().data
    periodos = (client.table("periodos_con_estado")
                .select("id, descripcion, estado")
                .eq("estado", "activo")
                .order("id", desc=True).execute().data)
    carreras = client.table("carreras").select("id, nombre_banner, nivel_id").order("nombre_banner").execute().data
    return maestros, salones, materias, periodos, carreras


maestros, salones, materias, periodos, carreras = cargar_catalogos()
salones = completar_capacidades(salones)
capacidad_por_salon = {s["codigo"]: (int(s["capacidad"]) if s.get("capacidad") else None) for s in salones}
maestros_dict = {m["clave"]: m["nombre_completo"] for m in maestros}
materias_dict = {m["id"]: m["descripcion"] for m in materias}
materias_semanas = {m["id"]: m.get("semanas_curso") for m in materias}
salon_codigos = [s["codigo"] for s in salones]
salon_opciones = [""] + salon_codigos
maestro_claves = [None] + [m["clave"] for m in maestros]
materia_ids = [None] + sorted([m["id"] for m in materias], key=lambda i: materias_dict.get(i, "").upper())
carrera_ids = [None] + [c["id"] for c in carreras]
carrera_label = {c["id"]: f"{c['nombre_banner']} · {c['nivel_id']}" for c in carreras}

# Aplicar selección pendiente (cuando se acaba de crear materia/maestro nuevo)
for pend, target in [("_nueva_materia", "ag_materia"), ("_nuevo_maestro", "ag_maestro")]:
    if pend in st.session_state:
        st.session_state[target] = st.session_state.pop(pend)
        if target == "ag_materia":
            st.session_state["_materia_extra"] = st.session_state[target]
            st.session_state["_carreras_sugeridas"] = []

def carreras_de_materia(materia_id):
    """Carreras en las que ya se imparte la materia, de más a menos clases (activas y archivadas)."""
    from collections import Counter
    if not materia_id:
        return []
    cuenta = Counter()
    for tabla in ("clases", "clases_archivadas"):
        try:
            filas = (client.table(tabla).select("carrera_id").eq("materia_id", materia_id)
                     .execute().data) or []
        except Exception:
            filas = []
        cuenta.update(f["carrera_id"] for f in filas if f.get("carrera_id"))
    return [c for c, _ in cuenta.most_common() if c in carrera_label]


@st.cache_data(ttl=300)
def materias_de_periodo(periodo_id):
    """Materias que tienen clases (activas o archivadas) en el periodo."""
    ids = set()
    if not periodo_id:
        return ids
    for tabla in ("clases", "clases_archivadas"):
        inicio, tam = 0, 1000
        while True:
            try:
                filas = (client.table(tabla).select("materia_id").eq("periodo_id", periodo_id)
                         .order("crn").range(inicio, inicio + tam - 1).execute().data) or []
            except Exception:
                filas = []
            ids.update(f["materia_id"] for f in filas if f.get("materia_id"))
            if len(filas) < tam:
                break
            inicio += tam
    return ids


def _al_elegir_materia():
    """Al elegir materia, pone sola la carrera que le corresponde (la más común de esa clave)."""
    sugeridas = carreras_de_materia(st.session_state.get("ag_materia"))
    st.session_state["_carreras_sugeridas"] = sugeridas
    if sugeridas:
        st.session_state["ag_carrera"] = sugeridas[0]


def buscar_clase_por_crn(crn_buscar, periodo_id):
    """Busca un CRN para traer materia y docente. Primero en el periodo elegido
    (activas y archivadas); si no está, en otros periodos (el más reciente)."""
    if not crn_buscar:
        return None, None
    campos = "crn, periodo_id, materia_id, maestro_clave, carrera_id, grupo"
    for tabla, origen in (("clases", "activa"), ("clases_archivadas", "archivada")):
        try:
            filas = (client.table(tabla).select(campos).eq("crn", int(crn_buscar))
                     .eq("periodo_id", periodo_id).limit(1).execute().data) or []
        except Exception:
            filas = []
        if filas:
            return filas[0], f"mismo_periodo_{origen}"
    for tabla in ("clases", "clases_archivadas"):
        try:
            filas = (client.table(tabla).select(campos).eq("crn", int(crn_buscar))
                     .order("periodo_id", desc=True).limit(1).execute().data) or []
        except Exception:
            filas = []
        if filas:
            return filas[0], "otro_periodo"
    return None, None


def _al_cambiar_crn():
    """Al escribir el CRN (o cambiar el periodo), trae sola la materia y el docente."""
    crn_v = st.session_state.get("ag_crn")
    st.session_state.pop("_crn_info", None)
    if not crn_v:
        return
    fila, origen = buscar_clase_por_crn(crn_v, st.session_state.get("ag_periodo"))
    if not fila:
        st.session_state["_crn_info"] = ("nuevo", int(crn_v), None)
        return
    if fila.get("materia_id") in materias_dict:
        st.session_state["ag_materia"] = fila["materia_id"]
        st.session_state["_materia_extra"] = fila["materia_id"]
        _al_elegir_materia()
    if fila.get("carrera_id") in carrera_label:
        st.session_state["ag_carrera"] = fila["carrera_id"]
    if fila.get("maestro_clave") in maestros_dict:
        st.session_state["ag_maestro"] = fila["maestro_clave"]
    elif fila.get("maestro_clave") is None:
        st.session_state["ag_maestro"] = None
    st.session_state["_crn_info"] = (origen, int(crn_v), fila)


# 1. Datos principales
st.subheader("1️⃣ Datos de la clase")
col1, col2, col3 = st.columns(3)
with col1:
    periodo_label = {p["id"]: etiqueta_periodo(p["id"], p.get("descripcion")) for p in periodos}
    periodo_sel = st.selectbox("Periodo *", [p["id"] for p in periodos], on_change=_al_cambiar_crn,
                               format_func=lambda x: periodo_label.get(x, str(x)), key="ag_periodo")
    tipo_alta = st.selectbox("Tipo de alta *", [None] + TIPOS_ALTA, key="ag_tipo_alta",
                             format_func=lambda t: "— Elige el tipo de alta —" if t is None else t)
    crn_obligatorio = tipo_alta == TIPO_NUEVA_MATERIA
    if tipo_alta == TIPO_EVENTO:
        # Eventos: sin CRN a la vista (se genera solo)
        crn = None
        st.caption("🔢 El CRN del evento se genera automáticamente.")
    else:
        crn = st.number_input("CRN *" if crn_obligatorio else "CRN (opcional, si lo dejas vacío se genera solo)",
                              min_value=1, step=1, value=None,
                              placeholder="Ej. 25001", key="ag_crn", on_change=_al_cambiar_crn,
                              help="Si el CRN ya existe, se llenan solos la materia y el docente (puedes cambiarlos).")
        _info = st.session_state.get("_crn_info")
        if crn and _info and _info[1] == int(crn):
            _origen, _, _fila = _info
            if _origen == "nuevo":
                st.caption("🆕 CRN nuevo: elige materia y docente.")
            else:
                _mat = materias_dict.get(_fila.get("materia_id"), _fila.get("materia_id") or "—")
                _doc = maestros_dict.get(_fila.get("maestro_clave"), "Sin docente")
                if _origen == "mismo_periodo_activa":
                    st.warning(f"⚠️ El CRN {int(crn)} ya existe en este periodo ({_mat} · {_doc}). "
                               "Para cambiarlo usa 'Editar Clases'.")
                elif _origen == "mismo_periodo_archivada":
                    st.info(f"📦 El CRN {int(crn)} está archivado en este periodo. Se trajeron materia y docente: "
                            f"{_mat} · {_doc}.")
                else:
                    st.info(f"↩️ Se trajeron materia y docente del CRN {int(crn)} en el periodo "
                            f"{_fila.get('periodo_id')}: {_mat} · {_doc}. Puedes cambiarlos.")
with col2:
    es_evento = tipo_alta == TIPO_EVENTO
    nombre_evento = ""
    responsable_evento = ""
    if es_evento:
        # Un evento no lleva materia: se desactiva el campo y se pide el nombre del evento.
        st.selectbox("Materia", ["— No aplica para eventos —"], disabled=True, key="ag_materia_evento")
        nombre_evento = st.text_input("Nombre del evento *", key="ag_evento_nombre",
                                      placeholder="Ej. Congreso de Ingeniería").strip()
        responsable_evento = st.text_input("Responsable del evento *", key="ag_evento_responsable",
                                           placeholder="Nombre de quien organiza").strip()
        materia_sel = None
    else:
        ver_todas_materias = st.checkbox("Ver todas las materias del catálogo", key="ag_todas_materias",
                                         help="Por defecto solo aparecen las materias que ya tienen clases en el periodo elegido.")
        if ver_todas_materias:
            opciones_materia = materia_ids
        else:
            _del_periodo = materias_de_periodo(periodo_sel)
            # Excepción: la materia que trajo el CRN o la que se acaba de crear
            _extra = st.session_state.get("_materia_extra")
            opciones_materia = [None] + [m for m in materia_ids[1:] if m in _del_periodo or m == _extra]
            if not _del_periodo:
                st.caption("ℹ️ Este periodo aún no tiene clases cargadas; activa 'Ver todas las materias'.")
        if st.session_state.get("ag_materia") not in opciones_materia:
            st.session_state["ag_materia"] = None
        materia_sel = st.selectbox("Materia *", opciones_materia, key="ag_materia", on_change=_al_elegir_materia,
                                   format_func=lambda i: "— Elige materia —" if i is None else f"{i} · {materias_dict.get(i, '')}")
        # "Materia nueva" solo aparece mientras no se haya elegido una materia
        if materia_sel is None:
            with st.expander("➕ Materia nueva (si no está en la lista)"):
                st.caption("💡 La clave se genera automáticamente. Solo escribe el nombre.")
                nm_desc = st.text_input("Nombre de la materia", key="nm_desc").strip()
                if st.button("Agregar materia"):
                    if not nm_desc:
                        st.error("El nombre de la materia es obligatorio.")
                    else:
                        nueva_clave = generar_clave_materia_unica(client)
                        if nueva_clave is None:
                            st.error("No se pudo generar una clave automática.")
                        else:
                            # Semanas se calculan de las fechas del formulario principal (si el usuario ya las puso)
                            sem = calcular_semanas(st.session_state.get("ag_fi"), st.session_state.get("ag_ff"))
                            client.table("materias").insert({
                                "id": nueva_clave, "descripcion": nm_desc,
                                "semanas_curso": sem,
                            }).execute()
                            st.session_state["_nueva_materia"] = nueva_clave
                            st.cache_data.clear()
                            st.success(f"✅ Materia '{nm_desc}' creada con clave {nueva_clave}.")
                            st.rerun()
with col3:
    if es_evento:
        # Eventos: sin maestro
        maestro = None
        st.caption("👤 Los eventos no llevan maestro; se registra el responsable.")
    else:
        maestro = st.selectbox("Maestro", maestro_claves, key="ag_maestro",
                               format_func=lambda c: "— Sin maestro —" if c is None else maestros_dict.get(c, str(c)))
        with st.expander("➕ Maestro nuevo (si no está en la lista)"):
            st.caption("💡 La clave se genera automáticamente. Solo escribe el nombre.")
            mn_nombre = st.text_input("Nombre completo", key="mn_nombre").strip()
            if st.button("Agregar maestro"):
                if not mn_nombre:
                    st.error("El nombre del maestro es obligatorio.")
                else:
                    nueva_clave = generar_clave_maestro_unica(client)
                    if nueva_clave is None:
                        st.error("No se pudo generar una clave automática.")
                    else:
                        client.table("maestros").insert({
                            "clave": nueva_clave, "nombre_completo": mn_nombre, "activo": True,
                        }).execute()
                        st.session_state["_nuevo_maestro"] = nueva_clave
                        st.cache_data.clear()
                        st.success(f"✅ Maestro '{mn_nombre}' creado con clave {nueva_clave}.")
                        st.rerun()

col4, col5, col6 = st.columns(3)
with col4:
    carrera_sel = st.selectbox("Carrera", carrera_ids, key="ag_carrera",
                               format_func=lambda i: "— Sin carrera (multi) —" if i is None else carrera_label.get(i, str(i)))
    _sug = st.session_state.get("_carreras_sugeridas")
    if materia_sel and _sug is not None:
        if not _sug:
            st.caption("ℹ️ Esta materia no tiene clases previas con carrera; elígela a mano.")
        elif len(_sug) > 1:
            st.caption("ℹ️ Se eligió la carrera más común para esta materia. También se imparte en: "
                       + ", ".join(carrera_label[c] for c in _sug[1:4]) + ("…" if len(_sug) > 4 else ""))
with col5:
    grupo = st.text_input("Grupo (opcional, si lo dejas vacío se genera solo)", key="ag_grupo")
with col6:
    capacidad = st.number_input("Capacidad requerida (alumnos) *", min_value=1, step=1, value=None,
                                placeholder="Ej. 30", key="ag_capacidad",
                                help="No se podrá asignar un salón con menos lugares que este número.")
    st.caption("💡 Status e inscritos se establecen automáticamente.")
    inscritos = 0

es_reposicion = tipo_alta == TIPO_REPOSICION
dia_reposicion = None
if es_reposicion:
    # Reposición / adelanto: la clase es de UNA sola fecha
    fecha_unica = st.date_input("Fecha de la reposición / adelanto *", value=None, key="ag_fecha_unica",
                                help="La clase solo existe ese día. Los horarios deben ser de ese día de la semana.")
    fi = ff = fecha_unica
    if fecha_unica:
        dia_reposicion = DIAS[fecha_unica.weekday()]
        st.caption(f"📅 Solo se pueden capturar horarios del **{dia_reposicion}** "
                   f"{fecha_unica.strftime('%d/%m/%Y')}; la disponibilidad del salón se revisa solo en esa fecha.")
else:
    col_fi, col_ff = st.columns(2)
    with col_fi:
        fi = st.date_input("Fecha inicio", value=None, key="ag_fi")
    with col_ff:
        ff = st.date_input("Fecha fin", value=None, key="ag_ff")

# 2. Horarios
st.subheader("2️⃣ Horarios")
st.caption("💡 Para borrar un renglón: márcalo con la casilla de la izquierda y presiona el 🗑️ que aparece arriba a la derecha. "
           "Para elegir día/hora/salón: **doble click** sobre la celda.")

with st.expander("➕ Escenario (salón): consultar, dar de alta o corregir datos"):
    st.caption("💡 Da de alta el salón aquí y luego elígelo en la columna **Salón** de la tabla de abajo.")
    creado = formulario_salon_nuevo(client, {s["codigo"]: s for s in salones}, key_prefix="ag_salon_nuevo")
    if creado:
        st.session_state["_salon_creado"] = creado
        st.rerun()
if "_salon_creado" in st.session_state:
    st.success(f"✅ Escenario {st.session_state.pop('_salon_creado')} guardado. Ya aparece en la columna Salón.")

# Iniciar el df con dtypes explícitos para que Streamlit respete los SelectboxColumn
# (con dtype 'object' por default, la columna "Día" cae a texto libre y pierde el dropdown).
df_h = pd.DataFrame({
    "Día":     pd.Series([], dtype="string"),
    "Inicio":  pd.Series([], dtype="string"),
    "Fin":     pd.Series([], dtype="string"),
    "Salón":   pd.Series([], dtype="string"),
    "Virtual": pd.Series([], dtype="boolean"),
})

h_edit = st.data_editor(
    df_h, num_rows="dynamic", width="stretch", key="ag_hor",
    column_config={
        "Día": st.column_config.SelectboxColumn("Día", options=[dia_reposicion] if dia_reposicion else DIAS,
                                                required=True),
        "Inicio": st.column_config.SelectboxColumn("Inicio ⌄", options=HORAS_OPCIONES,
                                                    help="Doble click para abrir el menú de horas (cada 30 min)"),
        "Fin": st.column_config.SelectboxColumn("Fin ⌄", options=HORAS_OPCIONES,
                                                 help="Doble click para abrir el menú de horas (cada 30 min)"),
        "Salón": st.column_config.SelectboxColumn(
            "Salón", options=salon_opciones,
            help="Abajo verás la capacidad y la disponibilidad del salón elegido."),
        "Virtual": st.column_config.CheckboxColumn("Virtual"),
    },
)

# Disponibilidad del salón: qué está ocupado en el rango de fechas de la clase que estás creando.
# Se busca por traslape de fechas (no por periodo administrativo), porque un salón físico
# solo puede estar en un lugar a la vez, sin importar de qué periodo sean las otras clases.
def mostrar_disponibilidad(salon):
    if not fi or not ff:
        st.warning(f"⚠️ Para ver la disponibilidad de {salon}, pon arriba la fecha de inicio y de fin.")
        return
    try:
        hors = client.rpc("disponibilidad_de_salon", {
            "p_salon": salon,
            "p_fecha_ini": fi.isoformat(),
            "p_fecha_fin": ff.isoformat(),
        }).execute().data or []
    except Exception as e:
        st.error(f"No se pudo consultar la disponibilidad de {salon}: {e}")
        return
    if not hors:
        st.success(f"🟢 {salon} está libre entre {fi.isoformat()} y {ff.isoformat()}.")
        return
    df_grid, _ = construir_horario_cuadricula(hors, etiqueta_extra="salon")
    if df_grid is not None and not df_grid.empty:
        st.caption(f"Horario ocupado de {salon} entre {fi.isoformat()} y {ff.isoformat()}. "
                   f"Las celdas con — están libres. (Incluye clases de cualquier periodo cuyas fechas se traslapen.)")
        st.dataframe(df_grid, width="stretch", hide_index=True,
                     height=38 + len(df_grid) * 38 + 3)


# En cuanto se elige un salón en la tabla, se despliega solo su disponibilidad.
salones_en_tabla = []
for _, _row in h_edit.iterrows():
    _s = _texto(_row.get("Salón"))
    if _s and not _check(_row.get("Virtual")) and _s not in salones_en_tabla:
        salones_en_tabla.append(_s)
for _s in salones_en_tabla:
    _cap_s = capacidad_por_salon.get(_s)
    st.markdown(f"**🔎 Disponibilidad de {_s}** · capacidad: {_cap_s if _cap_s else 'sin registrar'}")
    if capacidad and _cap_s and _cap_s < int(capacidad):
        st.error(f"⛔ {_s} tiene {_cap_s} lugares y la clase requiere {int(capacidad)}. Elige otro salón.")
    mostrar_disponibilidad(_s)

with st.expander("🔎 Ver disponibilidad de otro salón (para saber qué horarios están libres)"):
    ver_salon = st.selectbox("Salón a revisar", [""] + salon_codigos, key="ag_ver_salon")
    if ver_salon:
        mostrar_disponibilidad(ver_salon)

# Vista tradicional de la clase que estás creando
materia_nombre = nombre_evento if es_evento else (materias_dict.get(materia_sel, "") if materia_sel else "")
preview = []
for _, row in h_edit.iterrows():
    dia = _texto(row.get("Día"))
    ini = _texto(row.get("Inicio"))
    fin = _texto(row.get("Fin"))
    if dia in DIAS and _valida_hora(ini) and _valida_hora(fin) and _minutos(ini) < _minutos(fin):
        preview.append({"dia_semana": dia, "hora_inicio": _norm(ini), "hora_fin": _norm(fin),
                        "salon_codigo": _texto(row.get("Salón")) or None,
                        "es_virtual": _check(row.get("Virtual")), "materia_nombre": materia_nombre})
if preview:
    st.markdown("**Vista tradicional del horario de esta clase**")
    df_g2, _ = construir_horario_cuadricula(preview, etiqueta_extra="salon")
    if df_g2 is not None and not df_g2.empty:
        st.dataframe(df_g2, width="stretch", hide_index=True, height=38 + len(df_g2) * 38 + 3)

# 3. Crear
st.divider()
# Tipo de escenario permitido por materia (catálogo SZATUSO)
_requisitos = cargar_requisitos(client) or {}
_codigos_por_salon = {s["codigo"]: codigos_de_salon(s.get("tipo_uso_codigo")) for s in salones}
permitir_otro_tipo = False
if st.session_state.get("rol") == "admin":
    permitir_otro_tipo = st.checkbox("Permitir un salón de tipo no autorizado para esta materia (excepción)",
                                     key="ag_excepcion_tipo")

if st.button("➕ Crear clase", type="primary"):
    problemas = []  # (qué está mal, cómo arreglarlo)

    if es_reposicion and not fi:
        problemas.append(("Falta la fecha de la reposición / adelanto.", "Elige la fecha en que se dará la clase."))
    if tipo_alta is None:
        problemas.append(("No elegiste el tipo de alta.",
                          "Elige: " + ", ".join(TIPOS_ALTA) + "."))
    if crn_obligatorio and not crn:
        problemas.append(("Para una nueva materia el CRN es obligatorio.", "Escribe el CRN de Banner."))
    # Si no puso CRN (y no es obligatorio), generarlo automáticamente
    elif not crn:
        crn = generar_crn_unico(client, periodo_sel)
        if crn is None:
            problemas.append(("No se pudo generar un CRN automático.", "Escribe uno a mano."))
        else:
            st.info(f"CRN generado automáticamente: **{crn}**")

    # Si no puso grupo, generarlo automáticamente
    if not grupo or not str(grupo).strip():
        grupo = generar_grupo_unico(client, periodo_sel)
        if grupo is None:
            problemas.append(("No se pudo generar un grupo automático.", "Escribe uno a mano."))
        else:
            st.info(f"Grupo generado automáticamente: **{grupo}**")

    if es_evento:
        if not nombre_evento:
            problemas.append(("No escribiste el nombre del evento.", "Escríbelo en 'Nombre del evento'."))
        if not responsable_evento:
            problemas.append(("No escribiste el responsable del evento.", "Escríbelo en 'Responsable del evento'."))
    elif materia_sel is None:
        problemas.append(("No elegiste materia.", "Selecciona una materia (o créala con el botón ➕)."))
    if crn and client.table("clases").select("crn").eq("crn", int(crn)).eq("periodo_id", periodo_sel).execute().data:
        problemas.append((f"El CRN {int(crn)} ya existe en el periodo {periodo_sel}.",
                          "Usa la página 'Editar Clases', o cambia el CRN."))
    if not capacidad:
        problemas.append(("Falta la capacidad requerida.", "Escribe cuántos alumnos necesita la clase."))
    if fi and ff and ff < fi:
        problemas.append(("La fecha de fin es anterior a la de inicio.",
                          "Corrige las fechas: la de fin debe ser igual o posterior a la de inicio."))

    filas = []
    for n, (_, row) in enumerate(h_edit.iterrows(), start=1):
        dia = _texto(row.get("Día"))
        ini = _texto(row.get("Inicio"))
        fin = _texto(row.get("Fin"))
        if not dia and not ini and not fin:
            continue
        if dia not in DIAS:
            problemas.append((f"Renglón {n} de horarios: falta el día.", "Elige un día de la lista."))
        elif dia_reposicion and dia != dia_reposicion:
            problemas.append((f"Renglón {n} de horarios: {dia} no coincide con la fecha de la reposición.",
                              f"La reposición es el {dia_reposicion} {fi.strftime('%d/%m/%Y')}; usa solo ese día."))
        elif not _valida_hora(ini) or not _valida_hora(fin):
            problemas.append((f"Renglón {n} de horarios: hora mal escrita ('{ini}' - '{fin}').",
                              "Elige las horas del menú desplegable."))
        elif _minutos(ini) >= _minutos(fin):
            problemas.append((f"Renglón {n} ({dia}): el inicio no es menor que el fin.",
                              "Pon la hora de inicio antes que la de fin."))
        else:
            filas.append({"crn": int(crn), "periodo_id": periodo_sel, "dia_semana": dia,
                          "hora_inicio": _norm(ini), "hora_fin": _norm(fin),
                          "salon_codigo": _texto(row.get("Salón")) or None,
                          "es_virtual": _check(row.get("Virtual"))})

    # Validación: al menos un horario válido es obligatorio
    if not filas:
        problemas.append(("Falta agregar al menos un horario.",
                          "Agrega mínimo un renglón con día, hora de inicio y hora de fin."))

    if problemas:
        st.error("No se puede crear todavía. Revisa esto:")
        for que, como in problemas:
            st.markdown(f"- **{que}** → {como}")
        st.stop()

    # Revisar que el salón sea de un tipo permitido para la materia
    malos_tipo = problemas_tipo_salon(filas, materia_sel, _requisitos, _codigos_por_salon)
    if malos_tipo and not permitir_otro_tipo:
        st.error("🧪 No se guardó: hay salones que no son del tipo permitido para esta materia:")
        for que, como in malos_tipo:
            st.markdown(f"- **{que}** → {como}")
        st.stop()
    elif malos_tipo:
        st.warning("Se guardará como excepción: " + "; ".join(q for q, _ in malos_tipo))

    # Revisar que el salón tenga lugar para la capacidad requerida (sin excepciones)
    malos_cap = problemas_capacidad(filas, capacidad, capacidad_por_salon)
    if malos_cap:
        st.error("👥 No se guardó: el salón no tiene la capacidad requerida:")
        for que, como in malos_cap:
            st.markdown(f"- **{que}** → {como}")
        st.stop()

    # Revisar que el salón no esté ya ocupado a esa hora (choque real)
    choques = []
    for f in filas:
        if f["salon_codigo"] and not f["es_virtual"]:
            ocupado = client.rpc("choques_de_horario", {
                "p_salon": f["salon_codigo"], "p_dia": f["dia_semana"],
                "p_ini": f["hora_inicio"], "p_fin": f["hora_fin"],
                "p_periodo": periodo_sel,
                "p_fecha_ini": fi.isoformat() if fi else None,
                "p_fecha_fin": ff.isoformat() if ff else None,
                "p_excluir_crn": None,
            }).execute().data
            for o in (ocupado or []):
                choques.append((f, o))

    if choques:
        st.error("🚨 No se creó: ese salón ya está ocupado a esa hora (habría choque):")
        choques.sort(key=lambda par: (par[0]["dia_semana"], par[1]["hora_inicio"]))
        for f, o in choques:
            st.markdown(f"- **{f['dia_semana']} {f['hora_inicio'][:5]}–{f['hora_fin'][:5]}** en "
                        f"**{f['salon_codigo']}** ya lo usa **CRN {o['crn']} · {o['materia']}** "
                        f"({o['hora_inicio'][:5]}–{o['hora_fin'][:5]})")
        st.info("Cambia el salón o la hora en la tabla de horarios y vuelve a intentar.")
        st.stop()

    # Eventos: la base pide una materia, así que el evento se guarda como una "materia" EVT con su nombre
    if es_evento:
        try:
            materia_sel = obtener_materia_evento(client, f"{nombre_evento} (RESP. {responsable_evento})",
                                                 calcular_semanas(fi, ff))
        except Exception as e:
            st.error(f"❌ No se pudo registrar el evento: {e}")
            st.stop()

    # Calcular status según fechas
    status = calcular_status(fi, ff)

    try:
        ahora = datetime.now().isoformat()
        _extra_cols = {"tipo_alta": tipo_alta} if existe(client, "clases", "tipo_alta") else {}
        client.table("clases").insert({
            **_extra_cols,
            "crn": int(crn), "periodo_id": periodo_sel, "grupo": grupo or None,
            "materia_id": materia_sel, "maestro_clave": maestro, "carrera_id": carrera_sel,
            "status": status, "capacidad_materia": int(capacidad), "inscritos": int(inscritos),
            "vacantes": int(capacidad) - int(inscritos),
            "fecha_inicio": fi.isoformat() if fi else None,
            "fecha_fin": ff.isoformat() if ff else None,
            "semanas_curso": calcular_semanas(fi, ff) or materias_semanas.get(materia_sel),
            "creado_por": usuario_actual, "creado_en": ahora,
            "modificado_por": usuario_actual, "modificado_en": ahora,
        }).execute()
        if filas:
            client.table("horarios").insert(filas).execute()
        registrar(client, "AGREGAR", "CLASE",
                  f"{tipo_alta} · "
                  + (f"{nombre_evento} · responsable: {responsable_evento}" if es_evento
                     else str(materias_dict.get(materia_sel, materia_sel)))
                  + f" · grupo {grupo}",
                  crn=crn, periodo_id=periodo_sel)
        st.success(f"✅ Clase {int(crn)} creada (status: {status}). Ya aparece en todo el sistema.")
    except Exception as e:
        st.error(f"❌ No se pudo crear: {e}")
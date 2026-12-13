"""
Cálculos de ocupación de escenarios (salones) y requisitos de tipo de salón por materia.
Lo usan la página "Ocupación de escenarios" y las validaciones de Agregar/Editar clase.
"""
import re
import streamlit as st

DIAS_SEMANA = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO"]
DIAS_CORTOS = {"LUNES": "Lun", "MARTES": "Mar", "MIERCOLES": "Mié", "JUEVES": "Jue",
               "VIERNES": "Vie", "SABADO": "Sáb", "DOMINGO": "Dom"}

# Turnos (minutos desde 00:00). Ajustar aquí si el campus usa otros cortes.
TURNOS = {
    "Matutino": (7 * 60, 14 * 60),      # 07:00 – 14:00
    "Vespertino": (14 * 60, 18 * 60),   # 14:00 – 18:00
    "Nocturno": (18 * 60, 22 * 60),     # 18:00 – 22:00
}
UMBRAL_SATURADO = 85   # % o más
UMBRAL_SUBUTILIZADO = 30  # % o menos

SQL_REQUISITO = (
    "alter table materias add column if not exists tipos_uso_permitidos text;"
)


# ----------------------------------------------------------------------------
# Horas
# ----------------------------------------------------------------------------
def a_minutos(hora):
    partes = str(hora).split(":")
    return int(partes[0]) * 60 + int(partes[1])


def intervalo(h_ini, h_fin):
    """Devuelve (inicio, fin) en minutos. Banner guarda los fines como HH:59 / HH:29,
    así que se suma 1 minuto para que 07:00–08:59 cuente como 2 horas exactas."""
    ini, fin = a_minutos(h_ini), a_minutos(h_fin)
    if fin % 30 == 29:
        fin += 1
    return ini, fin


def unir_intervalos(intervalos):
    """Une intervalos traslapados para no contar dos veces el mismo tiempo (choques)."""
    res = []
    for ini, fin in sorted(intervalos):
        if res and ini <= res[-1][1]:
            res[-1] = (res[-1][0], max(res[-1][1], fin))
        else:
            res.append((ini, fin))
    return res


def minutos_en_rango(intervalos, r_ini, r_fin):
    return sum(max(0, min(fin, r_fin) - max(ini, r_ini)) for ini, fin in intervalos)


def edificio_de(codigo):
    """'11-F001' -> 'F'; '11-LAB02' -> 'LAB'. Si no se reconoce, 'Otros'."""
    m = re.match(r"^\d+-([A-Z]+)", str(codigo or "").upper())
    return m.group(1) if m else "Otros"


# ----------------------------------------------------------------------------
# Datos
# ----------------------------------------------------------------------------
def cargar_horarios_en_fecha(client, fecha):
    """Horarios con salón de las clases activas en la fecha dada (fecha_inicio <= fecha <= fecha_fin).
    Pagina de 1000 en 1000 porque Supabase corta ahí."""
    f = fecha.isoformat()
    out, inicio, tam = [], 0, 1000
    while True:
        lote = (client.table("horarios")
                .select("crn, periodo_id, dia_semana, hora_inicio, hora_fin, salon_codigo, es_virtual, "
                        "clases!inner(grupo, materia_id, fecha_inicio, fecha_fin, inscritos, "
                        "materias(descripcion))")
                .not_.is_("salon_codigo", "null")
                .lte("clases.fecha_inicio", f)
                .gte("clases.fecha_fin", f)
                .order("crn").order("periodo_id").order("dia_semana").order("hora_inicio")
                .range(inicio, inicio + tam - 1)
                .execute().data) or []
        out.extend(lote)
        if len(lote) < tam:
            break
        inicio += tam
    return [h for h in out if not h.get("es_virtual")]


def calcular_ocupacion(horarios, salones, dias):
    """Devuelve una lista de dicts por salón con % de ocupación total y por turno.
    salones: lista de dicts con codigo, capacidad, tipo_uso_descripcion."""
    por_salon_dia = {}
    for h in horarios:
        if h["dia_semana"] not in dias:
            continue
        clave = (h["salon_codigo"], h["dia_semana"])
        por_salon_dia.setdefault(clave, []).append(intervalo(h["hora_inicio"], h["hora_fin"]))

    filas = []
    for s in salones:
        cod = s["codigo"]
        fila = {"Salón": cod, "Edificio": edificio_de(cod), "Tipo": s.get("tipo_uso_descripcion") or "—",
                "Capacidad": s.get("capacidad") or 0}
        total_ocupado = total_disponible = 0
        for turno, (t_ini, t_fin) in TURNOS.items():
            ocupado = sum(minutos_en_rango(unir_intervalos(por_salon_dia.get((cod, d), [])), t_ini, t_fin)
                          for d in dias)
            disponible = (t_fin - t_ini) * len(dias)
            fila[f"% {turno}"] = round(100 * ocupado / disponible) if disponible else 0
            total_ocupado += ocupado
            total_disponible += disponible
        fila["Horas/semana"] = round(total_ocupado / 60, 1)
        fila["% Ocupación"] = round(100 * total_ocupado / total_disponible) if total_disponible else 0
        if fila["% Ocupación"] >= UMBRAL_SATURADO:
            fila["Estado"] = "🔴 Saturado"
        elif fila["% Ocupación"] <= UMBRAL_SUBUTILIZADO:
            fila["Estado"] = "🔵 Subutilizado"
        else:
            fila["Estado"] = "🟢 Normal"
        filas.append(fila)
    return filas


# ----------------------------------------------------------------------------
# Tipos de uso (escenario) permitidos por materia — catálogo SZATUSO de Banner
# ----------------------------------------------------------------------------
PATRON_TIPO = re.compile(r"^[A-Z]{1,4}\d{2,4}$")
# Variantes que aparecen escritas distinto en SZATUSO
ALIAS_TIPO = {"CC001": "CC01", "C001": "CC01", "CC002": "CC02", "DA008": "DA08",
              "ING014": "IN14", "ING04": "IN14"}
TIPOS_IGNORADOS = {"BB01"}  # virtual
# Nombres de los tipos de uso según SZATUSO (oct 2025), solo para mostrarlos en pantalla
DESC_TIPOS = {
    "CC01": "CENTRO DE COMPUTO",
    "CC02": "SALA DE MEDIOS DIGITALES",
    "CE01": "CENTRO EXTERNO",
    "CS01": "CAMARA DE GESELL",
    "CS02": "CEN DE EDUC Y DESARR HUMANO",
    "CS05": "GIMNASIO TERAPEUTICO",
    "CS06": "LAB DE ESTRUC Y FUNC HUMANA",
    "CS07": "LAB MULTIDISCIPLINARIO",
    "CS08": "LAB TECNICAS DIETETICAS",
    "CS09": "CEN DE SIMULACION",
    "CS10": "LAB DE MATERIALES DENTALES",
    "CS11": "LAB SIMULACION ANIMAL",
    "CS12": "LAB DE SIMULACION DENTAL",
    "CS13": "CLINICA UNIVERSITARIA",
    "CS14": "HOSPITAL VETERINARIO",
    "CS17": "CONSULTORIO SIMULADO",
    "CS18": "HOSPITAL SIMULADO",
    "CS19": "LAB DE ESTRUCTUR Y FUN ANIMAL",
    "CS21": "LAB DE NUTRICION",
    "CS22": "CLINICA ODONTOLOGICA",
    "CS23": "LAB DE HABILIDADES Y DESTREZAS",
    "CS24": "SIMULACION VERSATIL",
    "CS25": "QUIROFANO SIMULADO",
    "CS26": "LAB MULTIDISCIPLINARIO CS",
    "CS27": "LAB HABILID Y DESTREZAS ANIMAL",
    "CU01": "USO CULTURAL (DANZA)",
    "DA04": "TALL DE DIBUJO E ILUSTRACION",
    "DA08": "MODALAB",
    "DA10": "TALL DE MADERA",
    "DA11": "TALL DE PLAST Y VITROCERAMICO",
    "DA13": "LAB DE MAQUINAS Y MATERIALES",
    "DA17": "TALL DE COSTURA Y PATRONAJE",
    "DA20": "LAB DE DISEÑO MULTIMEDIA",
    "HG01": "COCINA DE APRENDIZAJE",
    "HG02": "HABITACION MODELO",
    "HG03": "COCINA DEMOSTRACION Y SERVICIO",
    "HG05": "RESTAURANTE ESCUELA",
    "IN08": "LAB DE HIDRAULICA",
    "IN09": "LAB DE MECANICA DE SUELOS",
    "IN14": "CEN DE COMPUTO AVANZADO",
    "IN15": "CEN MOCAPS Y REALIDAD VIRTUAL",
    "IN16": "ANALISIS Y ESTUDIO DE LA ENER",
    "IN17": "LAB D CIEN BSICS/D LA TIERRA",
    "IN19": "LAB DE INGENIERIA BASICA",
    "IN20": "LAB DE AUTOM AVANZADA",
    "IN21": "LAB DE SIM E INSTRU BIOMEDICA",
    "SA06": "SALON PUPITRE (TODOS NIVELES)",
    "SA07": "SALAS.COM",
    "SO03": "ESTUDIO DE TELEVISION",
    "SO05": "ESTUDIO DE FOTOGRAFIA DIGITAL",
    "SO06": "SALA DE JUICIOS ORALES",
    "TS01": "LAB DE SIMUL Y PERFORACION",
    "UN01": "LAB DE EXPERIM DE QUIMICA",
    "UN02": "LAB DE EXPERIM DE BIOLOGIA",
    "UN03": "LAB DE EXPERIM DE FISICA",
    "UN04": "LAB MULTIDISCIPLINARIO UNAM",
}


def nombre_tipo(codigo):
    return f"{codigo} · {DESC_TIPOS[codigo]}" if codigo in DESC_TIPOS else codigo


def normalizar_tipo(codigo, descripcion=None):
    """Devuelve el código de tipo de uso limpio, o None si no es válido.
    Algunas filas de SZATUSO traen código y descripción intercambiados."""
    c = str(codigo or "").strip().upper()
    if not PATRON_TIPO.match(c):
        d = str(descripcion or "").strip().upper()
        c = d if PATRON_TIPO.match(d) else ""
    c = ALIAS_TIPO.get(c, c)
    return c if c and c not in TIPOS_IGNORADOS else None


def leer_szatuso(archivo):
    """Lee el Excel SZATUSO y devuelve ({materia_id: [códigos]}, {código: descripción}).
    Solo toma filas de modalidad PRESENCIAL y une los tipos de todos los componentes
    (teoría, laboratorio, taller...), porque los horarios no distinguen el componente."""
    import pandas as pd
    df = pd.read_excel(archivo)
    if "Modalidad" in df.columns:
        df = df[df["Modalidad"].astype(str).str.upper().str.strip() == "PRESENCIAL"]
    permitidos, descripciones = {}, {}
    for _, row in df.iterrows():
        mat = str(row.get("Codigo Materia") or "").strip().upper()
        if not mat or mat == "NAN":
            continue
        for n in range(1, 7):
            cod = row.get(f"Tipo de uso{n}")
            desc = row.get(f"Desc_Tipo de uso{n}")
            if pd.isna(cod) and pd.isna(desc):
                continue
            c = normalizar_tipo(None if pd.isna(cod) else cod, None if pd.isna(desc) else desc)
            if not c:
                continue
            permitidos.setdefault(mat, set()).add(c)
            d = "" if pd.isna(desc) else str(desc).strip()
            if d and not PATRON_TIPO.match(d.upper()):
                descripciones.setdefault(c, d)
    return {m: sorted(v) for m, v in permitidos.items()}, descripciones


def codigos_de_salon(tipo_uso_codigo):
    return {ALIAS_TIPO.get(t.strip().upper(), t.strip().upper())
            for t in str(tipo_uso_codigo or "").split(",") if t.strip()}


CATALOGO_CSV = __import__("pathlib").Path(__file__).resolve().parent / "tipos_uso_por_materia.csv"


@st.cache_data
def cargar_catalogo_archivo():
    """Catálogo SZATUSO incluido en el código (app/utils/tipos_uso_por_materia.csv). {materia_id: set(códigos)}."""
    import csv
    out = {}
    try:
        with open(CATALOGO_CSV, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cods = codigos_de_salon(row.get("tipos_uso_permitidos"))
                if row.get("materia_id") and cods:
                    out[row["materia_id"].strip().upper()] = cods
    except FileNotFoundError:
        pass
    return out


@st.cache_data(ttl=120)
def cargar_requisitos_base(_client):
    """{materia_id: set(códigos)} guardados en la base. None si la columna aún no existe."""
    client = _client
    try:
        out, inicio, tam = {}, 0, 1000
        while True:
            lote = (client.table("materias").select("id, tipos_uso_permitidos")
                    .not_.is_("tipos_uso_permitidos", "null").order("id")
                    .range(inicio, inicio + tam - 1).execute().data) or []
            for d in lote:
                cods = codigos_de_salon(d.get("tipos_uso_permitidos"))
                if cods:
                    out[d["id"]] = cods
            if len(lote) < tam:
                break
            inicio += tam
        return out
    except Exception:
        return None


def cargar_requisitos(client):
    """Reglas vigentes: las del catálogo SZATUSO incluido en el código, y encima las que se
    hayan guardado en la base (si la columna existe), que tienen prioridad."""
    reglas = dict(cargar_catalogo_archivo())
    base = cargar_requisitos_base(client)
    if base:
        reglas.update(base)
    return reglas


def base_tiene_columna(client):
    return cargar_requisitos_base(client) is not None


def regla_aplicable(permitidos, codigos_campus):
    """Solo se aplica la regla si el campus tiene al menos un salón de algún tipo permitido;
    si no, la materia no se podría programar en ningún lado y se deja libre."""
    return bool(permitidos) and bool(permitidos & codigos_campus)


def salon_cumple(codigos_salon, permitidos):
    return not permitidos or bool(codigos_salon & permitidos)


def problemas_tipo_salon(filas, materia_id, requisitos, codigos_por_salon):
    """Lista de (qué está mal, cómo arreglarlo) para horarios en salones de un tipo no permitido."""
    permitidos = (requisitos or {}).get(materia_id)
    codigos_campus = set().union(*codigos_por_salon.values()) if codigos_por_salon else set()
    if not regla_aplicable(permitidos, codigos_campus):
        return []
    out = []
    for f in filas:
        cod = f.get("salon_codigo")
        if not cod or f.get("es_virtual"):
            continue
        if not salon_cumple(codigos_por_salon.get(cod, set()), permitidos):
            out.append((f"{f['dia_semana']} {f['hora_inicio'][:5]}: el salón {cod} "
                        f"(tipo {', '.join(sorted(codigos_por_salon.get(cod, set()))) or 'sin tipo'}) "
                        f"no está permitido para esta materia.",
                        f"Elige un salón de tipo {', '.join(sorted(permitidos & codigos_campus))}."))
    return out

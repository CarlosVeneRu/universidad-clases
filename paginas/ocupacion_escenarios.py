"""
Control de escenarios:
1. Reporte de ocupación por salón, edificio y turno (saturados / subutilizados).
2. Vista semanal por edificio: todos los salones del edificio a la vez, día por día.
3. Tipo de salón requerido por materia (p. ej. Química solo en laboratorio).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date
from io import BytesIO
import pandas as pd
import plotly.express as px
import streamlit as st

from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.capacidades import completar_capacidades
from app.utils.ocupacion import (
    DIAS_SEMANA, DIAS_CORTOS, TURNOS, UMBRAL_SATURADO, UMBRAL_SUBUTILIZADO, SQL_REQUISITO,
    cargar_horarios_en_fecha, calcular_ocupacion, edificio_de, intervalo,
    cargar_requisitos, base_tiene_columna, salon_cumple, regla_aplicable, codigos_de_salon, leer_szatuso, nombre_tipo,
)

ROJO, GRIS, NEGRO = "#D7282F", "#858584", "#000000"

encabezado("Ocupación de escenarios", "Uso de salones por edificio y turno, y reglas por materia", "🏫")

client = get_client()
rol = st.session_state.get("rol", "viewer")


@st.cache_data(ttl=300)
def cargar_salones():
    return (client.table("salones").select("codigo, capacidad, tipo_uso_codigo, tipo_uso_descripcion")
            .order("codigo").execute().data) or []


@st.cache_data(ttl=120)
def horarios_en(fecha_iso):
    return cargar_horarios_en_fecha(client, date.fromisoformat(fecha_iso))


salones = completar_capacidades(cargar_salones())
capacidad_por_salon = {x["codigo"]: x.get("capacidad") for x in salones}
codigos_por_salon = {s["codigo"]: codigos_de_salon(s.get("tipo_uso_codigo")) for s in salones}
codigos_campus = set().union(*codigos_por_salon.values()) if codigos_por_salon else set()
edificios = sorted({edificio_de(s["codigo"]) for s in salones})

c1, c2 = st.columns([1, 2])
with c1:
    fecha_ref = st.date_input("Fecha de referencia", value=date.today(), key="oc_fecha",
                              help="Se toman las clases que están vigentes en esta fecha (su inicio y fin la incluyen).")
with c2:
    incluir_sab = st.checkbox("Contar el sábado como día disponible", value=True, key="oc_sab")
dias = DIAS_SEMANA if incluir_sab else DIAS_SEMANA[:5]

horarios = horarios_en(fecha_ref.isoformat())
st.caption(f"{len(horarios)} bloques de clase presenciales con salón vigentes el {fecha_ref.strftime('%d/%m/%Y')}. "
           "Turnos: " + ", ".join(f"{t} {i // 60:02d}:00–{f // 60:02d}:00" for t, (i, f) in TURNOS.items()) + ".")

tab_rep, tab_vista, tab_req = st.tabs(["📊 Reporte de ocupación", "🗓️ Vista por edificio",
                                       "🧪 Tipo de escenario por materia"])

# =============================================================================
# 1. REPORTE DE OCUPACIÓN
# =============================================================================
with tab_rep:
    filas = calcular_ocupacion(horarios, salones, dias)
    df = pd.DataFrame(filas)
    if df.empty:
        st.info("No hay salones registrados.")
    else:
        f1, f2, f3 = st.columns(3)
        with f1:
            ed_sel = st.multiselect("Edificio", edificios, key="oc_ed")
        with f2:
            tipos = sorted(df["Tipo"].unique())
            tipo_sel = st.multiselect("Tipo de salón", tipos, key="oc_tipo")
        with f3:
            estado_sel = st.multiselect("Estado", ["🔴 Saturado", "🟢 Normal", "🔵 Subutilizado"], key="oc_estado")
        if ed_sel:
            df = df[df["Edificio"].isin(ed_sel)]
        if tipo_sel:
            df = df[df["Tipo"].isin(tipo_sel)]
        if estado_sel:
            df = df[df["Estado"].isin(estado_sel)]

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Salones", len(df))
        m5.metric("Capacidad total (lugares)", f"{int(pd.to_numeric(df['Capacidad'], errors='coerce').fillna(0).sum()):,}",
                  help="Suma de la capacidad de los salones filtrados (reporte integral de Banner o la base).")
        m2.metric("Ocupación promedio", f"{round(df['% Ocupación'].mean()) if len(df) else 0}%")
        m3.metric("Saturados", int((df["Estado"] == "🔴 Saturado").sum()),
                  help=f"{UMBRAL_SATURADO}% o más de las horas disponibles")
        m4.metric("Subutilizados", int((df["Estado"] == "🔵 Subutilizado").sum()),
                  help=f"{UMBRAL_SUBUTILIZADO}% o menos de las horas disponibles")

        # Por edificio y turno
        st.markdown("#### Por edificio y turno")
        cols_turno = [f"% {t}" for t in TURNOS]
        por_ed = df.groupby("Edificio")[cols_turno + ["% Ocupación"]].mean().round().astype(int).reset_index()
        por_ed.insert(1, "Salones", df.groupby("Edificio").size().values)
        por_ed.insert(2, "Capacidad total", pd.to_numeric(df["Capacidad"], errors="coerce").fillna(0)
                      .groupby(df["Edificio"]).sum().astype(int).values)
        largo = por_ed.melt(id_vars=["Edificio"], value_vars=cols_turno, var_name="Turno", value_name="%")
        largo["Turno"] = largo["Turno"].str.replace("% ", "", regex=False)
        fig = px.bar(largo, x="Edificio", y="%", color="Turno", barmode="group", text="%",
                     color_discrete_sequence=[ROJO, GRIS, NEGRO])
        fig.update_layout(height=380, yaxis_title="% de ocupación", yaxis_range=[0, 100],
                          legend_title_text="", margin=dict(t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(por_ed, use_container_width=True, hide_index=True)

        # Por salón
        st.markdown("#### Por salón")
        orden = st.radio("Ordenar por", ["Más ocupados primero", "Menos ocupados primero", "Código"],
                         horizontal=True, key="oc_orden")
        if orden == "Código":
            df = df.sort_values("Salón")
        else:
            df = df.sort_values("% Ocupación", ascending=(orden == "Menos ocupados primero"))
        columnas = ["Estado", "Salón", "Edificio", "Tipo", "Capacidad", "Horas/semana", "% Ocupación"] + cols_turno
        st.dataframe(
            df[columnas], use_container_width=True, hide_index=True,
            column_config={c: st.column_config.ProgressColumn(c, format="%d%%", min_value=0, max_value=100)
                           for c in ["% Ocupación"] + cols_turno},
        )

        buf = BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            df[columnas].to_excel(xw, sheet_name="Por salón", index=False)
            por_ed.to_excel(xw, sheet_name="Por edificio", index=False)
        st.download_button("📥 Descargar reporte en Excel", buf.getvalue(),
                           file_name=f"ocupacion_escenarios_{fecha_ref.isoformat()}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# =============================================================================
# 2. VISTA SEMANAL POR EDIFICIO
# =============================================================================
with tab_vista:
    if not edificios:
        st.info("No hay salones registrados.")
    else:
        v1, v2 = st.columns([1, 3])
        with v1:
            ed = st.selectbox("Edificio", edificios, key="vista_ed")
        with v2:
            dia = st.radio("Día", dias, format_func=lambda d: DIAS_CORTOS[d], horizontal=True, key="vista_dia")
        salones_ed = [s["codigo"] for s in salones if edificio_de(s["codigo"]) == ed]

        bloques = list(range(7 * 60, 22 * 60, 30))
        grid = {cod: ["" for _ in bloques] for cod in salones_ed}
        for h in horarios:
            if h["dia_semana"] != dia or h["salon_codigo"] not in grid:
                continue
            ini, fin = intervalo(h["hora_inicio"], h["hora_fin"])
            clase = h.get("clases") or {}
            nombre = ((clase.get("materias") or {}).get("descripcion") or "(sin materia)")[:22]
            texto = f"{nombre} · {clase.get('grupo') or ''} (CRN {h['crn']})"
            for i, b in enumerate(bloques):
                if ini < b + 30 and fin > b:
                    celda = grid[h["salon_codigo"]][i]
                    grid[h["salon_codigo"]][i] = f"⚠️ {celda} ║ {texto}" if celda else texto

        tabla = pd.DataFrame(grid, index=[f"{b // 60:02d}:{b % 60:02d}" for b in bloques])
        tabla.columns = [f"{c} ({capacidad_por_salon.get(c) or 's/c'})" for c in tabla.columns]
        tabla = tabla.replace("", "—")
        ocupadas = (tabla != "—").sum().sum()
        st.caption(f"Edificio **{ed}** · {DIAS_CORTOS[dia]} · {len(salones_ed)} salones · "
                   f"{round(100 * ocupadas / tabla.size) if tabla.size else 0}% de los bloques ocupados. "
                   "Entre paréntesis, la capacidad de cada salón. Las celdas con — están libres; ⚠️ marca un empalme.")

        def _color(v):
            if v == "—":
                return ""
            if str(v).startswith("⚠️"):
                return "background-color:#F6C6C8; color:#000"
            return "background-color:#FBE3E4; color:#000"

        st.dataframe(tabla.style.map(_color), use_container_width=True,
                     height=38 + len(tabla) * 35 + 3)

# =============================================================================
# 3. TIPO DE ESCENARIO PERMITIDO POR MATERIA (catálogo SZATUSO)
# =============================================================================
with tab_req:
    requisitos = cargar_requisitos(client)
    puede_editar = base_tiene_columna(client)
    if not puede_editar:
        st.info("Se está usando el catálogo SZATUSO (oct 2025) incluido en el sistema. Para poder ajustar "
                "materias o cargar un SZATUSO nuevo desde aquí, quien administre Supabase debe ejecutar "
                "una sola vez en **SQL Editor**:")
        st.code(SQL_REQUISITO, language="sql")
    if True:
        st.caption("Cada materia tiene los tipos de escenario donde se puede impartir (catálogo SZATUSO de Banner). "
                   "Agregar Clase y Editar Clases avisan y no dejan guardar si eliges un salón de otro tipo. "
                   "Se unen los tipos de todos los componentes (teoría, laboratorio, taller), porque el horario "
                   "no indica qué sesión es teoría y cuál laboratorio.")

        @st.cache_data(ttl=300)
        def cargar_materias():
            out, inicio = [], 0
            while True:
                lote = (client.table("materias").select("id, descripcion").order("id")
                        .range(inicio, inicio + 999).execute().data) or []
                out.extend(lote)
                if len(lote) < 1000:
                    return out
                inicio += 1000

        mat_nombre = {m["id"]: m["descripcion"] for m in cargar_materias()}
        opciones_tipo = sorted(codigos_campus | {c for v in requisitos.values() for c in v})

        if rol == "admin" and puede_editar:
            with st.expander("📥 Cargar tipos desde el archivo SZATUSO (Excel de Banner)"):
                arch = st.file_uploader("Archivo SZATUSO (.xlsx)", type=["xlsx"], key="req_szatuso")
                if arch is not None:
                    permitidos, _ = leer_szatuso(arch)
                    en_base = {m: v for m, v in permitidos.items() if m in mat_nombre}
                    cambian = {m: v for m, v in en_base.items() if set(v) != requisitos.get(m, set())}
                    a, b, c = st.columns(3)
                    a.metric("Materias en el archivo (presencial)", len(permitidos))
                    b.metric("Existen en el sistema", len(en_base))
                    c.metric("Cambian", len(cambian))
                    if cambian:
                        st.dataframe(pd.DataFrame([{"Materia": mat_nombre.get(m), "Clave": m,
                                                    "Tipos": ", ".join(v)} for m, v in list(cambian.items())[:200]]),
                                     use_container_width=True, hide_index=True, height=250)
                        if st.button(f"Aplicar {len(cambian)} cambio(s)", type="primary", key="req_aplicar"):
                            barra = st.progress(0.0)
                            errores = []
                            for n, (m, v) in enumerate(cambian.items(), start=1):
                                try:
                                    client.table("materias").update({"tipos_uso_permitidos": ",".join(v)}) \
                                        .eq("id", m).execute()
                                except Exception as e:
                                    errores.append(f"{m}: {str(e)[:60]}")
                                barra.progress(n / len(cambian))
                            st.cache_data.clear()
                            if errores:
                                st.error(f"{len(errores)} no se pudieron guardar: " + "; ".join(errores[:5]))
                            st.success(f"✅ Se actualizaron {len(cambian) - len(errores)} materias.")

        if rol in ("admin", "moderador") and puede_editar:
            st.markdown("#### Ajustar una materia")
            r1, r2 = st.columns([2, 3])
            with r1:
                mat_ids = sorted(mat_nombre, key=lambda i: str(mat_nombre.get(i, "")).upper())
                mat_sel = st.selectbox("Materia", [None] + mat_ids, key="req_mat",
                                       format_func=lambda i: "— Elige materia —" if i is None
                                       else f"{mat_nombre.get(i, '')} · {i}")
            with r2:
                actuales = sorted(requisitos.get(mat_sel, set()))
                sel = st.multiselect("Tipos de escenario permitidos (vacío = cualquiera)",
                                     sorted(set(opciones_tipo) | set(actuales)), default=actuales,
                                     format_func=nombre_tipo, key=f"req_tipos_{mat_sel}")
            if st.button("Guardar", type="primary", disabled=mat_sel is None, key="req_guardar"):
                client.table("materias").update({"tipos_uso_permitidos": ",".join(sorted(sel)) or None}) \
                    .eq("id", mat_sel).execute()
                st.cache_data.clear()
                st.success(f"✅ {mat_nombre.get(mat_sel)}: {', '.join(sorted(sel)) or 'cualquier salón'}.")
                st.rerun()

        # Clases vigentes en un salón de tipo no permitido
        malos = []
        for h in horarios:
            mat = (h.get("clases") or {}).get("materia_id")
            perm = requisitos.get(mat)
            if regla_aplicable(perm, codigos_campus) and \
                    not salon_cumple(codigos_por_salon.get(h["salon_codigo"], set()), perm):
                malos.append({"CRN": h["crn"], "Materia": mat_nombre.get(mat, mat),
                              "Día": DIAS_CORTOS.get(h["dia_semana"], h["dia_semana"]),
                              "Hora": f"{str(h['hora_inicio'])[:5]}–{str(h['hora_fin'])[:5]}",
                              "Salón": h["salon_codigo"],
                              "Tipo del salón": ", ".join(sorted(codigos_por_salon.get(h["salon_codigo"], set()))) or "—",
                              "Permitidos": ", ".join(sorted(perm & codigos_campus))})
        st.markdown("#### Clases programadas en un escenario no permitido")
        if malos:
            st.error(f"{len(malos)} bloque(s) no cumplen. Muévelos desde Editar Clases.")
            st.dataframe(pd.DataFrame(malos), use_container_width=True, hide_index=True)
        else:
            st.success("Todas las clases vigentes están en un tipo de escenario permitido.")

        st.markdown("#### Materias con tipos definidos")
        busca = st.text_input("Buscar materia", key="req_busca").strip().upper()
        tabla = [{"Materia": mat_nombre.get(i, i), "Clave": i, "Tipos permitidos": ", ".join(sorted(t)),
                  "Se aplica en el campus": "Sí" if regla_aplicable(t, codigos_campus) else "No (ningún salón de esos tipos)"}
                 for i, t in requisitos.items() if not mat_nombre or i in mat_nombre]
        if busca:
            tabla = [r for r in tabla if busca in str(r["Materia"]).upper() or busca in r["Clave"]]
        st.caption(f"{len(tabla)} materia(s)")
        st.dataframe(pd.DataFrame(tabla), use_container_width=True, hide_index=True, height=350)

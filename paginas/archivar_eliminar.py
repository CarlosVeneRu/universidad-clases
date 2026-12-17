"""
Archivar (recuperable) o eliminar (permanente) clases, y eliminar maestros.
Nota: el bloqueo por rol (Admin/Moderador) se aplica en el paso del login.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date, datetime
import pandas as pd
import streamlit as st
from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.bitacora import registrar

NIVELES_LEGIBLES = {
    "LX": "Licenciatura Ejecutiva", "NC": "Ciencias de la Salud",
    "PT": "Posgrado / Maestría", "L6": "Licenciatura", "LS": "Licenciatura",
    "B6": "Bachillerato", "6B": "Bachillerato",
}
NIVELES_CODIGOS = ["B6", "L6", "LS", "LX", "NC", "PT"]


def etiqueta_periodo(pid, desc):
    cods = []
    for clave in str(desc or "").split(","):
        clave = clave.strip().upper()
        for cod in NIVELES_LEGIBLES:
            if cod in clave and cod not in cods:
                cods.append(cod)
                break
    return f"{pid} · {NIVELES_LEGIBLES[cods[0]]} ({', '.join(sorted(cods))})" if cods else str(pid)


def nivel_de_clave(clave):
    """De 'BL6', '1LX', etc. saca el código de nivel corto."""
    if not clave:
        return "—"
    clave = str(clave).upper()
    for cod in NIVELES_CODIGOS:
        if cod in clave:
            return cod
    return "Otros"


encabezado("Archivar / Eliminar", "Archiva (recuperable) o elimina (permanente)", "🗑️")

# Solo administrador y moderador pueden usar esta página (además del filtro del menú)
if st.session_state.get("rol") not in ("admin", "moderador"):
    st.error("🔒 Solo el administrador y el moderador pueden usar esta página.")
    st.stop()

client = get_client()
usuario = st.session_state.get("usuario", "editor_web")


@st.cache_data(ttl=300)
def cargar_catalogos():
    # Traer periodos con su estado (activo / concluido / vacio)
    periodos = (client.table("periodos_con_estado")
                .select("id, descripcion, estado")
                .order("id", desc=True).execute().data)
    materias = client.table("materias").select("id, descripcion").execute().data
    maestros = client.table("maestros").select("clave, nombre_completo").order("nombre_completo").execute().data
    return periodos, materias, maestros


periodos, materias, maestros = cargar_catalogos()
materias_dict = {m["id"]: m["descripcion"] for m in materias}
maestros_dict = {m["clave"]: m["nombre_completo"] for m in maestros}
periodo_label = {p["id"]: etiqueta_periodo(p["id"], p.get("descripcion")) for p in periodos}

ROL_ACTUAL = st.session_state.get("rol", "viewer")


@st.cache_data(ttl=300)
def _roles_de_usuarios():
    """usuario -> rol. None si no se pudo consultar."""
    try:
        return {u["usuario"]: u.get("rol") for u in (client.rpc("listar_usuarios", {}).execute().data or [])}
    except Exception:
        return None


def _creado_por(tabla, crn, per):
    try:
        filas = (client.table(tabla).select("creado_por").eq("crn", int(crn)).eq("periodo_id", per)
                 .limit(1).execute().data) or []
    except Exception:
        return None
    return (filas[0].get("creado_por") or None) if filas else None


def bloqueada_para_moderador(tabla, crn, per):
    """Un moderador no puede eliminar una clase que creó OTRO moderador.
    Devuelve el usuario que la creó si está bloqueada; None si se puede borrar."""
    if ROL_ACTUAL != "moderador":
        return None
    creador = _creado_por(tabla, crn, per)
    if not creador or creador == usuario:
        return None
    roles = _roles_de_usuarios()
    if roles is None or roles.get(creador) == "moderador":
        return creador
    return None


def separar_permitidas(tabla, seleccion):
    """Separa la selección en (permitidas, bloqueadas[(crn, per, creador)]) según la regla del moderador."""
    ok, bloq = [], []
    for crn, per in seleccion:
        creador = bloqueada_para_moderador(tabla, crn, per)
        if creador:
            bloq.append((crn, per, creador))
        else:
            ok.append((crn, per))
    return ok, bloq


def aviso_bloqueadas(bloq):
    if bloq:
        st.warning("🔒 No puedes eliminar clases creadas por otro moderador: "
                   + ", ".join(f"CRN {c} ({u})" for c, _, u in bloq[:10])
                   + ("…" if len(bloq) > 10 else "")
                   + ". Pídeselo a quien la creó o al administrador.")


# =======================================================================
# MENU LATERAL (radio) — decide qué sección se muestra
# =======================================================================
OPCIONES = {
    "clases": "📂 Clases activas (buscar, archivar o eliminar)",
    "archivadas": "♻️ Clases archivadas (recuperar o borrar)",
    "maestro": "👨‍🏫 Eliminar maestro",
    "materia": "📚 Eliminar materia",
    "masivo": "📦 Archivado masivo (por nivel/programa)",
    "borrar_periodo": "🧨 Borrar registros (clase, periodo o todo)",
}

col_menu, col_contenido = st.columns([1.2, 4])

with col_menu:
    st.markdown("**¿Qué quieres hacer?**")
    seccion = st.radio(
        "Secciones",
        list(OPCIONES.keys()),
        format_func=lambda k: OPCIONES[k],
        label_visibility="collapsed",
        key="seccion_archeliminar",
    )


# =======================================================================
# HELPERS DE BÚSQUEDA/TABLA
# =======================================================================
def render_filtros(prefijo, incluir_concluidos=False):
    """Devuelve (texto, nivel, periodo) según lo que elija el usuario.
    incluir_concluidos: si es True, en el selector de periodos también aparecen los concluidos."""
    col_f1, col_f2, col_f3 = st.columns([3, 1, 2])
    with col_f1:
        texto = st.text_input(
            "🔎 Buscar por CRN, materia, maestro o grupo",
            key=f"{prefijo}_texto",
            placeholder="Ej: 12345, CALCULO, GARCIA...",
        ).strip()
    with col_f2:
        opciones_nivel = ["Todos"] + NIVELES_CODIGOS
        nivel_sel = st.selectbox(
            "🏷️ Nivel",
            opciones_nivel,
            format_func=lambda v: v if v == "Todos" else f"{v} · {NIVELES_LEGIBLES.get(v, '')}",
            key=f"{prefijo}_nivel"
        )
        nivel = None if nivel_sel == "Todos" else nivel_sel
    with col_f3:
        # Filtrar según sea sección de activas o archivadas
        periodos_filtrados = periodos if incluir_concluidos else [p for p in periodos if p.get("estado") == "activo"]
        opciones_periodo = [None] + [p["id"] for p in periodos_filtrados]

        def _etq_periodo(v):
            if v is None:
                return "Todos los periodos"
            p = next((x for x in periodos if x["id"] == v), None)
            base = periodo_label.get(v, str(v))
            if p and p.get("estado") == "concluido":
                return f"🔒 {base} (Concluido)"
            return base

        periodo_sel = st.selectbox(
            "📅 Periodo",
            opciones_periodo,
            format_func=_etq_periodo,
            key=f"{prefijo}_periodo"
        )
    return texto or None, nivel, periodo_sel


def render_tabla_seleccion(prefijo, es_archivadas=False, estado_temporal="todas", recientes_primero=False):
    """Muestra los filtros + tabla con casillas y devuelve las claves (crn, periodo) seleccionadas.
    estado_temporal: 'todas' | 'activas_hoy' | 'futuras' (solo se aplica a clases activas)."""
    texto, nivel, periodo = render_filtros(prefijo, incluir_concluidos=es_archivadas)

    rpc = "buscar_archivadas_con_detalle" if es_archivadas else "buscar_clases_con_detalle"
    try:
        params = {"p_texto": texto, "p_nivel": nivel, "p_periodo": periodo}
        # El estado temporal solo aplica a clases activas (no a archivadas)
        if not es_archivadas:
            params["p_estado_temporal"] = estado_temporal
        res = client.rpc(rpc, params).execute().data or []
    except Exception as e:
        st.error(f"Error al buscar: {e}")
        return []

    # Reordenar poniendo las creadas desde el sistema primero (más recientes al inicio)
    if recientes_primero and not es_archivadas:
        def _es_manual(r):
            cp = r.get("creado_por")
            return bool(cp) and cp != "web_admin"

        manuales = sorted(
            [r for r in res if _es_manual(r)],
            key=lambda r: str(r.get("creado_en") or ""),
            reverse=True
        )
        resto = [r for r in res if not _es_manual(r)]
        res = manuales + resto

        if manuales:
            st.caption(f"🆕 {len(manuales)} clase(s) creadas desde el sistema van arriba (más recientes primero).")
        else:
            st.caption("🆕 No hay clases creadas desde el sistema en este filtro.")

    if not res:
        st.info("No hay clases que coincidan con estos filtros.")
        return []

    # Sacar el total desde la RPC (viene repetido en cada fila)
    total_encontradas = res[0].get("total_encontradas", len(res)) if res else 0
    mostradas = len(res)
    if total_encontradas > mostradas:
        st.caption(f"🔎 Mostrando **{mostradas}** de **{total_encontradas}** clase(s) que coinciden. "
                   f"Afina los filtros (por CRN, materia, maestro, grupo o periodo) para reducir la lista.")
    else:
        st.caption(f"🔎 {total_encontradas} clase(s) encontrada(s).")

    seleccion = []
    cols_head = st.columns([0.5, 1, 1.2, 3, 2, 2, 0.8])
    for col, txt in zip(cols_head, ["☑", "CRN", "Nivel", "Materia", "Maestro", "Salón", "Grupo"]):
        col.markdown(f"**{txt}**")

    for r in res:
        cols = st.columns([0.5, 1, 1.2, 3, 2, 2, 0.8])
        clave = (r["crn"], r["periodo_id"])
        with cols[0]:
            marcado = st.checkbox("Marcar", key=f"{prefijo}_chk_{r['crn']}_{r['periodo_id']}", label_visibility="collapsed")
        cols[1].markdown(f"`{r['crn']}`")
        cols[2].markdown(f"**{nivel_de_clave(r.get('clave_periodo'))}** · {r['periodo_id']}")
        cols[3].markdown(r.get("materia_descripcion") or "—")
        cols[4].markdown(r.get("maestro_nombre") or "*sin asignar*")
        cols[5].markdown(f"`{r.get('salones') or '—'}`")
        cols[6].markdown(r.get("grupo") or "—")
        if marcado:
            seleccion.append(clave)

    return seleccion


def limpiar_checkboxes(prefijo, claves):
    # Streamlit no deja modificar el valor de un widget ya instanciado en la misma corrida,
    # pero sí deja borrar su key. Al borrarla, en el siguiente rerun el checkbox nace limpio.
    for crn, per in claves:
        k = f"{prefijo}_chk_{crn}_{per}"
        if k in st.session_state:
            del st.session_state[k]


# =======================================================================
# CONTENIDO (según la sección elegida)
# =======================================================================
with col_contenido:

    if seccion == "clases":
        st.markdown("### 📂 Clases activas")
        st.caption("Busca las clases que quieras, márcalas y elige la acción: archivar (reversible) o eliminar (permanente).")

        # Filtro temporal (radio con 3 opciones) + toggle de recientes primero
        col_estado, col_tog_b = st.columns([2, 1.5])
        with col_estado:
            estado_temporal = st.radio(
                "Mostrar:",
                ["todas", "activas_hoy", "futuras"],
                format_func=lambda k: {
                    "activas_hoy": "🟢 Solo activas hoy",
                    "futuras":     "📅 Solo futuras",
                    "todas":       "🌐 Todas (activas + futuras)",
                }[k],
                horizontal=True,
                key="estado_temporal_archivar",
            )
        with col_tog_b:
            recientes_primero = st.toggle(
                "🆕 Añadidas desde este sistema primero",
                value=False,
                help="Muestra arriba las clases creadas manualmente en el sistema (no las importadas de Banner), "
                     "ordenadas de la más reciente a la más antigua.",
                key="tog_recientes_archivar"
            )

        seleccion = render_tabla_seleccion(
            "clases",
            estado_temporal=estado_temporal,
            recientes_primero=recientes_primero
        )

        if seleccion:
            st.divider()
            st.markdown(f"**{len(seleccion)} clase(s) marcada(s).** ¿Qué quieres hacer con ellas?")

            col_a, col_b = st.columns(2)

            with col_a:
                st.markdown("**📦 Archivar** (se pueden recuperar en 30 días)")
                if st.button(f"📦 Archivar {len(seleccion)}", type="primary", key="btn_arch"):
                    n_ok, errs = 0, []
                    for crn, per in seleccion:
                        try:
                            client.rpc("archivar_clase",
                                       {"p_crn": crn, "p_periodo": per, "p_usuario": usuario}).execute()
                            registrar(client, "ARCHIVAR", "CLASE", crn=crn, periodo_id=per)
                            n_ok += 1
                        except Exception as e:
                            errs.append(f"CRN {crn}: {str(e)[:80]}")
                    limpiar_checkboxes("clases", seleccion)
                    if n_ok:
                        st.success(f"📦 {n_ok} clase(s) archivada(s).")
                    if errs:
                        st.error("; ".join(errs[:5]))
                    st.cache_data.clear()
                    st.rerun()

            with col_b:
              if ROL_ACTUAL != "admin":
                st.markdown("**🗑️ Eliminar**")
                st.info("🔒 Solo el administrador puede eliminar clases. Puedes archivarlas.")
              else:
                st.markdown("**🗑️ Eliminar** (permanente, no se puede deshacer)")
                confirmo_del = st.checkbox(
                    f"✓ Confirmo que quiero **eliminar permanentemente** las {len(seleccion)} clase(s) marcada(s).",
                    key="conf_del"
                )
                permitidas_del, bloq_del = separar_permitidas("clases", seleccion)
                aviso_bloqueadas(bloq_del)
                if st.button(f"🗑️ Eliminar {len(permitidas_del)}", type="primary",
                             disabled=not confirmo_del or not permitidas_del, key="btn_del"):
                    n_ok, errs = 0, []
                    for crn, per in permitidas_del:
                        try:
                            client.table("clases").delete().eq("crn", crn).eq("periodo_id", per).execute()
                            registrar(client, "ELIMINAR", "CLASE", "activa", crn=crn, periodo_id=per)
                            n_ok += 1
                        except Exception as e:
                            errs.append(f"CRN {crn}: {str(e)[:80]}")
                    limpiar_checkboxes("clases", seleccion)
                    if n_ok:
                        st.success(f"🗑️ {n_ok} clase(s) eliminada(s).")
                    if errs:
                        st.error("; ".join(errs[:5]))
                    st.rerun()

    elif seccion == "archivadas":
        st.markdown("### ♻️ Clases archivadas")
        st.caption("Se borran solas a los 30 días. Puedes eliminarlas antes.")

        seleccion = render_tabla_seleccion("archrec", es_archivadas=True)

        if seleccion:
            st.divider()
            st.markdown(f"**{len(seleccion)} clase(s) marcada(s).** ¿Qué quieres hacer?")

            col_r, col_e = st.columns(2)

            with col_r:
                st.markdown("**♻️ Recuperar** (vuelven al sistema)")
                if st.button(f"♻️ Recuperar {len(seleccion)}", type="primary", key="btn_rec"):
                    n_ok, errs = 0, []
                    for crn, per in seleccion:
                        try:
                            client.rpc("recuperar_clase", {"p_crn": crn, "p_periodo": per}).execute()
                            registrar(client, "RECUPERAR", "CLASE", crn=crn, periodo_id=per)
                            n_ok += 1
                        except Exception as e:
                            errs.append(f"CRN {crn}: {str(e)[:80]}")
                    limpiar_checkboxes("archrec", seleccion)
                    if n_ok:
                        st.success(f"♻️ {n_ok} recuperada(s).")
                    if errs:
                        st.error("; ".join(errs[:5]))
                    st.cache_data.clear()
                    st.rerun()

            with col_e:
              if ROL_ACTUAL != "admin":
                st.markdown("**🗑️ Eliminar del archivo**")
                st.info("🔒 Solo el administrador puede eliminar clases.")
              else:
                st.markdown("**🗑️ Eliminar del archivo** (permanente)")
                confirmo_elim_arch = st.checkbox(
                    f"✓ Confirmo que quiero **eliminar permanentemente del archivo** las {len(seleccion)} clase(s) marcada(s).",
                    key="conf_elim_arch"
                )
                permitidas_arch, bloq_arch = separar_permitidas("clases_archivadas", seleccion)
                aviso_bloqueadas(bloq_arch)
                if st.button(f"🗑️ Eliminar {len(permitidas_arch)}", type="primary",
                             disabled=not confirmo_elim_arch or not permitidas_arch, key="btn_elim_arch"):
                    n_ok, errs = 0, []
                    for crn, per in permitidas_arch:
                        try:
                            client.table("clases_archivadas").delete().eq("crn", crn).eq("periodo_id", per).execute()
                            registrar(client, "ELIMINAR", "CLASE", "archivada", crn=crn, periodo_id=per)
                            n_ok += 1
                        except Exception as e:
                            errs.append(f"CRN {crn}: {str(e)[:80]}")
                    limpiar_checkboxes("archrec", seleccion)
                    if n_ok:
                        st.success(f"🗑️ {n_ok} eliminada(s) permanentemente.")
                    if errs:
                        st.error("; ".join(errs[:5]))
                    st.rerun()

    elif seccion == "maestro":
        st.markdown("### 👨‍🏫 Eliminar maestro")
        st.warning("Al eliminar un maestro, todas sus clases quedan con 'sin_docente = TRUE' (no se borran).")

        opciones = [""] + [f"{m['nombre_completo']} · {m['clave']}" for m in maestros]
        etq = st.selectbox("Maestro a eliminar", opciones, key="del_maestro_sel")
        if etq:
            clave = int(etq.split("·")[-1].strip())
            if st.button(f"🗑️ Eliminar maestro {clave}", type="primary", key="btn_del_maestro"):
                try:
                    # Marcar sus clases como sin docente
                    client.table("clases").update({"maestro_clave": None, "sin_docente": True}).eq("maestro_clave", clave).execute()
                    client.table("maestros").delete().eq("clave", clave).execute()
                    registrar(client, "ELIMINAR", "MAESTRO", f"clave {clave}")
                    st.success(f"✅ Maestro {clave} eliminado.")
                    st.cache_data.clear()
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ No se pudo eliminar: {e}")

    elif seccion == "materia":
        st.markdown("### 📚 Eliminar materia")
        st.warning("Solo se pueden eliminar materias sin clases asociadas.")

        opciones = [""] + [f"{mat['descripcion']} · {mat['id']}" for mat in materias]
        etq = st.selectbox("Materia a eliminar", opciones, key="del_materia_sel")
        if etq:
            mat_id = etq.split("·")[-1].strip()
            n = client.table("clases").select("crn", count="exact").eq("materia_id", mat_id).execute().count
            if n and n > 0:
                st.error(f"No se puede eliminar: la materia tiene {n} clases activas.")
            else:
                if st.button(f"🗑️ Eliminar materia {mat_id}", type="primary", key="btn_del_materia"):
                    try:
                        client.table("materias").delete().eq("id", mat_id).execute()
                        registrar(client, "ELIMINAR", "MATERIA", mat_id)
                        st.success(f"✅ Materia {mat_id} eliminada.")
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ No se pudo eliminar: {e}")

    elif seccion == "masivo":
        st.markdown("### 📦 Archivado masivo")
        st.warning("⚠️ Estas herramientas afectan MUCHAS clases de una sola vez. "
                   "Las de archivado se pueden recuperar; las de eliminar del archivo NO.")

        rol = st.session_state.get("rol", "viewer")
        if rol != "admin":
            st.info("🔒 Solo el administrador puede usar el archivado masivo.")
        elif not st.session_state.get("bulk_activo", False):
            st.info("Por seguridad, esta sección necesita que la actives manualmente.")
            if st.button("🔓 Activar herramientas de archivado masivo"):
                st.session_state["bulk_activo"] = True
                st.rerun()
        else:
            # Elegir sobre qué tabla operar
            modo_op = st.radio(
                "¿Sobre qué quieres operar?",
                ["Clases activas (archivar)", "Clases archivadas (eliminar o recuperar)"],
                key="masivo_operacion",
                horizontal=True,
            )

            # ============================================================
            # A) SOBRE CLASES ACTIVAS — Archivar
            # ============================================================
            if modo_op.startswith("Clases activas"):
                st.markdown("#### 📂 Origen: clases activas")
                por_nivel = client.rpc("conteo_por_nivel", {}).execute().data or []
                programas = client.rpc("conteo_programas", {}).execute().data or []

                submodo = st.radio(
                    "¿Qué quieres archivar?",
                    ["Un nivel académico", "Un programa (carrera)"],
                    key="masivo_act_submodo",
                )

                if submodo == "Un nivel académico":
                    if not por_nivel:
                        st.info("No hay clases activas para archivar.")
                    else:
                        opciones_niv = [row["nivel"] for row in por_nivel]
                        detalle = {row["nivel"]: row for row in por_nivel}

                        def _etq_niv(cod):
                            d = detalle[cod]
                            partes = []
                            if d["con_carrera"]:
                                partes.append(f"{d['con_carrera']} con carrera")
                            if d["multicarrera"]:
                                partes.append(f"{d['multicarrera']} multicarrera")
                            desglose = " + ".join(partes) if partes else "sin desglose"
                            return f"{NIVELES_LEGIBLES.get(cod, cod)} ({cod}) — {d['total']} clases ({desglose})"

                        nivel_sel = st.selectbox("Nivel a archivar", opciones_niv,
                                                 format_func=_etq_niv, key="masivo_act_niv")
                        d = detalle[nivel_sel]
                        st.error(f"Vas a archivar **{d['total']} clases** del nivel "
                                 f"**{NIVELES_LEGIBLES.get(nivel_sel, nivel_sel)}** "
                                 f"({d['con_carrera']} con carrera + {d['multicarrera']} multicarrera).")
                        conf = st.text_input("Para confirmar, escribe:  ARCHIVAR", key="conf_act_niv")
                        if st.button("📦 Archivar este nivel", type="primary",
                                     disabled=(conf.strip().upper() != "ARCHIVAR"), key="btn_act_niv"):
                            try:
                                n = client.rpc("archivar_por_nivel",
                                               {"p_nivel": nivel_sel, "p_usuario": usuario}).execute().data
                                registrar(client, "ARCHIVAR", "NIVEL", f"nivel {nivel_sel}: {n} clases")
                                st.success(f"✅ Se archivaron {n} clases del nivel {nivel_sel}. "
                                           "Puedes recuperarlas en '♻️ Clases archivadas'.")
                                st.cache_data.clear()
                                st.rerun()
                            except Exception as e:
                                st.error(f"❌ No se pudo archivar: {e}")

                else:  # Por programa
                    if not programas:
                        st.info("No hay programas con clases activas.")
                    else:
                        mapa = {f"{pr['nombre']} · {pr['nivel']} — {pr['clases']} clases": pr for pr in programas}
                        etq = st.selectbox("Programa a archivar", list(mapa.keys()), key="masivo_act_prog")
                        prog = mapa[etq]
                        st.error(f"Vas a archivar **{prog['clases']} clases** del programa **{prog['nombre']}**.")
                        conf = st.text_input("Para confirmar, escribe:  ARCHIVAR", key="conf_act_prog")
                        if st.button("📦 Archivar este programa", type="primary",
                                     disabled=(conf.strip().upper() != "ARCHIVAR"), key="btn_act_prog"):
                            try:
                                n = client.rpc("archivar_por_programa",
                                               {"p_carrera_id": prog["carrera_id"], "p_usuario": usuario}).execute().data
                                registrar(client, "ARCHIVAR", "PROGRAMA", f"{prog['nombre']}: {n} clases")
                                st.success(f"✅ Se archivaron {n} clases del programa {prog['nombre']}. "
                                           "Puedes recuperarlas en '♻️ Clases archivadas'.")
                                st.cache_data.clear()
                                st.rerun()
                            except Exception as e:
                                st.error(f"❌ No se pudo archivar: {e}")

            # ============================================================
            # B) SOBRE CLASES ARCHIVADAS — Eliminar del archivo o Recuperar
            # ============================================================
            else:
                st.markdown("#### ♻️ Origen: clases archivadas")
                por_nivel_arch = client.rpc("conteo_archivadas_por_nivel", {}).execute().data or []
                programas_arch = client.rpc("conteo_archivadas_por_programa", {}).execute().data or []

                accion = st.radio(
                    "¿Qué acción?",
                    ["🗑️ Eliminar del archivo (permanente)",
                     "♻️ Recuperar (volver a clases activas)"],
                    key="masivo_arch_accion",
                )
                es_eliminar = accion.startswith("🗑️")

                agrupar = st.radio(
                    "¿Agrupar por?",
                    ["Un nivel académico", "Un programa (carrera)"],
                    key="masivo_arch_agrupar",
                )

                if agrupar == "Un nivel académico":
                    if not por_nivel_arch:
                        st.info("No hay clases archivadas.")
                    else:
                        opciones_niv = [row["nivel"] for row in por_nivel_arch]
                        detalle = {row["nivel"]: row for row in por_nivel_arch}

                        def _etq_niv_arch(cod):
                            d = detalle[cod]
                            partes = []
                            if d["con_carrera"]:
                                partes.append(f"{d['con_carrera']} con carrera")
                            if d["multicarrera"]:
                                partes.append(f"{d['multicarrera']} multicarrera")
                            desglose = " + ".join(partes) if partes else "sin desglose"
                            return f"{NIVELES_LEGIBLES.get(cod, cod)} ({cod}) — {d['total']} clases ({desglose})"

                        nivel_sel = st.selectbox("Nivel", opciones_niv,
                                                 format_func=_etq_niv_arch, key="masivo_arch_niv")
                        d = detalle[nivel_sel]

                        if es_eliminar:
                            st.error(f"⚠️ Vas a **ELIMINAR PERMANENTEMENTE** {d['total']} clases del archivo "
                                     f"del nivel **{NIVELES_LEGIBLES.get(nivel_sel, nivel_sel)}**. "
                                     f"NO se pueden recuperar.")
                            confirmo_arch_niv_del = st.checkbox(
                                f"✓ Confirmo que quiero **eliminar permanentemente** las {d['total']} clases del nivel "
                                f"**{NIVELES_LEGIBLES.get(nivel_sel, nivel_sel)}**.",
                                key="conf_arch_niv_del"
                            )
                            if st.button("🗑️ Eliminar del archivo", type="primary",
                                         disabled=not confirmo_arch_niv_del, key="btn_arch_niv_del"):
                                try:
                                    n = client.rpc("eliminar_archivadas_por_nivel",
                                                   {"p_nivel": nivel_sel}).execute().data
                                    registrar(client, "ELIMINAR", "NIVEL", f"archivadas nivel {nivel_sel}: {n} clases")
                                    st.success(f"✅ Se eliminaron {n} clases del archivo.")
                                    st.cache_data.clear()
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"❌ No se pudo eliminar: {e}")
                        else:
                            st.warning(f"Vas a recuperar **{d['total']} clases** del archivo "
                                       f"al sistema activo (nivel **{NIVELES_LEGIBLES.get(nivel_sel, nivel_sel)}**).")
                            conf = st.text_input("Para confirmar, escribe:  RECUPERAR", key="conf_arch_niv_rec")
                            if st.button("♻️ Recuperar todas", type="primary",
                                         disabled=(conf.strip().upper() != "RECUPERAR"), key="btn_arch_niv_rec"):
                                try:
                                    n = client.rpc("recuperar_por_nivel",
                                                   {"p_nivel": nivel_sel}).execute().data
                                    registrar(client, "RECUPERAR", "NIVEL", f"nivel {nivel_sel}: {n} clases")
                                    st.success(f"✅ Se recuperaron {n} clases al sistema activo.")
                                    st.cache_data.clear()
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"❌ No se pudo recuperar: {e}")

                else:  # Por programa
                    if not programas_arch:
                        st.info("No hay programas con clases archivadas.")
                    else:
                        mapa = {f"{pr['nombre']} · {pr['nivel']} — {pr['clases']} clases": pr for pr in programas_arch}
                        etq = st.selectbox("Programa", list(mapa.keys()), key="masivo_arch_prog")
                        prog = mapa[etq]

                        if es_eliminar:
                            st.error(f"⚠️ Vas a **ELIMINAR PERMANENTEMENTE** {prog['clases']} clases del archivo "
                                     f"del programa **{prog['nombre']}**. NO se pueden recuperar.")
                            confirmo_arch_prog_del = st.checkbox(
                                f"✓ Confirmo que quiero **eliminar permanentemente** las {prog['clases']} clases del programa "
                                f"**{prog['nombre']}**.",
                                key="conf_arch_prog_del"
                            )
                            if st.button("🗑️ Eliminar del archivo", type="primary",
                                         disabled=not confirmo_arch_prog_del, key="btn_arch_prog_del"):
                                try:
                                    n = client.rpc("eliminar_archivadas_por_programa",
                                                   {"p_carrera_id": prog["carrera_id"]}).execute().data
                                    registrar(client, "ELIMINAR", "PROGRAMA", f"archivadas {prog['nombre']}: {n} clases")
                                    st.success(f"✅ Se eliminaron {n} clases del archivo.")
                                    st.cache_data.clear()
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"❌ No se pudo eliminar: {e}")
                        else:
                            st.warning(f"Vas a recuperar **{prog['clases']} clases** del programa "
                                       f"**{prog['nombre']}** al sistema activo.")
                            conf = st.text_input("Para confirmar, escribe:  RECUPERAR", key="conf_arch_prog_rec")
                            if st.button("♻️ Recuperar todas", type="primary",
                                         disabled=(conf.strip().upper() != "RECUPERAR"), key="btn_arch_prog_rec"):
                                try:
                                    n = client.rpc("recuperar_por_programa",
                                                   {"p_carrera_id": prog["carrera_id"]}).execute().data
                                    registrar(client, "RECUPERAR", "PROGRAMA", f"{prog['nombre']}: {n} clases")
                                    st.success(f"✅ Se recuperaron {n} clases al sistema activo.")
                                    st.cache_data.clear()
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"❌ No se pudo recuperar: {e}")

            st.divider()
            if st.button("Cerrar herramientas de archivado masivo"):
                st.session_state["bulk_activo"] = False
                st.rerun()

    elif seccion == "borrar_periodo":
        st.markdown("### 🧨 Borrar registros")
        st.error("⚠️ Todo lo que se borra aquí es **permanente**, con sus horarios. No se puede deshacer. "
                 "Si solo quieres sacar clases de la vista, usa el archivado.")

        rol = st.session_state.get("rol", "viewer")
        if rol != "admin":
            st.info("🔒 Solo el administrador puede borrar registros.")
        else:
            if "_bp_ok" in st.session_state:
                st.success(st.session_state.pop("_bp_ok"))

            # Moderador: solo una clase. Admin: también periodo completo y todo.
            modos = ["Una clase", "Un periodo", "Todos los registros"] if rol == "admin" else ["Una clase"]
            modo = st.radio("¿Qué quieres borrar?", modos, horizontal=True, key="bp_modo")
            if rol != "admin":
                st.caption("🔒 Borrar un periodo completo o todos los registros es solo para el administrador.")

            def _contar(tabla, periodo=None, crn=None):
                q = client.table(tabla).select("crn", count="exact")
                if periodo is not None:
                    q = q.eq("periodo_id", periodo)
                if crn is not None:
                    q = q.eq("crn", crn)
                return (q.limit(1).execute().count) or 0

            def _leer_todo(tabla, periodo=None):
                """Lee una tabla completa (de 1000 en 1000) para el respaldo."""
                filas, ini = [], 0
                while True:
                    q = client.table(tabla).select("*")
                    if periodo is not None:
                        q = q.eq("periodo_id", periodo)
                    lote = (q.range(ini, ini + 999).execute().data) or []
                    filas.extend(lote)
                    if len(lote) < 1000:
                        return filas
                    ini += 1000

            def _respaldo(key, tablas, periodo=None, nombre="respaldo"):
                """Obliga a descargar un Excel con lo que se va a borrar. Devuelve True cuando ya se descargó."""
                from io import BytesIO
                st.markdown("**1. Respaldo obligatorio** · antes de borrar, descarga el Excel con todo lo que se va a borrar.")
                datos_key, ok_key = f"{key}_respaldo_xlsx", f"{key}_respaldo_ok"
                firma = (tuple(tablas), periodo)
                if st.session_state.get(f"{key}_respaldo_firma") != firma:
                    st.session_state.pop(datos_key, None)
                    st.session_state.pop(ok_key, None)
                    st.session_state[f"{key}_respaldo_firma"] = firma
                if datos_key not in st.session_state:
                    if st.button("📦 Preparar respaldo en Excel", key=f"{key}_prep"):
                        buf = BytesIO()
                        with st.spinner("Preparando respaldo…"):
                            with pd.ExcelWriter(buf, engine="openpyxl") as xw:
                                for t in tablas:
                                    por_periodo = periodo if t in ("clases", "clases_archivadas", "horarios") else None
                                    df_t = pd.DataFrame(_leer_todo(t, por_periodo))
                                    for col in df_t.columns:  # Excel no acepta objetos anidados
                                        if df_t[col].map(lambda v: isinstance(v, (dict, list))).any():
                                            df_t[col] = df_t[col].astype(str)
                                    (df_t if not df_t.empty else pd.DataFrame({"(vacío)": []})).to_excel(
                                        xw, sheet_name=t[:31], index=False)
                        st.session_state[datos_key] = buf.getvalue()
                        st.rerun()
                    return False
                st.download_button("📥 Descargar respaldo (Excel)", st.session_state[datos_key],
                                   file_name=f"{nombre}_{datetime.now():%Y%m%d_%H%M}.xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   key=f"{key}_descargar",
                                   on_click=lambda: st.session_state.__setitem__(ok_key, True))
                if st.session_state.get(ok_key):
                    st.success("✅ Respaldo descargado. Guárdalo antes de continuar.")
                    return True
                st.caption("El botón de borrar se activa cuando descargues el respaldo.")
                return False

            def _confirmacion(palabra, total, etiqueta, key, respaldo_ok=True):
                if respaldo_ok:
                    st.markdown("**2. Confirmación**")
                texto = st.text_input(f"Para confirmar, escribe **{palabra}**", key=f"{key}_conf",
                                      disabled=not respaldo_ok)
                listo = texto.strip().upper() == palabra and total > 0 and respaldo_ok
                return st.button(etiqueta, type="primary", disabled=not listo, key=f"{key}_btn")

            def _hecho(msg, key):
                st.session_state.pop(f"{key}_conf", None)
                for sufijo in ("_respaldo_xlsx", "_respaldo_ok", "_respaldo_firma"):
                    st.session_state.pop(f"{key}{sufijo}", None)
                st.cache_data.clear()
                st.session_state["_bp_ok"] = msg
                st.rerun()

            per_ids = [p["id"] for p in periodos]

            # ---------------- Una clase ----------------
            if modo == "Una clase":
                c1, c2 = st.columns(2)
                with c1:
                    crn_b = st.number_input("CRN", min_value=1, step=1, value=None, key="bc_crn")
                with c2:
                    per_b = st.selectbox("Periodo", [None] + per_ids, key="bc_periodo",
                                         format_func=lambda x: "— Elige un periodo —" if x is None
                                         else periodo_label.get(x, str(x)))
                if crn_b and per_b is not None:
                    act = (client.table("clases").select("crn, grupo, materia_id, maestro_clave")
                           .eq("crn", int(crn_b)).eq("periodo_id", per_b).execute().data) or []
                    arch = (client.table("clases_archivadas").select("crn, grupo, materia_id, maestro_clave")
                            .eq("crn", int(crn_b)).eq("periodo_id", per_b).execute().data) or []
                    encontrada = (act or arch)
                    if not encontrada:
                        st.warning(f"No existe la clase CRN {int(crn_b)} en el periodo {per_b}.")
                    else:
                        c = encontrada[0]
                        st.markdown(f"**CRN {c['crn']}** · {materias_dict.get(c.get('materia_id'), c.get('materia_id') or '—')} "
                                    f"· grupo {c.get('grupo') or '—'} · {maestros_dict.get(c.get('maestro_clave'), 'sin maestro')} "
                                    f"· {'activa' if act else 'archivada'}")
                        creador_bloq = bloqueada_para_moderador("clases" if act else "clases_archivadas",
                                                                crn_b, per_b)
                        if creador_bloq:
                            st.warning(f"🔒 Esta clase la creó otro moderador ({creador_bloq}). "
                                       "Solo quien la creó o el administrador pueden borrarla.")
                        elif _confirmacion("BORRAR", 1, f"🗑️ Borrar la clase {c['crn']}", "bc"):
                            try:
                                tabla = "clases" if act else "clases_archivadas"
                                client.table(tabla).delete().eq("crn", int(crn_b)).eq("periodo_id", per_b).execute()
                                registrar(client, "ELIMINAR", "CLASE", "activa" if act else "archivada",
                                          crn=crn_b, periodo_id=per_b)
                                _hecho(f"🗑️ Se borró la clase CRN {int(crn_b)} del periodo {per_b} (por {usuario}).", "bc")
                            except Exception as e:
                                st.error(f"❌ No se pudo borrar la clase: {e}")

            # ---------------- Un periodo ----------------
            elif modo == "Un periodo":
                per_sel = st.selectbox("Periodo a borrar", [None] + per_ids, key="bp_periodo",
                                       format_func=lambda x: "— Elige un periodo —" if x is None
                                       else periodo_label.get(x, str(x)))
                if per_sel is not None:
                    n_act, n_arch = _contar("clases", per_sel), _contar("clases_archivadas", per_sel)
                    m1, m2 = st.columns(2)
                    m1.metric("Clases activas", n_act)
                    m2.metric("Clases archivadas", n_arch)
                    incluir_arch = st.checkbox("Borrar también las clases archivadas de este periodo",
                                               value=True, key="bp_incluir_arch")
                    total = n_act + (n_arch if incluir_arch else 0)
                    _tablas = ["clases", "horarios"] + (["clases_archivadas"] if incluir_arch else [])
                    _ok = _respaldo("bp", _tablas, periodo=per_sel, nombre=f"respaldo_periodo_{per_sel}") if total else False
                    if _confirmacion("BORRAR", total, f"🧨 Borrar {total} clase(s) del periodo {per_sel}", "bp",
                                     respaldo_ok=_ok):
                        try:
                            client.table("clases").delete().eq("periodo_id", per_sel).execute()
                            if incluir_arch:
                                client.table("clases_archivadas").delete().eq("periodo_id", per_sel).execute()
                            registrar(client, "ELIMINAR", "PERIODO", f"{total} clases"
                                      + (" (incluye archivadas)" if incluir_arch else ""), periodo_id=per_sel)
                            _hecho(f"🗑️ Se borraron {total} clase(s) del periodo {per_sel} (por {usuario}).", "bp")
                        except Exception as e:
                            st.error(f"❌ No se pudo borrar el periodo: {e}")

            # ---------------- Todos los registros ----------------
            else:
                st.warning("Esto borra **todo el registro**: todas las clases (activas y archivadas), sus "
                           "**horarios**, los **escenarios** (salones) y los **docentes**. Materias, carreras y "
                           "cuentas de usuario **no** se borran. Primero se descarga un respaldo en Excel.")

                def _contar_tabla(tabla, col):
                    try:
                        return (client.table(tabla).select(col, count="exact").limit(1).execute().count) or 0
                    except Exception:
                        return 0

                n_act, n_arch = _contar("clases"), _contar("clases_archivadas")
                n_hor = _contar_tabla("horarios", "crn")
                n_sal = _contar_tabla("salones", "codigo")
                n_mae = _contar_tabla("maestros", "clave")
                m1, m2, m3, m4, m5 = st.columns(5)
                m1.metric("Clases activas", n_act)
                m2.metric("Clases archivadas", n_arch)
                m3.metric("Horarios", n_hor)
                m4.metric("Escenarios", n_sal)
                m5.metric("Docentes", n_mae)
                total = n_act + n_arch + n_hor + n_sal + n_mae
                _ok = _respaldo("bt", ["clases", "clases_archivadas", "horarios", "salones", "maestros"],
                                nombre="respaldo_todo") if total else False
                if _confirmacion("BORRAR TODO", total, "🧨 Borrar todo el registro", "bt", respaldo_ok=_ok):
                    try:
                        # PostgREST exige un filtro en DELETE. Orden: horarios y clases primero,
                        # luego escenarios y docentes (las clases los referencian).
                        client.table("horarios").delete().gte("crn", 0).execute()
                        for pid in per_ids:
                            client.table("clases").delete().eq("periodo_id", pid).execute()
                            client.table("clases_archivadas").delete().eq("periodo_id", pid).execute()
                        client.table("clases").delete().gte("crn", 0).execute()
                        client.table("clases_archivadas").delete().gte("crn", 0).execute()
                        client.table("salones").delete().neq("codigo", "").execute()
                        client.table("maestros").delete().not_.is_("clave", "null").execute()
                        registrar(client, "ELIMINAR", "TODO",
                                  f"{n_act + n_arch} clases, {n_hor} horarios, {n_sal} escenarios, {n_mae} docentes")
                        _hecho(f"🗑️ Se borró todo el registro: {n_act + n_arch} clases, {n_hor} horarios, "
                               f"{n_sal} escenarios y {n_mae} docentes (por {usuario}).", "bt")
                    except Exception as e:
                        st.error(f"❌ No se pudo borrar todo: {e}")

"""
Página de administración de cuentas del sistema.
SOLO accesible por usuarios con rol 'admin'.
Permite: crear, editar (nombre/rol/activo), cambiar contraseña y eliminar usuarios.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st
import pandas as pd
from app.utils.queries import get_client
from app.utils.ui import encabezado
from app.utils.bitacora import registrar
from app.utils.ocupacion import edificio_de
from app.utils.capacidades import cargar_capacidades_archivo
from app.utils.prefectos import (separar as separar_prefecto, componer as componer_prefecto, rol_efectivo,
                                 ROL_BD_PREFECTO, cargar_mapa, guardar as guardar_prefecto, tabla_disponible)


# =========================================================================
# GATE DE ACCESO: doble verificación por si el menú se saltara
# =========================================================================
if st.session_state.get("rol") != "admin":
    st.error("🔒 Esta sección solo está disponible para usuarios con rol **Administrador**.")
    st.stop()


encabezado("Administrar cuentas", "Gestión de usuarios del sistema", "👤")

client = get_client()
USUARIO_ACTUAL = st.session_state.get("usuario", "")

ROLES = ["admin", "moderador", "viewer", "prefecto"]
ROL_LABELS = {
    "admin": "🛡️ Administrador",
    "moderador": "✏️ Moderador",
    "viewer": "👁️ Solo lectura",
    "prefecto": "🔑 Prefecto",
}


@st.cache_data(ttl=600)
def _edificios_disponibles():
    """Edificios que existen (letra del código de salón: 11-J001 -> J)."""
    eds = set()
    try:
        for s_ in client.table("salones").select("codigo").execute().data or []:
            eds.add(edificio_de(s_["codigo"]))
    except Exception:
        pass
    eds |= {edificio_de(c) for c in cargar_capacidades_archivo()}
    eds.discard("Otros")
    return sorted(eds)


MAPA_PREFECTOS = cargar_mapa(client)
TABLA_PREFECTOS = tabla_disponible(client)


def _info(u):
    """(nombre limpio, rol efectivo, edificios) de un usuario de la base."""
    limpio, eds = separar_prefecto(u.get("nombre"))
    if u.get("usuario") in MAPA_PREFECTOS:
        eds = MAPA_PREFECTOS[u["usuario"]]
    return limpio, rol_efectivo(u, MAPA_PREFECTOS), eds or []


def _nombre_para_bd(nombre, rol, edificios):
    """Con la tabla de prefectos, el nombre va limpio; sin ella, lleva la etiqueta de edificios."""
    if rol == "prefecto" and not TABLA_PREFECTOS:
        return componer_prefecto(nombre, edificios)
    return separar_prefecto(nombre)[0]


def _cargar_usuarios():
    return client.rpc("listar_usuarios", {}).execute().data or []


# =========================================================================
# MENÚ LATERAL: elegir acción
# =========================================================================
col_menu, col_contenido = st.columns([1.2, 4])

with col_menu:
    st.markdown("**¿Qué quieres hacer?**")
    accion = st.radio(
        "Acciones",
        ["ver", "crear", "editar", "password", "eliminar"],
        format_func=lambda k: {
            "ver":       "👀 Ver todos los usuarios",
            "crear":     "➕ Crear usuario",
            "editar":    "✏️ Editar usuario",
            "password":  "🔑 Cambiar contraseña",
            "eliminar":  "🗑️ Eliminar usuario",
        }[k],
        label_visibility="collapsed",
        key="acc_admin_usu",
    )


with col_contenido:

    # ==============================================================
    # VER TODOS
    # ==============================================================
    if accion == "ver":
        st.markdown("### 👀 Todos los usuarios")
        usuarios = _cargar_usuarios()

        if not usuarios:
            st.info("No hay usuarios registrados.")
        else:
            filas = []
            for u in usuarios:
                _nom, _rol, _eds = _info(u)
                filas.append({
                    "ID": u["id"],
                    "Usuario": u["usuario"],
                    "Nombre": _nom,
                    "Rol": ROL_LABELS.get(_rol, _rol),
                    "Edificios": ", ".join(_eds) if _rol == "prefecto" else "",
                    "Estado": "✅ Activo" if u["activo"] else "❌ Inactivo",
                    "Creado": (u.get("created_at") or "")[:10],
                })
            df = pd.DataFrame(filas)
            st.dataframe(df, width="stretch", hide_index=True, height=460)

            # Métricas rápidas
            total = len(usuarios)
            admins = sum(1 for u in usuarios if u["rol"] == "admin" and u["activo"])
            moderadores = sum(1 for u in usuarios if u["rol"] == "moderador" and u["activo"])
            viewers = sum(1 for u in usuarios if _info(u)[1] == "viewer" and u["activo"])
            prefectos = sum(1 for u in usuarios if _info(u)[1] == "prefecto" and u["activo"])
            inactivos = sum(1 for u in usuarios if not u["activo"])

            col_m1, col_m2, col_m3, col_m4, col_m5, col_m6 = st.columns(6)
            with col_m1:
                st.metric("Total", total)
            with col_m2:
                st.metric("🛡️ Admins activos", admins)
            with col_m3:
                st.metric("✏️ Moderadores activos", moderadores)
            with col_m4:
                st.metric("👁️ Viewers activos", viewers)
            with col_m5:
                st.metric("🔑 Prefectos activos", prefectos)
            with col_m6:
                st.metric("❌ Inactivos", inactivos)


    # ==============================================================
    # CREAR
    # ==============================================================
    elif accion == "crear":
        st.markdown("### ➕ Crear nuevo usuario")
        st.caption("El nombre de usuario se guarda en minúsculas. La contraseña debe tener mínimo 6 caracteres.")

        with st.form("form_crear_usuario", clear_on_submit=True):
            col_a, col_b = st.columns(2)
            with col_a:
                nuevo_usuario = st.text_input("Usuario", placeholder="ej: juan.perez", key="crear_usu")
                nuevo_nombre = st.text_input("Nombre completo", placeholder="ej: Juan Pérez", key="crear_nom")
            with col_b:
                nuevo_password = st.text_input("Contraseña", type="password",
                                                placeholder="Mínimo 6 caracteres", key="crear_pw")
                nuevo_rol = st.selectbox("Rol", ROLES,
                                          format_func=lambda r: ROL_LABELS[r], key="crear_rol")
            nuevos_edificios = st.multiselect("Edificios a su cargo (solo para Prefecto)", _edificios_disponibles(),
                                              key="crear_edificios")

            enviar = st.form_submit_button("➕ Crear usuario", type="primary", width="stretch")

        if enviar:
            if not nuevo_usuario.strip() or not nuevo_nombre.strip():
                st.error("❌ Escribe el usuario y el nombre.")
            elif len(nuevo_password) < 6:
                st.error("❌ La contraseña debe tener al menos 6 caracteres.")
            elif nuevo_rol == "prefecto" and not nuevos_edificios:
                st.error("❌ Elige al menos un edificio para el prefecto.")
            else:
                try:
                    es_pref = nuevo_rol == "prefecto"
                    nid = client.rpc("crear_usuario", {
                        "p_usuario": nuevo_usuario,
                        "p_nombre": _nombre_para_bd(nuevo_nombre, nuevo_rol, nuevos_edificios),
                        "p_password": nuevo_password,
                        "p_rol": ROL_BD_PREFECTO if es_pref else nuevo_rol,
                    }).execute().data
                    if es_pref:
                        guardar_prefecto(client, nuevo_usuario.lower().strip(), nuevos_edificios)
                    registrar(client, "AGREGAR", "USUARIO", f"{nuevo_usuario.lower().strip()} ({nuevo_rol}"
                              + (f": {', '.join(nuevos_edificios)}" if nuevo_rol == "prefecto" else "") + ")")
                    st.success(f"✅ Usuario creado con ID {nid}: **{nuevo_usuario.lower().strip()}** ({ROL_LABELS[nuevo_rol]})")
                except Exception as e:
                    st.error(f"❌ No se pudo crear: {str(e)[:200]}")


    # ==============================================================
    # EDITAR (nombre / rol / activo)
    # ==============================================================
    elif accion == "editar":
        st.markdown("### ✏️ Editar usuario")

        usuarios = _cargar_usuarios()
        if not usuarios:
            st.info("No hay usuarios registrados.")
        else:
            opciones = [f"{u['usuario']} · {_info(u)[0]} · {ROL_LABELS.get(_info(u)[1], _info(u)[1])}"
                        for u in usuarios]
            idx = st.selectbox("Elige el usuario a editar", range(len(opciones)),
                               format_func=lambda i: opciones[i], key="edit_usu_sel")
            u = usuarios[idx]
            nombre_limpio, rol_actual, eds_actuales = _info(u)

            es_yo = (u["usuario"] == USUARIO_ACTUAL)
            if es_yo:
                st.info("ℹ️ Este es **tu propio usuario**. No puedes cambiar tu rol ni desactivarte.")

            # Las llaves llevan el id del usuario para que, al cambiar de usuario, se carguen sus datos
            with st.form(f"form_editar_usuario_{u['id']}"):
                col_a, col_b = st.columns(2)
                with col_a:
                    nuevo_nombre = st.text_input("Nombre completo", value=nombre_limpio, key=f"edit_nom_{u['id']}")
                    if es_yo:
                        st.selectbox("Rol", [rol_actual],
                                     format_func=lambda r: ROL_LABELS.get(r, r),
                                     disabled=True, key=f"edit_rol_ro_{u['id']}")
                        nuevo_rol = rol_actual
                    else:
                        nuevo_rol = st.selectbox("Rol", ROLES,
                                                  index=ROLES.index(rol_actual) if rol_actual in ROLES else 0,
                                                  format_func=lambda r: ROL_LABELS[r], key=f"edit_rol_{u['id']}")
                with col_b:
                    st.text_input("Usuario (no editable)", value=u["usuario"], disabled=True, key=f"edit_usuario_ro_{u['id']}")
                    st.text_input("Contraseña actual (no editable)", value="••••••••", disabled=True,
                                  key=f"edit_pw_ro_{u['id']}",
                                  help="Se guarda cifrada (bcrypt), así que nadie puede verla, ni el administrador. "
                                       "Para cambiarla usa la opción 🔑 Cambiar contraseña del menú.")
                    if es_yo:
                        st.checkbox("Activo", value=u["activo"], disabled=True, key=f"edit_act_ro_{u['id']}")
                        nuevo_activo = u["activo"]
                    else:
                        nuevo_activo = st.checkbox("Activo", value=u["activo"], key=f"edit_act_{u['id']}")

                _opc_eds = sorted(set(_edificios_disponibles()) | set(eds_actuales))
                nuevos_edificios = st.multiselect("Edificios a su cargo (solo para Prefecto)", _opc_eds,
                                                  default=eds_actuales, key=f"edit_eds_{u['id']}")

                guardar = st.form_submit_button("💾 Guardar cambios", type="primary", width="stretch")

            if guardar and nuevo_rol == "prefecto" and not nuevos_edificios:
                st.error("❌ Elige al menos un edificio para el prefecto.")
            elif guardar:
                try:
                    es_pref = nuevo_rol == "prefecto"
                    client.rpc("actualizar_usuario", {
                        "p_id": u["id"],
                        "p_nombre": _nombre_para_bd(nuevo_nombre, nuevo_rol, nuevos_edificios),
                        "p_rol": ROL_BD_PREFECTO if es_pref else nuevo_rol,
                        "p_activo": nuevo_activo,
                        "p_usuario_actual": USUARIO_ACTUAL,
                    }).execute()
                    guardar_prefecto(client, u["usuario"], nuevos_edificios if es_pref else None)
                    registrar(client, "MODIFICAR", "USUARIO",
                              f"{u['usuario']}: nombre={nuevo_nombre}, rol={nuevo_rol}, activo={nuevo_activo}"
                              + (f", edificios={', '.join(nuevos_edificios)}" if nuevo_rol == "prefecto" else ""))
                    st.success(f"✅ Usuario **{u['usuario']}** actualizado.")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ No se pudo actualizar: {str(e)[:200]}")


    # ==============================================================
    # CAMBIAR CONTRASEÑA
    # ==============================================================
    elif accion == "password":
        st.markdown("### 🔑 Cambiar contraseña de un usuario")

        usuarios = _cargar_usuarios()
        if not usuarios:
            st.info("No hay usuarios registrados.")
        else:
            opciones = [f"{u['usuario']} · {_info(u)[0]} · {ROL_LABELS.get(_info(u)[1], _info(u)[1])}"
                        for u in usuarios]
            idx = st.selectbox("Elige el usuario", range(len(opciones)),
                               format_func=lambda i: opciones[i], key="pw_usu_sel")
            u = usuarios[idx]

            st.info(f"Vas a cambiar la contraseña de **{u['usuario']}** ({_info(u)[0]}).")

            with st.form("form_password"):
                nueva_pw = st.text_input("Nueva contraseña", type="password",
                                          placeholder="Mínimo 6 caracteres", key="pw_new")
                confirmar_pw = st.text_input("Confirma la contraseña", type="password", key="pw_conf")
                cambiar = st.form_submit_button("🔑 Cambiar contraseña",
                                                 type="primary", width="stretch")

            if cambiar:
                if len(nueva_pw) < 6:
                    st.error("❌ La contraseña debe tener al menos 6 caracteres.")
                elif nueva_pw != confirmar_pw:
                    st.error("❌ Las contraseñas no coinciden.")
                else:
                    try:
                        client.rpc("cambiar_password_usuario", {
                            "p_id": u["id"],
                            "p_nueva_password": nueva_pw,
                        }).execute()
                        registrar(client, "MODIFICAR", "USUARIO", f"{u['usuario']}: cambio de contraseña")
                        st.success(f"✅ Contraseña de **{u['usuario']}** actualizada.")
                    except Exception as e:
                        st.error(f"❌ No se pudo cambiar: {str(e)[:200]}")


    # ==============================================================
    # ELIMINAR
    # ==============================================================
    elif accion == "eliminar":
        st.markdown("### 🗑️ Eliminar usuario")
        st.warning("⚠️ La eliminación es **permanente**. Si solo quieres desactivar temporalmente, "
                   "usa la opción **Editar usuario** y desmarca **Activo**.")

        usuarios = _cargar_usuarios()
        # Ocultar al usuario actual del selector (para evitar tentaciones)
        usuarios_elim = [u for u in usuarios if u["usuario"] != USUARIO_ACTUAL]

        if not usuarios_elim:
            st.info("No hay usuarios eliminables (aparte del tuyo).")
        else:
            opciones = [f"{u['usuario']} · {_info(u)[0]} · {ROL_LABELS.get(_info(u)[1], _info(u)[1])}"
                        for u in usuarios_elim]
            idx = st.selectbox("Elige el usuario a eliminar", range(len(opciones)),
                               format_func=lambda i: opciones[i], key="del_usu_sel")
            u = usuarios_elim[idx]

            st.error(f"⚠️ Vas a eliminar **permanentemente** al usuario **{u['usuario']}** ({_info(u)[0]}).")

            confirmo = st.checkbox(
                f"✓ Confirmo que quiero eliminar permanentemente al usuario **{u['usuario']}**.",
                key="conf_del_usu"
            )

            if st.button(f"🗑️ Eliminar {u['usuario']}", type="primary",
                         disabled=not confirmo, key="btn_del_usu"):
                try:
                    client.rpc("eliminar_usuario", {
                        "p_id": u["id"],
                        "p_usuario_actual": USUARIO_ACTUAL,
                    }).execute()
                    registrar(client, "ELIMINAR", "USUARIO", u["usuario"])
                    st.success(f"✅ Usuario **{u['usuario']}** eliminado.")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ No se pudo eliminar: {str(e)[:200]}")
"""
Punto de entrada del Sistema de Gestión de Clases UVM.
Login + navegación según el rol del usuario.
"""
import sys
import base64
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import streamlit as st

from app.utils.queries import get_client
from app.utils.prefectos import separar as separar_prefecto, cargar_mapa as cargar_mapa_prefectos

st.set_page_config(
    page_title="Gestor de Clases UVM",
    page_icon="assets/uvm_logo.png",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================
# LOGO UVM en el header del sidebar (vía CSS)
# ============================================
def _logo_base64(ruta):
    with open(ruta, "rb") as f:
        return base64.b64encode(f.read()).decode()

_logo_b64 = _logo_base64("assets/uvm_logo.png")

# CSS base: se aplica siempre (logo del sidebar, ocultar el stLogo default y toolbar del data_editor)
st.markdown(f"""
    <style>
        [data-testid="stSidebarHeader"] {{
            background-image: url("data:image/png;base64,{_logo_b64}");
            background-repeat: no-repeat;
            background-position: center;
            background-size: contain;
            height: 120px;
            margin: 0.5rem 1rem 0.5rem 1rem;
        }}
        [data-testid="stLogo"] {{ display: none; }}
        /* Toolbar del data_editor: agrandar solo el ícono, mantener el botón compacto,
           y subir el toolbar para que no lo tape la tabla. */
        [data-testid="stElementToolbar"] {{
            opacity: 1 !important;
            z-index: 10 !important;
            margin-top: -14px !important;
        }}
        [data-testid="stElementToolbar"] button {{
            padding: 6px !important;
            min-width: 34px !important;
            min-height: 34px !important;
        }}
        [data-testid="stElementToolbar"] button svg {{
            width: 20px !important;
            height: 20px !important;
        }}
    </style>
""", unsafe_allow_html=True)


# Diseño adaptable a computadora, tableta y móvil
from app.utils.ui import estilos_responsivos
estilos_responsivos()


# ============================================
# LOGIN / LOGOUT
# ============================================
def pantalla_login():
    # CSS de fuentes grandes: SOLO en la pantalla de login
    st.markdown("""
        <style>
            [data-testid="stMarkdownContainer"] p { font-size: 1.25rem; line-height: 1.65; }
            [data-testid="stMarkdownContainer"] li { font-size: 1.25rem; line-height: 1.65; }
            [data-testid="stWidgetLabel"] label p { font-size: 1.15rem; }
            [data-testid="stRadio"] label p,
            [data-baseweb="tab"] { font-size: 1.12rem; }
            [data-testid="stCaptionContainer"] p { font-size: 1.0rem; }
        </style>
    """, unsafe_allow_html=True)

    col_i, col_c, col_d = st.columns([1, 1.3, 1])
    with col_c:
        st.markdown("<div style='height:5vh'></div>", unsafe_allow_html=True)
        st.markdown(
            f"<div style='text-align:center'>"
            f"<img src='data:image/png;base64,{_logo_b64}' style='max-width:220px; width:60%'></div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<h2 style='text-align:center; margin-bottom:0'>Sistema de Gestión de Clases</h2>"
            "<p style='text-align:center; color:#858584; margin-top:4px'>"
            "Universidad del Valle de México · Campus Querétaro</p>",
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:2vh'></div>", unsafe_allow_html=True)

        # Dentro de un formulario: al presionar "Entrar" se envía lo que haya en los campos,
        # incluso si el navegador los llenó solo (autocompletado). Enter también envía.
        with st.form("form_login", border=False):
            usuario = st.text_input("Usuario", key="login_usuario", placeholder="Tu usuario")
            password = st.text_input("Contraseña", type="password", key="login_password", placeholder="Tu contraseña")
            entrar = st.form_submit_button("Entrar", type="primary", width="stretch")

        # Pista al navegador: es un login, no un registro (evita el popup de "crear contraseña")
        st.html(
            """
            <script>
            const d = window.parent.document;
            d.querySelectorAll('input[type=password]').forEach(function(el){
                el.setAttribute('autocomplete','current-password');
            });
            const u = d.querySelector('input[aria-label="Usuario"]');
            if (u) { u.setAttribute('autocomplete','username'); }
            </script>
            """,
            unsafe_allow_javascript=True,
        )

        if entrar:
            usuario = (usuario or "").strip()
            if not usuario or not password:
                st.error("Escribe tu usuario y contraseña.")
                return
            try:
                client = get_client()
                res = client.rpc("verificar_login",
                                 {"p_usuario": usuario, "p_password": password}).execute().data
                if res:
                    u = res[0]
                    st.session_state["logged_in"] = True
                    st.session_state["usuario"] = u["usuario"]
                    nombre_limpio, edificios = separar_prefecto(u["nombre"])
                    try:
                        _mapa = cargar_mapa_prefectos(client)
                    except Exception:
                        _mapa = {}
                    if u["usuario"] in _mapa:
                        edificios = _mapa[u["usuario"]]
                    st.session_state["nombre"] = nombre_limpio
                    st.session_state["rol"] = "prefecto" if edificios is not None else u["rol"]
                    st.session_state["edificios"] = edificios or []
                    st.rerun()
                else:
                    st.error("Usuario o contraseña incorrectos.")
            except Exception as e:
                st.error(f"No se pudo verificar el login: {e}")


def cerrar_sesion():
    for k in ["logged_in", "usuario", "nombre", "rol", "edificios"]:
        st.session_state.pop(k, None)
    st.rerun()


# ============================================
# DEFINIR PÁGINAS
# ============================================
inicio = st.Page("paginas/inicio.py", title="Inicio", icon="🏠", default=True)
buscar = st.Page("paginas/buscar_clases.py", title="Clases", icon="🔍")
maestros = st.Page("paginas/maestros.py", title="Maestros", icon="👨‍🏫")
salones = st.Page("paginas/salones.py", title="Salones", icon="🚪")
materias = st.Page("paginas/materias.py", title="Materias", icon="📚")
choques = st.Page("paginas/choques.py", title="Choques", icon="🚨")
reportes = st.Page("paginas/reportes.py", title="Reportes", icon="📊")
ocupacion = st.Page("paginas/ocupacion_escenarios.py", title="Ocupación de escenarios", icon="🏫")
apertura = st.Page("paginas/apertura_escenarios.py", title="Apertura de escenarios (prefectos)", icon="🔑")
exportar = st.Page("paginas/exportar.py", title="Exportar Datos", icon="📤")
subir = st.Page("paginas/subir_excel.py", title="Subir Excel", icon="📥")
editar = st.Page("paginas/editar_clases.py", title="Editar Clases", icon="✏️")
agregar = st.Page("paginas/agregar_clase.py", title="Agregar Clase", icon="➕")
agregar_esc = st.Page("paginas/agregar_escenario.py", title="Agregar Escenario", icon="🏫")
reservar = st.Page("paginas/reservar_escenario.py", title="Reservar Escenario", icon="📅")
gestionar = st.Page("paginas/archivar_eliminar.py", title="Archivar / Eliminar", icon="🗑️")
bitacora = st.Page("paginas/bitacora.py", title="Bitácora de cambios", icon="📋")
respaldo = st.Page("paginas/respaldo_completo.py", title="Respaldo completo", icon="💾")
admin_cuentas = st.Page("paginas/administrar_usuarios.py", title="Administrar cuentas", icon="👤")

# ============================================
# NAVEGACIÓN: primero login, luego menú según rol
# ============================================
if not st.session_state.get("logged_in"):
    # Sin sesión: solo se ve la pantalla de login
    st.navigation([st.Page(pantalla_login, title="Iniciar sesión", icon="🔒")]).run()
else:
    rol = st.session_state.get("rol", "viewer")

    # Prefecto: solo ve el módulo de apertura de escenarios
    if rol == "prefecto":
        menu = {"Prefectura": [apertura]}
    # Estas secciones las ven TODOS los demás roles
    else:
        menu = {
            "Principal": [inicio, buscar, maestros, salones, apertura],
            "Reportes": [reportes, ocupacion, exportar],
            "Alertas": [choques],
        }

    # Solo admin y moderador pueden modificar datos
    if rol in ("admin", "moderador"):
        administracion = [editar, agregar, agregar_esc, reservar, gestionar]
        if rol == "admin":
            administracion.append(subir)  # Subir Excel: solo admin
            administracion.append(admin_cuentas)  # Administrar cuentas: solo admin
            administracion.append(bitacora)  # Bitácora de cambios: solo admin
            administracion.append(respaldo)  # Respaldo completo: solo admin
        menu["Administración"] = administracion

    pg = st.navigation(menu)

    # Datos del usuario + botón de salir, abajo en el sidebar
    with st.sidebar:
        st.divider()
        st.caption(f"👤 {st.session_state.get('nombre', '')} · rol: {rol}")
        if st.button("🔒 Cerrar sesión", width="stretch"):
            cerrar_sesion()

    pg.run()

    # ============================================
    # FIX: cerrar dropdown del data_editor al scrollear
    # (evita que el popup se quede flotando fuera de lugar)
    # ============================================
    st.html("""
    <script>
    (function() {
        const parentDoc = window.parent.document;
        const parentWin = window.parent;

        // Evitar registrar el listener múltiples veces al hacer rerun
        if (parentWin.__uvmScrollFixInstalado) return;
        parentWin.__uvmScrollFixInstalado = true;

        function cerrarPopup() {
            const evt = {
                key: 'Escape', code: 'Escape',
                keyCode: 27, which: 27, bubbles: true
            };
            parentDoc.dispatchEvent(new KeyboardEvent('keydown', evt));
            parentDoc.body.dispatchEvent(new KeyboardEvent('keydown', evt));
        }

        parentDoc.addEventListener('scroll', cerrarPopup, true);
        parentWin.addEventListener('scroll', cerrarPopup, true);
        parentDoc.addEventListener('wheel', cerrarPopup, true);
    })();
    </script>
    """, unsafe_allow_javascript=True)
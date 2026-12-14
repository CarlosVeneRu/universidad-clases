"""
Componentes visuales reutilizables para mantener consistencia entre páginas.
"""
import streamlit as st


def encabezado(titulo, subtitulo="", icono=""):
    """
    Dibuja un encabezado consistente y centrado para cualquier página.
    
    titulo: el nombre de la página (ej: "Clases")
    subtitulo: texto descriptivo debajo (opcional)
    icono: emoji que acompaña el título (opcional)
    """
    sub_html = ""
    if subtitulo:
        sub_html = (
            f"<div class='uvm-enc-sub' style='font-size:1.05rem; color:#858584; margin-top:8px; font-weight:400;'>"
            f"{subtitulo}</div>"
        )
    
    icono_html = f"{icono} " if icono else ""
    
    st.markdown(
        f"""
        <div class="uvm-encabezado" style="
            background: linear-gradient(90deg, rgba(244,244,244,0) 0%, #F4F4F4 50%, rgba(244,244,244,0) 100%);
            border-top: 3px solid #D7282F;
            border-bottom: 3px solid #D7282F;
            padding: 24px 16px;
            margin-bottom: 22px;
            text-align: center;
        ">
            <div class="uvm-enc-titulo" style="font-size:2.3rem; font-weight:800; color:#000000; line-height:1.15;">
                {icono_html}{titulo}
            </div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True
    )


CSS_RESPONSIVO = """
<style>
/* ===== Diseño adaptable: escritorio, portátil, tableta y móvil ===== */
/* Las tablas y gráficas nunca se salen de la pantalla: si no caben, se desplazan de lado */
[data-testid="stDataFrame"], [data-testid="stDataEditor"], [data-testid="stTable"],
[data-testid="stPlotlyChart"], [data-testid="stMarkdownContainer"] table {
    max-width: 100%;
    overflow-x: auto;
}
[data-testid="stMarkdownContainer"] img { max-width: 100%; height: auto; }

/* Portátil chica y tableta (hasta 1100 px): las filas de muchas columnas se acomodan
   en varios renglones en vez de apretarse */
@media (max-width: 1100px) {
    [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; row-gap: 0.5rem; }
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 260px !important;
        min-width: min(260px, 100%) !important;
    }
    .block-container, [data-testid="stMainBlockContainer"] {
        padding-left: 1.5rem !important; padding-right: 1.5rem !important;
    }
    .uvm-enc-titulo { font-size: 1.9rem !important; }
}

/* Móvil (hasta 640 px): una sola columna, menos márgenes, botones a todo lo ancho */
@media (max-width: 640px) {
    .block-container, [data-testid="stMainBlockContainer"] {
        padding: 3.5rem 0.75rem 2rem 0.75rem !important;
    }
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 100% !important; min-width: 100% !important;
    }
    .uvm-encabezado { padding: 14px 8px !important; margin-bottom: 14px !important; }
    .uvm-enc-titulo { font-size: 1.45rem !important; }
    .uvm-enc-sub { font-size: 0.92rem !important; }
    h1 { font-size: 1.6rem !important; }
    h2 { font-size: 1.35rem !important; }
    h3 { font-size: 1.15rem !important; }
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
        width: 100%; min-height: 44px;
    }
    /* Evita que el iPhone haga zoom al escribir */
    input, textarea, [data-baseweb="select"] * { font-size: 16px !important; }
    [data-testid="stMetricValue"] { font-size: 1.4rem !important; }
    /* Pestañas: se desplazan de lado */
    [data-baseweb="tab-list"] { overflow-x: auto; flex-wrap: nowrap; }
    [data-testid="stSidebar"] { min-width: 80vw !important; }
}
</style>
"""


def estilos_responsivos():
    """Aplica el CSS que adapta la app a computadora, tableta y móvil. Se llama una vez en streamlit_app.py."""
    st.markdown(CSS_RESPONSIVO, unsafe_allow_html=True)

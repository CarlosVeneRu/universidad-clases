"""
Perfil de Prefecto sin cambiar la base de datos.
El usuario se guarda con rol 'viewer' y sus edificios van al final del nombre:
    "Juan Pérez [Prefecto: J, K]"
Al iniciar sesión, la app lo reconoce como rol 'prefecto' y solo le muestra
el módulo de Apertura de escenarios, filtrado a sus edificios.
"""
import re

ROL_BD_PREFECTO = "viewer"
_TAG = re.compile(r"\s*\[\s*Prefecto\s*:\s*([^\]]*)\]\s*$", re.IGNORECASE)


def separar(nombre):
    """'Juan Pérez [Prefecto: J, K]' -> ('Juan Pérez', ['J', 'K']). Sin etiqueta -> (nombre, None)."""
    nombre = nombre or ""
    m = _TAG.search(nombre)
    if not m:
        return nombre.strip(), None
    edificios = [e.strip().upper() for e in m.group(1).split(",") if e.strip()]
    return nombre[:m.start()].strip(), edificios


def componer(nombre, edificios):
    """Nombre limpio + edificios -> texto que se guarda en la base."""
    limpio, _ = separar(nombre)
    eds = ", ".join(sorted({e.strip().upper() for e in edificios if e and e.strip()}))
    return f"{limpio} [Prefecto: {eds}]"


def rol_efectivo(usuario, mapa=None):
    """Rol con el que se trata al usuario en la app ('prefecto' si está en la tabla o trae la etiqueta)."""
    if mapa and usuario.get("usuario") in mapa:
        return "prefecto"
    _, eds = separar(usuario.get("nombre"))
    return "prefecto" if eds is not None else usuario.get("rol")


# ---- Tabla opcional prefecto_edificios (si Carlos ya la creó) ----
TABLA = "prefecto_edificios"


def tabla_disponible(client):
    from app.utils.esquema import existe
    return existe(client, TABLA)


def cargar_mapa(client):
    """{usuario: [edificios]} desde la tabla opcional. Vacío si no existe."""
    if not tabla_disponible(client):
        return {}
    try:
        filas = client.table(TABLA).select("usuario, edificios").execute().data or []
    except Exception:
        return {}
    return {f["usuario"]: [e.strip().upper() for e in (f.get("edificios") or "").split(",") if e.strip()]
            for f in filas if f.get("usuario")}


def guardar(client, usuario, edificios):
    """Guarda (o borra si edificios es None) los edificios del prefecto en la tabla opcional."""
    if not tabla_disponible(client):
        return False
    if edificios is None:
        client.table(TABLA).delete().eq("usuario", usuario).execute()
    else:
        client.table(TABLA).upsert({"usuario": usuario,
                                    "edificios": ", ".join(sorted({e.upper() for e in edificios}))}).execute()
    return True


def edificios_de(usuario, nombre, mapa):
    """Edificios del usuario: primero la tabla, si no la etiqueta del nombre. None si no es prefecto."""
    if usuario in mapa:
        return mapa[usuario]
    return separar(nombre)[1]

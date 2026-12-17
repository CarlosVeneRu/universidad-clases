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


def rol_efectivo(usuario):
    """Rol con el que se trata al usuario en la app ('prefecto' si trae la etiqueta)."""
    _, eds = separar(usuario.get("nombre"))
    return "prefecto" if eds is not None else usuario.get("rol")

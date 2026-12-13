"""
Alta manual de escenarios (salones) en la tabla 'salones'.
Se usa desde la página "Agregar escenario" y desde "Agregar Clase"
(para crear un salón al vuelo si no aparece en la lista).
"""
import re
import streamlit as st

# Formato de los salones de Banner: campus + edificio/letra + número, p. ej. 11-F001, 11-LAB02
PATRON_CODIGO = re.compile(r"^\d{1,3}-[A-Z0-9]{2,10}$")
CAMPUS_DEFAULT = 11  # Querétaro


def normalizar_codigo(txt):
    """Quita espacios y pasa a mayúsculas: ' 11-f001 ' -> '11-F001'."""
    return re.sub(r"\s+", "", str(txt or "")).upper()


def validar_salon(codigo, capacidad, codigos_existentes):
    """Devuelve la lista de problemas (vacía si todo está bien)."""
    problemas = []
    if not codigo:
        problemas.append("Escribe el código del escenario (ej. 11-F001).")
    elif not PATRON_CODIGO.match(codigo):
        problemas.append(f"El código '{codigo}' no tiene el formato esperado: campus-guion-salón, ej. 11-F001.")
    elif "-Z" in codigo:
        problemas.append("Los códigos con '-Z' son virtuales; para una clase virtual marca la casilla 'Virtual' en el horario.")
    elif codigo in codigos_existentes:
        problemas.append(f"El escenario {codigo} ya existe; elígelo de la lista.")
    if capacidad is None or int(capacidad) < 0:
        problemas.append("La capacidad debe ser 0 o más.")
    return problemas


def campus_de_codigo(codigo):
    try:
        return int(codigo.split("-")[0])
    except Exception:
        return CAMPUS_DEFAULT


def crear_salon(client, codigo, descripcion, capacidad, tipo_uso, tipo_codigo=None):
    """Inserta el salón. Asegura antes que el campus exista (igual que el cargador de Excel)."""
    campus_id = campus_de_codigo(codigo)
    existe_campus = client.table("campus").select("id").eq("id", campus_id).execute().data
    if not existe_campus:
        client.table("campus").insert({
            "id": campus_id,
            "nombre": "QUERETARO" if campus_id == 11 else f"CAMPUS_{campus_id}",
        }).execute()
    client.table("salones").insert({
        "codigo": codigo,
        "descripcion": descripcion or None,
        "capacidad": int(capacidad or 0),
        "tipo_uso_codigo": tipo_codigo or None,
        "tipo_uso_descripcion": tipo_uso or None,
        "campus_id": campus_id,
    }).execute()


def formulario_salon_nuevo(client, codigos_existentes, tipos_uso, key_prefix):
    """Dibuja el formulario de escenario nuevo. Devuelve el código creado o None."""
    c1, c2 = st.columns(2)
    with c1:
        codigo = normalizar_codigo(st.text_input("Código del escenario *", key=f"{key_prefix}_codigo",
                                                 placeholder="Ej. 11-F001"))
        capacidad = st.number_input("Capacidad (alumnos)", min_value=0, step=1, value=30,
                                    key=f"{key_prefix}_cap")
    with c2:
        descripcion = st.text_input("Descripción", key=f"{key_prefix}_desc",
                                    placeholder="Ej. Aula edificio F planta baja").strip()
        from app.utils.ocupacion import DESC_TIPOS, nombre_tipo
        opciones_tipo = [""] + sorted(DESC_TIPOS)
        tipo_cod = st.selectbox("Tipo de uso (catálogo Banner)", opciones_tipo, key=f"{key_prefix}_tipo",
                                format_func=lambda t: "— Sin especificar —" if t == "" else nombre_tipo(t),
                                help="Define qué materias se pueden programar aquí (p. ej. SA06 = salón pupitre).")
        tipo = DESC_TIPOS.get(tipo_cod, "")

    if st.button("Agregar escenario", key=f"{key_prefix}_btn"):
        problemas = validar_salon(codigo, capacidad, codigos_existentes)
        if problemas:
            for p in problemas:
                st.error(p)
            return None
        try:
            crear_salon(client, codigo, descripcion, capacidad, tipo, tipo_cod)
        except Exception as e:
            st.error(f"No se pudo guardar el escenario: {e}")
            return None
        st.cache_data.clear()
        return codigo
    return None

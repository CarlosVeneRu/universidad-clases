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


def _tipo_principal(tipo_uso_codigo):
    """De '11-...' multifuncional 'CC01,SA06' toma el primer código que esté en el catálogo."""
    from app.utils.ocupacion import DESC_TIPOS
    for t in str(tipo_uso_codigo or "").split(","):
        t = t.strip().upper()
        if t in DESC_TIPOS:
            return t
    return ""


def formulario_salon_nuevo(client, salones_existentes, key_prefix):
    """Formulario de escenario. salones_existentes: {codigo: {descripcion, capacidad, tipo_uso_codigo}}.
    Al elegir un escenario que ya existe, llena solos descripción, capacidad y tipo de uso,
    y el botón guarda los cambios. Si el código es nuevo, lo da de alta.
    Devuelve el código guardado o None."""
    from app.utils.ocupacion import DESC_TIPOS, nombre_tipo
    k_cod, k_cap, k_desc, k_tipo = (f"{key_prefix}_codigo", f"{key_prefix}_cap",
                                    f"{key_prefix}_desc", f"{key_prefix}_tipo")
    st.session_state.setdefault(k_cap, 30)

    def _al_elegir():
        cod = normalizar_codigo(st.session_state.get(k_cod))
        s = salones_existentes.get(cod)
        if s:
            st.session_state[k_desc] = s.get("descripcion") or ""
            st.session_state[k_cap] = int(s.get("capacidad") or 0)
            st.session_state[k_tipo] = _tipo_principal(s.get("tipo_uso_codigo"))

    opciones_tipo = [""] + sorted(DESC_TIPOS)
    if st.session_state.get(k_tipo) not in opciones_tipo:
        st.session_state[k_tipo] = ""

    c1, c2 = st.columns(2)
    with c1:
        elegido = st.selectbox(
            "Código del escenario *", sorted(salones_existentes), index=None, key=k_cod,
            accept_new_options=True, on_change=_al_elegir,
            placeholder="Elige uno de la lista o escribe uno nuevo (ej. 11-F001)",
            format_func=lambda c: f"{c} · {salones_existentes[c].get('descripcion') or ''}"
                                  if c in salones_existentes else c,
        )
        codigo = normalizar_codigo(elegido)
        existe = codigo in salones_existentes
        capacidad = st.number_input("Capacidad (alumnos)", min_value=0, step=1, key=k_cap)
    with c2:
        descripcion = st.text_input("Descripción", key=k_desc,
                                    placeholder="Ej. Aula edificio F planta baja").strip()
        tipo_cod = st.selectbox("Tipo de uso (catálogo Banner)", opciones_tipo, key=k_tipo,
                                format_func=lambda t: "— Sin especificar —" if t == "" else nombre_tipo(t),
                                help="Define qué materias se pueden programar aquí (p. ej. SA06 = salón pupitre).")
        tipo = DESC_TIPOS.get(tipo_cod, "")

    if existe:
        st.caption(f"ℹ️ {codigo} ya está registrado: se cargaron sus datos. Si cambias algo, pulsa "
                   "**Guardar cambios**. Para usarlo en un horario, elígelo en la columna Salón.")
    etiqueta = "Guardar cambios" if existe else "Agregar escenario"
    if st.button(etiqueta, key=f"{key_prefix}_btn", disabled=not codigo):
        if existe:
            original = salones_existentes[codigo]
            cambios = {"descripcion": descripcion or None, "capacidad": int(capacidad or 0)}
            if tipo_cod != _tipo_principal(original.get("tipo_uso_codigo")):
                cambios.update({"tipo_uso_codigo": tipo_cod or None, "tipo_uso_descripcion": tipo or None})
            try:
                client.table("salones").update(cambios).eq("codigo", codigo).execute()
                from app.utils.bitacora import registrar
                registrar(client, "MODIFICAR", "ESCENARIO", f"{codigo}: {cambios}")
            except Exception as e:
                st.error(f"No se pudo guardar el escenario: {e}")
                return None
            st.cache_data.clear()
            return codigo
        problemas = validar_salon(codigo, capacidad, set(salones_existentes))
        if problemas:
            for p in problemas:
                st.error(p)
            return None
        try:
            crear_salon(client, codigo, descripcion, capacidad, tipo, tipo_cod)
            from app.utils.bitacora import registrar
            registrar(client, "AGREGAR", "ESCENARIO", f"{codigo} · {descripcion} · cap {capacidad} · {tipo_cod}")
        except Exception as e:
            st.error(f"No se pudo guardar el escenario: {e}")
            return None
        st.cache_data.clear()
        return codigo
    return None

"""Kairos · App de gestión para la importadora de skin care coreano.

Ejecutar localmente:  streamlit run app.py
"""
import streamlit as st

from comun import motor, usuario
from servicios import autenticar, cambiar_clave, crear_usuario, hay_usuarios

st.set_page_config(page_title="Kairos", page_icon="🌸", layout="centered",
                   initial_sidebar_state="collapsed")

st.markdown("""
<style>
  .block-container {padding-top: 2.2rem; padding-bottom: 4rem; max-width: 760px;}
  div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {
      width: 100%; min-height: 2.9rem; border-radius: 12px; font-weight: 600;}
  [data-testid="stMetricValue"] {font-size: 1.45rem;}
  .kairos-logo {font-size: 2.1rem; font-weight: 800; color: #7A3E55; letter-spacing: -0.02em;}
</style>
""", unsafe_allow_html=True)

m = motor()

# 0) Catálogo público: no requiere iniciar sesión (solo si está activado en Ajustes)
if "catalogo" in st.query_params:
    from comun import config as _config
    if _config()["catalogo_publico"] >= 1:
        from paginas import catalogo
        catalogo.mostrar_publico()
        st.stop()


def logo(sub="Gestión de productos y ventas"):
    st.markdown("<div class='kairos-logo'>Kairos</div>", unsafe_allow_html=True)
    st.caption(sub)


# 1) Primera vez: no hay usuarios → crear el administrador
if not hay_usuarios(m):
    logo("Configuración inicial")
    st.info("No hay usuarios todavía. Crea la cuenta de administrador.")
    with st.form("admin_inicial"):
        u = st.text_input("Usuario", value="felipe")
        n = st.text_input("Nombre", value="Felipe Valladares")
        c1 = st.text_input("Contraseña", type="password")
        c2 = st.text_input("Repite la contraseña", type="password")
        if st.form_submit_button("Crear administrador"):
            if len(c1) < 8 or c1 != c2:
                st.error("La contraseña debe tener al menos 8 caracteres y coincidir.")
            else:
                crear_usuario(m, u, n, "admin", c1, debe_cambiar=False)
                st.success("Listo. Ahora inicia sesión.")
                st.rerun()
    st.stop()

# 2) Inicio de sesión
if "usuario" not in st.session_state:
    logo()
    with st.form("login"):
        u = st.text_input("Usuario", autocomplete="username")
        c = st.text_input("Contraseña", type="password", autocomplete="current-password")
        if st.form_submit_button("Ingresar"):
            fila = autenticar(m, u, c)
            if fila:
                fila.pop("pass_hash", None)
                st.session_state["usuario"] = fila
                st.rerun()
            else:
                st.error("Usuario o contraseña incorrectos.")
    st.caption("Acceso solo para usuarios autorizados.")
    st.stop()

# 3) Cambio de contraseña obligatorio la primera vez
if usuario().get("debe_cambiar"):
    logo("Crea tu contraseña")
    st.write(f"Hola {usuario()['nombre']}, elige una contraseña personal para continuar.")
    with st.form("nueva_clave"):
        c1 = st.text_input("Nueva contraseña", type="password")
        c2 = st.text_input("Repite la contraseña", type="password")
        if st.form_submit_button("Guardar"):
            if len(c1) < 8 or c1 != c2:
                st.error("Debe tener al menos 8 caracteres y coincidir.")
            else:
                cambiar_clave(m, usuario()["id"], c1)
                st.session_state["usuario"]["debe_cambiar"] = False
                st.rerun()
    st.stop()

# 4) Navegación según el rol
from paginas import clientes, inicio, informes, lotes, productos, usuarios, ventas  # noqa: E402

rol = usuario()["rol"]
paginas = [
    st.Page(inicio.mostrar, title="Inicio", icon=":material/home:", url_path="inicio", default=True),
    st.Page(ventas.mostrar, title="Ventas", icon=":material/point_of_sale:", url_path="ventas"),
    st.Page(productos.mostrar, title="Productos", icon=":material/inventory_2:", url_path="productos"),
    st.Page(clientes.mostrar, title="Clientes", icon=":material/group:", url_path="clientes"),
]
if rol in ("admin", "socio"):
    paginas += [
        st.Page(lotes.mostrar, title="Lotes", icon=":material/local_shipping:", url_path="lotes"),
        st.Page(informes.mostrar, title="Informes", icon=":material/insights:", url_path="informes"),
    ]
if rol == "admin":
    paginas.append(st.Page(usuarios.mostrar, title="Ajustes", icon=":material/settings:", url_path="ajustes"))

import comun  # noqa: E402
comun.PAGINAS.clear()
comun.PAGINAS.update({pg.url_path: pg for pg in paginas})
nav = st.navigation(paginas, position="top")

with st.sidebar:
    st.markdown(f"**{usuario()['nombre']}** · {rol}")
    if st.button("Cerrar sesión"):
        st.session_state.clear()
        st.rerun()

nav.run()

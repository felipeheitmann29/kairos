import streamlit as st
from sqlalchemy import select, update

from comun import config, motor, usuario
from db import ROLES, guardar_config, usuarios
from servicios import cambiar_clave, clave_temporal, crear_usuario, df


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Ajustes")
    t1, t2, t3 = st.tabs(["Usuarios", "Parámetros", "Mi contraseña"])
    with t1:
        d = df(m, select(usuarios.c.id, usuarios.c.usuario, usuarios.c.nombre, usuarios.c.rol, usuarios.c.activo))
        st.dataframe(d.drop(columns="id"), hide_index=True, width="stretch")
        st.markdown("**Crear usuario**")
        with st.form("nuevo_usuario", clear_on_submit=True):
            c1, c2 = st.columns(2)
            u = c1.text_input("Usuario (sin espacios)")
            n = c2.text_input("Nombre")
            rol = st.selectbox("Rol", ROLES, index=2,
                               help="admin: todo · socio: todo menos usuarios · vendedor: ventas y productos, sin costos")
            if st.form_submit_button("Crear") and u.strip() and n.strip():
                if u.strip().lower() in set(d["usuario"]):
                    st.error("Ese usuario ya existe.")
                else:
                    clave = crear_usuario(m, u, n, rol)
                    st.success(f"Usuario creado. Contraseña temporal: **{clave}** — compártela por un medio privado; se pedirá cambiarla al entrar.")
        st.markdown("**Restablecer o desactivar**")
        otros = d[d["id"] != usuario()["id"]]
        if not otros.empty:
            sel = st.selectbox("Usuario", otros["usuario"].tolist())
            fila = otros[otros["usuario"] == sel].iloc[0]
            a, b = st.columns(2)
            if a.button("Nueva contraseña temporal"):
                clave = clave_temporal()
                cambiar_clave(m, int(fila["id"]), clave, debe_cambiar=True)
                st.success(f"Contraseña temporal de {sel}: **{clave}**")
            if b.button("Activar / desactivar"):
                with m.begin() as cx:
                    cx.execute(update(usuarios).where(usuarios.c.id == int(fila["id"])).values(activo=not bool(fila["activo"])))
                st.rerun()
    with t2:
        with st.form("parametros"):
            iva = st.number_input("IVA %", value=cfg["iva_pct"], step=1.0)
            margen = st.number_input("Margen objetivo %", value=cfg["margen_objetivo_pct"], step=1.0)
            gastos = st.number_input("Gastos fijos mensuales (CLP)", value=int(cfg["gastos_fijos_mes"]), step=50000,
                                     help="Arriendo, sueldos, publicidad, contador, etc. Se usa para el punto de equilibrio.")
            dias = st.number_input("Alertar vencimientos con (días)", value=int(cfg["dias_alerta_vencimiento"]), step=15)
            if st.form_submit_button("Guardar parámetros"):
                guardar_config(m, {"iva_pct": iva, "margen_objetivo_pct": margen,
                                   "gastos_fijos_mes": gastos, "dias_alerta_vencimiento": dias})
                st.success("Parámetros guardados.")
    with t3:
        with st.form("mi_clave"):
            c1 = st.text_input("Nueva contraseña", type="password")
            c2 = st.text_input("Repite", type="password")
            if st.form_submit_button("Cambiar"):
                if len(c1) < 8 or c1 != c2:
                    st.error("Mínimo 8 caracteres y deben coincidir.")
                else:
                    cambiar_clave(m, usuario()["id"], c1)
                    st.success("Contraseña cambiada.")

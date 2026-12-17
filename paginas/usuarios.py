import streamlit as st
from sqlalchemy import select, update

from comun import config, motor, usuario
from db import ROLES, guardar_config, usuarios
from servicios import cambiar_clave, clave_temporal, crear_usuario, df, editar_usuario, eliminar_usuario

AYUDA_ROL = "admin: todo · socio: todo menos usuarios y ajustes · vendedor: ventas, productos y clientes, sin costos"


def _usuarios(m):
    d = df(m, select(usuarios.c.id, usuarios.c.usuario, usuarios.c.nombre, usuarios.c.rol, usuarios.c.activo)
           .order_by(usuarios.c.usuario))
    st.dataframe(d.drop(columns="id"), hide_index=True, width="stretch",
                 column_config={"usuario": "Usuario", "nombre": "Nombre", "rol": "Rol", "activo": "Activo"})

    with st.expander("➕ Crear usuario"):
        with st.form("nuevo_usuario", clear_on_submit=True):
            c1, c2 = st.columns(2)
            u = c1.text_input("Usuario (sin espacios)")
            n = c2.text_input("Nombre")
            rol = st.selectbox("Rol", ROLES, index=2, help=AYUDA_ROL)
            if st.form_submit_button("Crear") and u.strip() and n.strip():
                if u.strip().lower() in set(d["usuario"]):
                    st.error("Ese usuario ya existe.")
                elif " " in u.strip():
                    st.error("El usuario no puede tener espacios.")
                else:
                    clave = crear_usuario(m, u, n, rol)
                    st.success(f"Usuario creado. Contraseña temporal: **{clave}** — compártela por un medio privado; "
                               "se pedirá cambiarla al entrar.")

    st.markdown("**Editar un usuario**")
    ops = {f"{r['usuario']} · {r['nombre']}": r for _, r in d.iterrows()}
    sel = st.selectbox("Usuario", list(ops.keys()), index=None, placeholder="Elige un usuario")
    if not sel:
        return
    fila = ops[sel]
    uid = int(fila["id"])
    es_yo = uid == usuario()["id"]
    with st.form(f"editar_{uid}"):
        c1, c2 = st.columns(2)
        nu = c1.text_input("Usuario", value=fila["usuario"])
        nn = c2.text_input("Nombre", value=fila["nombre"])
        nr = st.selectbox("Rol", ROLES, index=ROLES.index(fila["rol"]), help=AYUDA_ROL, disabled=es_yo)
        if st.form_submit_button("Guardar cambios", type="primary"):
            try:
                editar_usuario(m, uid, nu, nn, fila["rol"] if es_yo else nr)
                if es_yo:
                    st.session_state["usuario"].update(usuario=nu.strip().lower(), nombre=nn.strip())
                st.success("Usuario actualizado.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    if es_yo:
        st.caption("Para cambiar tu propia contraseña usa la pestaña Mi contraseña.")
        return
    a, b, c = st.columns(3)
    if a.button("Contraseña temporal", help="Genera una nueva contraseña que deberá cambiar al entrar"):
        clave = clave_temporal()
        cambiar_clave(m, uid, clave, debe_cambiar=True)
        st.success(f"Contraseña temporal de {fila['usuario']}: **{clave}**")
    if b.button("Desactivar" if fila["activo"] else "Activar"):
        with m.begin() as cx:
            cx.execute(update(usuarios).where(usuarios.c.id == uid).values(activo=not bool(fila["activo"])))
        st.rerun()
    if c.button("Eliminar", help="Solo si no tiene ventas registradas"):
        st.session_state["confirmar_eliminar"] = uid
    if st.session_state.get("confirmar_eliminar") == uid:
        st.warning(f"¿Eliminar definitivamente a {fila['usuario']}?")
        x, y = st.columns(2)
        if x.button("Sí, eliminar", type="primary"):
            try:
                eliminar_usuario(m, uid)
                st.session_state.pop("confirmar_eliminar", None)
                st.success("Usuario eliminado.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
        if y.button("Cancelar"):
            st.session_state.pop("confirmar_eliminar", None)
            st.rerun()


def _parametros(m, cfg):
    with st.form("parametros"):
        st.markdown("**Negocio**")
        nombre = st.text_input("Nombre de la tienda", value=cfg["nombre_tienda"])
        c1, c2 = st.columns(2)
        iva = c1.number_input("IVA %", value=cfg["iva_pct"], step=1.0)
        margen = c2.number_input("Margen objetivo %", value=cfg["margen_objetivo_pct"], step=1.0)
        gastos = st.number_input("Gastos fijos mensuales (CLP)", value=int(cfg["gastos_fijos_mes"]), step=50000,
                                 help="Arriendo, sueldos, publicidad, contador, etc. Se usa para el punto de equilibrio.")
        st.markdown("**Stock y pedidos**")
        c3, c4, c5 = st.columns(3)
        dias = c3.number_input("Alerta vencimiento (días)", value=int(cfg["dias_alerta_vencimiento"]), step=15)
        lead = c4.number_input("Días hasta que llega un pedido", value=int(cfg["lead_time_dias"]), step=5)
        cob = c5.number_input("Días que debe durar un pedido", value=int(cfg["cobertura_dias"]), step=15)
        st.markdown("**Catálogo público**")
        publico = st.toggle("Mostrar catálogo público (sin precios de costo ni stock exacto)",
                            value=cfg["catalogo_publico"] >= 1)
        wsp = st.text_input("WhatsApp para pedidos (con código de país, solo números)", value=cfg["whatsapp_numero"],
                            placeholder="56912345678")
        if st.form_submit_button("Guardar parámetros", type="primary"):
            guardar_config(m, {"nombre_tienda": nombre.strip() or "Kairos", "iva_pct": iva, "margen_objetivo_pct": margen,
                               "gastos_fijos_mes": gastos, "dias_alerta_vencimiento": dias, "lead_time_dias": lead,
                               "cobertura_dias": cob, "catalogo_publico": 1 if publico else 0,
                               "whatsapp_numero": "".join(ch for ch in wsp if ch.isdigit())})
            st.success("Parámetros guardados.")
    if cfg["catalogo_publico"] >= 1:
        st.info("El catálogo público está activo. Su dirección es la de esta app terminada en **/?catalogo=1** "
                "(por ejemplo `https://tu-app.streamlit.app/?catalogo=1`). Compártela en Instagram o WhatsApp.")


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Ajustes")
    t1, t2, t3 = st.tabs(["Usuarios", "Parámetros", "Mi contraseña"])
    with t1:
        _usuarios(m)
    with t2:
        _parametros(m, cfg)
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

from datetime import date

import streamlit as st

from comun import config, es_gestor, motor, nombre_producto, usuario
from costeo import clp
from db import CANALES
from servicios import lista_productos, registrar_venta, stock_por_producto, ventas_detalle


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Registrar venta")
    p = lista_productos(m)
    if p.empty:
        st.info("Primero agrega productos y un lote de importación con stock.")
        return
    s = stock_por_producto(m)
    p = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0})
    p = p[p["stock"] > 0]
    if p.empty:
        st.info("No hay productos con stock. Registra un lote de importación.")
        return
    opciones = {nombre_producto(r) + f" · stock {int(r['stock'])}": r for _, r in p.iterrows()}
    eleccion = st.selectbox("Producto", list(opciones.keys()), index=None,
                            placeholder="Busca por nombre, marca o SKU")
    if eleccion:
        prod = opciones[eleccion]
        with st.form("venta", clear_on_submit=True):
            c1, c2 = st.columns(2)
            cantidad = c1.number_input("Cantidad", min_value=1, max_value=int(prod["stock"]), value=1)
            precio = c2.number_input("Precio unitario (con IVA)", min_value=0,
                                     value=int(prod["precio_venta"] or 0), step=1000)
            c3, c4 = st.columns(2)
            canal = c3.selectbox("Canal", CANALES)
            descuento = c4.number_input("Descuento %", min_value=0.0, max_value=100.0, value=0.0, step=5.0)
            fecha = st.date_input("Fecha", value=date.today(), format="DD/MM/YYYY")
            notas = st.text_input("Nota (opcional)", placeholder="Cliente, pedido, etc.")
            if st.form_submit_button("Guardar venta", type="primary"):
                if precio <= 0:
                    st.error("Ingresa el precio.")
                else:
                    total = cantidad * precio * (1 - descuento / 100)
                    try:
                        registrar_venta(m, fecha, canal, usuario()["id"], int(prod["id"]), cantidad,
                                        precio, descuento, notas)
                        st.success(f"Venta guardada: {cantidad} × {prod['nombre']} = {clp(total)}")
                    except ValueError as e:
                        st.error(str(e))

    st.markdown("#### Últimas ventas")
    v = ventas_detalle(m, iva_pct=cfg["iva_pct"])
    if v.empty:
        st.caption("Todavía no hay ventas.")
        return
    cols = ["fecha", "producto", "cantidad", "total_con_iva", "canal", "vendedor"]
    if es_gestor():
        cols.append("margen")
    vista = v[cols].head(30).copy()
    vista["fecha"] = vista["fecha"].dt.strftime("%d/%m")
    st.dataframe(vista, hide_index=True, width="stretch", column_config={
        "fecha": "Fecha", "producto": "Producto", "cantidad": "Cant.",
        "total_con_iva": st.column_config.NumberColumn("Total ($)", format="localized"),
        "canal": "Canal", "vendedor": "Vendió",
        "margen": st.column_config.NumberColumn("Margen ($)", format="localized")})

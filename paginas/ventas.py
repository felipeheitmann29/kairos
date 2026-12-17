from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import insert

from codigos import leer_codigos
from comun import config, es_gestor, motor, nombre_producto, usuario
from costeo import clp
from db import CANALES, clientes
from servicios import (anular_pedido, expandir_pack, lista_clientes, lista_packs, lista_productos,
                       pedidos_recientes, registrar_pedido, stock_por_producto, ventas_detalle)


def _carrito() -> list:
    return st.session_state.setdefault("carrito", [])


def _en_carrito(pid) -> int:
    return sum(l["cantidad"] for l in _carrito() if l["producto_id"] == pid)


def _cliente(m):
    c = lista_clientes(m)
    ops = {"(sin cliente)": None} | {f"{r['nombre']}" + (f" · {r['telefono']}" if pd.notna(r["telefono"]) and r["telefono"] else "")
                                     + f" #{int(r['id'])}": int(r["id"]) for _, r in c.iterrows()}
    sel = st.selectbox("Cliente", list(ops.keys()), key="venta_cliente")
    with st.expander("➕ Cliente nuevo"):
        with st.form("cliente_rapido", clear_on_submit=True):
            n = st.text_input("Nombre *")
            a, b = st.columns(2)
            tel = a.text_input("Teléfono")
            ig = b.text_input("Instagram")
            if st.form_submit_button("Crear cliente") and n.strip():
                with m.begin() as cx:
                    cx.execute(insert(clientes).values(nombre=n.strip(), telefono=tel.strip() or None,
                                                       instagram=ig.strip().lstrip("@") or None))
                st.success(f"Cliente {n} creado. Elígelo en la lista.")
                st.rerun()
    return ops[sel]


def _nueva_venta(m, cfg):
    p = lista_productos(m)
    if p.empty:
        st.info("Primero agrega productos y un lote de importación con stock.")
        return
    s = stock_por_producto(m)
    p = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0})
    con_stock = p[p["stock"] > 0]
    opciones = {nombre_producto(r): r for _, r in con_stock.iterrows()}

    cliente_id = _cliente(m)

    # Escáner: elige el producto según el código de barras de la foto
    n = st.session_state.setdefault("venta_n", 0)
    clave_prod = f"venta_producto_{n}"
    with st.expander("📷 Escanear código de barras"):
        foto = st.file_uploader("Toma una foto del código (en el celular se abre la cámara)",
                                type=["jpg", "jpeg", "png", "webp", "heic"], key="scan_venta")
        if foto is not None and st.session_state.get("scan_venta_ultimo") != foto.file_id:
            st.session_state["scan_venta_ultimo"] = foto.file_id
            codigos = leer_codigos(foto.getvalue())
            if not codigos:
                st.warning("No pude leer el código. Acércate, evita reflejos y que salga completo y derecho.")
            else:
                hit = p[p["codigo_barras"].astype(str).isin(codigos)]
                if hit.empty:
                    st.warning(f"Código {codigos[0]} no está asociado a ningún producto. Agrégalo en Productos > Editar.")
                elif hit.iloc[0]["stock"] <= 0:
                    st.warning(f"{hit.iloc[0]['nombre']} no tiene stock.")
                else:
                    st.session_state[clave_prod] = nombre_producto(hit.iloc[0])
                    st.success(f"Encontrado: {hit.iloc[0]['nombre']}")

    st.markdown("**Agregar producto**")
    if not opciones:
        st.info("No hay productos con stock. Registra un lote de importación.")
    else:
        if st.session_state.get(clave_prod) not in opciones:
            st.session_state.pop(clave_prod, None)
        eleccion = st.selectbox("Producto", list(opciones.keys()), index=None, key=clave_prod,
                                placeholder="Busca por nombre, marca o SKU")
        if eleccion:
            prod = opciones[eleccion]
            libre = int(prod["stock"]) - _en_carrito(int(prod["id"]))
            st.caption(f"Stock disponible: {libre}")
            a, b, c = st.columns(3)
            cant = a.number_input("Cantidad", min_value=1, max_value=max(libre, 1), value=1, key=f"cant_{prod['id']}")
            precio = b.number_input("Precio c/IVA", min_value=0, value=int(prod["precio_venta"] or 0), step=1000,
                                    key=f"precio_{prod['id']}")
            desc = c.number_input("Desc. %", min_value=0.0, max_value=100.0, value=0.0, step=5.0, key=f"desc_{prod['id']}")
            if st.button("Agregar al pedido", disabled=libre <= 0):
                if precio <= 0:
                    st.error("Ingresa el precio.")
                else:
                    _carrito().append({"producto_id": int(prod["id"]), "nombre": prod["nombre"], "cantidad": int(cant),
                                       "precio_unit": float(precio), "descuento_pct": float(desc), "pack_id": None})
                    st.session_state["venta_n"] = n + 1  # deja el buscador vacío para el siguiente producto
                    st.rerun()

    pk = lista_packs(m)
    if not pk.empty:
        with st.expander("🎁 Agregar un pack"):
            nombres = pk.drop_duplicates("id").set_index("nombre")
            sel = st.selectbox("Pack", list(nombres.index), key="venta_pack")
            veces = st.number_input("Cantidad de packs", min_value=1, value=1, key="venta_pack_n")
            fila = nombres.loc[sel]
            st.caption(f"Precio del pack: {clp(fila['precio_venta'])}")
            if st.button("Agregar pack"):
                comp = pk[pk["id"] == fila["id"]]
                lineas = expandir_pack(comp, float(fila["precio_venta"]), int(veces))
                falta = [l for l in lineas
                         if l["cantidad"] + _en_carrito(l["producto_id"]) >
                         int(p.set_index("id").loc[l["producto_id"], "stock"])]
                if falta:
                    st.error("No hay stock suficiente para ese pack.")
                else:
                    nombres_p = p.set_index("id")["nombre"]
                    for l in lineas:
                        _carrito().append(l | {"nombre": f"{nombres_p[l['producto_id']]} (pack {sel})"})
                    st.rerun()

    st.markdown("**Pedido**")
    carrito = _carrito()
    if not carrito:
        st.caption("Agrega uno o más productos.")
        return
    total = 0
    for i, l in enumerate(carrito):
        sub = l["cantidad"] * l["precio_unit"] * (1 - l["descuento_pct"] / 100)
        total += sub
        a, b = st.columns([5, 1])
        extra = f" · -{l['descuento_pct']:.0f}%" if l["descuento_pct"] else ""
        a.write(f"{l['cantidad']}× {l['nombre']} — {clp(sub)}{extra}")
        if b.button("Quitar", key=f"quitar_{i}", type="tertiary"):
            carrito.pop(i)
            st.rerun()
    st.markdown(f"### Total {clp(total)}")
    a, b = st.columns(2)
    canal = a.selectbox("Canal", CANALES)
    fecha = b.date_input("Fecha", value=date.today(), format="DD/MM/YYYY")
    notas = st.text_input("Nota (opcional)")
    a, b = st.columns(2)
    if a.button("Guardar venta", type="primary"):
        try:
            pid, tot = registrar_pedido(m, fecha, canal, usuario()["id"], carrito, cliente_id, notas)
            st.session_state["carrito"] = []
            st.session_state["ultima_venta"] = f"Venta #{pid} guardada: {clp(tot)}"
            st.rerun()
        except ValueError as e:
            st.error(str(e))
    if b.button("Vaciar pedido"):
        st.session_state["carrito"] = []
        st.rerun()


def _ultimas(m, cfg):
    v = ventas_detalle(m, iva_pct=cfg["iva_pct"])
    if v.empty:
        st.caption("Todavía no hay ventas.")
        return
    cols = ["fecha", "producto", "cantidad", "total_con_iva", "canal", "vendedor"] + (["margen"] if es_gestor() else [])
    vista = v[cols].head(50).copy()
    vista["fecha"] = vista["fecha"].dt.strftime("%d/%m")
    st.dataframe(vista, hide_index=True, width="stretch", column_config={
        "fecha": "Fecha", "producto": "Producto", "cantidad": "Cant.",
        "total_con_iva": st.column_config.NumberColumn("Total ($)", format="localized"),
        "canal": "Canal", "vendedor": "Vendió",
        "margen": st.column_config.NumberColumn("Margen ($)", format="localized")})


def _anular(m):
    st.write("Anula una venta mal registrada. El stock vuelve a los lotes de donde salió.")
    d = pedidos_recientes(m, 40)
    if d.empty:
        st.caption("No hay ventas para anular.")
        return
    ops = {f"#{r['clave']} · {pd.to_datetime(r['fecha']):%d/%m} · {clp(r['total'])} · {r['detalle'][:60]}"
           + (f" · {r['cliente']}" if pd.notna(r["cliente"]) and r["cliente"] else ""): r["clave"] for _, r in d.iterrows()}
    sel = st.selectbox("Venta", list(ops.keys()), index=None, placeholder="Elige la venta a anular")
    motivo = st.text_input("Motivo", placeholder="Ej.: precio mal ingresado, devolución")
    confirmar = st.checkbox("Confirmo que quiero anular esta venta")
    if st.button("Anular venta", type="primary", disabled=not (sel and confirmar)):
        try:
            n = anular_pedido(m, ops[sel], usuario()["id"], motivo)
            st.success(f"Venta anulada ({n} línea(s)). El stock fue devuelto.")
        except ValueError as e:
            st.error(str(e))


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Ventas")
    aviso = st.container()  # siempre presente, para que las pestañas no cambien de posición
    if st.session_state.get("ultima_venta"):
        aviso.success(st.session_state.pop("ultima_venta"))
    nombres = ["Nueva venta", "Últimas"] + (["Anular"] if es_gestor() else [])
    tabs = st.tabs(nombres)
    with tabs[0]:
        _nueva_venta(m, cfg)
    with tabs[1]:
        _ultimas(m, cfg)
    if es_gestor():
        with tabs[2]:
            _anular(m)

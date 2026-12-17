from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import select, update

from comun import config, motor, nombre_producto
from costeo import ItemLote, clp, costear_lote, margen_de_precio, precio_sugerido
from db import lote_items, lotes, productos, proveedores
from servicios import df, guardar_lote, lista_productos


def parsear_items(validos: pd.DataFrame, nombres: dict) -> list[dict]:
    """Convierte las filas de la tabla editable en items del lote."""
    lista = []
    for _, r in validos.iterrows():
        prod = nombres[r["producto"]]
        fob = r.get("fob_usd")
        fob = float(fob) if pd.notna(fob) and float(fob) > 0 else float(prod["costo_fob_usd"] or 0)
        venc = r.get("vencimiento")
        venc = pd.to_datetime(venc).date() if venc is not None and pd.notna(venc) else None
        lista.append({"producto_id": int(prod["id"]), "cantidad": int(r["cantidad"]),
                      "fob_unit_usd": fob, "vencimiento": venc, "nombre": prod["nombre"],
                      "precio_venta": prod["precio_venta"] or 0})
    return lista


def _nuevo_lote(m, cfg):
    p = lista_productos(m)
    if p.empty:
        st.info("Primero agrega productos.")
        return
    prov = df(m, select(proveedores.c.id, proveedores.c.nombre))
    st.markdown("**1. Datos del embarque**")
    c1, c2 = st.columns(2)
    codigo = c1.text_input("Código del lote", value=f"L{date.today():%y%m%d}")
    fecha = c2.date_input("Fecha de llegada", value=date.today(), format="DD/MM/YYYY")
    ops_prov = {"(sin proveedor)": None} | {r["nombre"]: int(r["id"]) for _, r in prov.iterrows()}
    prov_id = ops_prov[st.selectbox("Proveedor", list(ops_prov.keys()))]
    c3, c4 = st.columns(2)
    tc = c3.number_input("Tipo de cambio (CLP por USD)", min_value=1.0, value=950.0, step=5.0)
    arancel = c4.number_input("Arancel %", min_value=0.0, value=0.0, step=1.0,
                              help="Con certificado de origen del TLC Chile–Corea podría ser 0%. Confírmalo con tu agente de aduana.")
    c5, c6 = st.columns(2)
    flete = c5.number_input("Flete total (CLP)", min_value=0, value=0, step=10000)
    seguro = c6.number_input("Seguro total (CLP)", min_value=0, value=0, step=5000)
    c7, c8 = st.columns(2)
    agente = c7.number_input("Agente de aduana (CLP)", min_value=0, value=0, step=10000)
    otros = c8.number_input("Otros costos (CLP)", min_value=0, value=0, step=10000,
                            help="Permisos sanitarios, almacenaje, transporte interno, etc.")
    notas = st.text_input("Notas")

    st.markdown("**2. Productos del lote**")
    nombres = {nombre_producto(r): r for _, r in p.iterrows()}
    if "items_lote" not in st.session_state:
        st.session_state["items_lote"] = pd.DataFrame(
            {"producto": pd.Series(dtype="str"), "cantidad": pd.Series(dtype="int"),
             "fob_usd": pd.Series(dtype="float"), "vencimiento": pd.Series(dtype="datetime64[ns]")})
    items = st.data_editor(
        st.session_state["items_lote"], num_rows="dynamic", width="stretch", key="editor_lote",
        column_config={
            "producto": st.column_config.SelectboxColumn("Producto", options=list(nombres.keys()), required=True, width="large"),
            "cantidad": st.column_config.NumberColumn("Cantidad", min_value=1, step=1, required=True),
            "fob_usd": st.column_config.NumberColumn("FOB unit. USD", min_value=0.0, step=0.1, format="%.2f",
                                                     help="Si lo dejas vacío se usa el costo FOB del producto"),
            "vencimiento": st.column_config.DateColumn("Vence", format="DD/MM/YYYY"),
        })
    validos = items.dropna(subset=["producto", "cantidad"])
    if validos.empty:
        st.caption("Agrega filas con el botón + de la tabla.")
        return
    lista = parsear_items(validos, nombres)
    if len({i["producto_id"] for i in lista}) < len(lista):
        st.error("Hay un producto repetido. Usa una sola fila por producto.")
        return

    res, resumen = costear_lote([ItemLote(i["producto_id"], i["cantidad"], i["fob_unit_usd"]) for i in lista],
                                tc, flete, seguro, arancel, agente, otros, cfg["iva_pct"])
    st.markdown("**3. Costo puesto en Chile**")
    tabla = pd.DataFrame([{
        "Producto": i["nombre"], "Cant.": r.cantidad, "FOB": clp(r.fob_unit_clp),
        "Flete+seguro": clp(r.flete_seguro_unit), "Arancel": clp(r.arancel_unit),
        "Aduana+otros": clp(r.agente_otros_unit), "Costo unit.": clp(r.costo_unit_clp),
        "Precio sugerido": clp(precio_sugerido(r.costo_unit_clp, cfg["margen_objetivo_pct"], cfg["iva_pct"])),
        "Margen a precio actual": f"{margen_de_precio(i['precio_venta'], r.costo_unit_clp, cfg['iva_pct']):.0f}%" if i["precio_venta"] else "-",
    } for i, r in zip(lista, res)])
    st.dataframe(tabla, hide_index=True, width="stretch")
    a, b = st.columns(2)
    a.metric("Costo total del lote", clp(resumen["costo_total_clp"]))
    b.metric("IVA importación (crédito fiscal)", clp(resumen["iva_importacion_clp"]))
    actualizar = st.checkbox(f"Actualizar precios de venta al sugerido (margen {cfg['margen_objetivo_pct']:.0f}%)")
    if st.button("Guardar lote y sumar al stock", type="primary"):
        cab = dict(codigo=codigo, fecha=fecha, proveedor_id=prov_id, tipo_cambio=tc, flete_clp=flete,
                   seguro_clp=seguro, arancel_pct=arancel, agente_clp=agente, otros_clp=otros,
                   iva_pct=cfg["iva_pct"], notas=notas)
        guardar_lote(m, cab, lista)
        if actualizar:
            with m.begin() as cx:
                for r in res:
                    cx.execute(update(productos).where(productos.c.id == r.producto_id).values(
                        precio_venta=precio_sugerido(r.costo_unit_clp, cfg["margen_objetivo_pct"], cfg["iva_pct"])))
        st.session_state.pop("items_lote", None)
        st.session_state.pop("editor_lote", None)
        st.success(f"Lote {codigo} guardado: {resumen['unidades']} unidades sumadas al stock.")


def _historial(m):
    q = (select(lotes.c.codigo, lotes.c.fecha, proveedores.c.nombre.label("proveedor"), lotes.c.tipo_cambio,
                productos.c.nombre.label("producto"), lote_items.c.cantidad, lote_items.c.disponible,
                lote_items.c.costo_unit_clp, lote_items.c.vencimiento)
         .select_from(lote_items.join(lotes, lote_items.c.lote_id == lotes.c.id)
                      .join(productos, lote_items.c.producto_id == productos.c.id)
                      .outerjoin(proveedores, lotes.c.proveedor_id == proveedores.c.id))
         .order_by(lotes.c.fecha.desc()))
    d = df(m, q)
    if d.empty:
        st.caption("Aún no hay lotes.")
        return
    st.dataframe(d, hide_index=True, width="stretch", column_config={
        "codigo": "Lote", "fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YY"),
        "proveedor": "Proveedor", "tipo_cambio": "TC", "producto": "Producto", "cantidad": "Cant.",
        "disponible": "Disponible", "costo_unit_clp": st.column_config.NumberColumn("Costo unit. ($)", format="localized"),
        "vencimiento": st.column_config.DateColumn("Vence", format="DD/MM/YY")})
    st.download_button("Descargar CSV", d.to_csv(index=False).encode("utf-8-sig"), "lotes.csv", "text/csv")


def _calculadora(cfg):
    st.write("Calcula rápido un precio antes de comprar.")
    c1, c2 = st.columns(2)
    fob = c1.number_input("FOB USD por unidad", min_value=0.0, value=6.5, step=0.5)
    tc = c2.number_input("Tipo de cambio", min_value=1.0, value=950.0, step=5.0, key="calc_tc")
    c3, c4 = st.columns(2)
    extra = c3.number_input("Costos de internación %", min_value=0.0, value=15.0, step=1.0,
                            help="Flete, seguro, aduana y otros como % del FOB. Ajústalo con tus lotes reales.")
    margen = c4.number_input("Margen objetivo %", min_value=0.0, max_value=95.0, value=cfg["margen_objetivo_pct"])
    comp = st.number_input("Precio de la competencia (con IVA)", min_value=0, value=0, step=1000)
    costo = fob * tc * (1 + extra / 100)
    sug = precio_sugerido(costo, margen, cfg["iva_pct"])
    a, b = st.columns(2)
    a.metric("Costo estimado", clp(costo))
    b.metric("Precio sugerido", clp(sug))
    if comp:
        mg = margen_de_precio(comp, costo, cfg["iva_pct"])
        st.info(f"Vendiendo al precio de la competencia ({clp(comp)}) el margen sería {mg:.0f}%.")


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Lotes de importación")
    t1, t2, t3 = st.tabs(["Nuevo lote", "Historial", "Calculadora"])
    with t1:
        _nuevo_lote(m, cfg)
    with t2:
        _historial(m)
    with t3:
        _calculadora(cfg)

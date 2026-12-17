from datetime import date

import streamlit as st

from comun import config, motor
from costeo import clp
from informes import (exportar_excel, informe_pdf, kpis, mes_a_mes, rango_periodo, recomendaciones,
                      resumen_productos)
from servicios import (df, lista_productos, lotes_por_vencer, resumen_clientes, stock_por_producto,
                       ventas_detalle)


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Informes")
    periodo = st.segmented_control("Período", ["Este mes", "Mes anterior", "Últimos 30 días", "Últimos 90 días", "Todo"],
                                   default="Últimos 30 días")
    periodo = periodo or "Últimos 30 días"
    desde, hasta = rango_periodo(periodo)
    v = ventas_detalle(m, desde, hasta, cfg["iva_pct"])
    p = lista_productos(m)
    if p.empty:
        st.info("Agrega productos, lotes y ventas para ver informes.")
        return
    dias = (hasta - desde).days + 1 if desde else max(((date.today() - v["fecha"].min().date()).days + 1) if not v.empty else 30, 1)
    r = resumen_productos(v, p, stock_por_producto(m), dias)
    k = kpis(r, cfg["gastos_fijos_mes"] * dias / 30)
    pv = lotes_por_vencer(m, int(cfg["dias_alerta_vencimiento"]))

    c1, c2 = st.columns(2)
    c1.metric("Venta neta", clp(k["venta_neta"]))
    c2.metric("Margen bruto", f"{clp(k['margen'])} · {k['margen_pct']:.0f}%")
    c3, c4 = st.columns(2)
    c3.metric("Stock valorizado", clp(k["valor_stock"]))
    c4.metric("Utilidad estimada", clp(k["utilidad_estimada"]),
              help="Margen bruto menos gastos fijos del período (configurables en Ajustes).")
    if k["equilibrio_venta_neta"]:
        avance = min(k["venta_neta"] / k["equilibrio_venta_neta"], 1.0)
        st.progress(avance, text=f"Punto de equilibrio: {clp(k['equilibrio_venta_neta'])} de venta neta · llevas {avance*100:.0f}%")

    t1, t2, t3, t4, t5 = st.tabs(["Productos", "Canales", "Mes a mes", "Recomendaciones", "Por vencer"])
    with t1:
        con_venta = r[r["unidades"] > 0]
        if not con_venta.empty:
            st.caption("Margen bruto por producto (CLP)")
            import altair as alt
            top = con_venta.sort_values("margen", ascending=False).head(12)
            graf = alt.Chart(top).mark_bar(color="#7A3E55", cornerRadiusEnd=3).encode(
                x=alt.X("margen:Q", title=None, axis=alt.Axis(format="~s")),
                y=alt.Y("nombre:N", sort="-x", title=None, axis=alt.Axis(labelLimit=150)),
                tooltip=[alt.Tooltip("nombre:N", title="Producto"), alt.Tooltip("margen:Q", title="Margen", format=",.0f")])
            st.altair_chart(graf.properties(height=28 * len(top)), width="stretch")
        st.dataframe(r[["nombre", "abc", "unidades", "venta_neta", "margen", "margen_pct", "stock", "dias_inventario"]],
                     hide_index=True, width="stretch", column_config={
                         "nombre": "Producto", "abc": "ABC", "unidades": "Unid.",
                         "venta_neta": st.column_config.NumberColumn("Venta neta ($)", format="localized"),
                         "margen": st.column_config.NumberColumn("Margen ($)", format="localized"),
                         "margen_pct": st.column_config.NumberColumn("Margen %", format="%.0f%%"),
                         "stock": "Stock", "dias_inventario": st.column_config.NumberColumn("Días inv.", format="%d")})
        st.caption("ABC: los productos A generan el 80% del margen; B el siguiente 15%; C el resto.")
    canal = None
    with t2:
        if v.empty:
            st.caption("Sin ventas en el período.")
        else:
            canal = v.groupby("canal").agg(venta_neta=("venta_neta", "sum"), margen=("margen", "sum")).reset_index()
            canal["margen_pct"] = canal["margen"] / canal["venta_neta"] * 100
            st.bar_chart(canal.set_index("canal")["venta_neta"], color="#E8A0A8")
            st.dataframe(canal, hide_index=True, width="stretch", column_config={
                "canal": "Canal", "venta_neta": st.column_config.NumberColumn("Venta neta ($)", format="localized"),
                "margen": st.column_config.NumberColumn("Margen ($)", format="localized"),
                "margen_pct": st.column_config.NumberColumn("Margen %", format="%.0f%%")})
            diario = v.set_index("fecha").resample("D")["venta_neta"].sum()
            st.caption("Venta neta diaria")
            st.line_chart(diario, color="#7A3E55")
    with t3:
        _mes_a_mes(m, cfg)
    rec = recomendaciones(r, pv, cfg["margen_objetivo_pct"])
    with t4:
        for titulo, clave in [("Reponer", "reponer"), ("Liquidar o promocionar", "liquidar"), ("Revisar precio", "revisar_precio")]:
            st.markdown(f"**{titulo}**")
            if rec[clave]:
                for x in rec[clave]:
                    st.write("• " + x)
            else:
                st.caption("Nada por ahora.")
    with t5:
        if pv.empty:
            st.success("No hay lotes por vencer.")
        else:
            st.dataframe(pv, hide_index=True, width="stretch")

    import pandas as pd
    pdf = informe_pdf("Informe Kairos", f"{periodo} ({desde:%d/%m/%Y} al {hasta:%d/%m/%Y})" if desde else "Todo el historial",
                      k, r, rec, canal if canal is not None else pd.DataFrame())
    st.download_button("Descargar informe PDF", pdf, f"informe_kairos_{date.today():%Y%m%d}.pdf", "application/pdf",
                       type="primary")
    if st.button("Preparar Excel para el contador"):
        st.session_state["excel_kairos"] = _excel(m, cfg, v, r)
    if st.session_state.get("excel_kairos"):
        st.download_button("Descargar Excel", st.session_state["excel_kairos"], f"kairos_{date.today():%Y%m%d}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _excel(m, cfg, v, r):
    from sqlalchemy import select
    from db import lote_items, lotes, productos
    hojas = {}
    if not v.empty:
        hojas["Ventas"] = v[["fecha", "pedido_id", "canal", "producto", "marca", "categoria", "cantidad", "precio_unit",
                             "descuento_pct", "total_con_iva", "venta_neta", "costo_total_clp", "margen", "vendedor"]]
    hojas["Productos"] = r[["sku", "nombre", "marca", "categoria", "abc", "unidades", "venta_neta", "margen", "margen_pct",
                            "stock", "valor_stock", "dias_inventario"]]
    q = (select(lotes.c.codigo.label("lote"), lotes.c.fecha, productos.c.sku, productos.c.nombre, lote_items.c.cantidad,
                lote_items.c.disponible, lote_items.c.costo_unit_clp, lote_items.c.vencimiento)
         .select_from(lote_items.join(lotes, lote_items.c.lote_id == lotes.c.id)
                      .join(productos, lote_items.c.producto_id == productos.c.id))
         .where(lote_items.c.disponible > 0))
    stock = df(m, q)
    stock["valor_stock"] = stock["disponible"] * stock["costo_unit_clp"]
    hojas["Stock por lote"] = stock
    c = resumen_clientes(m, cfg["iva_pct"])
    if not c.empty:
        hojas["Clientes"] = c[["nombre", "telefono", "instagram", "email", "comuna", "compras", "total", "ultima"]]
    return exportar_excel(hojas)


def _mes_a_mes(m, cfg):
    import altair as alt
    todas = ventas_detalle(m, iva_pct=cfg["iva_pct"])
    if todas.empty:
        st.caption("Sin ventas todavía.")
        return
    a, b = st.columns(2)
    por = a.segmented_control("Agrupar por", ["marca", "categoria"], default="categoria",
                              format_func=lambda x: "Marca" if x == "marca" else "Categoría") or "categoria"
    medida = b.segmented_control("Medir", ["venta_neta", "margen"], default="venta_neta",
                                 format_func=lambda x: "Venta neta" if x == "venta_neta" else "Margen") or "venta_neta"
    d = mes_a_mes(todas, por, 6)
    if d.empty:
        st.caption("Sin ventas en los últimos 6 meses.")
        return
    top = d.groupby(por)[medida].sum().nlargest(6).index
    d = d[d[por].isin(top)]
    graf = alt.Chart(d).mark_line(point=True).encode(
        x=alt.X("yearmonth(mes):T", title=None),
        y=alt.Y(f"{medida}:Q", title=None, axis=alt.Axis(format="~s")),
        color=alt.Color(f"{por}:N", title=None, legend=alt.Legend(orient="bottom", columns=2)),
        tooltip=[alt.Tooltip("yearmonth(mes):T", title="Mes"), alt.Tooltip(f"{por}:N"),
                 alt.Tooltip(f"{medida}:Q", format=",.0f", title="Monto")])
    st.altair_chart(graf.properties(height=300), width="stretch")
    tabla = d.pivot_table(index=por, columns=d["mes"].dt.strftime("%Y-%m"), values=medida, aggfunc="sum").fillna(0)
    if tabla.shape[1] >= 2:
        tabla["Variación último mes"] = ((tabla.iloc[:, -1] / tabla.iloc[:, -2].replace(0, float("nan")) - 1) * 100).round()
    st.dataframe(tabla.round(0), width="stretch")
    st.caption("Montos en CLP sin IVA. La variación compara el último mes con el anterior (el mes en curso puede ir incompleto).")

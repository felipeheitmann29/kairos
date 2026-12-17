from datetime import date

import streamlit as st

from comun import config, motor
from costeo import clp
from informes import informe_pdf, kpis, rango_periodo, recomendaciones, resumen_productos
from servicios import lista_productos, lotes_por_vencer, stock_por_producto, ventas_detalle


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

    t1, t2, t3, t4 = st.tabs(["Productos", "Canales", "Recomendaciones", "Por vencer"])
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
    rec = recomendaciones(r, pv, cfg["margen_objetivo_pct"])
    with t3:
        for titulo, clave in [("Reponer", "reponer"), ("Liquidar o promocionar", "liquidar"), ("Revisar precio", "revisar_precio")]:
            st.markdown(f"**{titulo}**")
            if rec[clave]:
                for x in rec[clave]:
                    st.write("• " + x)
            else:
                st.caption("Nada por ahora.")
    with t4:
        if pv.empty:
            st.success("No hay lotes por vencer.")
        else:
            st.dataframe(pv, hide_index=True, width="stretch")

    import pandas as pd
    pdf = informe_pdf("Informe Kairos", f"{periodo} ({desde:%d/%m/%Y} al {hasta:%d/%m/%Y})" if desde else "Todo el historial",
                      k, r, rec, canal if canal is not None else pd.DataFrame())
    st.download_button("Descargar informe PDF", pdf, f"informe_kairos_{date.today():%Y%m%d}.pdf", "application/pdf",
                       type="primary")

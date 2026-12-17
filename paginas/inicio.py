from datetime import date

import streamlit as st

from comun import PAGINAS, config, es_gestor, motor, usuario
from costeo import clp
from servicios import lista_productos, lotes_por_vencer, stock_por_producto, ventas_detalle


def mostrar():
    m, cfg = motor(), config()
    st.markdown(f"### Hola, {usuario()['nombre'].split()[0]} 👋")
    hoy = date.today()
    v = ventas_detalle(m, hoy.replace(day=1), hoy, cfg["iva_pct"])

    c1, c2 = st.columns(2)
    if es_gestor():
        c1.metric("Ventas del mes (neto)", clp(v["venta_neta"].sum() if not v.empty else 0))
        margen = (v["margen"].sum() / v["venta_neta"].sum() * 100) if not v.empty and v["venta_neta"].sum() else 0
        c2.metric("Margen bruto", f"{margen:.0f}%")
    else:
        c1.metric("Ventas del mes", clp(v["total_con_iva"].sum() if not v.empty else 0))
        c2.metric("Unidades vendidas", int(v["cantidad"].sum()) if not v.empty else 0)

    b1, b2 = st.columns(2)
    b1.page_link(PAGINAS["ventas"], label="Registrar venta", icon=":material/add_shopping_cart:")
    b2.page_link(PAGINAS["productos"], label="Ver productos", icon=":material/inventory_2:")

    if es_gestor():
        b3, b4 = st.columns(2)
        b3.page_link(PAGINAS["lotes"], label="Nuevo lote", icon=":material/local_shipping:")
        b4.page_link(PAGINAS["informes"], label="Informes", icon=":material/insights:")

    st.markdown("#### Alertas")
    p = lista_productos(m)
    s = stock_por_producto(m)
    bajos = p.iloc[0:0]
    if not p.empty:
        st_df = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0})
        bajos = st_df[st_df["stock"] < st_df["stock_minimo"]]
    pv = lotes_por_vencer(m, int(cfg["dias_alerta_vencimiento"]))
    if bajos.empty and pv.empty:
        st.success("Todo en orden: sin stock bajo ni productos por vencer.")
    if not bajos.empty:
        with st.expander(f"⚠️ {len(bajos)} productos con stock bajo", expanded=len(bajos) <= 3):
            for _, r in bajos.iterrows():
                st.write(f"• **{r['nombre']}**: quedan {int(r['stock'])} (mínimo {int(r['stock_minimo'])})")
    if not pv.empty:
        with st.expander(f"⏳ {len(pv)} lotes vencen en menos de {int(cfg['dias_alerta_vencimiento'])} días",
                         expanded=len(pv) <= 3):
            for _, r in pv.iterrows():
                st.write(f"• **{r['nombre']}**: {int(r['disponible'])} u. en {int(r['dias'])} días")

    if not bajos.empty or not pv.empty:
        import urllib.parse
        texto = [f"Alertas {cfg['nombre_tienda']} {hoy:%d/%m}"]
        texto += [f"- Stock bajo: {r['nombre']} ({int(r['stock'])})" for _, r in bajos.head(15).iterrows()]
        texto += [f"- Vence en {int(r['dias'])} días: {r['nombre']} ({int(r['disponible'])} u.)" for _, r in pv.head(15).iterrows()]
        st.link_button("Compartir alertas por WhatsApp", "https://wa.me/?text=" + urllib.parse.quote("\n".join(texto)))

    st.divider()
    if st.button("Cerrar sesión", type="secondary"):
        st.session_state.clear()
        st.rerun()

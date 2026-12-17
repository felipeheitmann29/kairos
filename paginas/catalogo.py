"""Catálogo público: se ve sin iniciar sesión en la dirección de la app terminada en /?catalogo=1.
Muestra solo productos con stock y su precio de venta; nunca costos, márgenes ni cantidades exactas."""
import urllib.parse

import streamlit as st

from comun import config, motor
from costeo import clp
from db import CATEGORIAS, TIPOS_PIEL
from servicios import lista_packs, lista_productos, stock_por_producto


def _link(numero, texto):
    return f"https://wa.me/{numero}?text={urllib.parse.quote(texto)}" if numero else None


def mostrar_publico():
    m, cfg = motor(), config()
    st.markdown(f"<div class='kairos-logo'>{cfg['nombre_tienda']}</div>", unsafe_allow_html=True)
    st.caption("Skin care coreano · Catálogo")
    p = lista_productos(m, incluir_foto=True)
    if p.empty:
        st.info("Pronto publicaremos nuestros productos.")
        return
    s = stock_por_producto(m)
    p = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0})
    p = p[(p["stock"] > 0) & (p["precio_venta"] > 0)]
    if p.empty:
        st.info("Estamos reponiendo stock. ¡Vuelve pronto!")
        return
    buscar = st.text_input("Buscar", placeholder="Sérum, protector, centella…", label_visibility="collapsed")
    c1, c2 = st.columns(2)
    cats = [c for c in CATEGORIAS if c in set(p["categoria"])]
    cat = c1.selectbox("Categoría", ["Todas"] + cats)
    piel = c2.selectbox("Tipo de piel", ["Todas"] + TIPOS_PIEL)
    vista = p
    if buscar:
        b = buscar.lower()
        vista = vista[vista.apply(lambda r: b in f"{r['nombre']} {r['marca']} {r['categoria']}".lower(), axis=1)]
    if cat != "Todas":
        vista = vista[vista["categoria"] == cat]
    if piel != "Todas":
        vista = vista[vista["tipo_piel"].fillna("").str.contains(piel) | vista["tipo_piel"].fillna("").str.contains("Todo tipo")]
    numero = cfg["whatsapp_numero"]
    st.caption(f"{len(vista)} productos")
    for _, r in vista.iterrows():
        with st.container(border=True):
            if r["foto"] is not None and not isinstance(r["foto"], float):
                st.image(bytes(r["foto"]), width=160)
            st.markdown(f"**{r['nombre']}**")
            detalle = " · ".join(x for x in [r["marca"], r["categoria"],
                                             f"{r['ml']:.0f} ml" if r["ml"] == r["ml"] and r["ml"] else None,
                                             r["tipo_piel"]] if x)
            st.caption(detalle)
            aviso = " · Últimas unidades" if r["stock"] <= 3 else ""
            st.markdown(f"### {clp(r['precio_venta'])}{aviso}")
            link = _link(numero, f"Hola! Quiero comprar {r['nombre']} ({clp(r['precio_venta'])}) 🌸")
            if link:
                st.link_button("Pedir por WhatsApp", link, type="primary")
    pk = lista_packs(m)
    if not pk.empty:
        st.markdown("#### Packs")
        disponibles = set(p["id"])
        for pid, g in pk.groupby("id"):
            if not set(g["producto_id"]) <= disponibles:
                continue
            with st.container(border=True):
                st.markdown(f"**{g['nombre'].iloc[0]}** · {clp(g['precio_venta'].iloc[0])}")
                st.caption(" + ".join(f"{int(x['cantidad'])}× {x['producto']}" for _, x in g.iterrows()))
                link = _link(numero, f"Hola! Quiero el pack {g['nombre'].iloc[0]} 🌸")
                if link:
                    st.link_button("Pedir pack", link)

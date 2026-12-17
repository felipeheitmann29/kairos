import urllib.parse

import pandas as pd
import streamlit as st
from sqlalchemy import insert, update

from comun import config, es_gestor, motor
from costeo import clp
from db import clientes
from servicios import lista_clientes, resumen_clientes, ventas_detalle


def _form(m, actual=None):
    a = actual or {}
    with st.form(f"cli_{a.get('id', 'nuevo')}", clear_on_submit=actual is None):
        nombre = st.text_input("Nombre *", value=a.get("nombre") or "")
        c1, c2 = st.columns(2)
        tel = c1.text_input("Teléfono", value=a.get("telefono") or "", placeholder="+56 9 1234 5678")
        ig = c2.text_input("Instagram", value=a.get("instagram") or "", placeholder="usuario sin @")
        c3, c4 = st.columns(2)
        email = c3.text_input("Email", value=a.get("email") or "")
        comuna = c4.text_input("Comuna", value=a.get("comuna") or "")
        notas = st.text_area("Notas (tipo de piel, preferencias)", value=a.get("notas") or "", height=80)
        if not st.form_submit_button("Guardar cliente", type="primary"):
            return
    if not nombre.strip():
        st.error("El nombre es obligatorio.")
        return
    valores = dict(nombre=nombre.strip(), telefono=tel.strip() or None, instagram=ig.strip().lstrip("@") or None,
                   email=email.strip() or None, comuna=comuna.strip() or None, notas=notas.strip() or None)
    with m.begin() as cx:
        if actual:
            cx.execute(update(clientes).where(clientes.c.id == actual["id"]).values(**valores))
        else:
            cx.execute(insert(clientes).values(**valores))
    st.success("Cliente guardado.")


def _txt(x) -> str:
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)


def _whatsapp(tel: str, texto: str) -> str | None:
    num = "".join(ch for ch in str(tel or "") if ch.isdigit())
    if len(num) == 9 and num.startswith("9"):
        num = "56" + num
    return f"https://wa.me/{num}?text={urllib.parse.quote(texto)}" if len(num) >= 10 else None


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Clientes")
    t1, t2, t3, t4 = st.tabs(["Lista", "Nuevo", "Editar", "Recompra"])
    r = resumen_clientes(m, cfg["iva_pct"])

    with t1:
        if r.empty:
            st.info("Aún no hay clientes. Créalos aquí o al registrar una venta.")
        else:
            buscar = st.text_input("Buscar", placeholder="Nombre, teléfono o Instagram", label_visibility="collapsed")
            vista = r
            if buscar:
                b = buscar.lower()
                vista = r[r.apply(lambda x: b in f"{x['nombre']} {_txt(x['telefono'])} {_txt(x['instagram'])}".lower(), axis=1)]
            for _, c in vista.head(60).iterrows():
                with st.container(border=True):
                    st.markdown(f"**{c['nombre']}**" + (f" · @{_txt(c['instagram'])}" if _txt(c["instagram"]) else ""))
                    ultima = pd.to_datetime(c["ultima"]).strftime("%d/%m/%Y") if pd.notna(c.get("ultima")) else "—"
                    st.caption(f"{int(c['compras'])} compras · {clp(c['total'])} · ticket {clp(c['ticket'])} · última {ultima}")
                    link = _whatsapp(_txt(c["telefono"]), f"Hola {c['nombre'].split()[0]}! Te escribimos de {cfg['nombre_tienda']} 🌸")
                    if link:
                        st.link_button("WhatsApp", link)

    with t2:
        _form(m)

    with t3:
        c = lista_clientes(m)
        if c.empty:
            st.caption("No hay clientes para editar.")
        else:
            ops = {f"{x['nombre']} ({_txt(x['telefono']) or _txt(x['instagram']) or x['id']})":
                   {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in x.to_dict().items()}
                   for _, x in c.iterrows()}
            sel = st.selectbox("Cliente", list(ops.keys()), index=None)
            if sel:
                _form(m, ops[sel])
                v = ventas_detalle(m, iva_pct=cfg["iva_pct"])
                if not v.empty:
                    h = v[v["cliente_id"] == ops[sel]["id"]]
                    if not h.empty:
                        st.markdown("**Historial de compras**")
                        h = h[["fecha", "producto", "cantidad", "total_con_iva"]].copy()
                        h["fecha"] = h["fecha"].dt.strftime("%d/%m/%Y")
                        st.dataframe(h, hide_index=True, width="stretch", column_config={
                            "total_con_iva": st.column_config.NumberColumn("Total ($)", format="localized")})

    with t4:
        if r.empty or r["compras"].sum() == 0:
            st.caption("Cuando registres ventas con cliente verás aquí quién vuelve a comprar.")
        else:
            compradores = r[r["compras"] > 0]
            recompra = (compradores["compras"] > 1).mean() * 100
            a, b = st.columns(2)
            a.metric("Clientes con compras", len(compradores))
            b.metric("Vuelven a comprar", f"{recompra:.0f}%")
            a, b = st.columns(2)
            a.metric("Ticket promedio", clp(compradores["total"].sum() / compradores["compras"].sum()))
            b.metric("Compras por cliente", f"{compradores['compras'].mean():.1f}")
            st.markdown("**Mejores clientes**")
            cols = ["nombre", "compras", "total", "ultima"] + (["margen"] if es_gestor() else [])
            top = compradores[cols].head(15).copy()
            top["ultima"] = pd.to_datetime(top["ultima"]).dt.strftime("%d/%m/%Y")
            st.dataframe(top, hide_index=True, width="stretch", column_config={
                "nombre": "Cliente", "compras": "Compras", "ultima": "Última",
                "total": st.column_config.NumberColumn("Total ($)", format="localized"),
                "margen": st.column_config.NumberColumn("Margen ($)", format="localized")})
            hoy = pd.Timestamp.today()
            dormidos = compradores[pd.to_datetime(compradores["ultima"]) < hoy - pd.Timedelta(days=60)]
            if not dormidos.empty:
                st.markdown(f"**{len(dormidos)} clientes sin comprar hace más de 60 días**")
                st.caption("Buena lista para una promoción por WhatsApp.")
                st.dataframe(dormidos[["nombre", "telefono", "instagram"]], hide_index=True, width="stretch")

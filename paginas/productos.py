import pandas as pd
import streamlit as st
from sqlalchemy import insert, select, update

from codigos import leer_codigos
from comun import comprimir_foto, config, es_gestor, motor, nombre_producto
from costeo import clp, margen_de_precio
from db import CATEGORIAS, TIPOS_PIEL, pack_items, packs, productos, proveedores
from informes import promos_liquidacion
from servicios import df, lista_packs, lista_productos, lotes_por_vencer, stock_por_producto


def _proveedores(m):
    return df(m, select(proveedores.c.id, proveedores.c.nombre).order_by(proveedores.c.nombre))


def _formulario(m, actual=None):
    """Formulario de producto. actual = fila existente (dict) para editar."""
    a = actual or {}
    prov = _proveedores(m)
    gestor = es_gestor()
    clave = f"prod_{a.get('id', 'nuevo')}"
    with st.expander("📷 Leer código de barras con la cámara"):
        foto_cod = st.file_uploader("Foto del código de barras", type=["jpg", "jpeg", "png", "webp"], key=clave + "_scan")
        if foto_cod is not None and st.session_state.get(clave + "_scan_ultimo") != foto_cod.file_id:
            st.session_state[clave + "_scan_ultimo"] = foto_cod.file_id
            cods = leer_codigos(foto_cod.getvalue())
            if cods:
                st.session_state[clave + "_cod"] = cods[0]
                st.success(f"Código leído: {cods[0]}")
            else:
                st.warning("No pude leerlo. Acércate, evita reflejos y que salga completo.")
    codigo_def = st.session_state.get(clave + "_cod") or a.get("codigo_barras") or ""
    with st.form(clave, clear_on_submit=actual is None):
        nombre = st.text_input("Nombre *", value=a.get("nombre", ""), placeholder="Sérum de arroz y niacinamida")
        c1, c2 = st.columns(2)
        sku = c1.text_input("SKU *", value=a.get("sku", ""), placeholder="KB-SR-030")
        marca = c2.text_input("Marca", value=a.get("marca") or "")
        c3, c4 = st.columns(2)
        cat_i = CATEGORIAS.index(a["categoria"]) if a.get("categoria") in CATEGORIAS else 0
        categoria = c3.selectbox("Categoría", CATEGORIAS, index=cat_i)
        ml = c4.number_input("Tamaño (ml o g)", min_value=0.0, value=float(a.get("ml") or 0), step=10.0)
        pieles_act = [x for x in (a.get("tipo_piel") or "").split(", ") if x in TIPOS_PIEL]
        piel = st.multiselect("Tipo de piel", TIPOS_PIEL, default=pieles_act)
        c5, c6 = st.columns(2)
        precio = c5.number_input("Precio de venta (con IVA)", min_value=0, value=int(a.get("precio_venta") or 0), step=1000)
        minimo = c6.number_input("Stock mínimo", min_value=0, value=int(a.get("stock_minimo") or 10))
        costo_fob = a.get("costo_fob_usd") or 0.0
        prov_id = int(a["proveedor_id"]) if a.get("proveedor_id") is not None else None
        if gestor:
            c7, c8 = st.columns(2)
            costo_fob = c7.number_input("Costo FOB (USD)", min_value=0.0, value=float(costo_fob), step=0.5)
            ops = {"(sin proveedor)": None} | {r["nombre"]: int(r["id"]) for _, r in prov.iterrows()}
            nombres = list(ops.keys())
            idx = next((i for i, k in enumerate(nombres) if ops[k] == prov_id), 0)
            prov_id = ops[c8.selectbox("Proveedor", nombres, index=idx)]
        c9, c10 = st.columns(2)
        barras = c9.text_input("Código de barras", value=codigo_def)
        caja = c10.number_input("Unidades por caja", min_value=1, value=int(a.get("unidades_caja") or 1),
                                help="Para redondear el pedido sugerido a cajas completas")
        foto_archivo = st.file_uploader("Foto (en el celular puedes tomarla con la cámara)",
                                        type=["jpg", "jpeg", "png", "webp"])
        enviar = st.form_submit_button("Guardar producto", type="primary")
    if not enviar:
        return
    if not nombre.strip() or not sku.strip():
        st.error("Nombre y SKU son obligatorios.")
        return
    valores = dict(nombre=nombre.strip(), sku=sku.strip().upper(), marca=marca.strip() or None,
                   categoria=categoria, ml=ml or None, tipo_piel=", ".join(piel) or None,
                   precio_venta=precio, stock_minimo=minimo, costo_fob_usd=costo_fob,
                   proveedor_id=prov_id, codigo_barras=barras.strip() or None, unidades_caja=int(caja))
    foto = comprimir_foto(foto_archivo)
    if foto:
        valores["foto"] = foto
    try:
        with m.begin() as cx:
            if actual:
                cx.execute(update(productos).where(productos.c.id == actual["id"]).values(**valores))
            else:
                cx.execute(insert(productos).values(**valores))
        st.session_state.pop(clave + "_cod", None)
        st.success("Producto guardado.")
    except Exception as e:
        if "unique" in str(e).lower() or "duplicate" in str(e).lower():
            st.error("Ya existe un producto con ese SKU.")
        else:
            raise


def _importar_csv(m):
    st.write("Sube un CSV con columnas: **sku, nombre, marca, categoria, ml, costo_fob_usd, precio_venta, stock_minimo**")
    plantilla = ("sku,nombre,marca,categoria,ml,costo_fob_usd,precio_venta,stock_minimo,codigo_barras,unidades_caja\n"
                 "KB-SR-030,Sérum de arroz,Marca,Sérum,30,6.5,18990,10,8801234567893,24\n")
    st.download_button("Descargar plantilla", plantilla.encode("utf-8-sig"), "plantilla_productos.csv", "text/csv")
    archivo = st.file_uploader("CSV de productos", type=["csv"])
    if archivo is None:
        return
    d = pd.read_csv(archivo, sep=None, engine="python")
    d.columns = [c.strip().lower() for c in d.columns]
    if not {"sku", "nombre"} <= set(d.columns):
        st.error("El archivo necesita al menos las columnas sku y nombre.")
        return
    st.dataframe(d.head(20), hide_index=True)
    if st.button(f"Importar {len(d)} productos", type="primary"):
        existentes = set(lista_productos(m)["sku"])
        cols = ["sku", "nombre", "marca", "categoria", "ml", "costo_fob_usd", "precio_venta", "stock_minimo",
                "codigo_barras", "unidades_caja"]
        nuevos = 0
        with m.begin() as cx:
            for _, r in d.iterrows():
                fila = {c: (None if pd.isna(r.get(c)) else r.get(c)) for c in cols if c in d.columns}
                fila["sku"] = str(fila["sku"]).strip().upper()
                if fila.get("codigo_barras") is not None:
                    fila["codigo_barras"] = str(fila["codigo_barras"]).split(".")[0]
                if fila["sku"] in existentes:
                    continue
                cx.execute(insert(productos).values(**fila))
                nuevos += 1
        st.success(f"Importados {nuevos} productos nuevos (se omitieron los SKU repetidos).")


def _proveedores_tab(m):
    with st.form("nuevo_prov", clear_on_submit=True):
        n = st.text_input("Nombre del proveedor *")
        c1, c2 = st.columns(2)
        contacto = c1.text_input("Contacto")
        email = c2.text_input("Email")
        notas = st.text_area("Notas", height=80)
        if st.form_submit_button("Agregar proveedor") and n.strip():
            with m.begin() as cx:
                cx.execute(insert(proveedores).values(nombre=n.strip(), contacto=contacto, email=email, notas=notas))
            st.success("Proveedor agregado.")
    st.dataframe(df(m, select(proveedores)), hide_index=True, width="stretch")


def _packs_promos(m, cfg, p):
    st.markdown("**Packs**")
    st.caption("Un pack agrupa productos con un precio especial. Se vende desde Ventas > Agregar un pack.")
    pk = lista_packs(m)
    if not pk.empty:
        for pid, g in pk.groupby("id"):
            lista = sum(g["precio_producto"].fillna(0) * g["cantidad"])
            precio = g["precio_venta"].iloc[0]
            with st.container(border=True):
                st.markdown(f"**{g['nombre'].iloc[0]}** · {clp(precio)}"
                            + (f" (ahorro {clp(lista - precio)})" if lista > precio else ""))
                st.caption(" + ".join(f"{int(r['cantidad'])}× {r['producto']}" for _, r in g.iterrows()))
                if st.button("Desactivar pack", key=f"despack_{pid}"):
                    with m.begin() as cx:
                        cx.execute(update(packs).where(packs.c.id == int(pid)).values(activo=False))
                    st.rerun()
    if p.empty:
        return
    with st.expander("➕ Crear pack"):
        nombre = st.text_input("Nombre del pack", placeholder="Rutina básica piel mixta")
        desc = st.text_input("Descripción (opcional)")
        ops = {nombre_producto(r): r for _, r in p.iterrows()}
        elegidos = st.multiselect("Productos", list(ops.keys()))
        cantidades, lista = {}, 0
        for e in elegidos:
            cantidades[e] = st.number_input(f"Cantidad · {ops[e]['nombre']}", min_value=1, value=1, key=f"pk_{e}")
            lista += (ops[e]["precio_venta"] or 0) * cantidades[e]
        if elegidos:
            st.caption(f"Precio de lista sumado: {clp(lista)}")
        precio = st.number_input("Precio del pack (con IVA)", min_value=0, value=int(lista * 0.9 // 1000 * 1000 + 990) if lista else 0,
                                 step=1000)
        if st.button("Crear pack", type="primary", disabled=not (nombre.strip() and elegidos and precio > 0)):
            with m.begin() as cx:
                pack_id = cx.execute(insert(packs).values(nombre=nombre.strip(), descripcion=desc or None,
                                                          precio_venta=precio, activo=True)).inserted_primary_key[0]
                for e in elegidos:
                    cx.execute(insert(pack_items).values(pack_id=pack_id, producto_id=int(ops[e]["id"]),
                                                         cantidad=int(cantidades[e])))
            st.success("Pack creado.")
            st.rerun()

    st.markdown("**Promociones de liquidación**")
    pv = promos_liquidacion(lotes_por_vencer(m, int(cfg["dias_alerta_vencimiento"])))
    if pv.empty:
        st.success("No hay productos por vencer.")
    else:
        st.caption("Productos por vencer con un descuento sugerido. Aplícalo al registrar la venta o crea un pack.")
        st.dataframe(pv[["nombre", "lote", "disponible", "dias", "descuento_sugerido", "idea"]], hide_index=True,
                     width="stretch", column_config={
                         "nombre": "Producto", "lote": "Lote", "disponible": "Unid.", "dias": "Días",
                         "descuento_sugerido": st.column_config.NumberColumn("Desc. sugerido", format="%d%%"),
                         "idea": "Idea"})


def mostrar():
    m, cfg = motor(), config()
    st.markdown("### Productos")
    nombres = ["Catálogo", "Nuevo", "Editar"] + (["Importar CSV", "Proveedores", "Packs y promos"] if es_gestor() else [])
    tabs = st.tabs(nombres)

    p = lista_productos(m, incluir_foto=True)
    s = stock_por_producto(m)
    if not p.empty:
        p = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0, "valor_stock": 0})

    with tabs[0]:
        if p.empty:
            st.info("Aún no hay productos. Agrégalos en la pestaña Nuevo.")
        else:
            buscar = st.text_input("Buscar", placeholder="Nombre, marca o SKU", label_visibility="collapsed")
            vista = p
            if buscar:
                b = buscar.lower()
                vista = p[p.apply(lambda r: b in f"{r['nombre']} {r['marca']} {r['sku']}".lower(), axis=1)]
            for _, r in vista.iterrows():
                with st.container(border=True):
                    c1, c2 = st.columns([1, 3])
                    if r["foto"] is not None and not (isinstance(r["foto"], float)):
                        c1.image(bytes(r["foto"]), width=110)
                    else:
                        c1.markdown("<div style='font-size:2.4rem;text-align:center'>🧴</div>", unsafe_allow_html=True)
                    c2.markdown(f"**{r['nombre']}**  \n{r['marca'] or ''} · {r['categoria'] or ''} · {r['sku']}")
                    linea = f"Precio {clp(r['precio_venta'])} · Stock {int(r['stock'])}"
                    if es_gestor() and r["stock"] > 0:
                        costo_prom = r["valor_stock"] / r["stock"]
                        linea += f" · Costo {clp(costo_prom)} · Margen {margen_de_precio(r['precio_venta'], costo_prom, cfg['iva_pct']):.0f}%"
                    c2.caption(linea)

    with tabs[1]:
        _formulario(m)

    with tabs[2]:
        if p.empty:
            st.caption("No hay productos para editar.")
        else:
            ops = {nombre_producto(r): {k: (None if isinstance(v, float) and pd.isna(v) else v)
                                        for k, v in r.to_dict().items()} for _, r in p.iterrows()}
            sel = st.selectbox("Producto a editar", list(ops.keys()), index=None)
            if sel:
                _formulario(m, ops[sel])
                if es_gestor() and st.button("Desactivar este producto", type="secondary"):
                    with m.begin() as cx:
                        cx.execute(update(productos).where(productos.c.id == ops[sel]["id"]).values(activo=False))
                    st.success("Producto desactivado.")
                    st.rerun()

    if es_gestor():
        with tabs[3]:
            _importar_csv(m)
        with tabs[4]:
            _proveedores_tab(m)
        with tabs[5]:
            _packs_promos(m, cfg, p)

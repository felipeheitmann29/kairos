"""Operaciones de negocio sobre la base de datos: usuarios, lotes, ventas y stock."""
import secrets
import string
from datetime import date

import bcrypt
import pandas as pd
from sqlalchemy import delete, func, insert, or_, select, update

from costeo import ItemLote, costear_lote
from db import (clientes, lote_items, lotes, pack_items, packs, pedidos, productos, proveedores, usuarios,
                venta_lotes, ventas)


# ---------- Usuarios ----------

def hash_clave(clave: str) -> str:
    return bcrypt.hashpw(clave.encode(), bcrypt.gensalt()).decode()


def clave_temporal(largo: int = 10) -> str:
    alfabeto = string.ascii_letters + string.digits
    return "".join(secrets.choice(alfabeto) for _ in range(largo))


def autenticar(motor, usuario: str, clave: str):
    with motor.connect() as cx:
        fila = cx.execute(select(usuarios).where(
            func.lower(usuarios.c.usuario) == usuario.strip().lower(),
            usuarios.c.activo.is_(True))).mappings().first()
    if fila and bcrypt.checkpw(clave.encode(), fila["pass_hash"].encode()):
        return dict(fila)
    return None


def crear_usuario(motor, usuario, nombre, rol, clave=None, debe_cambiar=True):
    clave = clave or clave_temporal()
    with motor.begin() as cx:
        cx.execute(insert(usuarios).values(usuario=usuario.strip().lower(), nombre=nombre.strip(),
                                           rol=rol, pass_hash=hash_clave(clave), debe_cambiar=debe_cambiar,
                                           activo=True))
    return clave


def cambiar_clave(motor, usuario_id, nueva, debe_cambiar=False):
    with motor.begin() as cx:
        cx.execute(update(usuarios).where(usuarios.c.id == usuario_id)
                   .values(pass_hash=hash_clave(nueva), debe_cambiar=debe_cambiar))


def hay_usuarios(motor) -> bool:
    with motor.connect() as cx:
        return cx.execute(select(func.count()).select_from(usuarios)).scalar() > 0


# ---------- Consultas ----------

def df(motor, consulta) -> pd.DataFrame:
    with motor.connect() as cx:
        return pd.read_sql(consulta, cx)


def lista_productos(motor, incluir_foto=False) -> pd.DataFrame:
    cols = [c for c in productos.c if incluir_foto or c.name != "foto"]
    q = (select(*cols, proveedores.c.nombre.label("proveedor"))
         .select_from(productos.outerjoin(proveedores, productos.c.proveedor_id == proveedores.c.id))
         .where(productos.c.activo.is_(True)).order_by(productos.c.nombre))
    return df(motor, q)


def stock_por_producto(motor) -> pd.DataFrame:
    q = (select(lote_items.c.producto_id,
                func.sum(lote_items.c.disponible).label("stock"),
                func.sum(lote_items.c.disponible * lote_items.c.costo_unit_clp).label("valor_stock"),
                func.min(lote_items.c.vencimiento).label("proximo_venc"))
         .where(lote_items.c.disponible > 0).group_by(lote_items.c.producto_id))
    return df(motor, q)


def lotes_por_vencer(motor, dias: int) -> pd.DataFrame:
    hoy = date.today()
    q = (select(productos.c.nombre, productos.c.sku, lotes.c.codigo.label("lote"),
                lote_items.c.vencimiento, lote_items.c.disponible, lote_items.c.costo_unit_clp)
         .select_from(lote_items.join(productos, lote_items.c.producto_id == productos.c.id)
                      .join(lotes, lote_items.c.lote_id == lotes.c.id))
         .where(lote_items.c.disponible > 0, lote_items.c.vencimiento.isnot(None))
         .order_by(lote_items.c.vencimiento))
    d = df(motor, q)
    if d.empty:
        return d
    d["vencimiento"] = pd.to_datetime(d["vencimiento"]).dt.date
    d["dias"] = d["vencimiento"].apply(lambda v: (v - hoy).days)
    return d[d["dias"] <= dias]


# ---------- Lotes ----------

def guardar_lote(motor, cabecera: dict, items: list[dict]):
    """cabecera: codigo, fecha, proveedor_id, tipo_cambio, flete_clp, seguro_clp, arancel_pct,
    agente_clp, otros_clp, iva_pct, notas. items: producto_id, cantidad, fob_unit_usd, vencimiento."""
    res, resumen = costear_lote(
        [ItemLote(i["producto_id"], int(i["cantidad"]), float(i["fob_unit_usd"])) for i in items],
        cabecera["tipo_cambio"], cabecera["flete_clp"], cabecera["seguro_clp"],
        cabecera["arancel_pct"], cabecera["agente_clp"], cabecera["otros_clp"], cabecera["iva_pct"])
    venc = {i["producto_id"]: i.get("vencimiento") for i in items}
    with motor.begin() as cx:
        lote_id = cx.execute(insert(lotes).values(**cabecera, iva_clp=resumen["iva_importacion_clp"])
                             ).inserted_primary_key[0]
        for r in res:
            cx.execute(insert(lote_items).values(
                lote_id=lote_id, producto_id=r.producto_id, cantidad=r.cantidad,
                fob_unit_usd=r.fob_unit_clp / cabecera["tipo_cambio"], vencimiento=venc.get(r.producto_id),
                costo_unit_clp=r.costo_unit_clp, disponible=r.cantidad))
    return lote_id, res, resumen


# ---------- Ventas (pedidos con una o varias líneas) ----------

def _descontar_fefo(cx, producto_id, cantidad):
    """Descuenta stock del lote que vence primero. Devuelve (costo_total, [(lote_item_id, cantidad)])."""
    filas = cx.execute(
        select(lote_items.c.id, lote_items.c.disponible, lote_items.c.costo_unit_clp, lote_items.c.vencimiento)
        .where(lote_items.c.producto_id == producto_id, lote_items.c.disponible > 0)
    ).all()
    filas = sorted(filas, key=lambda f: (f.vencimiento is None, f.vencimiento or date.max, f.id))
    if sum(f.disponible for f in filas) < cantidad:
        nombre = cx.execute(select(productos.c.nombre).where(productos.c.id == producto_id)).scalar()
        raise ValueError(f"No hay stock suficiente de {nombre or 'este producto'}")
    pendiente, costo, usados = cantidad, 0.0, []
    for f in filas:
        if pendiente == 0:
            break
        usa = min(pendiente, f.disponible)
        costo += usa * f.costo_unit_clp
        cx.execute(update(lote_items).where(lote_items.c.id == f.id).values(disponible=f.disponible - usa))
        usados.append((f.id, usa))
        pendiente -= usa
    return costo, usados


def registrar_pedido(motor, fecha, canal, usuario_id, lineas, cliente_id=None, notas=""):
    """lineas: dicts con producto_id, cantidad, precio_unit (con IVA), descuento_pct y opcional pack_id.
    Todo se guarda en una sola transacción: si falta stock de algo, no se guarda nada."""
    lineas = [l for l in lineas if int(l["cantidad"]) > 0]
    if not lineas:
        raise ValueError("El pedido no tiene productos")
    # Validar stock total por producto antes de tocar nada
    pedido_por_producto = {}
    for l in lineas:
        pedido_por_producto[l["producto_id"]] = pedido_por_producto.get(l["producto_id"], 0) + int(l["cantidad"])
    total = sum(int(l["cantidad"]) * float(l["precio_unit"]) * (1 - float(l.get("descuento_pct", 0)) / 100)
                for l in lineas)
    with motor.begin() as cx:
        for pid, cant in pedido_por_producto.items():
            disp = cx.execute(select(func.coalesce(func.sum(lote_items.c.disponible), 0))
                              .where(lote_items.c.producto_id == pid)).scalar()
            if disp < cant:
                nombre = cx.execute(select(productos.c.nombre).where(productos.c.id == pid)).scalar()
                raise ValueError(f"No hay stock suficiente de {nombre}: quedan {int(disp)}, pides {cant}")
        pedido_id = cx.execute(insert(pedidos).values(
            fecha=fecha, canal=canal, cliente_id=cliente_id, usuario_id=usuario_id,
            total_con_iva=total, notas=notas, anulado=False)).inserted_primary_key[0]
        for l in lineas:
            costo, usados = _descontar_fefo(cx, l["producto_id"], int(l["cantidad"]))
            venta_id = cx.execute(insert(ventas).values(
                fecha=fecha, canal=canal, usuario_id=usuario_id, producto_id=l["producto_id"],
                cantidad=int(l["cantidad"]), precio_unit=float(l["precio_unit"]),
                descuento_pct=float(l.get("descuento_pct", 0)), costo_total_clp=costo, notas=notas,
                pedido_id=pedido_id, cliente_id=cliente_id, pack_id=l.get("pack_id"), anulada=False,
            )).inserted_primary_key[0]
            for lote_item_id, cant in usados:
                cx.execute(insert(venta_lotes).values(venta_id=venta_id, lote_item_id=lote_item_id, cantidad=cant))
    return pedido_id, total


def registrar_venta(motor, fecha, canal, usuario_id, producto_id, cantidad, precio_unit,
                    descuento_pct=0.0, notas="", cliente_id=None):
    """Venta de un solo producto (atajo de registrar_pedido). Devuelve el costo de lo vendido."""
    pedido_id, _ = registrar_pedido(motor, fecha, canal, usuario_id,
                                    [{"producto_id": producto_id, "cantidad": cantidad,
                                      "precio_unit": precio_unit, "descuento_pct": descuento_pct}],
                                    cliente_id, notas)
    with motor.connect() as cx:
        return cx.execute(select(func.sum(ventas.c.costo_total_clp)).where(ventas.c.pedido_id == pedido_id)).scalar()


def pedidos_recientes(motor, limite=50) -> pd.DataFrame:
    """Pedidos no anulados (incluye ventas antiguas sin pedido, una por línea)."""
    q = (select(ventas.c.id, ventas.c.pedido_id, ventas.c.fecha, ventas.c.canal, ventas.c.cantidad,
                ventas.c.precio_unit, ventas.c.descuento_pct, productos.c.nombre.label("producto"),
                clientes.c.nombre.label("cliente"))
         .select_from(ventas.join(productos, ventas.c.producto_id == productos.c.id)
                      .outerjoin(clientes, ventas.c.cliente_id == clientes.c.id))
         .where(or_(ventas.c.anulada.is_(None), ventas.c.anulada.is_(False)))
         .order_by(ventas.c.id.desc()).limit(limite * 5))
    d = df(motor, q)
    if d.empty:
        return d
    d["clave"] = d.apply(lambda r: f"P{int(r['pedido_id'])}" if pd.notna(r["pedido_id"]) else f"V{int(r['id'])}", axis=1)
    d["linea"] = d.apply(lambda r: f"{int(r['cantidad'])}× {r['producto']}", axis=1)
    d["total"] = d["cantidad"] * d["precio_unit"] * (1 - d["descuento_pct"] / 100)
    g = d.groupby("clave", sort=False).agg(fecha=("fecha", "first"), canal=("canal", "first"),
                                            cliente=("cliente", "first"), detalle=("linea", " · ".join),
                                            total=("total", "sum")).reset_index()
    return g.head(limite)


def anular_pedido(motor, clave: str, usuario_id=None, motivo=""):
    """Anula un pedido (clave 'P<id>') o una venta antigua ('V<id>') y devuelve el stock a sus lotes."""
    with motor.begin() as cx:
        if clave.startswith("P"):
            pid = int(clave[1:])
            filas = cx.execute(select(ventas).where(ventas.c.pedido_id == pid)).mappings().all()
            cx.execute(update(pedidos).where(pedidos.c.id == pid).values(
                anulado=True, anulado_por=usuario_id, motivo_anulacion=motivo))
        else:
            filas = cx.execute(select(ventas).where(ventas.c.id == int(clave[1:]))).mappings().all()
        filas = [f for f in filas if not f["anulada"]]
        if not filas:
            raise ValueError("Ese pedido no existe o ya fue anulado")
        for v in filas:
            usados = cx.execute(select(venta_lotes).where(venta_lotes.c.venta_id == v["id"])).mappings().all()
            if usados:
                for u in usados:
                    cx.execute(update(lote_items).where(lote_items.c.id == u["lote_item_id"])
                               .values(disponible=lote_items.c.disponible + u["cantidad"]))
            else:  # venta de la versión 1: se devuelve al lote más reciente del producto
                li = cx.execute(select(lote_items.c.id).where(lote_items.c.producto_id == v["producto_id"])
                                .order_by(lote_items.c.id.desc()).limit(1)).scalar()
                if li:
                    cx.execute(update(lote_items).where(lote_items.c.id == li)
                               .values(disponible=lote_items.c.disponible + v["cantidad"]))
            cx.execute(update(ventas).where(ventas.c.id == v["id"]).values(anulada=True))
    return len(filas)


# ---------- Packs ----------

def lista_packs(motor) -> pd.DataFrame:
    q = (select(packs.c.id, packs.c.nombre, packs.c.precio_venta, packs.c.descripcion,
                pack_items.c.producto_id, pack_items.c.cantidad, productos.c.nombre.label("producto"),
                productos.c.precio_venta.label("precio_producto"))
         .select_from(packs.join(pack_items, pack_items.c.pack_id == packs.c.id)
                      .join(productos, pack_items.c.producto_id == productos.c.id))
         .where(packs.c.activo.is_(True)))
    return df(motor, q)


def expandir_pack(componentes: pd.DataFrame, precio_pack: float, veces: int = 1) -> list[dict]:
    """Convierte un pack en líneas de venta, repartiendo el precio del pack según el precio de lista."""
    base = (componentes["precio_producto"].fillna(0) * componentes["cantidad"]).sum()
    lineas = []
    for _, c in componentes.iterrows():
        cant = int(c["cantidad"]) * veces
        if base > 0:
            parte = precio_pack * (c["precio_producto"] or 0) * c["cantidad"] / base
        else:
            parte = precio_pack * c["cantidad"] / componentes["cantidad"].sum()
        lineas.append({"producto_id": int(c["producto_id"]), "cantidad": cant,
                       "precio_unit": round(parte / int(c["cantidad"])), "descuento_pct": 0.0,
                       "pack_id": int(c["id"])})
    return lineas


# ---------- Lotes: edición y anulación ----------

def items_de_lote(motor, lote_id) -> pd.DataFrame:
    q = (select(lote_items, productos.c.nombre.label("producto"))
         .select_from(lote_items.join(productos, lote_items.c.producto_id == productos.c.id))
         .where(lote_items.c.lote_id == lote_id).order_by(lote_items.c.id))
    return df(motor, q)


def editar_lote(motor, lote_id, cabecera: dict, items: list[dict]):
    """items: lote_item_id, cantidad, fob_unit_usd, vencimiento. La cantidad nueva no puede ser menor que lo ya vendido.
    Recalcula el costo unitario de todo el lote; las ventas ya hechas conservan su costo histórico."""
    with motor.begin() as cx:
        actuales = {r.id: r for r in cx.execute(select(lote_items).where(lote_items.c.lote_id == lote_id))}
        nuevos = []
        for it in items:
            act = actuales[it["lote_item_id"]]
            vendido = act.cantidad - act.disponible
            if int(it["cantidad"]) < vendido:
                raise ValueError(f"No puedes dejar menos de {vendido} unidades: ya se vendieron")
            nuevos.append((act, it, vendido))
        con_cantidad = [n for n in nuevos if int(n[1]["cantidad"]) > 0]
        if not con_cantidad:
            raise ValueError("El lote debe tener al menos un producto. Si quieres eliminarlo, anúlalo.")
        res, resumen = costear_lote(
            [ItemLote(a.producto_id, int(it["cantidad"]), float(it["fob_unit_usd"])) for a, it, _ in con_cantidad],
            cabecera["tipo_cambio"], cabecera["flete_clp"], cabecera["seguro_clp"], cabecera["arancel_pct"],
            cabecera["agente_clp"], cabecera["otros_clp"], cabecera["iva_pct"])
        cx.execute(update(lotes).where(lotes.c.id == lote_id).values(**cabecera, iva_clp=resumen["iva_importacion_clp"]))
        costos = {a.id: r.costo_unit_clp for (a, _, _), r in zip(con_cantidad, res)}
        for act, it, vendido in nuevos:
            cant = int(it["cantidad"])
            if cant == 0:
                cx.execute(delete(lote_items).where(lote_items.c.id == act.id))
                continue
            cx.execute(update(lote_items).where(lote_items.c.id == act.id).values(
                cantidad=cant, disponible=cant - vendido, fob_unit_usd=float(it["fob_unit_usd"]),
                vencimiento=it.get("vencimiento"), costo_unit_clp=costos[act.id]))
    return resumen


def anular_lote(motor, lote_id):
    """Solo se puede anular un lote del que no se ha vendido nada."""
    with motor.begin() as cx:
        filas = cx.execute(select(lote_items).where(lote_items.c.lote_id == lote_id)).all()
        if any(f.cantidad != f.disponible for f in filas):
            raise ValueError("Este lote ya tiene ventas. Anula esas ventas primero o edita las cantidades.")
        cx.execute(update(lote_items).where(lote_items.c.lote_id == lote_id).values(disponible=0))
        cx.execute(update(lotes).where(lotes.c.id == lote_id).values(anulado=True))


# ---------- Usuarios: edición ----------

def editar_usuario(motor, usuario_id, usuario, nombre, rol):
    usuario = usuario.strip().lower()
    if not usuario or " " in usuario:
        raise ValueError("El usuario no puede estar vacío ni tener espacios")
    with motor.begin() as cx:
        otro = cx.execute(select(usuarios.c.id).where(func.lower(usuarios.c.usuario) == usuario,
                                                      usuarios.c.id != usuario_id)).first()
        if otro:
            raise ValueError("Ya existe otro usuario con ese nombre")
        actual = cx.execute(select(usuarios.c.rol).where(usuarios.c.id == usuario_id)).scalar()
        if actual == "admin" and rol != "admin":
            admins = cx.execute(select(func.count()).select_from(usuarios)
                                .where(usuarios.c.rol == "admin", usuarios.c.activo.is_(True))).scalar()
            if admins <= 1:
                raise ValueError("Debe quedar al menos un administrador")
        cx.execute(update(usuarios).where(usuarios.c.id == usuario_id)
                   .values(usuario=usuario, nombre=nombre.strip(), rol=rol))


def eliminar_usuario(motor, usuario_id):
    with motor.begin() as cx:
        usos = cx.execute(select(func.count()).select_from(ventas).where(ventas.c.usuario_id == usuario_id)).scalar()
        usos += cx.execute(select(func.count()).select_from(pedidos).where(pedidos.c.usuario_id == usuario_id)).scalar()
        if usos:
            raise ValueError("Este usuario tiene ventas registradas: desactívalo en vez de eliminarlo")
        rol = cx.execute(select(usuarios.c.rol).where(usuarios.c.id == usuario_id)).scalar()
        if rol == "admin":
            admins = cx.execute(select(func.count()).select_from(usuarios).where(usuarios.c.rol == "admin")).scalar()
            if admins <= 1:
                raise ValueError("No puedes eliminar al único administrador")
        cx.execute(delete(usuarios).where(usuarios.c.id == usuario_id))


# ---------- Clientes ----------

def lista_clientes(motor) -> pd.DataFrame:
    return df(motor, select(clientes).order_by(clientes.c.nombre))


def resumen_clientes(motor, iva_pct=19.0) -> pd.DataFrame:
    """Una fila por cliente con compras, total, ticket promedio y última compra."""
    c = lista_clientes(motor)
    if c.empty:
        return c
    v = ventas_detalle(motor, iva_pct=iva_pct)
    if v.empty or v["cliente_id"].isna().all():
        for col in ["compras", "total", "ticket", "margen"]:
            c[col] = 0
        c["ultima"] = None
        return c
    v = v[v["cliente_id"].notna()].copy()
    v["clave"] = v.apply(lambda r: f"P{int(r['pedido_id'])}" if pd.notna(r["pedido_id"]) else f"V{int(r['id'])}", axis=1)
    g = v.groupby("cliente_id").agg(compras=("clave", "nunique"), total=("total_con_iva", "sum"),
                                     margen=("margen", "sum"), ultima=("fecha", "max")).reset_index()
    g["ticket"] = g["total"] / g["compras"]
    c = c.merge(g, left_on="id", right_on="cliente_id", how="left").drop(columns=["cliente_id"])
    c[["compras", "total", "ticket", "margen"]] = c[["compras", "total", "ticket", "margen"]].fillna(0)
    return c.sort_values("total", ascending=False)


def ventas_detalle(motor, desde=None, hasta=None, iva_pct=19.0) -> pd.DataFrame:
    q = (select(ventas, productos.c.nombre.label("producto"), productos.c.marca,
                productos.c.categoria, usuarios.c.nombre.label("vendedor"))
         .select_from(ventas.join(productos, ventas.c.producto_id == productos.c.id)
                      .outerjoin(usuarios, ventas.c.usuario_id == usuarios.c.id)))
    q = q.where(or_(ventas.c.anulada.is_(None), ventas.c.anulada.is_(False)))
    if desde:
        q = q.where(ventas.c.fecha >= desde)
    if hasta:
        q = q.where(ventas.c.fecha <= hasta)
    d = df(motor, q.order_by(ventas.c.fecha.desc(), ventas.c.id.desc()))
    if d.empty:
        return d
    d["fecha"] = pd.to_datetime(d["fecha"])
    d["total_con_iva"] = d["cantidad"] * d["precio_unit"] * (1 - d["descuento_pct"] / 100)
    d["venta_neta"] = d["total_con_iva"] / (1 + iva_pct / 100)
    d["margen"] = d["venta_neta"] - d["costo_total_clp"]
    return d

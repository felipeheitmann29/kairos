"""Operaciones de negocio sobre la base de datos: usuarios, lotes, ventas y stock."""
import secrets
import string
from datetime import date

import bcrypt
import pandas as pd
from sqlalchemy import func, insert, select, update

from costeo import ItemLote, costear_lote
from db import lote_items, lotes, productos, proveedores, usuarios, ventas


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


# ---------- Ventas ----------

def registrar_venta(motor, fecha, canal, usuario_id, producto_id, cantidad, precio_unit,
                    descuento_pct=0.0, notas=""):
    """Descuenta stock del lote que vence primero (FEFO) y guarda el costo real de lo vendido."""
    cantidad = int(cantidad)
    with motor.begin() as cx:
        filas = cx.execute(
            select(lote_items.c.id, lote_items.c.disponible, lote_items.c.costo_unit_clp,
                   lote_items.c.vencimiento)
            .where(lote_items.c.producto_id == producto_id, lote_items.c.disponible > 0)
        ).all()
        filas = sorted(filas, key=lambda f: (f.vencimiento is None, f.vencimiento or date.max, f.id))
        if sum(f.disponible for f in filas) < cantidad:
            raise ValueError("No hay stock suficiente para esta venta")
        pendiente, costo = cantidad, 0.0
        for f in filas:
            if pendiente == 0:
                break
            usa = min(pendiente, f.disponible)
            costo += usa * f.costo_unit_clp
            cx.execute(update(lote_items).where(lote_items.c.id == f.id)
                       .values(disponible=f.disponible - usa))
            pendiente -= usa
        cx.execute(insert(ventas).values(
            fecha=fecha, canal=canal, usuario_id=usuario_id, producto_id=producto_id,
            cantidad=cantidad, precio_unit=precio_unit, descuento_pct=descuento_pct,
            costo_total_clp=costo, notas=notas))
    return costo


def ventas_detalle(motor, desde=None, hasta=None, iva_pct=19.0) -> pd.DataFrame:
    q = (select(ventas, productos.c.nombre.label("producto"), productos.c.marca,
                productos.c.categoria, usuarios.c.nombre.label("vendedor"))
         .select_from(ventas.join(productos, ventas.c.producto_id == productos.c.id)
                      .outerjoin(usuarios, ventas.c.usuario_id == usuarios.c.id)))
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

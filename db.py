"""Conexión y estructura de la base de datos de Kairos.

Funciona con Supabase (PostgreSQL) en producción y con SQLite para pruebas locales.
La cadena de conexión se lee de DATABASE_URL (secrets de Streamlit o variable de entorno).
"""
import os
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, LargeBinary,
    MetaData, String, Table, Text, create_engine, select, insert, update,
)

metadata = MetaData()

usuarios = Table(
    "usuarios", metadata,
    Column("id", Integer, primary_key=True),
    Column("usuario", String(60), unique=True, nullable=False),
    Column("nombre", String(120), nullable=False),
    Column("rol", String(20), nullable=False),  # admin | socio | vendedor
    Column("pass_hash", String(200), nullable=False),
    Column("debe_cambiar", Boolean, default=True),
    Column("activo", Boolean, default=True),
    Column("creado", DateTime, default=datetime.now),
)

proveedores = Table(
    "proveedores", metadata,
    Column("id", Integer, primary_key=True),
    Column("nombre", String(120), nullable=False),
    Column("pais", String(60), default="Corea del Sur"),
    Column("contacto", String(120)),
    Column("email", String(120)),
    Column("notas", Text),
)

productos = Table(
    "productos", metadata,
    Column("id", Integer, primary_key=True),
    Column("sku", String(40), unique=True, nullable=False),
    Column("nombre", String(160), nullable=False),
    Column("marca", String(80)),
    Column("categoria", String(40)),
    Column("tipo_piel", String(120)),
    Column("ml", Float),
    Column("proveedor_id", Integer, ForeignKey("proveedores.id")),
    Column("costo_fob_usd", Float, default=0),
    Column("precio_venta", Float, default=0),  # CLP con IVA
    Column("stock_minimo", Integer, default=10),
    Column("codigo_barras", String(40)),
    Column("unidades_caja", Integer, default=1),
    Column("foto", LargeBinary),
    Column("activo", Boolean, default=True),
    Column("creado", DateTime, default=datetime.now),
)

lotes = Table(
    "lotes", metadata,
    Column("id", Integer, primary_key=True),
    Column("codigo", String(40), nullable=False),
    Column("fecha", Date, nullable=False),
    Column("proveedor_id", Integer, ForeignKey("proveedores.id")),
    Column("tipo_cambio", Float, nullable=False),
    Column("flete_clp", Float, default=0),
    Column("seguro_clp", Float, default=0),
    Column("arancel_pct", Float, default=0),
    Column("agente_clp", Float, default=0),
    Column("otros_clp", Float, default=0),
    Column("iva_pct", Float, default=19),
    Column("iva_clp", Float, default=0),  # crédito fiscal, informativo
    Column("notas", Text),
    Column("anulado", Boolean, default=False),
)

lote_items = Table(
    "lote_items", metadata,
    Column("id", Integer, primary_key=True),
    Column("lote_id", Integer, ForeignKey("lotes.id"), nullable=False),
    Column("producto_id", Integer, ForeignKey("productos.id"), nullable=False),
    Column("cantidad", Integer, nullable=False),
    Column("fob_unit_usd", Float, nullable=False),
    Column("vencimiento", Date),
    Column("costo_unit_clp", Float, nullable=False),
    Column("disponible", Integer, nullable=False),
)

ventas = Table(
    "ventas", metadata,
    Column("id", Integer, primary_key=True),
    Column("fecha", Date, nullable=False),
    Column("canal", String(30), nullable=False),
    Column("usuario_id", Integer, ForeignKey("usuarios.id")),
    Column("producto_id", Integer, ForeignKey("productos.id"), nullable=False),
    Column("cantidad", Integer, nullable=False),
    Column("precio_unit", Float, nullable=False),  # CLP con IVA
    Column("descuento_pct", Float, default=0),
    Column("costo_total_clp", Float, default=0),
    Column("notas", Text),
    Column("pedido_id", Integer),
    Column("cliente_id", Integer),
    Column("pack_id", Integer),
    Column("anulada", Boolean, default=False),
)

clientes = Table(
    "clientes", metadata,
    Column("id", Integer, primary_key=True),
    Column("nombre", String(120), nullable=False),
    Column("telefono", String(40)),
    Column("instagram", String(80)),
    Column("email", String(120)),
    Column("comuna", String(80)),
    Column("notas", Text),
    Column("creado", DateTime, default=datetime.now),
)

pedidos = Table(
    "pedidos", metadata,
    Column("id", Integer, primary_key=True),
    Column("fecha", Date, nullable=False),
    Column("canal", String(30), nullable=False),
    Column("cliente_id", Integer, ForeignKey("clientes.id")),
    Column("usuario_id", Integer, ForeignKey("usuarios.id")),
    Column("total_con_iva", Float, default=0),
    Column("notas", Text),
    Column("anulado", Boolean, default=False),
    Column("anulado_por", Integer),
    Column("motivo_anulacion", Text),
    Column("creado", DateTime, default=datetime.now),
)

venta_lotes = Table(
    "venta_lotes", metadata,
    Column("id", Integer, primary_key=True),
    Column("venta_id", Integer, ForeignKey("ventas.id"), nullable=False),
    Column("lote_item_id", Integer, ForeignKey("lote_items.id"), nullable=False),
    Column("cantidad", Integer, nullable=False),
)

packs = Table(
    "packs", metadata,
    Column("id", Integer, primary_key=True),
    Column("nombre", String(120), nullable=False),
    Column("descripcion", Text),
    Column("precio_venta", Float, nullable=False),  # CLP con IVA
    Column("activo", Boolean, default=True),
)

pack_items = Table(
    "pack_items", metadata,
    Column("id", Integer, primary_key=True),
    Column("pack_id", Integer, ForeignKey("packs.id"), nullable=False),
    Column("producto_id", Integer, ForeignKey("productos.id"), nullable=False),
    Column("cantidad", Integer, nullable=False),
)

config = Table(
    "config", metadata,
    Column("clave", String(60), primary_key=True),
    Column("valor", String(200)),
)

CONFIG_DEFECTO = {
    "iva_pct": "19",
    "margen_objetivo_pct": "55",
    "gastos_fijos_mes": "1500000",
    "dias_alerta_vencimiento": "90",
    "lead_time_dias": "45",        # días desde que pides hasta que llega
    "cobertura_dias": "60",        # días de venta que quieres cubrir con cada pedido
    "catalogo_publico": "0",       # 1 = catálogo visible en ?catalogo=1
}
CONFIG_TEXTO = {
    "nombre_tienda": "Kairos",
    "whatsapp_numero": "",         # ej. 56912345678, para el catálogo
}

# Columnas agregadas en la versión 2: se crean solas en bases existentes
COLUMNAS_V2 = [
    ("productos", "unidades_caja", "INTEGER", "1"),
    ("lotes", "anulado", "BOOLEAN", "FALSE"),
    ("ventas", "pedido_id", "INTEGER", None),
    ("ventas", "cliente_id", "INTEGER", None),
    ("ventas", "pack_id", "INTEGER", None),
    ("ventas", "anulada", "BOOLEAN", "FALSE"),
]

CATEGORIAS = ["Limpiador", "Tónico", "Esencia", "Sérum", "Crema", "Protector solar",
              "Mascarilla", "Contorno de ojos", "Exfoliante", "Otro"]
TIPOS_PIEL = ["Todo tipo", "Seca", "Grasa", "Mixta", "Sensible", "Con acné", "Madura"]
CANALES = ["Instagram", "Web", "Marketplace", "Tienda", "WhatsApp", "Otro"]
ROLES = ["admin", "socio", "vendedor"]


def url_bd() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            import streamlit as st
            url = st.secrets.get("DATABASE_URL")
        except Exception:
            url = None
    url = url or "sqlite:///kairos.db"
    # Usar siempre el conector psycopg (v3), incluido en requirements.txt
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            url = "postgresql+psycopg://" + url[len(prefijo):]
    return url


def crear_motor(url: str | None = None):
    url = url or url_bd()
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kwargs = {"pool_pre_ping": True}
    if not url.startswith("sqlite"):
        kwargs.update(pool_size=3, max_overflow=2, pool_recycle=300)
    motor = create_engine(url, **kwargs)
    metadata.create_all(motor)
    migrar(motor)
    if motor.dialect.name == "postgresql":
        # Supabase publica el esquema "public" por su API REST. Activar RLS sin políticas
        # bloquea ese acceso; la app se conecta como dueña de las tablas y no se ve afectada.
        with motor.begin() as cx:
            for tabla in metadata.sorted_tables:
                cx.exec_driver_sql(f'ALTER TABLE public."{tabla.name}" ENABLE ROW LEVEL SECURITY')
    with motor.begin() as cx:
        existentes = {r.clave for r in cx.execute(select(config.c.clave))}
        for k, v in (CONFIG_DEFECTO | CONFIG_TEXTO).items():
            if k not in existentes:
                cx.execute(insert(config).values(clave=k, valor=v))
    return motor


def migrar(motor):
    """Agrega columnas nuevas a tablas creadas por versiones anteriores, sin tocar los datos."""
    from sqlalchemy import inspect
    insp = inspect(motor)
    with motor.begin() as cx:
        for tabla, columna, tipo, defecto in COLUMNAS_V2:
            if columna in {c["name"] for c in insp.get_columns(tabla)}:
                continue
            sql = f'ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}'
            if defecto is not None:
                sql += f" DEFAULT {defecto}"
            cx.exec_driver_sql(sql)


def leer_config(motor) -> dict:
    with motor.connect() as cx:
        datos = {r.clave: r.valor for r in cx.execute(select(config))}
    res = {}
    for k, v in CONFIG_DEFECTO.items():
        try:
            res[k] = float(datos.get(k, v))
        except (TypeError, ValueError):
            res[k] = float(v)
    for k, v in CONFIG_TEXTO.items():
        res[k] = datos.get(k) if datos.get(k) is not None else v
    return res


def guardar_config(motor, valores: dict):
    with motor.begin() as cx:
        existentes = {r.clave for r in cx.execute(select(config.c.clave))}
        for k, v in valores.items():
            if k in existentes:
                cx.execute(update(config).where(config.c.clave == k).values(valor=str(v)))
            else:
                cx.execute(insert(config).values(clave=k, valor=str(v)))

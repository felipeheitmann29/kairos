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
}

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
    if motor.dialect.name == "postgresql":
        # Supabase publica el esquema "public" por su API REST. Activar RLS sin políticas
        # bloquea ese acceso; la app se conecta como dueña de las tablas y no se ve afectada.
        with motor.begin() as cx:
            for tabla in metadata.sorted_tables:
                cx.exec_driver_sql(f'ALTER TABLE public."{tabla.name}" ENABLE ROW LEVEL SECURITY')
    with motor.begin() as cx:
        existentes = {r.clave for r in cx.execute(select(config.c.clave))}
        for k, v in CONFIG_DEFECTO.items():
            if k not in existentes:
                cx.execute(insert(config).values(clave=k, valor=v))
    return motor


def leer_config(motor) -> dict:
    with motor.connect() as cx:
        datos = {r.clave: r.valor for r in cx.execute(select(config))}
    return {k: float(datos.get(k, v)) for k, v in CONFIG_DEFECTO.items()}


def guardar_config(motor, valores: dict):
    with motor.begin() as cx:
        for k, v in valores.items():
            cx.execute(update(config).where(config.c.clave == k).values(valor=str(v)))

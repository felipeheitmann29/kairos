"""Utilidades compartidas por las páginas."""
import io

import streamlit as st
from PIL import Image

from db import crear_motor, leer_config

# Páginas registradas en app.py (para enlaces entre páginas)
PAGINAS: dict = {}


@st.cache_resource(show_spinner="Conectando a la base de datos…")
def motor():
    return crear_motor()


def usuario() -> dict:
    return st.session_state.get("usuario", {})


def es_gestor() -> bool:
    """Admin y socio ven costos y márgenes."""
    return usuario().get("rol") in ("admin", "socio")


def es_admin() -> bool:
    return usuario().get("rol") == "admin"


def config() -> dict:
    return leer_config(motor())


def comprimir_foto(archivo, lado=700) -> bytes | None:
    if archivo is None:
        return None
    img = Image.open(archivo).convert("RGB")
    img.thumbnail((lado, lado))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def nombre_producto(fila) -> str:
    marca = f" · {fila['marca']}" if fila.get("marca") else ""
    return f"{fila['nombre']}{marca} ({fila['sku']})"

"""Lee DATABASE_URL para los scripts que se ejecutan fuera de Streamlit."""
import os
import tomllib
from pathlib import Path


def cargar_url():
    if os.environ.get("DATABASE_URL"):
        return
    ruta = Path(__file__).parent / ".streamlit" / "secrets.toml"
    if ruta.exists():
        with open(ruta, "rb") as f:
            url = tomllib.load(f).get("DATABASE_URL")
        if url:
            os.environ["DATABASE_URL"] = url

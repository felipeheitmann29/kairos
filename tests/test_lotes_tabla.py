import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paginas.lotes import parsear_items  # noqa: E402


def test_parsear_items_fechas_y_fob_por_defecto():
    nombres = {"Sérum (A)": {"id": 1, "costo_fob_usd": 6.5, "nombre": "Sérum", "precio_venta": 0},
               "Crema (B)": {"id": 2, "costo_fob_usd": 9.0, "nombre": "Crema", "precio_venta": 25990}}
    d = pd.DataFrame([
        {"producto": "Sérum (A)", "cantidad": 10, "fob_usd": None, "vencimiento": date(2027, 5, 1)},
        {"producto": "Crema (B)", "cantidad": 5, "fob_usd": 8.0, "vencimiento": pd.Timestamp("2027-06-01")},
        {"producto": "Crema (B)", "cantidad": 1, "fob_usd": float("nan"), "vencimiento": pd.NaT},
    ])
    r = parsear_items(d, nombres)
    assert r[0]["fob_unit_usd"] == 6.5 and r[0]["vencimiento"] == date(2027, 5, 1)
    assert r[1]["fob_unit_usd"] == 8.0 and r[1]["vencimiento"] == date(2027, 6, 1)
    assert r[2]["vencimiento"] is None and r[2]["fob_unit_usd"] == 9.0

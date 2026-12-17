import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import insert, select  # noqa: E402

from db import crear_motor, lote_items, productos  # noqa: E402
from servicios import autenticar, crear_usuario, guardar_lote, registrar_venta  # noqa: E402


@pytest.fixture
def m(tmp_path):
    motor = crear_motor(f"sqlite:///{tmp_path}/t.db")
    with motor.begin() as cx:
        cx.execute(insert(productos).values(sku="A", nombre="Sérum", costo_fob_usd=5, precio_venta=15990))
    return motor


def test_login(m):
    clave = crear_usuario(m, "Felipe", "Felipe", "admin")
    assert autenticar(m, "felipe", clave)["rol"] == "admin"
    assert autenticar(m, "felipe", "mala") is None


def test_venta_descuenta_primero_lo_que_vence_antes(m):
    hoy = date.today()
    cab = dict(codigo="L1", fecha=hoy, proveedor_id=None, tipo_cambio=1000, flete_clp=0, seguro_clp=0,
               arancel_pct=0, agente_clp=0, otros_clp=0, iva_pct=19, notas="")
    guardar_lote(m, cab, [{"producto_id": 1, "cantidad": 5, "fob_unit_usd": 5, "vencimiento": hoy + timedelta(days=300)}])
    guardar_lote(m, cab | {"codigo": "L2"}, [{"producto_id": 1, "cantidad": 5, "fob_unit_usd": 6, "vencimiento": hoy + timedelta(days=30)}])
    costo = registrar_venta(m, hoy, "Web", None, 1, 7, 15990)
    assert costo == pytest.approx(5 * 6000 + 2 * 5000)
    with m.connect() as cx:
        disp = {r.vencimiento: r.disponible for r in cx.execute(select(lote_items))}
    assert disp[hoy + timedelta(days=30)] == 0 and disp[hoy + timedelta(days=300)] == 3
    with pytest.raises(ValueError):
        registrar_venta(m, hoy, "Web", None, 1, 4, 15990)

import io
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from sqlalchemy import func, insert, inspect, select  # noqa: E402

from db import crear_motor, lote_items, lotes, pedidos, productos, usuarios, ventas  # noqa: E402
from informes import exportar_excel, mes_a_mes, pedido_sugerido, promos_liquidacion  # noqa: E402
from servicios import (anular_lote, anular_pedido, crear_usuario, editar_lote, editar_usuario,  # noqa: E402
                       eliminar_usuario, expandir_pack, guardar_lote, items_de_lote, lista_productos,
                       pedidos_recientes, registrar_pedido, registrar_venta, resumen_clientes,
                       stock_por_producto, ventas_detalle)

HOY = date.today()
CAB = dict(codigo="L1", fecha=HOY, proveedor_id=None, tipo_cambio=1000, flete_clp=0, seguro_clp=0,
           arancel_pct=0, agente_clp=0, otros_clp=0, iva_pct=19, notas="")


@pytest.fixture
def m(tmp_path):
    motor = crear_motor(f"sqlite:///{tmp_path}/t.db")
    with motor.begin() as cx:
        cx.execute(insert(productos).values(sku="A", nombre="Sérum", marca="M1", categoria="Sérum",
                                            costo_fob_usd=5, precio_venta=15990, unidades_caja=12))
        cx.execute(insert(productos).values(sku="B", nombre="Crema", marca="M2", categoria="Crema",
                                            costo_fob_usd=8, precio_venta=24990))
    guardar_lote(motor, CAB, [{"producto_id": 1, "cantidad": 10, "fob_unit_usd": 5, "vencimiento": HOY + timedelta(days=40)},
                              {"producto_id": 2, "cantidad": 5, "fob_unit_usd": 8, "vencimiento": HOY + timedelta(days=300)}])
    return motor


def stock(motor, pid):
    with motor.connect() as cx:
        return cx.execute(select(func.sum(lote_items.c.disponible)).where(lote_items.c.producto_id == pid)).scalar()


def test_pedido_varias_lineas_y_anulacion(m):
    pid, total = registrar_pedido(m, HOY, "Web", None, [
        {"producto_id": 1, "cantidad": 3, "precio_unit": 15990, "descuento_pct": 0},
        {"producto_id": 2, "cantidad": 2, "precio_unit": 24990, "descuento_pct": 10}])
    assert total == pytest.approx(3 * 15990 + 2 * 24990 * 0.9)
    assert stock(m, 1) == 7 and stock(m, 2) == 3
    assert len(pedidos_recientes(m)) == 1
    anular_pedido(m, f"P{pid}", None, "prueba")
    assert stock(m, 1) == 10 and stock(m, 2) == 5
    assert ventas_detalle(m).empty
    with pytest.raises(ValueError):
        anular_pedido(m, f"P{pid}")


def test_pedido_sin_stock_no_guarda_nada(m):
    with pytest.raises(ValueError, match="Crema"):
        registrar_pedido(m, HOY, "Web", None, [
            {"producto_id": 1, "cantidad": 2, "precio_unit": 1, "descuento_pct": 0},
            {"producto_id": 2, "cantidad": 99, "precio_unit": 1, "descuento_pct": 0}])
    assert stock(m, 1) == 10
    with m.connect() as cx:
        assert cx.execute(select(func.count()).select_from(pedidos)).scalar() == 0


def test_anular_devuelve_al_lote_correcto(m):
    guardar_lote(m, CAB | {"codigo": "L2"}, [{"producto_id": 1, "cantidad": 4, "fob_unit_usd": 6,
                                             "vencimiento": HOY + timedelta(days=500)}])
    pid, _ = registrar_pedido(m, HOY, "Web", None, [{"producto_id": 1, "cantidad": 12, "precio_unit": 1}])
    anular_pedido(m, f"P{pid}")
    disp = sorted((r.cantidad, r.disponible) for r in items_de_lote(m, 1).itertuples() if r.producto_id == 1)
    assert disp == [(10, 10)]
    assert stock(m, 1) == 14


def test_editar_lote(m):
    registrar_venta(m, HOY, "Web", None, 1, 4, 15990)
    items = items_de_lote(m, 1)
    id_a = int(items[items["producto_id"] == 1]["id"].iloc[0])
    id_b = int(items[items["producto_id"] == 2]["id"].iloc[0])
    with pytest.raises(ValueError, match="ya se vendieron"):
        editar_lote(m, 1, CAB, [{"lote_item_id": id_a, "cantidad": 3, "fob_unit_usd": 5},
                                {"lote_item_id": id_b, "cantidad": 5, "fob_unit_usd": 8}])
    editar_lote(m, 1, CAB | {"flete_clp": 90000}, [{"lote_item_id": id_a, "cantidad": 12, "fob_unit_usd": 5},
                                                  {"lote_item_id": id_b, "cantidad": 0, "fob_unit_usd": 8}])
    nuevos = items_de_lote(m, 1)
    assert len(nuevos) == 1 and nuevos.iloc[0]["disponible"] == 8
    assert nuevos.iloc[0]["costo_unit_clp"] == pytest.approx(5000 + 90000 / 12)


def test_anular_lote(m):
    registrar_venta(m, HOY, "Web", None, 1, 1, 15990)
    with pytest.raises(ValueError, match="ventas"):
        anular_lote(m, 1)
    guardar_lote(m, CAB | {"codigo": "L2"}, [{"producto_id": 2, "cantidad": 3, "fob_unit_usd": 8}])
    anular_lote(m, 2)
    assert stock(m, 2) == 5


def test_usuarios(m):
    crear_usuario(m, "felipe", "Felipe", "admin")
    crear_usuario(m, "socio1", "Socio", "socio")
    with m.connect() as cx:
        ids = {r.usuario: r.id for r in cx.execute(select(usuarios))}
    editar_usuario(m, ids["socio1"], "Camila", "Camila Rojas", "socio")
    with pytest.raises(ValueError):
        editar_usuario(m, ids["socio1"], "felipe", "x", "socio")
    with pytest.raises(ValueError):
        editar_usuario(m, ids["felipe"], "felipe", "Felipe", "socio")  # único admin
    registrar_venta(m, HOY, "Web", ids["camila"] if "camila" in ids else ids["socio1"], 1, 1, 1)
    with pytest.raises(ValueError, match="desactívalo"):
        eliminar_usuario(m, ids["socio1"])
    crear_usuario(m, "temporal", "T", "vendedor")
    with m.connect() as cx:
        tid = cx.execute(select(usuarios.c.id).where(usuarios.c.usuario == "temporal")).scalar()
    eliminar_usuario(m, tid)


def test_pack_y_clientes(m):
    comp = pd.DataFrame([{"id": 9, "producto_id": 1, "cantidad": 1, "precio_producto": 15990},
                         {"id": 9, "producto_id": 2, "cantidad": 1, "precio_producto": 24990}])
    lineas = expandir_pack(comp, 34990, veces=2)
    assert sum(l["cantidad"] * l["precio_unit"] for l in lineas) == pytest.approx(2 * 34990, abs=4)
    from db import clientes
    with m.begin() as cx:
        cid = cx.execute(insert(clientes).values(nombre="Ana", telefono="912345678")).inserted_primary_key[0]
    registrar_pedido(m, HOY - timedelta(days=70), "Instagram", None, lineas, cliente_id=cid)
    registrar_venta(m, HOY, "Web", None, 1, 1, 15990, cliente_id=cid)
    r = resumen_clientes(m)
    assert int(r.iloc[0]["compras"]) == 2


def test_informes_v2(m):
    for d in range(0, 30):
        registrar_venta(m, HOY - timedelta(days=d), "Web", None, 1, 0 if d % 3 else 1, 15990) if d % 3 == 0 else None
    v = ventas_detalle(m)
    p = lista_productos(m)
    s = stock_por_producto(m)
    sug = pedido_sugerido(v, p, s, lead_time=45, cobertura=60)
    fila = sug[sug["id"] == 1].iloc[0]
    assert fila["sugerido"] % 12 == 0 and fila["sugerido"] > 0 and bool(fila["urgente"])
    assert sug[sug["id"] == 2].iloc[0]["sugerido"] == 0
    mm = mes_a_mes(v, "categoria")
    assert set(mm.columns) >= {"mes", "categoria", "venta_neta", "margen"}
    xlsx = exportar_excel({"Ventas": v, "Sugerido": sug})
    leido = pd.read_excel(io.BytesIO(xlsx), sheet_name=None)
    assert set(leido) == {"Ventas", "Sugerido"} and len(leido["Ventas"]) == len(v)
    pv = promos_liquidacion(pd.DataFrame([{"nombre": "x", "lote": "L", "disponible": 3, "dias": 20}]))
    assert pv.iloc[0]["descuento_sugerido"] == 50


def test_migracion_desde_v1(tmp_path):
    """Una base creada por la versión 1 se actualiza sola y conserva sus datos."""
    db = tmp_path / "v1.db"
    v1 = RAIZ.parent / "kairos_v1"
    if not v1.exists():
        pytest.skip("No está la copia de la versión 1")
    codigo = f"""
import sys, datetime as d
sys.path.insert(0, '.')
from sqlalchemy import insert
from db import crear_motor, productos
from servicios import crear_usuario, guardar_lote, registrar_venta
m = crear_motor('sqlite:///{db}')
crear_usuario(m, 'felipe', 'F', 'admin')
with m.begin() as cx:
    cx.execute(insert(productos).values(sku='A', nombre='S', precio_venta=1000))
guardar_lote(m, dict(codigo='L', fecha=d.date.today(), proveedor_id=None, tipo_cambio=900, flete_clp=0, seguro_clp=0,
             arancel_pct=0, agente_clp=0, otros_clp=0, iva_pct=19, notas=''),
             [{{'producto_id': 1, 'cantidad': 5, 'fob_unit_usd': 1}}])
registrar_venta(m, d.date.today(), 'Web', 1, 1, 2, 1000)
"""
    subprocess.run([sys.executable, "-c", codigo], cwd=v1, check=True)
    m = crear_motor(f"sqlite:///{db}")
    cols = {c["name"] for c in inspect(m).get_columns("ventas")}
    assert {"pedido_id", "cliente_id", "anulada", "pack_id"} <= cols
    v = ventas_detalle(m)
    assert len(v) == 1 and stock(m, 1) == 3
    clave = pedidos_recientes(m).iloc[0]["clave"]
    assert clave.startswith("V")
    anular_pedido(m, clave)
    assert stock(m, 1) == 5


def test_codigo_de_barras():
    barcode = pytest.importorskip("barcode")
    from barcode.writer import ImageWriter
    from codigos import leer_codigos
    buf = io.BytesIO()
    barcode.get("ean13", "880123456789", writer=ImageWriter()).write(buf)
    assert leer_codigos(buf.getvalue()) == ["8801234567893"]
    assert leer_codigos(b"no es imagen") == []

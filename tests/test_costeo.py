import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from costeo import ItemLote, clp, costear_lote, margen_de_precio, precio_sugerido, redondear_precio  # noqa: E402


def test_un_producto_ejemplo_folleto():
    res, resumen = costear_lote([ItemLote(1, 600, 6.5)], 950, flete_clp=420000, seguro_clp=48000,
                                arancel_pct=0, agente_clp=144000)
    assert res[0].fob_unit_clp == pytest.approx(6175)
    assert res[0].flete_seguro_unit == pytest.approx(780)
    assert res[0].agente_otros_unit == pytest.approx(240)
    assert res[0].costo_unit_clp == pytest.approx(7195)
    assert resumen["iva_importacion_clp"] == pytest.approx((600 * 6175 + 468000) * 0.19)


def test_prorrateo_por_valor_fob():
    res, resumen = costear_lote([ItemLote(1, 100, 10), ItemLote(2, 100, 5)], 1000, flete_clp=150000)
    assert res[0].flete_seguro_unit == pytest.approx(1000)
    assert res[1].flete_seguro_unit == pytest.approx(500)
    assert resumen["costo_total_clp"] == pytest.approx(100 * 10000 + 100 * 5000 + 150000)


def test_arancel_sobre_cif():
    res, _ = costear_lote([ItemLote(1, 10, 10)], 1000, flete_clp=10000, arancel_pct=6)
    assert res[0].arancel_unit == pytest.approx((10000 + 1000) * 0.06)


def test_precios():
    assert redondear_precio(19026.8) == 19990
    assert redondear_precio(18990) == 18990
    assert precio_sugerido(7195, 55) == 19990
    assert margen_de_precio(19990, 7195) == pytest.approx((19990 / 1.19 - 7195) / (19990 / 1.19) * 100)
    assert clp(18990) == "$18.990"


def test_errores():
    with pytest.raises(ValueError):
        costear_lote([], 950)
    with pytest.raises(ValueError):
        costear_lote([ItemLote(1, 1, 1)], 0)

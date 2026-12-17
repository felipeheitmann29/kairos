"""Cálculos de costeo de importación y precios (funciones puras, sin base de datos)."""
import math
from dataclasses import dataclass


@dataclass
class ItemLote:
    producto_id: int
    cantidad: int
    fob_unit_usd: float


@dataclass
class ResultadoItem:
    producto_id: int
    cantidad: int
    fob_unit_clp: float
    flete_seguro_unit: float
    arancel_unit: float
    agente_otros_unit: float
    costo_unit_clp: float


def costear_lote(items, tipo_cambio, flete_clp=0.0, seguro_clp=0.0, arancel_pct=0.0,
                 agente_clp=0.0, otros_clp=0.0, iva_pct=19.0):
    """Calcula el costo puesto en Chile por unidad.

    - Los costos compartidos (flete, seguro, agente, otros) se reparten según el valor FOB de cada producto.
    - El arancel se calcula sobre el valor CIF (FOB + flete + seguro).
    - El IVA de importación se calcula sobre CIF + arancel y se informa aparte: si la empresa
      declara IVA, es crédito fiscal y NO forma parte del costo.

    Devuelve (lista de ResultadoItem, resumen dict).
    """
    if tipo_cambio <= 0:
        raise ValueError("El tipo de cambio debe ser mayor que cero")
    items = [i for i in items if i.cantidad > 0]
    if not items:
        raise ValueError("El lote no tiene productos")

    fob_total_clp = sum(i.cantidad * i.fob_unit_usd * tipo_cambio for i in items)
    resultados = []
    for i in items:
        fob_unit_clp = i.fob_unit_usd * tipo_cambio
        peso = (i.cantidad * fob_unit_clp / fob_total_clp) if fob_total_clp else 1 / len(items)
        flete_seguro_unit = (flete_clp + seguro_clp) * peso / i.cantidad
        cif_unit = fob_unit_clp + flete_seguro_unit
        arancel_unit = cif_unit * arancel_pct / 100
        agente_otros_unit = (agente_clp + otros_clp) * peso / i.cantidad
        costo = fob_unit_clp + flete_seguro_unit + arancel_unit + agente_otros_unit
        resultados.append(ResultadoItem(i.producto_id, i.cantidad, fob_unit_clp, flete_seguro_unit,
                                        arancel_unit, agente_otros_unit, costo))

    cif_total = fob_total_clp + flete_clp + seguro_clp
    arancel_total = cif_total * arancel_pct / 100
    resumen = {
        "fob_total_clp": fob_total_clp,
        "cif_total_clp": cif_total,
        "arancel_total_clp": arancel_total,
        "iva_importacion_clp": (cif_total + arancel_total) * iva_pct / 100,
        "costo_total_clp": sum(r.costo_unit_clp * r.cantidad for r in resultados),
        "unidades": sum(r.cantidad for r in resultados),
    }
    return resultados, resumen


def redondear_precio(precio: float) -> int:
    """Redondea hacia arriba a un precio comercial terminado en 990 (ej. 18.990)."""
    if precio <= 0:
        return 0
    return int(math.ceil((precio + 10) / 1000.0) * 1000 - 10)


def precio_sugerido(costo_unit_clp: float, margen_pct: float, iva_pct: float = 19.0) -> int:
    """Precio de venta con IVA para lograr el margen objetivo sobre el precio neto."""
    if not 0 <= margen_pct < 100:
        raise ValueError("El margen debe estar entre 0 y 99")
    neto = costo_unit_clp / (1 - margen_pct / 100)
    return redondear_precio(neto * (1 + iva_pct / 100))


def margen_de_precio(precio_con_iva: float, costo_unit_clp: float, iva_pct: float = 19.0) -> float:
    """Margen bruto % sobre el precio neto (sin IVA)."""
    neto = precio_con_iva / (1 + iva_pct / 100)
    if neto <= 0:
        return 0.0
    return (neto - costo_unit_clp) / neto * 100


def clp(valor) -> str:
    """Formato chileno: $18.990"""
    try:
        return "$" + f"{round(float(valor)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "$0"

"""Análisis de datos e informe PDF con recomendaciones."""
import io
from datetime import date, timedelta

import pandas as pd

from costeo import clp


def resumen_productos(ventas_df: pd.DataFrame, productos_df: pd.DataFrame,
                      stock_df: pd.DataFrame, dias_periodo: int = 30) -> pd.DataFrame:
    """Una fila por producto con ventas, margen, stock, rotación y clase ABC."""
    base = productos_df[["id", "sku", "nombre", "marca", "categoria", "precio_venta",
                         "stock_minimo"]].rename(columns={"id": "producto_id"})
    if not ventas_df.empty:
        v = ventas_df.groupby("producto_id").agg(
            unidades=("cantidad", "sum"), venta_neta=("venta_neta", "sum"),
            costo=("costo_total_clp", "sum"), margen=("margen", "sum")).reset_index()
        base = base.merge(v, on="producto_id", how="left")
    else:
        for c in ["unidades", "venta_neta", "costo", "margen"]:
            base[c] = 0.0
    if not stock_df.empty:
        base = base.merge(stock_df, on="producto_id", how="left")
    else:
        base["stock"], base["valor_stock"], base["proximo_venc"] = 0, 0.0, None
    base[["unidades", "venta_neta", "costo", "margen", "stock", "valor_stock"]] = \
        base[["unidades", "venta_neta", "costo", "margen", "stock", "valor_stock"]].fillna(0)
    base["margen_pct"] = (base["margen"] / base["venta_neta"].where(base["venta_neta"] > 0)) * 100
    venta_diaria = base["unidades"] / max(dias_periodo, 1)
    base["dias_inventario"] = (base["stock"] / venta_diaria.where(venta_diaria > 0)).round()

    # Clasificación ABC por contribución al margen
    orden = base.sort_values("margen", ascending=False).copy()
    total = orden["margen"].clip(lower=0).sum()
    if total > 0:
        acum = orden["margen"].clip(lower=0).cumsum() / total
        orden["abc"] = pd.cut(acum, [-1, 0.80, 0.95, 2], labels=["A", "B", "C"]).astype(str)
        orden.loc[orden["margen"] <= 0, "abc"] = "C"
    else:
        orden["abc"] = "C"
    return orden


def kpis(resumen: pd.DataFrame, gastos_fijos: float) -> dict:
    venta = resumen["venta_neta"].sum()
    margen = resumen["margen"].sum()
    margen_pct = margen / venta * 100 if venta else 0
    equilibrio = gastos_fijos / (margen_pct / 100) if margen_pct > 0 else None
    return {
        "venta_neta": venta,
        "margen": margen,
        "margen_pct": margen_pct,
        "unidades": int(resumen["unidades"].sum()),
        "valor_stock": resumen["valor_stock"].sum(),
        "equilibrio_venta_neta": equilibrio,
        "utilidad_estimada": margen - gastos_fijos,
    }


def recomendaciones(resumen: pd.DataFrame, por_vencer: pd.DataFrame, margen_objetivo: float) -> dict:
    rec = {"reponer": [], "liquidar": [], "revisar_precio": []}
    for _, r in resumen.iterrows():
        if r["stock"] < r["stock_minimo"] and r["abc"] in ("A", "B"):
            rec["reponer"].append(f"{r['nombre']}: quedan {int(r['stock'])} (mínimo {int(r['stock_minimo'])}), clase {r['abc']}")
        if pd.notna(r["dias_inventario"]) and r["dias_inventario"] > 120 and r["stock"] > 0:
            rec["liquidar"].append(f"{r['nombre']}: {int(r['dias_inventario'])} días de inventario al ritmo actual")
        elif r["stock"] > 0 and r["unidades"] == 0:
            rec["liquidar"].append(f"{r['nombre']}: {int(r['stock'])} unidades sin ventas en el período")
        if pd.notna(r["margen_pct"]) and r["margen_pct"] < margen_objetivo - 10:
            rec["revisar_precio"].append(f"{r['nombre']}: margen {r['margen_pct']:.0f}% (objetivo {margen_objetivo:.0f}%)")
    if not por_vencer.empty:
        for _, r in por_vencer.iterrows():
            rec["liquidar"].append(f"{r['nombre']} (lote {r['lote']}): {int(r['disponible'])} u. vencen en {int(r['dias'])} días")
    return rec


def informe_pdf(titulo: str, periodo: str, k: dict, resumen: pd.DataFrame, rec: dict,
                por_canal: pd.DataFrame) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    vino = colors.HexColor("#7A3E55")
    rosa = colors.HexColor("#FBF1EF")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=vino, alignment=0, fontSize=20)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=vino, fontSize=13, spaceBefore=10)
    b = ParagraphStyle("b", parent=ss["Normal"], fontSize=10, leading=14)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=titulo)
    s = [Paragraph(titulo, h1), Paragraph(f"Período: {periodo}", b), Spacer(1, 8)]

    def tabla(filas, anchos):
        t = Table(filas, colWidths=anchos)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), rosa), ("FONTSIZE", (0, 0), (-1, -1), 9),
                               ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#EADFDD")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    eq = clp(k["equilibrio_venta_neta"]) if k["equilibrio_venta_neta"] else "Sin margen positivo"
    s += [Paragraph("Resumen", h2), tabla([
        ["Venta neta", "Margen bruto", "Margen %", "Unidades"],
        [clp(k["venta_neta"]), clp(k["margen"]), f"{k['margen_pct']:.1f}%", str(k["unidades"])],
        ["Stock valorizado", "Venta neta de equilibrio", "Utilidad estimada", ""],
        [clp(k["valor_stock"]), eq, clp(k["utilidad_estimada"]), ""],
    ], [4.2 * cm] * 4)]

    s += [Paragraph("Recomendaciones", h2)]
    for nombre, clave in [("Reponer", "reponer"), ("Liquidar o promocionar", "liquidar"),
                          ("Revisar precio", "revisar_precio")]:
        items = rec[clave] or ["Nada por ahora."]
        s.append(Paragraph(f"<b>{nombre}</b>", b))
        for i in items[:12]:
            s.append(Paragraph("• " + i, b))
        s.append(Spacer(1, 4))

    top = resumen.sort_values("margen", ascending=False).head(15)
    filas = [["Producto", "Clase", "Unid.", "Venta neta", "Margen", "Margen %", "Stock"]]
    for _, r in top.iterrows():
        filas.append([Paragraph(str(r["nombre"]), b), r["abc"], int(r["unidades"]), clp(r["venta_neta"]),
                      clp(r["margen"]), "-" if pd.isna(r["margen_pct"]) else f"{r['margen_pct']:.0f}%",
                      int(r["stock"])])
    s += [Paragraph("Productos (por margen)", h2),
          tabla(filas, [5.6 * cm, 1.2 * cm, 1.2 * cm, 2.6 * cm, 2.4 * cm, 1.6 * cm, 1.4 * cm])]

    if not por_canal.empty:
        filas = [["Canal", "Venta neta", "Margen", "Margen %"]]
        for _, r in por_canal.iterrows():
            filas.append([r["canal"], clp(r["venta_neta"]), clp(r["margen"]), f"{r['margen_pct']:.0f}%"])
        s += [Paragraph("Ventas por canal", h2), tabla(filas, [5 * cm, 4 * cm, 4 * cm, 3 * cm])]

    s += [Spacer(1, 10), Paragraph("Montos en CLP. Venta neta y margen sin IVA. Generado por Kairos.", b)]
    doc.build(s)
    return buf.getvalue()


def rango_periodo(opcion: str):
    hoy = date.today()
    if opcion == "Últimos 30 días":
        return hoy - timedelta(days=29), hoy
    if opcion == "Este mes":
        return hoy.replace(day=1), hoy
    if opcion == "Mes anterior":
        fin = hoy.replace(day=1) - timedelta(days=1)
        return fin.replace(day=1), fin
    if opcion == "Últimos 90 días":
        return hoy - timedelta(days=89), hoy
    return None, None  # Todo


# ---------- Versión 2 ----------

def pedido_sugerido(ventas_df: pd.DataFrame, productos_df: pd.DataFrame, stock_df: pd.DataFrame,
                    lead_time: float, cobertura: float, dias_historia: int = 60) -> pd.DataFrame:
    """Cuánto pedir de cada producto para no quedarte sin stock.

    Necesidad = venta diaria × (días hasta que llega el pedido + días que debe durar) − stock actual,
    redondeado hacia arriba a cajas completas.
    """
    import math
    hasta = date.today()
    desde = hasta - timedelta(days=dias_historia - 1)
    v = ventas_df
    if not v.empty:
        v = v[(v["fecha"].dt.date >= desde) & (v["fecha"].dt.date <= hasta)]
    unidades = v.groupby("producto_id")["cantidad"].sum() if not v.empty else pd.Series(dtype=float)
    base = productos_df[["id", "sku", "nombre", "marca", "costo_fob_usd", "unidades_caja"]].copy()
    base["unidades_caja"] = base["unidades_caja"].fillna(1).clip(lower=1).astype(int)
    base["vendidas"] = base["id"].map(unidades).fillna(0)
    stock = stock_df.set_index("producto_id")["stock"] if not stock_df.empty else pd.Series(dtype=float)
    base["stock"] = base["id"].map(stock).fillna(0)
    base["venta_diaria"] = base["vendidas"] / dias_historia
    base["dias_cubiertos"] = (base["stock"] / base["venta_diaria"].where(base["venta_diaria"] > 0)).round()
    necesidad = base["venta_diaria"] * (lead_time + cobertura) - base["stock"]
    base["sugerido"] = [
        int(math.ceil(n / c) * c) if n > 0 else 0 for n, c in zip(necesidad, base["unidades_caja"])]
    base["costo_fob_usd_total"] = base["sugerido"] * base["costo_fob_usd"].fillna(0)
    base["urgente"] = base["dias_cubiertos"] < lead_time
    return base.sort_values(["urgente", "sugerido"], ascending=[False, False])


def mes_a_mes(ventas_df: pd.DataFrame, por: str = "marca", meses: int = 6) -> pd.DataFrame:
    """Venta neta y margen por mes y por marca o categoría (formato largo)."""
    if ventas_df.empty:
        return pd.DataFrame(columns=["mes", por, "venta_neta", "margen"])
    v = ventas_df.copy()
    v[por] = v[por].fillna("(sin dato)")
    v["mes"] = v["fecha"].dt.to_period("M").dt.to_timestamp()
    inicio = (pd.Timestamp(date.today()).to_period("M") - (meses - 1)).to_timestamp()
    v = v[v["mes"] >= inicio]
    return v.groupby(["mes", por]).agg(venta_neta=("venta_neta", "sum"), margen=("margen", "sum")).reset_index()


def promos_liquidacion(por_vencer: pd.DataFrame) -> pd.DataFrame:
    """Descuento sugerido para liquidar según días al vencimiento."""
    if por_vencer.empty:
        return por_vencer
    d = por_vencer.copy()
    d["descuento_sugerido"] = d["dias"].apply(lambda x: 50 if x <= 30 else 30 if x <= 60 else 15)
    d["idea"] = d["dias"].apply(lambda x: "2×1 o regalo con compra" if x <= 30
                                else "Pack con un producto que rote bien" if x <= 60 else "Descuento en historias de Instagram")
    return d


def exportar_excel(hojas: dict) -> bytes:
    """hojas: {nombre: DataFrame}. Devuelve un .xlsx con una hoja por tabla y columnas ajustadas."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nombre, d in hojas.items():
            d = d.copy()
            for c in d.columns:
                if pd.api.types.is_datetime64_any_dtype(d[c]):
                    d[c] = d[c].dt.date
            d.to_excel(w, sheet_name=nombre[:31], index=False)
            hoja = w.sheets[nombre[:31]]
            for i, c in enumerate(d.columns, start=1):
                largo = max([len(str(c))] + [len(str(x)) for x in d[c].head(200)])
                hoja.column_dimensions[hoja.cell(1, i).column_letter].width = min(max(10, largo + 2), 45)
            hoja.freeze_panes = "A2"
    return buf.getvalue()

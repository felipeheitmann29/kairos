"""Carga datos ficticios para probar la app (20 productos, 2 lotes y 3 meses de ventas).

Uso:  python datos_demo.py
No lo ejecutes sobre la base real una vez que empieces a operar.
"""
import random
from datetime import date, timedelta

from configuracion import cargar_url

cargar_url()

from sqlalchemy import insert, select  # noqa: E402

from costeo import precio_sugerido  # noqa: E402
from db import CANALES, crear_motor, productos, proveedores, usuarios  # noqa: E402
from servicios import guardar_lote, registrar_venta  # noqa: E402

PRODUCTOS = [
    ("KB-LM-150", "Limpiador en gel de té verde", "Limpiador", 150, 5.2),
    ("KB-AC-200", "Aceite limpiador de soya", "Limpiador", 200, 7.8),
    ("KB-TO-150", "Tónico de centella", "Tónico", 150, 6.0),
    ("KB-TO-200", "Tónico exfoliante de arroz", "Tónico", 200, 6.8),
    ("KB-ES-100", "Esencia de mucina de caracol", "Esencia", 100, 8.5),
    ("KB-SR-030", "Sérum de arroz y niacinamida", "Sérum", 30, 6.5),
    ("KB-SR-031", "Sérum de vitamina C", "Sérum", 30, 7.9),
    ("KB-SR-032", "Sérum de propóleo", "Sérum", 30, 8.2),
    ("KB-SR-033", "Ampolla de ácido hialurónico", "Sérum", 50, 7.1),
    ("KB-CR-050", "Crema hidratante de ceramidas", "Crema", 50, 9.0),
    ("KB-CR-051", "Crema calmante de centella", "Crema", 50, 8.4),
    ("KB-CR-052", "Gel crema de aloe", "Crema", 100, 5.9),
    ("KB-PS-050", "Protector solar de arroz SPF50", "Protector solar", 50, 7.4),
    ("KB-PS-051", "Protector solar acuoso SPF50", "Protector solar", 50, 6.9),
    ("KB-MS-001", "Mascarilla de tela de té verde (10 u.)", "Mascarilla", 10, 4.5),
    ("KB-MS-002", "Mascarilla nocturna de arroz", "Mascarilla", 70, 8.8),
    ("KB-MS-003", "Mascarilla de arcilla", "Mascarilla", 100, 6.2),
    ("KB-OJ-030", "Contorno de ojos de péptidos", "Contorno de ojos", 30, 9.5),
    ("KB-EX-120", "Exfoliante suave de arroz", "Exfoliante", 120, 5.5),
    ("KB-PT-080", "Parches para granos (96 u.)", "Otro", 96, 2.8),
]


def main():
    random.seed(7)
    m = crear_motor()
    with m.begin() as cx:
        if cx.execute(select(productos.c.id).limit(1)).first():
            print("Ya hay productos: no se cargan datos demo.")
            return
        prov_id = cx.execute(insert(proveedores).values(nombre="Proveedor Seúl (demo)", contacto="Ji-woo",
                                                        email="ventas@ejemplo.kr")).inserted_primary_key[0]
        for sku, nombre, cat, ml, fob in PRODUCTOS:
            cx.execute(insert(productos).values(sku=sku, nombre=nombre, marca="Demo", categoria=cat, ml=ml,
                                                proveedor_id=prov_id, costo_fob_usd=fob, stock_minimo=12,
                                                tipo_piel="Todo tipo"))
        ids = [r.id for r in cx.execute(select(productos.c.id).order_by(productos.c.id))]
        uid = cx.execute(select(usuarios.c.id).limit(1)).scalar()

    hoy = date.today()
    for n, (dias_atras, tc) in enumerate([(100, 935.0), (40, 955.0)], start=1):
        items = [{"producto_id": pid, "cantidad": random.choice([24, 36, 48, 60]),
                  "fob_unit_usd": PRODUCTOS[i][4],
                  "vencimiento": hoy + timedelta(days=random.choice([60, 200, 400, 540]))}
                 for i, pid in enumerate(ids)]
        _, res, _ = guardar_lote(m, dict(codigo=f"DEMO-{n}", fecha=hoy - timedelta(days=dias_atras), proveedor_id=prov_id,
                                         tipo_cambio=tc, flete_clp=420000, seguro_clp=60000, arancel_pct=0,
                                         agente_clp=180000, otros_clp=90000, iva_pct=19, notas="Datos de prueba"), items)
    with m.begin() as cx:
        for r in res:
            cx.execute(productos.update().where(productos.c.id == r.producto_id)
                       .values(precio_venta=precio_sugerido(r.costo_unit_clp, 55)))
        precios = {r.id: r.precio_venta for r in cx.execute(select(productos.c.id, productos.c.precio_venta))}

    populares = ids[:14]
    total = 0
    for d in range(90, -1, -1):
        for _ in range(random.randint(1, 6)):
            pid = random.choice(populares if random.random() < 0.85 else ids)
            try:
                registrar_venta(m, hoy - timedelta(days=d), random.choice(CANALES[:4]), uid, pid,
                                random.choice([1, 1, 1, 2, 3]), precios[pid], random.choice([0, 0, 0, 10]))
                total += 1
            except ValueError:
                pass
    print(f"Listo: {len(ids)} productos, 2 lotes y {total} ventas de prueba.")


if __name__ == "__main__":
    main()

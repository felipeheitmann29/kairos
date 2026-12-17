# Kairos

App de gestión para la importadora de skin care coreano: productos, lotes de importación con costeo, ventas por canal, stock con vencimientos e informes para decidir.

Hecha con Python, Streamlit y Supabase (PostgreSQL). Optimizada para celular.

## Funciones

- Inicio de sesión con roles: **admin** (todo), **socio** (todo menos usuarios) y **vendedor** (ventas y productos, sin costos ni márgenes).
- Productos con foto, categoría, tipo de piel, SKU y código de barras. Importación desde CSV.
- Lotes de importación: costo puesto en Chile por unidad (FOB + flete + seguro + arancel + agente + otros, prorrateado por valor FOB). El IVA de importación se muestra aparte como crédito fiscal.
- Precio sugerido según margen objetivo, redondeado a $X.990.
- Ventas por canal; el stock se descuenta del lote que vence primero.
- Alertas de stock bajo y vencimientos.
- Informes: margen por producto y canal, ABC, días de inventario, punto de equilibrio, recomendaciones e informe PDF.

### Versión 2

- Ventas con varios productos (carrito), clientes y packs; anulación de ventas con devolución de stock al lote exacto.
- Edición y anulación de lotes.
- Edición y eliminación de usuarios desde Ajustes.
- Clientes con historial, recompra y acceso directo a WhatsApp.
- Escáner de código de barras (EAN/UPC) con la cámara del celular.
- Exportación a Excel para el contador.
- Pedido sugerido al proveedor, redondeado a cajas.
- Comparación mes a mes por marca o categoría.
- Packs y promociones de liquidación.
- Catálogo público en `/?catalogo=1` con botón de pedido por WhatsApp.
- Avisos diarios por correo (GitHub Actions) y alertas para compartir por WhatsApp.

Ver `ACTUALIZAR.md` para instalar la versión 2 sobre la versión 1.

## Uso rápido (en tu computador)

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .streamlit/secrets.toml.ejemplo .streamlit/secrets.toml   # y pega tu DATABASE_URL
python crear_usuarios.py           # crea los usuarios de usuarios.csv
streamlit run app.py
```

Sin `secrets.toml` la app usa un archivo local `kairos.db` (SQLite), útil para probar.
Para cargar datos ficticios: `python datos_demo.py`. Pruebas: `pytest`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `app.py` | Inicio de sesión y navegación |
| `paginas/` | Pantallas: inicio, ventas, productos, lotes, informes, ajustes |
| `costeo.py` | Cálculos de costeo y precios |
| `servicios.py` | Usuarios, lotes, ventas y stock |
| `informes.py` | Análisis y PDF |
| `db.py` | Tablas y conexión |
| `crear_usuarios.py` | Crea usuarios iniciales desde `usuarios.csv` |
| `datos_demo.py` | Datos de prueba |
| `codigos.py` | Lectura de códigos de barras |
| `avisos.py` | Resumen diario de alertas por correo |
| `.github/workflows/avisos.yml` | Programa el envío diario de avisos |

"""Envía por correo un resumen diario de alertas: stock bajo, lotes por vencer y ventas de ayer.

Uso manual:  python avisos.py            (envía el correo)
             python avisos.py --probar   (solo muestra el mensaje, no envía)

Variables necesarias (en GitHub > Settings > Secrets and variables > Actions, o en el entorno):
  DATABASE_URL   la misma de secrets.toml
  SMTP_USUARIO   tu correo de Gmail que envía
  SMTP_CLAVE     contraseña de aplicación de Gmail (16 letras, no tu contraseña normal)
  AVISOS_PARA    correos que reciben, separados por coma
Opcionales: SMTP_SERVIDOR (smtp.gmail.com), SMTP_PUERTO (465)
"""
import os
import smtplib
import sys
from datetime import date, timedelta
from email.message import EmailMessage

from configuracion import cargar_url

cargar_url()

from costeo import clp  # noqa: E402
from db import crear_motor, leer_config  # noqa: E402
from servicios import lista_productos, lotes_por_vencer, stock_por_producto, ventas_detalle  # noqa: E402


def armar_resumen(motor) -> tuple[str, str, int]:
    cfg = leer_config(motor)
    p = lista_productos(motor)
    s = stock_por_producto(motor)
    alertas = 0
    lineas = []
    if not p.empty:
        st_df = p.merge(s, left_on="id", right_on="producto_id", how="left").fillna({"stock": 0})
        bajos = st_df[st_df["stock"] < st_df["stock_minimo"]]
        if not bajos.empty:
            alertas += len(bajos)
            lineas.append(f"STOCK BAJO ({len(bajos)})")
            lineas += [f"  • {r['nombre']}: quedan {int(r['stock'])} (mínimo {int(r['stock_minimo'])})"
                       for _, r in bajos.iterrows()]
            lineas.append("")
    pv = lotes_por_vencer(motor, int(cfg["dias_alerta_vencimiento"]))
    if not pv.empty:
        alertas += len(pv)
        lineas.append(f"POR VENCER ({len(pv)})")
        lineas += [f"  • {r['nombre']} (lote {r['lote']}): {int(r['disponible'])} u. en {int(r['dias'])} días"
                   for _, r in pv.iterrows()]
        lineas.append("")
    ayer = date.today() - timedelta(days=1)
    v = ventas_detalle(motor, ayer, ayer, cfg["iva_pct"])
    if v.empty:
        lineas.append(f"Ventas de ayer ({ayer:%d/%m}): sin ventas.")
    else:
        lineas.append(f"Ventas de ayer ({ayer:%d/%m}): {clp(v['total_con_iva'].sum())} con IVA · "
                      f"{int(v['cantidad'].sum())} unidades · margen {clp(v['margen'].sum())}")
    if alertas == 0:
        lineas.insert(0, "Todo en orden: sin stock bajo ni productos por vencer.\n")
    asunto = f"{cfg['nombre_tienda']}: {alertas} alertas" if alertas else f"{cfg['nombre_tienda']}: todo en orden"
    return asunto, "\n".join(lineas), alertas


def enviar(asunto: str, cuerpo: str):
    usuario, clave = os.environ["SMTP_USUARIO"], os.environ["SMTP_CLAVE"]
    para = [x.strip() for x in os.environ["AVISOS_PARA"].split(",") if x.strip()]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = asunto, usuario, ", ".join(para)
    msg.set_content(cuerpo + "\n\n— Kairos")
    with smtplib.SMTP_SSL(os.environ.get("SMTP_SERVIDOR", "smtp.gmail.com"), int(os.environ.get("SMTP_PUERTO", 465))) as s:
        s.login(usuario, clave)
        s.send_message(msg)


if __name__ == "__main__":
    asunto, cuerpo, _ = armar_resumen(crear_motor())
    print(asunto, "\n", cuerpo, sep="")
    if "--probar" not in sys.argv:
        enviar(asunto, cuerpo)
        print("\nCorreo enviado.")

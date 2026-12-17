"""Crea los usuarios iniciales desde usuarios.csv con contraseñas temporales.

Uso:  python crear_usuarios.py
Las contraseñas se muestran en pantalla y se guardan en contrasenas_iniciales.txt
(ese archivo NO se sube a GitHub). Cada persona deberá cambiarla al entrar.
"""
import csv
from pathlib import Path

from configuracion import cargar_url

cargar_url()

from sqlalchemy import select  # noqa: E402

from db import ROLES, crear_motor, url_bd, usuarios  # noqa: E402
from servicios import crear_usuario  # noqa: E402


def main():
    motor = crear_motor()
    print("Base de datos:", "Supabase/PostgreSQL" if url_bd().startswith("postgresql") else url_bd())
    with motor.connect() as cx:
        existentes = {r.usuario for r in cx.execute(select(usuarios.c.usuario))}
    lineas = []
    with open(Path(__file__).parent / "usuarios.csv", encoding="utf-8-sig") as f:
        for fila in csv.DictReader(f):
            u, n, rol = fila["usuario"].strip().lower(), fila["nombre"].strip(), fila["rol"].strip().lower()
            if rol not in ROLES:
                print(f"  ✗ {u}: rol '{rol}' no válido (usa admin, socio o vendedor)")
                continue
            if u in existentes:
                print(f"  · {u}: ya existe, se omite")
                continue
            clave = crear_usuario(motor, u, n, rol)
            lineas.append(f"{u}\t{rol}\t{clave}")
            print(f"  ✓ {u} ({rol}) contraseña temporal: {clave}")
    if lineas:
        Path("contrasenas_iniciales.txt").write_text("usuario\trol\tcontraseña temporal\n" + "\n".join(lineas) + "\n")
        print("\nGuardadas en contrasenas_iniciales.txt. Entrégalas por un medio privado y luego borra el archivo.")


if __name__ == "__main__":
    main()

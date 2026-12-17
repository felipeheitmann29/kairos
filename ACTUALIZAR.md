# Actualizar Kairos a la versión 2

La actualización **no borra datos**: al iniciar, Kairos agrega solas las tablas y columnas nuevas en Supabase.

## 1. Copiar los archivos nuevos (PowerShell)

```powershell
cd "C:\Users\esste\OneDrive\Documentos\kairos\kairos"
Expand-Archive "$HOME\Downloads\kairos_v2.zip" -DestinationPath . -Force
```

No reemplaza `secrets.toml` ni `usuarios.csv`.

## 2. Instalar lo nuevo y probar

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## 3. Publicar

```powershell
git add .
git commit -m "Kairos version 2"
git push
```

Streamlit Cloud se actualiza solo en unos minutos.

## 4. Avisos diarios por correo (opcional)

1. En tu cuenta de Google activa la verificación en dos pasos y crea una **contraseña de aplicación** (myaccount.google.com > Seguridad > Contraseñas de aplicaciones).
2. En GitHub: repositorio `kairos` > **Settings** > **Secrets and variables** > **Actions** > **New repository secret**. Crea:
   - `DATABASE_URL`: la misma línea de secrets.toml, sin `DATABASE_URL =` ni comillas
   - `SMTP_USUARIO`: tu Gmail
   - `SMTP_CLAVE`: la contraseña de aplicación (16 letras)
   - `AVISOS_PARA`: correos que reciben, separados por coma
3. Prueba: pestaña **Actions** > **Avisos diarios Kairos** > **Run workflow**.

Se envía todos los días a las 08:30 aprox. GitHub pausa las tareas programadas de un repositorio sin cambios en 60 días; si pasa, reactívala en Actions.

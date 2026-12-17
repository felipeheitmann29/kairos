"""Lectura de códigos de barras desde una foto (EAN-13, UPC, Code128, etc.)."""
import numpy as np


def leer_codigos(imagen_bytes: bytes) -> list[str]:
    """Devuelve los códigos encontrados en la imagen (puede ser una lista vacía)."""
    try:
        import cv2
    except ImportError:
        return []
    arr = np.frombuffer(imagen_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return []
    detector = cv2.barcode.BarcodeDetector()
    encontrados = []
    # Probar tamaño original, una versión reducida y en gris (fotos de celular son grandes)
    alto, ancho = img.shape[:2]
    variantes = [img]
    if max(alto, ancho) > 1600:
        f = 1600 / max(alto, ancho)
        variantes.append(cv2.resize(img, (int(ancho * f), int(alto * f))))
    variantes.append(cv2.resize(img, (max(ancho // 2, 1), max(alto // 2, 1))))
    variantes.append(cv2.copyMakeBorder(img, 200, 200, 200, 200, cv2.BORDER_CONSTANT, value=(200, 195, 190)))
    variantes.append(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    for v in variantes:
        try:
            resultado = detector.detectAndDecode(v)
        except cv2.error:
            continue
        datos = resultado[0] if isinstance(resultado, tuple) else resultado
        if isinstance(datos, (list, tuple)):
            encontrados += [d for d in datos if d]
        elif datos:
            encontrados.append(datos)
        if encontrados:
            break
    return list(dict.fromkeys(encontrados))

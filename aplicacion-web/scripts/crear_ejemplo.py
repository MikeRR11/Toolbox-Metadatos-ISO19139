"""Crea datos sintéticos de ejemplo en ejemplo/ para probar la aplicación:
un GeoTIFF RGB pequeño en EPSG:9377 (con vistas reducidas) y un polígono límite.

Uso:  python scripts/crear_ejemplo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tests"))
from conftest import crear_geotiff, crear_limite  # noqa: E402

if __name__ == "__main__":
    carpeta = RAIZ / "ejemplo"
    (carpeta / "salida").mkdir(parents=True, exist_ok=True)
    print(crear_geotiff(carpeta / "orto_ejemplo.tif", vistas=True))
    print(crear_limite(carpeta / "limite_ejemplo.geojson"))
    print(carpeta / "salida")

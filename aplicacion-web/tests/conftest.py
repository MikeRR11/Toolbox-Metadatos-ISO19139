"""Datos sintéticos: un GeoTIFF pequeño en EPSG:9377 y un polígono límite."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Esquina superior izquierda cerca de Sogamoso (Boyacá) en Origen-Nacional.
X0, Y0, GSD = 5_006_000.0, 2_193_000.0, 0.10
ANCHO, ALTO = 400, 300


def crear_geotiff(ruta: Path, vistas: bool = False, bandas: int = 3, compresion: str | None = None,
                  ancho: int = ANCHO, alto: int = ALTO, tipo: str = "uint8") -> Path:
    rng = np.random.default_rng(42)
    perfil = dict(driver="GTiff", width=ancho, height=alto, count=bandas, dtype=tipo, crs="EPSG:9377",
                  transform=from_origin(X0, Y0, GSD, GSD), tiled=True, blockxsize=256, blockysize=256)
    if compresion:
        perfil["compress"] = compresion
    if bandas == 3 and tipo == "uint8":
        perfil["photometric"] = "RGB"
    with rasterio.open(ruta, "w", **perfil) as ds:
        maximo = 255 if tipo == "uint8" else 4000
        ds.write(rng.integers(0, maximo, size=(bandas, alto, ancho)).astype(tipo))
        if vistas:
            ds.build_overviews([2, 4], Resampling.average)
    return ruta


def crear_limite(ruta: Path, margen: float = 2.0, desplazamiento: float = 0.0) -> Path:
    x1, y1 = X0 + margen + desplazamiento, Y0 - margen
    x2, y2 = X0 + ANCHO * GSD - margen + desplazamiento, Y0 - ALTO * GSD + margen
    geojson = {
        "type": "FeatureCollection",
        "name": "limite",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::9377"}},
        "features": [{"type": "Feature", "properties": {"id": 1}, "geometry": {
            "type": "Polygon", "coordinates": [[[x1, y1], [x2, y1], [x2, y2], [x1, y2], [x1, y1]]]}}],
    }
    ruta.write_text(json.dumps(geojson), encoding="utf-8")
    return ruta


@pytest.fixture()
def raster(tmp_path) -> Path:
    return crear_geotiff(tmp_path / "orto.tif")


@pytest.fixture()
def limite(tmp_path) -> Path:
    return crear_limite(tmp_path / "limite.geojson")


@pytest.fixture()
def salida(tmp_path) -> Path:
    carpeta = tmp_path / "salida"
    carpeta.mkdir()
    return carpeta


@pytest.fixture()
def datos(raster, limite, salida) -> dict:
    """Solicitud mínima válida (como la enviaría el formulario)."""
    return {
        "raster": str(raster), "limite": str(limite), "carpeta_salida": str(salida),
        "departamento": "15", "municipio": "15759", "centro_poblado": "15759006",
        "fecha_vuelo": "2025-02-25", "sensor": "DJI Zenmuse P1",
        "organizacion": {
            "organizacion": "Geomática de Prueba S.A.S.", "dependencia": "Producción cartográfica",
            "telefono": "+57 (601) 5550000", "direccion": "Calle 1 # 2 - 3", "ciudad": "Bogotá D.C.",
            "departamento": "Cundinamarca", "codigo_postal": "110111", "pais": "CO",
            "email": "contacto@ejemplo.com.co", "horario": "Lunes a viernes de 8:00 a.m. a 5:00 p.m.",
            "instrucciones": "Atención con cita previa.",
        },
    }

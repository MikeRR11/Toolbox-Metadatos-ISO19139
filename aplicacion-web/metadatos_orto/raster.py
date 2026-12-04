"""Lectura de la cabecera de la ortoimagen con rasterio (nunca se leen los píxeles aquí)."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import ColorInterp

from . import sistema

EPSG_ESPERADO = 9377  # MAGNA-SIRGAS 2018 / Origen-Nacional

_BANDAS_POR_COLOR = {
    ColorInterp.red: "Rojo", ColorInterp.green: "Verde", ColorInterp.blue: "Azul",
    ColorInterp.alpha: "Alfa", ColorInterp.gray: "Gris",
}
_BANDAS_POR_POSICION = ["Rojo", "Verde", "Azul", "Infrarrojo"]
_COMPRESION_CON_PERDIDA = {"JPEG", "WEBP", "JXL", "LERC", "JP2000", "JPEG2000", "JPEGXL"}


class ErrorRaster(ValueError):
    pass


@dataclass
class Banda:
    indice: int
    nombre: str
    tipo: str
    bits: int
    minimo: float | None
    maximo: float | None
    origen_rango: str  # "estadísticas" | "tipo de dato"


@dataclass
class InfoRaster:
    ruta: str
    controlador: str
    columnas: int
    filas: int
    res_x: float
    res_y: float
    gsd_cm: float
    epsg: int | None
    crs_nombre: str
    crs_proyectado: bool
    unidad: str
    esquinas: list[tuple[float, float]]  # SI, SD, ID, II en el CRS del ráster (x, y)
    centro: tuple[float, float]
    limites: tuple[float, float, float, float]  # xmin, ymin, xmax, ymax
    punto_en_pixel: str  # MD_PixelOrientationCode
    bandas: list[Banda]
    compresion: str | None
    compresion_con_perdida: bool
    calidad_jpeg: int | None
    vistas_reducidas: list[int]
    megapixeles: float
    tamano_mb: float
    nodata: float | None
    crs_descripcion: str | None = None  # parámetros de la proyección cuando no hay código EPSG
    crs_wkt: str = ""
    advertencias: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return asdict(self)


def _rango(tipo: str, bits: int, etiquetas: dict) -> tuple[float | None, float | None, str]:
    try:
        return float(etiquetas["STATISTICS_MINIMUM"]), float(etiquetas["STATISTICS_MAXIMUM"]), "estadísticas"
    except (KeyError, ValueError):
        pass
    dt = np.dtype(tipo)
    if dt.kind == "u":
        return 0.0, float(2 ** bits - 1), "tipo de dato"
    if dt.kind == "i":
        return float(np.iinfo(dt).min), float(np.iinfo(dt).max), "tipo de dato"
    return None, None, "tipo de dato"


def leer_raster(ruta: str | os.PathLike) -> InfoRaster:
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorRaster(f"No existe el archivo ráster: {ruta}")
    try:
        ds = rasterio.open(ruta)
    except Exception as e:  # rasterio.errors.RasterioIOError y similares
        raise ErrorRaster(f"No se pudo abrir el ráster ({e}).") from e

    with ds:
        adv: list[str] = []
        if ds.crs is None:
            raise ErrorRaster("El ráster no tiene sistema de referencia definido; no se puede generar el metadato.")
        epsg = ds.crs.to_epsg() or sistema.epsg_de(ds.crs.to_wkt())  # reconoce también el WKT de Esri
        if epsg != EPSG_ESPERADO:
            actual = f"es EPSG:{epsg}" if epsg else "no tiene código EPSG (sistema local)"
            adv.append(f"El sistema de referencia {actual}; se esperaba EPSG:{EPSG_ESPERADO} (MAGNA-SIRGAS / "
                       "Origen-Nacional). Si es el sistema propio de un proyecto, elija la ubicación de tipo proyecto.")
        if not ds.crs.is_projected:
            adv.append("El sistema de referencia es geográfico (grados): el GSD no puede expresarse en centímetros.")
        try:
            import pyproj
            crs_nombre = pyproj.CRS.from_user_input(ds.crs.to_wkt()).name
        except Exception:
            crs_nombre = f"EPSG:{epsg}" if epsg else "desconocido"

        t = ds.transform
        if t.is_identity:
            raise ErrorRaster("El ráster no está georreferenciado (no tiene transformación afín).")
        w, h = ds.width, ds.height
        def a_terreno(col: float, fila: float) -> tuple[float, float]:
            return (t.a * col + t.b * fila + t.c, t.d * col + t.e * fila + t.f)

        esquinas = [a_terreno(0, 0), a_terreno(w, 0), a_terreno(w, h), a_terreno(0, h)]
        res_x, res_y = (float(abs(v)) for v in ds.res)
        if abs(res_x - res_y) > 1e-6 * max(res_x, res_y):
            adv.append(f"Los píxeles no son cuadrados ({res_x:g} × {res_y:g}); se usa el ancho como GSD.")
        if not t.is_rectilinear:
            adv.append("El ráster está rotado respecto al norte; las esquinas se calculan con la transformación afín.")
        factor = ds.crs.linear_units_factor[1] if ds.crs.is_projected else 1.0
        gsd_cm = res_x * factor * 100 if ds.crs.is_projected else 0.0

        etiquetas = ds.tags()
        estructura = ds.tags(ns="IMAGE_STRUCTURE")
        bandas = []
        for i in range(1, ds.count + 1):
            tipo = ds.dtypes[i - 1]
            bits = int(ds.tags(i, ns="IMAGE_STRUCTURE").get("NBITS", np.dtype(tipo).itemsize * 8))
            color = ds.colorinterp[i - 1]
            nombre = _BANDAS_POR_COLOR.get(color) or (
                _BANDAS_POR_POSICION[i - 1] if i <= len(_BANDAS_POR_POSICION) else f"Banda {i}")
            mn, mx, origen = _rango(tipo, bits, ds.tags(i))
            bandas.append(Banda(i, nombre, tipo, bits, mn, mx, origen))

        compresion = ds.compression.value if ds.compression else None
        con_perdida = bool(compresion) and compresion.upper() in _COMPRESION_CON_PERDIDA
        calidad = estructura.get("JPEG_QUALITY")
        vistas = ds.overviews(1) if ds.count else []
        xs, ys = [p[0] for p in esquinas], [p[1] for p in esquinas]
        return InfoRaster(
            ruta=str(ruta), controlador=ds.driver, columnas=w, filas=h,
            res_x=res_x, res_y=res_y, gsd_cm=round(gsd_cm, 3),
            epsg=epsg, crs_nombre=crs_nombre, crs_proyectado=bool(ds.crs.is_projected),
            unidad=(ds.crs.linear_units or "metre") if ds.crs.is_projected else "degree",
            esquinas=[(float(x), float(y)) for x, y in esquinas],
            centro=tuple(float(v) for v in a_terreno(w / 2, h / 2)),
            limites=(min(xs), min(ys), max(xs), max(ys)),
            punto_en_pixel="center" if etiquetas.get("AREA_OR_POINT", "Area").lower() == "point" else "upperLeft",
            bandas=bandas, compresion=compresion, compresion_con_perdida=con_perdida,
            calidad_jpeg=int(calidad) if calidad and str(calidad).isdigit() else None,
            vistas_reducidas=list(vistas), megapixeles=round(w * h / 1e6, 2),
            tamano_mb=round(ruta.stat().st_size / 1024 / 1024, 2),
            nodata=float(ds.nodata) if ds.nodata is not None else None,
            crs_descripcion=None if epsg else sistema.describir(ds.crs.to_wkt()), crs_wkt=ds.crs.to_wkt(),
            advertencias=adv,
        )

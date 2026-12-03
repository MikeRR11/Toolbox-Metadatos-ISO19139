"""Miniatura PNG de la ortoimagen.

Se lee siempre a resolución reducida. Si el TIFF tiene vistas reducidas (overviews), GDAL
las usa y la lectura es inmediata; si no las tiene, GDAL debe recorrer toda la imagen, lo
que en ortoimágenes de varios GB puede tardar minutos: en ese caso no se genera sin que
el usuario lo confirme.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import ColorInterp, Resampling

LADO_MAXIMO = 1024
MEGAPIXELES_SIN_AVISO = 150  # sin overviews, por encima de esto se pide confirmación


class MiniaturaRequiereConfirmacion(Exception):
    pass


def puede_tardar(megapixeles: float, vistas_reducidas: list[int]) -> bool:
    return not vistas_reducidas and megapixeles > MEGAPIXELES_SIN_AVISO


def generar_miniatura(ruta_raster: str | Path, destino: str | Path, forzar: bool = False) -> Path:
    destino = Path(destino)
    with rasterio.open(ruta_raster) as ds:
        if puede_tardar(ds.width * ds.height / 1e6, ds.overviews(1)) and not forzar:
            raise MiniaturaRequiereConfirmacion(
                f"La imagen tiene {ds.width * ds.height / 1e6:,.0f} megapíxeles y no tiene vistas reducidas (overviews): "
                "generar la miniatura obliga a leerla completa y puede tardar varios minutos.")
        escala = min(1.0, LADO_MAXIMO / max(ds.width, ds.height))
        alto, ancho = max(1, round(ds.height * escala)), max(1, round(ds.width * escala))
        colores = list(ds.colorinterp)
        indices_color = [i + 1 for i, c in enumerate(colores) if c != ColorInterp.alpha]
        indices = indices_color[:3] if len(indices_color) >= 3 else indices_color[:1]
        datos = ds.read(indices, out_shape=(len(indices), alto, ancho), resampling=Resampling.average)
        mascara = ds.dataset_mask(out_shape=(alto, ancho))

    if datos.dtype != np.uint8:  # realce lineal 2–98 % para imágenes de 16 bits o flotantes
        validos = datos[:, mascara > 0] if (mascara > 0).any() else datos.reshape(datos.shape[0], -1)
        bajo, alto_p = np.percentile(validos, (2, 98))
        datos = np.clip((datos.astype("float32") - bajo) / max(alto_p - bajo, 1e-9) * 255, 0, 255).astype(np.uint8)

    if datos.shape[0] == 1:
        imagen = Image.fromarray(datos[0], "L").convert("RGBA")
    else:
        imagen = Image.fromarray(np.moveaxis(datos, 0, -1), "RGB").convert("RGBA")
    imagen.putalpha(Image.fromarray(mascara.astype(np.uint8), "L"))
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino, "PNG", optimize=True)
    return destino

"""Lectura del polígono límite del proyecto: área en hectáreas y rectángulo en WGS 84."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pyogrio
import pyproj
import shapely

from . import sistema

EPSG_AREA = 9377  # el área se mide en MAGNA-SIRGAS / Origen-Nacional (metros)
MAX_ENTIDADES = 100_000


def transformar(funcion, geom):
    """Aplica una transformación de pyproj (x, y -> x, y) a una geometría."""
    return shapely.transform(geom, funcion, interleaved=False)


class ErrorLimite(ValueError):
    pass


@dataclass
class InfoLimite:
    ruta: str
    capa: str
    entidades: int
    epsg: int | None
    area_ha: float
    area_geodesica_ha: float
    oeste: float
    este: float
    sur: float
    norte: float
    limites_nativos: tuple[float, float, float, float]
    area_nativa_ha: float | None = None  # área plana en el sistema propio de la capa, si es proyectado en metros
    advertencias: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return asdict(self)


def listar_capas(ruta: str | os.PathLike) -> list[str]:
    try:
        # Las .gdb listan también tablas sin geometría (p. ej. las internas de topología): no sirven de límite.
        return [str(nombre) for nombre, tipo in pyogrio.list_layers(str(ruta)) if tipo]
    except Exception as e:
        raise ErrorLimite(f"No se pudo abrir el archivo de límite ({e}).") from e


def leer_limite(ruta: str | os.PathLike, capa: str = "") -> InfoLimite:
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorLimite(f"No existe el archivo de límite: {ruta}")
    capas = listar_capas(ruta)
    if not capas:
        raise ErrorLimite("El archivo de límite no contiene capas.")
    if capa and capa not in capas:
        raise ErrorLimite(f"La capa {capa!r} no existe. Capas disponibles: {', '.join(capas)}")
    adv: list[str] = []
    if not capa:
        capa = capas[0]
        if len(capas) > 1:
            adv.append(f"El archivo tiene {len(capas)} capas; se usó la primera ({capa}).")

    try:
        meta, _fids, wkb, _campos = pyogrio.raw.read(str(ruta), layer=capa, columns=[], max_features=MAX_ENTIDADES)
    except Exception as e:
        raise ErrorLimite(f"No se pudo leer la capa de límite ({e}).") from e

    geoms = [g for g in shapely.from_wkb(wkb) if g is not None and not g.is_empty]
    poligonos = [g for g in geoms if g.geom_type in ("Polygon", "MultiPolygon")]
    if not poligonos:
        raise ErrorLimite("La capa de límite no contiene polígonos.")
    if len(poligonos) < len(geoms):
        adv.append("Se ignoraron las geometrías que no son polígonos.")
    if not meta.get("crs"):
        raise ErrorLimite("La capa de límite no tiene sistema de referencia definido.")
    crs = pyproj.CRS.from_user_input(meta["crs"])
    epsg = sistema.epsg_de(crs)  # reconoce también el WKT de Esri de Origen-Nacional (shapefiles, .gdb)

    geom = shapely.force_2d(shapely.union_all([shapely.make_valid(g) for g in poligonos]))
    if len(poligonos) > 1:
        adv.append(f"El límite tiene {len(poligonos)} polígonos; se usó la unión de todos.")

    # Área plana en Origen-Nacional (igual que SHAPE@AREA del toolbox cuando la capa está en EPSG:9377).
    crs_area = pyproj.CRS.from_epsg(EPSG_AREA)
    if epsg == EPSG_AREA or crs.equals(crs_area):
        geom_area = geom
    else:
        a_9377 = pyproj.Transformer.from_crs(crs, crs_area, always_xy=True).transform
        geom_area = transformar(a_9377, geom)
        adv.append(f"El límite no está en EPSG:{EPSG_AREA}; se reproyectó para calcular el área.")

    area_nativa = None
    if crs.is_projected and crs.axis_info and crs.axis_info[0].unit_conversion_factor:
        area_nativa = geom.area * crs.axis_info[0].unit_conversion_factor ** 2 / 10_000

    # Rectángulo geográfico: se densifica para que la reproyección no recorte curvas.
    paso = max(geom.length / 2000, 1e-9)
    a_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    geom_wgs84 = transformar(a_wgs84, shapely.segmentize(geom, paso))
    oeste, sur, este, norte = geom_wgs84.bounds
    area_geod = abs(pyproj.Geod(ellps="GRS80").geometry_area_perimeter(geom_wgs84)[0])

    return InfoLimite(
        ruta=str(ruta), capa=capa, entidades=len(poligonos), epsg=epsg,
        area_ha=geom_area.area / 10_000, area_geodesica_ha=area_geod / 10_000,
        oeste=oeste, este=este, sur=sur, norte=norte,
        limites_nativos=tuple(geom.bounds), area_nativa_ha=area_nativa, advertencias=adv,
    )


def solapa_con_raster(limite: InfoLimite, epsg_raster: int | None, limites_raster: tuple[float, float, float, float]) -> bool | None:
    """True/False si el límite toca la extensión del ráster; None si no se puede comparar."""
    if not epsg_raster:
        return None
    try:
        t = pyproj.Transformer.from_crs(f"EPSG:{epsg_raster}", "EPSG:4326", always_xy=True)
        xmin, ymin, xmax, ymax = limites_raster
        caja = transformar(t.transform, shapely.segmentize(shapely.box(xmin, ymin, xmax, ymax), max((xmax - xmin) / 20, 1e-9)))
    except Exception:
        return None
    return bool(caja.intersects(shapely.box(limite.oeste, limite.sur, limite.este, limite.norte)))

"""Descripción en español de un sistema de referencia que no tiene código EPSG (sistema local de un proyecto)."""
from __future__ import annotations

import warnings

import pyproj

_METODOS = {
    "Transverse Mercator": "Transversa de Mercator",
    "Transverse Mercator (South Orientated)": "Transversa de Mercator (orientada al sur)",
    "Lambert Conic Conformal (1SP)": "Cónica Conforme de Lambert",
    "Lambert Conic Conformal (2SP)": "Cónica Conforme de Lambert",
    "Mercator (variant A)": "Mercator",
    "Oblique Stereographic": "Estereográfica oblicua",
}
_PARAMETROS = {
    "Latitude of natural origin": "latitud de origen",
    "Latitude of false origin": "latitud de origen",
    "Longitude of natural origin": "meridiano central",
    "Longitude of false origin": "meridiano central",
    "Scale factor at natural origin": "factor de escala",
    "False easting": "falso este",
    "Easting at false origin": "falso este",
    "False northing": "falso norte",
    "Northing at false origin": "falso norte",
    "Latitude of 1st standard parallel": "primer paralelo estándar",
    "Latitude of 2nd standard parallel": "segundo paralelo estándar",
}
_UNIDADES = {"degree": "°", "metre": " m", "meter": " m", "unity": ""}
_DATUM = {"SIRGAS 2000": "SIRGAS 2000", "D_SIRGAS_2000": "SIRGAS 2000", "MAGNA-SIRGAS": "MAGNA-SIRGAS",
          "Marco Geocentrico Nacional de Referencia": "MAGNA-SIRGAS",
          "Sistema de Referencia Geocentrico para las AmericaS 2000": "SIRGAS 2000",
          "Sistema de Referencia Geocentrico para las Americas 2000": "SIRGAS 2000"}


def _valor(v: float) -> str:
    """Hasta 12 cifras significativas, con coma decimal y sin separador de miles."""
    return f"{v:.12g}".replace(".", ",")


def describir(crs) -> str | None:
    """'proyección Transversa de Mercator sobre SIRGAS 2000 (latitud de origen 4,56°, meridiano central …)'."""
    try:
        crs = crs if isinstance(crs, pyproj.CRS) else pyproj.CRS.from_user_input(crs)
        if not crs.is_projected or crs.coordinate_operation is None:
            return None
        op = crs.coordinate_operation
        metodo = _METODOS.get(op.method_name, op.method_name)
        datum = crs.geodetic_crs.datum.name if crs.geodetic_crs and crs.geodetic_crs.datum else ""
        datum = _DATUM.get(datum, datum.replace("_", " ").removeprefix("D ").strip())
        partes = [f"{_PARAMETROS.get(p.name, p.name.lower())} {_valor(p.value)}{_UNIDADES.get(p.unit_name.lower(), ' ' + p.unit_name)}"
                  for p in op.params]
        return f"proyección {metodo}" + (f" sobre {datum}" if datum else "") + (f" ({', '.join(partes)})" if partes else "")
    except Exception:
        return None


def frase(nombre: str, epsg: int | None, descripcion: str | None) -> str:
    """Cómo se nombra el sistema en el linaje: con su código EPSG o, si es local, por sus parámetros."""
    if epsg:
        return f"{nombre} (EPSG:{epsg})"
    return f"local del proyecto, {descripcion}" if descripcion else nombre


_CLAVES = ("proj", "lat_0", "lon_0", "lat_1", "lat_2", "k", "k_0", "x_0", "y_0", "ellps", "units", "zone", "south")


def _parametros(crs: pyproj.CRS) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # PROJ avisa de que la cadena PROJ pierde información: aquí solo se compara
        d = crs.to_dict()
    return {k: (round(v, 9) if isinstance(v, float) else v) for k, v in d.items() if k in _CLAVES}


def epsg_de(crs) -> int | None:
    """Código EPSG del sistema, o None si es un sistema local.

    El WKT de Esri (shapefiles, geodatabases) no siempre se reconoce con la confianza por defecto de PROJ; al
    bajarla, PROJ puede proponer un sistema parecido de otro lugar, así que el candidato solo se acepta si
    tiene exactamente los mismos parámetros de proyección.
    """
    try:
        crs = crs if isinstance(crs, pyproj.CRS) else pyproj.CRS.from_user_input(crs)
        codigo = crs.to_epsg()
        if codigo:
            return codigo
        candidato = crs.to_epsg(min_confidence=20)
        if candidato and _parametros(pyproj.CRS.from_epsg(candidato)) == _parametros(crs):
            return candidato
    except Exception:
        pass
    return None

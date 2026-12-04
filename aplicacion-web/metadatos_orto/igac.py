"""División político-administrativa del IGAC (WFS) con copia local.

La app consulta siempre una copia local: la descargada del servicio (carpeta .metadatos-orto del usuario,
que se renueva a los 30 dias) o, si no la hay, la incluida en datos/division_igac.json.gz
(scripts/importar_igac.py). Si el servicio no responde se sigue usando la copia disponible. No se envia ningun dato.
"""
from __future__ import annotations

import gzip
import json
import re
import threading
from datetime import date
from pathlib import Path

import numpy as np
import pyogrio
import shapely
from pyproj import CRS, Transformer

from . import divipola, perfil

SERVICIO = "https://mapas2.igac.gov.co/server4/services/limites/divisionpoliticoadministrativa/MapServer/WFSServer"
INCLUIDA = Path(__file__).resolve().parent / "datos" / "division_igac.json.gz"
DIAS_VIGENCIA = 30
NIVELES = {2: "departamento", 5: "municipio", 8: "centro_poblado"}
_PISTAS = {2: ("de", "dpto", "depto"), 5: ("mp", "mpio", "mun"), 8: ("cp", "centro")}
_DESCARGA = threading.Lock()
_INDICE: tuple | None = None  # (fecha de modificación de la copia, árbol espacial, áreas)


class ErrorIgac(ValueError):
    pass


def ruta_copia() -> Path:
    return perfil.carpeta_datos() / "division_igac.json.gz"


def _activa() -> Path | None:
    """La copia descargada y, si no existe, la incluida en la aplicación."""
    return next((r for r in (ruta_copia(), INCLUIDA) if r.is_file()), None)


def _copia() -> dict | None:
    ruta = _activa()
    if ruta is None:
        return None
    try:
        return json.loads(gzip.decompress(ruta.read_bytes()))
    except (OSError, ValueError, EOFError):
        return None


def guardar(destino: Path, areas: list[dict], fecha: date, fuente: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps({"fecha": fecha.isoformat(), "fuente": fuente, "areas": areas}, ensure_ascii=False)
    temporal = destino.with_suffix(".tmp")
    temporal.write_bytes(gzip.compress(texto.encode("utf-8"), mtime=0))
    temporal.replace(destino)


def leer_origen(origen: str) -> list[dict]:
    """Áreas de un origen que lea GDAL: el WFS, un shapefile, un GeoPackage…"""
    return [a for capa, tipo in pyogrio.list_layers(origen) if tipo for a in _leer_areas(origen, capa)]


def estado() -> dict:
    c = _copia()
    if not c:
        return {"copia": None, "vigente": False, "niveles": []}
    return {"copia": c["fecha"], "vigente": (date.today() - date.fromisoformat(c["fecha"])).days < DIAS_VIGENCIA,
            "niveles": sorted({a["nivel"] for a in c["areas"]})}


def _campos_de_nivel(nombres: list[str], columnas: list) -> tuple[int, int, int] | None:
    """Reconoce el nivel de una capa por sus valores: devuelve (longitud del código, columna código, columna nombre)."""
    mejor = None
    for i, columna in enumerate(columnas):
        valores = [str(v).strip() for v in columna if v is not None]
        for largo in NIVELES:
            if valores and sum(bool(re.fullmatch(rf"\d{{{largo}}}", v)) for v in valores) >= 0.9 * len(valores):
                if mejor is None or largo > mejor[0]:
                    mejor = (largo, i)
    if mejor is None:
        return None
    largo, i = mejor
    candidatos = [j for j, n in enumerate(nombres) if re.search("nom", n, re.I) and columnas[j].dtype == object]
    if not candidatos:
        return None

    def afinidad(j):
        n = nombres[j].lower()
        comun = next((k for k, (a, b) in enumerate(zip(n, nombres[i].lower())) if a != b), 0)
        return (any(p in n for p in _PISTAS[largo]), comun)

    return largo, i, max(candidatos, key=afinidad)


def _leer_areas(origen: str, capa: str) -> list[dict]:
    meta, _, geometrias, columnas = pyogrio.raw.read(origen, layer=capa)
    campos = _campos_de_nivel(list(meta["fields"]), columnas)
    if campos is None or geometrias is None:
        return []
    largo, i, j = campos
    geoms = shapely.from_wkb(geometrias)
    crs = CRS.from_user_input(meta["crs"] or "EPSG:4326")
    if not crs.equals(CRS.from_epsg(4326), ignore_axis_order=True):
        t = Transformer.from_crs(crs, 4326, always_xy=True)
        geoms = shapely.transform(geoms, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))
    areas = []
    for codigo, nombre, g in zip(columnas[i], columnas[j], geoms):
        codigo = str(codigo).strip()
        # se omiten las filas de otro nivel (el shapefile trae también departamentos) y las áreas en litigio (00000)
        if g is None or not nombre or not re.fullmatch(rf"\d{{{largo}}}", codigo) or not codigo.strip("0"):
            continue
        g = shapely.simplify(shapely.force_2d(g), 0.0005)  # unos 55 m: suficiente para ubicar
        areas.append({"nivel": NIVELES[largo], "codigo": codigo, "nombre": str(nombre).strip(), "wkb": shapely.to_wkb(g, hex=True)})
    return areas


def descargar(origen: str = "") -> dict:
    """Descarga el servicio y reemplaza la copia local. Si algo falla, la copia anterior queda intacta."""
    if not _DESCARGA.acquire(blocking=False):
        raise ErrorIgac("Ya hay una descarga del IGAC en curso.")
    try:
        pyogrio.set_gdal_config_options({"GDAL_HTTP_TIMEOUT": "60", "GDAL_HTTP_CONNECTTIMEOUT": "20"})
        origen = origen or f"WFS:{SERVICIO}"
        try:
            areas = leer_origen(origen)
        except Exception as e:  # GDAL informa los fallos de red con varios tipos de excepción
            raise ErrorIgac("El servicio del IGAC no está disponible en este momento.") from e
        if not any(a["nivel"] == "municipio" for a in areas):
            raise ErrorIgac("El servicio del IGAC respondió, pero no se reconoció la capa de municipios.")
        guardar(ruta_copia(), areas, date.today(), SERVICIO)
        divipola.recargar()
        return estado()
    finally:
        _DESCARGA.release()


def actualizar_en_segundo_plano() -> None:
    """Al arrancar: renueva la copia si falta o está vencida, sin detener la aplicación."""
    def tarea():
        try:
            descargar()
        except ErrorIgac:
            pass

    if not estado()["vigente"]:
        threading.Thread(target=tarea, daemon=True).start()


def nombres() -> dict:
    """{nivel: {código: nombre}} de la copia local."""
    salida: dict = {n: {} for n in NIVELES.values()}
    for a in (_copia() or {}).get("areas", []):
        salida[a["nivel"]][a["codigo"]] = a["nombre"]
    return salida


def ubicar(lon: float, lat: float) -> dict:
    """Códigos de departamento, municipio y centro poblado que contienen el punto (según la copia local)."""
    global _INDICE
    ruta, copia = _activa(), None
    if ruta is None:
        raise ErrorIgac("Todavía no hay copia local del IGAC: elija la ubicación en las listas.")
    marca = (str(ruta), ruta.stat().st_mtime_ns)
    if _INDICE is None or _INDICE[0] != marca:
        copia = _copia()
        if not copia:
            raise ErrorIgac("La copia local del IGAC está dañada: actualícela.")
        areas = copia["areas"]
        _INDICE = (marca, shapely.STRtree([shapely.from_wkb(a["wkb"]) for a in areas]), areas, copia["fecha"])
    _, arbol, areas, fecha = _INDICE
    codigos = {areas[i]["nivel"]: areas[i]["codigo"] for i in arbol.query(shapely.Point(lon, lat), predicate="intersects")}
    mpio = codigos.get("municipio", "")
    centro = codigos.get("centro_poblado", "")
    if not mpio:
        raise ErrorIgac("El centro del polígono límite no cae en ningún municipio de la copia del IGAC.")
    return {"departamento": mpio[:2], "municipio": mpio, "centro_poblado": centro if centro.startswith(mpio) else "",
            "fecha_copia": fecha}

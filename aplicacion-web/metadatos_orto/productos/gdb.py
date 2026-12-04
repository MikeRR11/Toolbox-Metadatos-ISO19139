"""Metadato ISO 19139 de una base de datos vectorial de cartografía básica (File Geodatabase).

La lógica de referencia es GENERACIÓN_EXTERNOS_GDB.py del IGAC: nombre `Carto{escala}_{DIVIPOLA}_{AAAAMMDD}`,
resumen por literales según el modo de captura, topónimos de la capa `NGeogr` como palabras clave de
lugar, y palabras clave y categorías que dependen de si la base contiene curvas de nivel.
La geodatabase se lee con pyogrio (controlador OpenFileGDB de GDAL), sin ArcGIS. También admite
un GeoPackage con las mismas capas.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from datetime import date
from pathlib import Path

import pyogrio
import pyproj
import shapely
from lxml import etree
from pydantic import BaseModel, Field, field_validator

from .. import modelos, textos
from ..constructor import (GMD, NORMA, NORMA_VERSION, NSMAP, _bool, _codigo, _el, _fecha, _id_gml, _idioma, _informe,
                           _num, _parte_responsable, _q, _texto, _valor, serializar)
from ..divipola import Ubicacion, resolver
from .. import sistema
from ..generador import (ErrorEntrada, Resultado, _nombre_archivo, _version_epsg, ajustar_a_proyecto, nombre_de_archivo, preparar_carpeta,
                         proposito_efectivo)
from ..limite import InfoLimite, leer_limite
from ..modelos import Contacto, InformeCalidad, PasoProceso
from ..validador import validar_xml

EPSG_ESPERADO = 9377
CAPA_TOPONIMOS = "NGeogr"
CAMPOS_TOPONIMOS = ("NGCategori", "NGSubcateg", "NGNPrincip")
MAX_TOPONIMOS = 500_000

ESCALAS = [1000, 2000, 5000, 10000, 25000]
# Intervalo de curvas de nivel (m) por escala: (índice, intermedia).
CURVAS_POR_ESCALA = {1000: (5, 1), 2000: (10, 2), 5000: (25, 5), 10000: (50, 10), 25000: (100, 25)}

MODOS_CAPTURA = {
    "restitucion": "Restitución fotogramétrica",
    "digitalizacion_curvas": "Digitalización-Captura 2D | SÍ contiene curvas de nivel",
    "digitalizacion_sin_curvas": "Digitalización-Captura 2D | NO contiene curvas de nivel",
}
TIPOS_IMAGEN = {"satelital": "imágenes satelitales", "aerea": "fotografías aéreas"}

PALABRAS_CON_CURVAS = ["Cartografía Básica Digital", "Cobertura Terrestre", "Transporte", "Catastro", "Relieve",
                       "Hidrografía", "Planeación", "Elevación", "Altimetría"]
PALABRAS_SIN_CURVAS = ["Cartografía Básica Digital", "Cobertura Terrestre", "Transporte", "Catastro", "Hidrografía",
                       "Planeación"]
CATEGORIAS_SIN_CURVAS = ["location", "society", "utilitiesCommunication", "transportation", "planningCadastre",
                         "health", "structure"]
CATEGORIAS_CON_CURVAS = ["elevation"] + CATEGORIAS_SIN_CURVAS

PROPOSITO = (
    "La información contenida en este producto permite georreferenciar con precisión los elementos espaciales para "
    "múltiples aplicaciones de tipo temático, entre ellas: diseño y establecimiento de redes de servicios públicos, obras "
    "civiles urbanas, determinación de secciones para la organización política administrativa del municipio. Así mismo, "
    "se utiliza como base para la implementación de Sistemas de Información Geográfica para la planificación y gestión "
    "a nivel municipal."
)
LIMITACION = (
    "Producto generado para cálculo de áreas y longitudes de acuerdo con la escala de precisión de generación; no se "
    "recomienda la generación de nuevos productos de carácter temático de mayor precisión a partir de este, ya que "
    "pueden presentar valores inconsistentes."
)

# Topónimos que se toman de NGeogr: categoría (NGCategori) -> subcategorías (NGSubcateg) admitidas.
# Con centro poblado se describen también equipamientos; para un municipio o departamento solo lo general.
_CRITERIOS_GENERAL = {
    1: [1, 3, 6, 12, 13, 14, 15, 21, 20],  # Ambiente y desarrollo
    9: [5, 10, 13, 12, 11],  # Transporte
    10: [2, 3, 4, 5, 6, 7, 8, 9, 10, 14],  # Unidad administrativa
    11: [3, 4, 5, 6],  # Vivienda, ciudad y territorio
    13: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],  # Función pública
}
_CRITERIOS_DETALLE = {
    1: [1, 3, 6, 12, 13, 14, 15, 21, 20],
    2: [1],  # Comercio, industria y turismo
    3: [3, 4, 5, 6, 7],  # Cultura y ocio
    4: [1, 2, 3],  # Deporte y recreación
    5: [1, 2],  # Educación
    6: [3, 2, 4],  # Minas y energía
    7: [0, 1, 5, 6, 7],  # Salud y protección social
    8: [3, 4, 5, 6, 7, 8, 13, 12],  # Seguridad y defensa
    9: [5, 10, 13, 12, 11],
    10: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15],
    11: [3, 4, 5, 6],
    13: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
}
_NOMBRES_NULOS = {"", "null", "none", "sin nombre", "n/a", "<null>"}

_TIPO_OBJETO = {"point": "point", "linestring": "curve", "curve": "curve", "polygon": "surface", "surface": "surface"}
_NO_DIBUJAR = ("anot", "annot", "topolog")
# Tablas internas que ArcGIS crea por cada topología; no son capas del producto.
_INTERNAS = re.compile(r"^T_\d+_(DirtyAreas|PointErrors|LineErrors|PolyErrors)$", re.IGNORECASE)


class ErrorGdb(ValueError):
    pass


# ------------------------------------------------------------------ entradas
class Solicitud(BaseModel):
    """Todo lo necesario para generar el metadato de una base de datos vectorial."""

    # --- Archivos (rutas locales) ---
    gdb: str
    limite: str
    capa_limite: str = ""
    carpeta_salida: str

    # --- Producto ---
    departamento: str = Field(description="Código DIVIPOLA de 2 dígitos")
    municipio: str = ""
    centro_poblado: str = ""
    proyecto: str = ""  # sitio o nombre del proyecto (ubicación de tipo proyecto)
    tipo_proyecto: str = ""
    escala: int | None = Field(default=None, ge=1, description="Denominador; vacío = el del nombre Carto{escala}_…")
    fecha_vuelo: date = Field(description="Fecha de captura de las imágenes fuente")
    fecha_vuelo_fin: date | None = None
    sensor: str
    tipo_imagen: str = "aerea"
    modo_captura: str = "restitucion"
    anio_captura: int | None = Field(default=None, ge=1900, le=2100, description="Año de restitución o digitalización")
    compilacion_toponimica: str = ""  # fuentes y años de la compilación de nombres geográficos
    curva_indice: float | None = Field(default=None, gt=0)  # vacío = según la escala
    curva_intermedia: float | None = Field(default=None, gt=0)
    toponimos: bool = True  # palabras clave de lugar a partir de la capa NGeogr
    nombre_producto: str = ""  # vacío = Carto{escala}_{DIVIPOLA}_{AAAAMMDD}
    titulo: str = ""
    resumen: str = ""
    proposito: str = PROPOSITO
    credito: str = ""
    palabras_clave: list[str] = Field(default_factory=list)  # vacío = según el modo de captura
    categorias: list[str] = Field(default_factory=list)  # vacío = según el modo de captura
    estado: str = "completed"
    frecuencia_mantenimiento: str = "asNeeded"
    software: str = ""

    # --- Fechas ---
    fecha_creacion: date | None = None  # vacío = fecha de captura
    fecha_publicacion: date | None = None
    fecha_revision: date | None = None
    fecha_metadato: date | None = None  # vacío = hoy

    identificador_uuid: bool = False

    # --- Contactos ---
    organizacion: Contacto
    rol_organizacion: str = "originator"
    propietario: Contacto = Field(default_factory=Contacto)
    rol_propietario: str = "owner"
    distribuidor: Contacto = Field(default_factory=Contacto)  # vacío = la organización

    # --- Restricciones ---
    limitacion_uso: str = LIMITACION
    licencia: str = ""
    restriccion_acceso: str = ""
    restriccion_uso: str = ""
    otras_restricciones: str = ""
    clasificacion_seguridad: str = ""

    # --- Distribución ---
    formato_nombre: str = ""  # vacío = según el archivo (File Geodatabase o GeoPackage)
    formato_version: str = "1.0"
    enlace_descarga: str = ""

    # --- Calidad y linaje ---
    declaracion_calidad: str = ""
    pasos_proceso: list[PasoProceso] = Field(default_factory=list)
    informes: list[InformeCalidad] = Field(default_factory=list)

    # --- Salidas ---
    miniatura: bool = False
    pdf: bool = False

    @field_validator("categorias")
    @classmethod
    def _categorias(cls, v):
        malas = [c for c in v if c not in modelos.CATEGORIAS]
        if malas:
            raise ValueError(f"Categorías temáticas no válidas: {', '.join(malas)}")
        return v

    @field_validator("rol_organizacion", "rol_propietario")
    @classmethod
    def _rol(cls, v):
        if v not in modelos.ROLES:
            raise ValueError(f"Rol no válido: {v}")
        return v

    @field_validator("modo_captura")
    @classmethod
    def _modo(cls, v):
        if v not in MODOS_CAPTURA:
            raise ValueError(f"Modo de captura no válido: {v}. Opciones: {', '.join(MODOS_CAPTURA)}")
        return v

    @field_validator("tipo_imagen")
    @classmethod
    def _tipo_imagen(cls, v):
        if v not in TIPOS_IMAGEN:
            raise ValueError(f"Tipo de imagen no válido: {v}. Opciones: {', '.join(TIPOS_IMAGEN)}")
        return v

    @field_validator("sensor", "gdb", "limite", "carpeta_salida", "departamento")
    @classmethod
    def _obligatorio(cls, v):
        if not str(v).strip():
            raise ValueError("Este campo es obligatorio.")
        return v.strip()

    @property
    def con_curvas(self) -> bool:
        return self.modo_captura != "digitalizacion_sin_curvas"


def opciones() -> dict:
    """Catálogos propios del formulario de GDB."""
    return {"modos_captura": MODOS_CAPTURA, "tipos_imagen": {"satelital": "Imágenes satelitales", "aerea": "Fotografías aéreas"},
            "escalas": ESCALAS, "curvas_por_escala": {str(k): {"indice": v[0], "intermedia": v[1]} for k, v in CURVAS_POR_ESCALA.items()},
            "proposito": PROPOSITO, "limitacion_uso": LIMITACION,
            "categorias_con_curvas": CATEGORIAS_CON_CURVAS, "categorias_sin_curvas": CATEGORIAS_SIN_CURVAS}


# ------------------------------------------------------------------ lectura de la geodatabase
@dataclass
class InfoCapa:
    nombre: str
    geometria: str  # tipo OGC ("Polygon", "MultiLineString"…) o "" si es una tabla
    entidades: int


@dataclass
class InfoGdb:
    ruta: str
    formato: str  # "File Geodatabase" | "GeoPackage" | controlador de GDAL
    capas: list[InfoCapa]
    epsg: int | None
    crs_nombre: str
    limites: tuple[float, float, float, float] | None  # xmin, ymin, xmax, ymax de todas las capas
    tamano_mb: float
    escala_del_nombre: int | None
    advertencias: list[str] = field(default_factory=list)
    crs_descripcion: str | None = None  # parámetros de la proyección cuando no hay código EPSG

    @property
    def entidades(self) -> int:
        return sum(c.entidades for c in self.capas if c.geometria)

    def objetos_geometricos(self) -> dict[str, int]:
        """Entidades por tipo de objeto ISO (point, curve, surface)."""
        cuenta: dict[str, int] = {}
        for c in self.capas:
            tipo = _tipo_objeto(c.geometria)
            if tipo and c.entidades > 0:
                cuenta[tipo] = cuenta.get(tipo, 0) + c.entidades
        return cuenta

    def como_dict(self) -> dict:
        return asdict(self) | {"entidades": self.entidades, "objetos_geometricos": self.objetos_geometricos()}


def _tipo_objeto(geometria: str) -> str | None:
    g = (geometria or "").lower().replace("multi", "").replace("25d", "").replace(" z", "").replace(" m", "").strip()
    return _TIPO_OBJETO.get(g)


def _tamano_mb(ruta: Path) -> float:
    archivos = ruta.rglob("*") if ruta.is_dir() else [ruta]
    return round(sum(a.stat().st_size for a in archivos if a.is_file()) / 1024 / 1024, 2)


def escala_del_nombre(ruta: str | Path) -> int | None:
    """Carto2000_66075000_20200622.gdb -> 2000."""
    m = re.match(r"carto(\d+)", Path(ruta).stem, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _epsg(crs: pyproj.CRS) -> int | None:
    """Código EPSG; las geodatabases guardan el sistema en WKT de Esri y hace falta bajar la confianza exigida."""
    return sistema.epsg_de(crs)


def leer_gdb(ruta: str | Path) -> InfoGdb:
    """Capas, sistema de referencia y extensión. Se guarda en memoria mientras el archivo no cambie."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorGdb(f"No existe la base de datos: {ruta}")
    return _leer_gdb(str(ruta), ruta.stat().st_mtime_ns)


@lru_cache(maxsize=4)
def _leer_gdb(ruta_texto: str, _modificado: int) -> InfoGdb:
    ruta = Path(ruta_texto)
    try:
        listado = pyogrio.list_layers(str(ruta))
    except Exception as e:
        raise ErrorGdb(f"No se pudo abrir la base de datos ({e}).") from e
    if len(listado) == 0:
        raise ErrorGdb("La base de datos no contiene capas.")

    adv: list[str] = []
    capas: list[InfoCapa] = []
    sistemas: dict[int | str, str] = {}
    descripciones: dict[int | str, str | None] = {}
    cajas = []
    controlador = ""
    for nombre, geometria in listado:
        nombre, geometria = str(nombre), "" if geometria is None else str(geometria)
        if _INTERNAS.match(nombre):
            continue
        try:
            info = pyogrio.read_info(str(ruta), layer=nombre, force_feature_count=True,
                                     force_total_bounds=bool(geometria))
        except Exception as e:
            adv.append(f"No se pudo leer la capa {nombre} ({e}); se omitió.")
            continue
        controlador = controlador or info.get("driver", "")
        entidades = max(int(info.get("features") or 0), 0)
        capas.append(InfoCapa(nombre, geometria, entidades))
        if not geometria:
            continue
        if info.get("crs"):
            try:
                crs = pyproj.CRS.from_user_input(info["crs"])
                sistemas.setdefault(_epsg(crs) or crs.name, crs.name)
                descripciones.setdefault(_epsg(crs) or crs.name, None if _epsg(crs) else sistema.describir(crs))
            except Exception:
                pass
        caja = info.get("total_bounds")
        if entidades and caja is not None and all(v == v for v in caja):  # descarta NaN
            cajas.append(tuple(float(v) for v in caja))

    if not any(c.geometria for c in capas):
        raise ErrorGdb("La base de datos no contiene capas con geometría.")
    if not sistemas:
        raise ErrorGdb("Las capas de la base de datos no tienen sistema de referencia definido.")
    if len(sistemas) > 1:
        adv.append("Las capas usan más de un sistema de referencia; se documenta el de la primera capa.")
    clave, crs_nombre = next(iter(sistemas.items()))
    epsg = clave if isinstance(clave, int) else None
    if epsg != EPSG_ESPERADO:
        actual = f"es EPSG:{epsg}" if epsg else "no tiene código EPSG (sistema local)"
        adv.append(f"El sistema de referencia {actual}; se esperaba EPSG:{EPSG_ESPERADO} (MAGNA-SIRGAS / "
                   "Origen-Nacional). Si es el sistema propio de un proyecto, elija la ubicación de tipo proyecto.")
    vacias = [c.nombre for c in capas if c.geometria and c.entidades == 0]
    if vacias:
        adv.append(f"{len(vacias)} de {sum(1 for c in capas if c.geometria)} capas no tienen entidades.")
    limites = None
    if cajas:
        limites = (min(c[0] for c in cajas), min(c[1] for c in cajas), max(c[2] for c in cajas), max(c[3] for c in cajas))

    formato = {"OpenFileGDB": "File Geodatabase", "FileGDB": "File Geodatabase", "GPKG": "GeoPackage"}.get(controlador, controlador)
    return InfoGdb(ruta=str(ruta), formato=formato or "Base de datos vectorial", capas=capas, epsg=epsg,
                   crs_nombre=crs_nombre, limites=limites, tamano_mb=_tamano_mb(ruta),
                   escala_del_nombre=escala_del_nombre(ruta), advertencias=adv,
                   crs_descripcion=descripciones.get(clave))


def _sin_articulo(departamento: str) -> str:
    return re.sub(r"^(de las|de los|de la|del|de)\s+", "", departamento.strip(), flags=re.IGNORECASE)


def extraer_toponimos(gdb: InfoGdb, u: Ubicacion) -> tuple[list[str], list[str]]:
    """Topónimos de `NGeogr` que describen el área, ordenados y sin repetir. Devuelve (topónimos, advertencias)."""
    capa = next((c.nombre for c in gdb.capas if c.nombre.lower() == CAPA_TOPONIMOS.lower()), None)
    if capa is None:
        return [], [f"La base de datos no tiene la capa {CAPA_TOPONIMOS} (nombres geográficos): no se agregaron topónimos."]
    try:
        disponibles = {str(c).lower(): str(c) for c in pyogrio.read_info(gdb.ruta, layer=capa)["fields"]}
        faltan = [c for c in CAMPOS_TOPONIMOS if c.lower() not in disponibles]
        if faltan:
            return [], [f"La capa {capa} no tiene los campos {', '.join(faltan)}: no se agregaron topónimos."]
        columnas = [disponibles[c.lower()] for c in CAMPOS_TOPONIMOS]
        meta, _fids, _geom, datos = pyogrio.raw.read(gdb.ruta, layer=capa, columns=columnas, read_geometry=False,
                                                     max_features=MAX_TOPONIMOS)
    except Exception as e:
        return [], [f"No se pudo leer la capa {capa} ({e}): no se agregaron topónimos."]
    por_campo = {str(n).lower(): d for n, d in zip(meta["fields"], datos)}
    categorias, subcategorias, nombres = (por_campo[c.lower()] for c in CAMPOS_TOPONIMOS)

    criterios = _CRITERIOS_DETALLE if u.centro_poblado else _CRITERIOS_GENERAL
    excluir: set[str] = set()
    for valor in (_sin_articulo(u.departamento), u.municipio, u.centro_poblado):
        if valor:
            v = " ".join(valor.split()).upper()
            excluir |= {v, f"CENTRO POBLADO {v}", f"CENTRO POBLADO DE {v}", f"CABECERA MUNICIPAL {v}",
                        f"CABECERA MUNICIPAL DE {v}"}

    def entero(valor) -> int | None:
        try:
            return int(float(valor))
        except (TypeError, ValueError):
            return None

    unicos: dict[str, str] = {}
    for categoria, subcategoria, nombre in zip(categorias, subcategorias, nombres):
        if nombre is None:
            continue
        texto = " ".join(str(nombre).split())
        clave = texto.upper()
        if texto.lower() in _NOMBRES_NULOS or clave in excluir or clave in unicos:
            continue
        if entero(subcategoria) in criterios.get(entero(categoria), ()):
            unicos[clave] = texto
    return sorted(unicos.values(), key=str.upper), []


# ------------------------------------------------------------------ textos
def nombre_producto(escala: int, divipola: str, fecha: date) -> str:
    return f"Carto{escala}_{divipola}_{fecha:%Y%m%d}"


def titulo(u: Ubicacion, escala: int, fecha: date) -> str:
    partes = ["Cartografía Básica Digital", *textos.partes_ubicacion(u)]
    partes += [f"Escala {textos.escala_texto(escala)}", f"Año {fecha.year}"]
    return ". ".join(partes)


def _ubicacion_sujeto(u: Ubicacion) -> str:
    """'La cabecera municipal de Balboa, departamento de Risaralda' (sujeto del literal b del resumen)."""
    frase = textos.ubicacion_frase(u)
    for prefijo, articulo in (("de la ", "La "), ("del ", "El ")):
        if frase.startswith(prefijo):
            return articulo + frase[len(prefijo):]
    return frase


def curvas(s: Solicitud, escala: int) -> tuple[float, float] | None:
    """(índice, intermedia) en metros, o None si no aplican o no se conocen."""
    if not s.con_curvas:
        return None
    indice, intermedia = CURVAS_POR_ESCALA.get(escala, (None, None))
    indice, intermedia = s.curva_indice or indice, s.curva_intermedia or intermedia
    return (indice, intermedia) if indice and intermedia else None


def _numero_corto(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else textos.numero(v, 2).rstrip("0").rstrip(",")


def _frase_proceso(s: Solicitud) -> str:
    """Compilación toponímica y año de restitución o digitalización."""
    partes = []
    if s.compilacion_toponimica.strip():
        partes.append(f"Compilación toponímica insumo de: {s.compilacion_toponimica.strip().rstrip('.')}.")
    if s.anio_captura:
        accion = "Restitución fotogramétrica" if s.modo_captura == "restitucion" else "Digitalización"
        partes.append(f"{accion} en {s.anio_captura}.")
    return " ".join(partes)


def resumen(s: Solicitud, u: Ubicacion, escala: int, area_ha: float, sistema_local: str | None = None) -> str:
    texto = (
        f"Producto cartográfico básico a escala {textos.escala_texto(escala)} que contiene: a) Elementos planimétricos, "
        "obtenidos desde procesos fotogramétricos o fotointerpretación, los cuales son estructurados en una base de datos "
        "en formato Geodatabase, conforme al modelo de datos vigente de producción cartográfica. Se capturan los elementos "
        "para la escala de carácter permanente, hasta el límite determinado para el proyecto. "
        f"b) {_ubicacion_sujeto(u)}, República de Colombia, tiene un cubrimiento aproximado de {textos.numero(area_ha)} hectáreas. "
        f"c) El proceso se realizó con {TIPOS_IMAGEN[s.tipo_imagen]} del sensor {s.sensor} "
        f"{textos.periodo_vuelo(s.fecha_vuelo, s.fecha_vuelo_fin)}."
    )
    texto += textos.frase_sistema_local(sistema_local)
    if s.con_curvas:
        texto += (" d) Elementos altimétricos, los cuales se obtienen a partir de procesos fotogramétricos o técnicas "
                  "de interferometría.")
        intervalo = curvas(s, escala)
        if intervalo:
            texto += (f" Intervalo básico de curvas de nivel intermedias cada {_numero_corto(intervalo[1])} metros, "
                      f"curvas de nivel índice cada {_numero_corto(intervalo[0])} metros.")
    proceso = _frase_proceso(s)
    return f"{texto} {proceso}" if proceso else texto


def declaracion_linaje(s: Solicitud, nombre: str, u: Ubicacion, escala: int, area_ha: float, gdb: InfoGdb) -> str:
    """Declaración neutra: describe el producto sin afirmar aprobaciones que nadie ha dado."""
    crs = sistema.frase(gdb.crs_nombre, gdb.epsg, gdb.crs_descripcion)
    con_geometria = sum(1 for c in gdb.capas if c.geometria)
    return (
        f"Base de datos vectorial {nombre} {textos.ubicacion_frase(u)}, a escala {textos.escala_texto(escala)}, con una "
        f"extensión de {textos.numero(area_ha)} hectáreas, {con_geometria} capas y {textos.numero(gdb.entidades, 0)} "
        f"entidades, capturada por {MODOS_CAPTURA[s.modo_captura].split(' | ')[0].lower()} a partir de "
        f"{TIPOS_IMAGEN[s.tipo_imagen]} del sensor {s.sensor} {textos.periodo_vuelo(s.fecha_vuelo, s.fecha_vuelo_fin)}. "
        f"El producto está referido al sistema de referencia {crs}."
    )


def descripcion_fuente(s: Solicitud) -> str:
    tipo = TIPOS_IMAGEN[s.tipo_imagen]
    capturadas = "capturadas" if s.tipo_imagen == "satelital" else "tomadas"
    return f"{tipo.capitalize()} {capturadas} con el sensor {s.sensor} {textos.periodo_vuelo(s.fecha_vuelo, s.fecha_vuelo_fin)}."


# ------------------------------------------------------------------ propuesta
@dataclass
class Propuesta:
    """Valores calculados y textos propuestos antes de generar."""
    gdb: InfoGdb
    limite: InfoLimite
    ubicacion: Ubicacion
    nombre: str
    titulo: str
    resumen: str
    declaracion: str
    escala: str
    escala_denominador: int
    palabras_clave: list[str]
    categorias: list[str]
    toponimos: list[str]
    advertencias: list[str] = field(default_factory=list)
    proposito: str = ""
    raster = None  # este producto no tiene ráster (lo consulta el código común)


def _solapa(limite: InfoLimite, gdb: InfoGdb) -> bool | None:
    if not gdb.epsg or not gdb.limites:
        return None
    try:
        t = pyproj.Transformer.from_crs(gdb.epsg, 4326, always_xy=True)
        oeste, sur, este, norte = t.transform_bounds(*gdb.limites)
    except Exception:
        return None
    return not (este < limite.oeste or oeste > limite.este or norte < limite.sur or sur > limite.norte)


def proponer(s: Solicitud) -> Propuesta:
    """Lee la geodatabase y el límite y arma nombre, título, resumen y linaje. No escribe nada."""
    try:
        gdb = leer_gdb(s.gdb)
    except ErrorGdb as e:
        raise ErrorEntrada(str(e)) from e
    limite = leer_limite(s.limite, s.capa_limite)
    ubicacion = resolver(s.departamento, s.municipio, s.centro_poblado, s.proyecto, s.tipo_proyecto)
    limite, adv = ajustar_a_proyecto(ubicacion, limite, list(gdb.advertencias) + list(limite.advertencias))

    escala = s.escala or gdb.escala_del_nombre
    if not escala:
        raise ErrorEntrada("Indique la escala del producto: no se pudo deducir del nombre de la base de datos "
                           "(se espera Carto{escala}_{DIVIPOLA}_{AAAAMMDD}; en un proyecto, escríbala en el formulario).")
    if s.escala and gdb.escala_del_nombre and s.escala != gdb.escala_del_nombre:
        adv.append(f"La escala indicada ({textos.escala_texto(s.escala)}) no coincide con la del nombre de la base de datos "
                   f"({textos.escala_texto(gdb.escala_del_nombre)}).")
    if escala not in ESCALAS:
        adv.append(f"La escala {textos.escala_texto(escala)} no es una de las escalas de cartografía básica "
                   f"({', '.join(textos.escala_texto(e) for e in ESCALAS)}).")
    if s.con_curvas and curvas(s, escala) is None:
        adv.append("No se conoce el intervalo de curvas de nivel para esta escala: indíquelo o el resumen no lo mencionará.")
    if s.fecha_vuelo > date.today():
        adv.append("La fecha de captura de las imágenes es posterior a hoy.")
    if s.fecha_vuelo_fin and s.fecha_vuelo_fin < s.fecha_vuelo:
        raise ErrorEntrada("La fecha final de captura es anterior a la inicial.")
    if s.anio_captura and s.anio_captura < s.fecha_vuelo.year:
        adv.append("El año de restitución o digitalización es anterior a la fecha de las imágenes.")
    if _solapa(limite, gdb) is False:
        adv.append("El polígono límite no se superpone con la extensión de la base de datos: revise que correspondan "
                   "al mismo proyecto.")

    toponimos: list[str] = []
    if s.toponimos:
        toponimos, avisos = extraer_toponimos(gdb, ubicacion)
        adv += avisos

    nombre = s.nombre_producto.strip() or (nombre_de_archivo(s.gdb) if ubicacion.es_proyecto else
                                           nombre_producto(escala, ubicacion.codigo, s.fecha_vuelo))
    palabras = [p.strip() for p in s.palabras_clave if p.strip()] or (
        PALABRAS_CON_CURVAS if s.con_curvas else PALABRAS_SIN_CURVAS)
    categorias = s.categorias or (CATEGORIAS_CON_CURVAS if s.con_curvas else CATEGORIAS_SIN_CURVAS)
    return Propuesta(
        gdb=gdb, limite=limite, ubicacion=ubicacion, nombre=nombre, titulo=titulo(ubicacion, escala, s.fecha_vuelo),
        resumen=resumen(s, ubicacion, escala, limite.area_ha, gdb.crs_descripcion),
        declaracion=declaracion_linaje(s, nombre, ubicacion, escala, limite.area_ha, gdb),
        escala=textos.escala_texto(escala), escala_denominador=escala, palabras_clave=list(palabras),
        categorias=list(categorias), toponimos=toponimos, advertencias=adv,
        proposito=proposito_efectivo(s, ubicacion, PROPOSITO),
    )


# ------------------------------------------------------------------ XML
@dataclass
class Contexto:
    solicitud: Solicitud
    propuesta: Propuesta
    identificador: str
    titulo: str
    resumen: str
    declaracion: str
    version_epsg: str | None
    fecha_metadato: date
    fecha_creacion: date
    miniatura: str | None = None


def _representacion_espacial(raiz, gdb: InfoGdb):
    vector = _el(_el(raiz, "gmd:spatialRepresentationInfo"), "gmd:MD_VectorSpatialRepresentation")
    _codigo(vector, "gmd:topologyLevel", "MD_TopologyLevelCode", "geometryOnly")
    for tipo, cantidad in gdb.objetos_geometricos().items():
        objetos = _el(_el(vector, "gmd:geometricObjects"), "gmd:MD_GeometricObjects")
        _codigo(objetos, "gmd:geometricObjectType", "MD_GeometricObjectTypeCode", tipo)
        _valor(objetos, "gmd:geometricObjectCount", "gco:Integer", cantidad)


def _sistema_referencia(raiz, ctx: Contexto):
    gdb = ctx.propuesta.gdb
    ident = _el(_el(_el(_el(raiz, "gmd:referenceSystemInfo"), "gmd:MD_ReferenceSystem"),
                    "gmd:referenceSystemIdentifier"), "gmd:RS_Identifier")
    if gdb.epsg:
        _texto(ident, "gmd:code", str(gdb.epsg))
        _texto(ident, "gmd:codeSpace", "EPSG")
        _texto(ident, "gmd:version", ctx.version_epsg)
    else:
        _texto(ident, "gmd:code", gdb.crs_nombre)


def _identificacion(raiz, ctx: Contexto):
    s, p = ctx.solicitud, ctx.propuesta
    lim, u = p.limite, p.ubicacion
    ident = _el(_el(raiz, "gmd:identificationInfo"), "gmd:MD_DataIdentification")

    cita = _el(_el(ident, "gmd:citation"), "gmd:CI_Citation")
    _texto(cita, "gmd:title", ctx.titulo)
    _texto(cita, "gmd:alternateTitle", p.nombre)
    for fecha, tipo in ((ctx.fecha_creacion, "creation"), (s.fecha_publicacion, "publication"), (s.fecha_revision, "revision")):
        if fecha:
            ci_fecha = _el(_el(cita, "gmd:date"), "gmd:CI_Date")
            _fecha(ci_fecha, "gmd:date", fecha)
            _codigo(ci_fecha, "gmd:dateType", "CI_DateTypeCode", tipo)
    _texto(_el(_el(cita, "gmd:identifier"), "gmd:MD_Identifier"), "gmd:code", p.nombre)
    _parte_responsable(cita, "gmd:citedResponsibleParty", s.organizacion, s.rol_organizacion)
    if not s.propietario.vacio():
        _parte_responsable(cita, "gmd:citedResponsibleParty", s.propietario, s.rol_propietario)
    _codigo(cita, "gmd:presentationForm", "CI_PresentationFormCode", "mapDigital")

    _texto(ident, "gmd:abstract", ctx.resumen)
    _texto(ident, "gmd:purpose", s.proposito)
    _texto(ident, "gmd:credit", s.credito)
    _codigo(ident, "gmd:status", "MD_ProgressCode", s.estado)
    _parte_responsable(ident, "gmd:pointOfContact", s.organizacion, "pointOfContact")
    if not s.propietario.vacio():
        _parte_responsable(ident, "gmd:pointOfContact", s.propietario, s.rol_propietario)
    _codigo(_el(_el(ident, "gmd:resourceMaintenance"), "gmd:MD_MaintenanceInformation"),
            "gmd:maintenanceAndUpdateFrequency", "MD_MaintenanceFrequencyCode", s.frecuencia_mantenimiento)

    if ctx.miniatura:
        grafico = _el(_el(ident, "gmd:graphicOverview"), "gmd:MD_BrowseGraphic")
        _texto(grafico, "gmd:fileName", ctx.miniatura)
        _texto(grafico, "gmd:fileDescription", "Vista previa de la base de datos vectorial")
        _texto(grafico, "gmd:fileType", "PNG")

    formato = _el(_el(ident, "gmd:resourceFormat"), "gmd:MD_Format")
    _texto(formato, "gmd:name", s.formato_nombre.strip() or p.gdb.formato)
    _texto(formato, "gmd:version", s.formato_version.strip() or "1.0")

    for palabras, tipo in ((textos.palabras_lugar(u) + p.toponimos, "place"), (p.palabras_clave, "theme")):
        if palabras:
            claves = _el(_el(ident, "gmd:descriptiveKeywords"), "gmd:MD_Keywords")
            for palabra in palabras:
                _texto(claves, "gmd:keyword", palabra)
            _codigo(claves, "gmd:type", "MD_KeywordTypeCode", tipo)

    if s.limitacion_uso.strip():
        _texto(_el(_el(ident, "gmd:resourceConstraints"), "gmd:MD_Constraints"), "gmd:useLimitation", s.limitacion_uso)
    acceso = [s.restriccion_acceso] if s.restriccion_acceso else []
    uso = [s.restriccion_uso] if s.restriccion_uso else []
    if s.otras_restricciones.strip() and "otherRestrictions" not in acceso + uso:
        uso.append("otherRestrictions")  # condición de ISO 19115 para poder documentar otherConstraints
    if s.licencia.strip() or acceso or uso:
        legal = _el(_el(ident, "gmd:resourceConstraints"), "gmd:MD_LegalConstraints")
        _texto(legal, "gmd:useLimitation", s.licencia)
        for codigo in acceso:
            _codigo(legal, "gmd:accessConstraints", "MD_RestrictionCode", codigo)
        for codigo in uso:
            _codigo(legal, "gmd:useConstraints", "MD_RestrictionCode", codigo)
        if "otherRestrictions" in acceso + uso:
            _texto(legal, "gmd:otherConstraints", s.otras_restricciones or s.licencia or "Ver condiciones de uso.")
    if s.clasificacion_seguridad:
        _codigo(_el(_el(ident, "gmd:resourceConstraints"), "gmd:MD_SecurityConstraints"),
                "gmd:classification", "MD_ClassificationCode", s.clasificacion_seguridad)

    _codigo(ident, "gmd:spatialRepresentationType", "MD_SpatialRepresentationTypeCode", "vector")
    fraccion = _el(_el(_el(_el(ident, "gmd:spatialResolution"), "gmd:MD_Resolution"), "gmd:equivalentScale"),
                   "gmd:MD_RepresentativeFraction")
    _valor(fraccion, "gmd:denominator", "gco:Integer", p.escala_denominador)
    _idioma(ident)
    _codigo(ident, "gmd:characterSet", "MD_CharacterSetCode", "utf8")
    for categoria in p.categorias:
        _el(_el(ident, "gmd:topicCategory"), "gmd:MD_TopicCategoryCode").text = categoria
    _texto(ident, "gmd:environmentDescription", s.software)

    extension = _el(_el(ident, "gmd:extent"), "gmd:EX_Extent")
    _texto(extension, "gmd:description", f"Límite del proyecto, {textos.numero(lim.area_ha)} ha")
    caja = _el(_el(extension, "gmd:geographicElement"), "gmd:EX_GeographicBoundingBox")
    _bool(caja, "gmd:extentTypeCode", True)
    for nombre, v in (("west", lim.oeste), ("east", lim.este)):
        _valor(caja, f"gmd:{nombre}BoundLongitude", "gco:Decimal", f"{v:.6f}")
    for nombre, v in (("south", lim.sur), ("north", lim.norte)):
        _valor(caja, f"gmd:{nombre}BoundLatitude", "gco:Decimal", f"{v:.6f}")
    descripcion = _el(_el(extension, "gmd:geographicElement"), "gmd:EX_GeographicDescription")
    _bool(descripcion, "gmd:extentTypeCode", True)
    divipola = _el(_el(descripcion, "gmd:geographicIdentifier"), "gmd:RS_Identifier")
    _texto(divipola, "gmd:code", u.codigo)
    _texto(divipola, "gmd:codeSpace", "DIVIPOLA-DANE")
    temporal = _el(_el(_el(extension, "gmd:temporalElement"), "gmd:EX_TemporalExtent"), "gmd:extent")
    if s.fecha_vuelo_fin and s.fecha_vuelo_fin != s.fecha_vuelo:
        periodo = _el(temporal, "gml:TimePeriod", **{"gml:id": _id_gml("periodo")})
        _el(periodo, "gml:beginPosition").text = s.fecha_vuelo.isoformat()
        _el(periodo, "gml:endPosition").text = s.fecha_vuelo_fin.isoformat()
    else:
        instante = _el(temporal, "gml:TimeInstant", **{"gml:id": _id_gml("instante")})
        _el(instante, "gml:timePosition").text = s.fecha_vuelo.isoformat()


def _distribucion(raiz, ctx: Contexto):
    s, p = ctx.solicitud, ctx.propuesta
    dist = _el(_el(raiz, "gmd:distributionInfo"), "gmd:MD_Distribution")
    formato = _el(_el(dist, "gmd:distributionFormat"), "gmd:MD_Format")
    _texto(formato, "gmd:name", s.formato_nombre.strip() or p.gdb.formato)
    _texto(formato, "gmd:version", s.formato_version.strip() or "1.0")
    distribuidor = s.organizacion if s.distribuidor.vacio() else s.distribuidor
    _parte_responsable(_el(_el(dist, "gmd:distributor"), "gmd:MD_Distributor"), "gmd:distributorContact",
                       distribuidor, "distributor")
    opciones_ = _el(_el(dist, "gmd:transferOptions"), "gmd:MD_DigitalTransferOptions")
    _valor(opciones_, "gmd:transferSize", "gco:Real", _num(max(p.gdb.tamano_mb, 0.01), 2))  # megabytes
    if s.enlace_descarga.strip():
        recurso = _el(_el(opciones_, "gmd:onLine"), "gmd:CI_OnlineResource")
        _el(_el(recurso, "gmd:linkage"), "gmd:URL").text = s.enlace_descarga.strip()
        _texto(recurso, "gmd:name", p.nombre)
        _codigo(recurso, "gmd:function", "CI_OnLineFunctionCode", "download")


def _calidad(raiz, ctx: Contexto):
    s = ctx.solicitud
    calidad = _el(_el(raiz, "gmd:dataQualityInfo"), "gmd:DQ_DataQuality")
    _codigo(_el(_el(calidad, "gmd:scope"), "gmd:DQ_Scope"), "gmd:level", "MD_ScopeCode", "dataset")
    for inf in s.informes:
        _informe(calidad, inf)
    linaje = _el(_el(calidad, "gmd:lineage"), "gmd:LI_Lineage")
    _texto(linaje, "gmd:statement", ctx.declaracion)
    for paso in s.pasos_proceso:
        if paso.descripcion.strip():
            li = _el(_el(linaje, "gmd:processStep"), "gmd:LI_ProcessStep")
            _texto(li, "gmd:description", paso.descripcion)
            if paso.fecha:
                _valor(li, "gmd:dateTime", "gco:DateTime", f"{paso.fecha.isoformat()}T00:00:00")
    fuente = _el(_el(linaje, "gmd:source"), "gmd:LI_Source")
    _texto(fuente, "gmd:description", descripcion_fuente(s))


def construir(ctx: Contexto) -> etree._Element:
    s = ctx.solicitud
    raiz = etree.Element(_q("gmd:MD_Metadata"), nsmap=NSMAP)
    raiz.set(_q("xsi:schemaLocation"), f"{GMD} http://schemas.opengis.net/iso/19139/20070417/gmd/gmd.xsd")
    _texto(raiz, "gmd:fileIdentifier", ctx.identificador)
    _idioma(raiz)
    _codigo(raiz, "gmd:characterSet", "MD_CharacterSetCode", "utf8")
    _codigo(raiz, "gmd:hierarchyLevel", "MD_ScopeCode", "dataset")
    _texto(raiz, "gmd:hierarchyLevelName", "Conjunto de datos")
    _parte_responsable(raiz, "gmd:contact", s.organizacion, "pointOfContact")
    _fecha(raiz, "gmd:dateStamp", ctx.fecha_metadato)
    _texto(raiz, "gmd:metadataStandardName", NORMA)
    _texto(raiz, "gmd:metadataStandardVersion", NORMA_VERSION)
    _representacion_espacial(raiz, ctx.propuesta.gdb)
    _sistema_referencia(raiz, ctx)
    _identificacion(raiz, ctx)
    _distribucion(raiz, ctx)
    _calidad(raiz, ctx)
    _codigo(_el(_el(raiz, "gmd:metadataMaintenance"), "gmd:MD_MaintenanceInformation"),
            "gmd:maintenanceAndUpdateFrequency", "MD_MaintenanceFrequencyCode", s.frecuencia_mantenimiento)
    return raiz


# ------------------------------------------------------------------ miniatura
_COLORES = [(31, 119, 180), (44, 160, 44), (214, 39, 40), (148, 103, 189), (140, 86, 75), (227, 119, 194),
            (23, 190, 207), (188, 189, 34), (255, 127, 14), (90, 90, 90)]
MAX_ENTIDADES_DIBUJO = 60_000  # por capa
# Color por tema según el nombre de la capa del modelo de cartografía básica: (palabras, color, con relleno).
_TEMAS_DIBUJO = [
    (("mdanmu", "manzan", "depart", "llimit", "fronte", "indice", "limite"), (150, 150, 150), False),
    (("bosque", "zverde", "mangla", "cobert"), (76, 153, 76), True),
    (("drenaj", "dagua", "humeda", "lcoste", "isla", "hidro"), (51, 133, 214), True),
    (("cnivel", "ldterr", "mrterr"), (176, 122, 66), True),
    (("constr", "edific", "cerca", "muro"), (196, 98, 45), True),
    (("via", "vferre", "ciclor", "puente", "tunel", "telefe", "pista"), (70, 70, 70), True),
]
_SIN_DIBUJO = ("ngeogr",)  # los topónimos son texto: como puntos solo ensucian la vista


def _estilo_capa(nombre: str, indice: int) -> tuple[tuple[int, int, int], bool]:
    n = nombre.lower()
    for palabras, color, relleno in _TEMAS_DIBUJO:
        if any(n.startswith(p) for p in palabras):
            return color, relleno
    return _COLORES[indice % len(_COLORES)], True


def caja_del_limite(limite: InfoLimite, gdb: InfoGdb) -> tuple[float, float, float, float] | None:
    """Rectángulo del límite en el sistema de la base de datos, con 5 % de margen."""
    caja = None
    if limite.epsg and gdb.epsg and limite.epsg == gdb.epsg:
        caja = limite.limites_nativos
    elif gdb.epsg:
        try:
            t = pyproj.Transformer.from_crs(4326, gdb.epsg, always_xy=True)
            caja = t.transform_bounds(limite.oeste, limite.sur, limite.este, limite.norte)
        except Exception:
            caja = None
    caja = caja or gdb.limites
    if not caja:
        return None
    xmin, ymin, xmax, ymax = caja
    mx, my = (xmax - xmin) * 0.05 or 1.0, (ymax - ymin) * 0.05 or 1.0
    return xmin - mx, ymin - my, xmax + mx, ymax + my


def generar_miniatura(gdb: InfoGdb, destino: str | Path, caja: tuple[float, float, float, float],
                      lado: int = 1024) -> tuple[Path, list[str]]:
    """Dibujo simple de las capas (polígonos, líneas y puntos, un color por capa) recortado a `caja`.

    No reproduce la simbología cartográfica del .stylx de ArcGIS: es una vista general del contenido.
    """
    from PIL import Image, ImageDraw

    xmin, ymin, xmax, ymax = caja
    k = lado / max(xmax - xmin, ymax - ymin)
    ancho, alto = max(1, round((xmax - xmin) * k)), max(1, round((ymax - ymin) * k))
    imagen = Image.new("RGB", (ancho, alto), (255, 255, 255))
    dibujo = ImageDraw.Draw(imagen, "RGBA")
    adv: list[str] = []

    def pixeles(geom) -> list[tuple[float, float]]:
        c = shapely.get_coordinates(geom)
        return list(zip(((c[:, 0] - xmin) * k).tolist(), ((ymax - c[:, 1]) * k).tolist()))

    orden = {"surface": 0, "curve": 1, "point": 2}
    capas = [c for c in gdb.capas if _tipo_objeto(c.geometria) and c.entidades
             and not any(x in c.nombre.lower() for x in _NO_DIBUJAR) and c.nombre.lower() not in _SIN_DIBUJO]
    capas.sort(key=lambda c: orden[_tipo_objeto(c.geometria)])
    recortadas = 0
    for i, capa in enumerate(capas):
        color, relleno = _estilo_capa(capa.nombre, i)
        try:
            _m, _f, wkb, _d = pyogrio.raw.read(gdb.ruta, layer=capa.nombre, columns=[], bbox=caja,
                                               max_features=MAX_ENTIDADES_DIBUJO)
            geoms = shapely.force_2d(shapely.from_wkb(wkb, on_invalid="ignore"))
        except Exception as e:
            adv.append(f"No se pudo dibujar la capa {capa.nombre} ({e}).")
            continue
        recortadas += len(geoms) >= MAX_ENTIDADES_DIBUJO
        tipo = _tipo_objeto(capa.geometria)
        for geom in geoms:
            if geom is None or geom.is_empty:
                continue
            for parte in shapely.get_parts(geom):
                if tipo == "surface" and parte.geom_type == "Polygon":
                    pts = pixeles(parte.exterior)
                    if len(pts) >= 3:
                        dibujo.polygon(pts, fill=color + (70,) if relleno else None, outline=color + (255,))
                elif tipo == "curve" and parte.geom_type in ("LineString", "LinearRing"):
                    pts = pixeles(parte)
                    if len(pts) >= 2:
                        dibujo.line(pts, fill=color + (255,), width=1)
                elif tipo == "point" and parte.geom_type == "Point":
                    (x, y), = pixeles(parte)
                    dibujo.ellipse((x - 2, y - 2, x + 2, y + 2), fill=color + (255,))
    if recortadas:
        adv.append(f"La miniatura dibuja como máximo {textos.numero(MAX_ENTIDADES_DIBUJO, 0)} entidades por capa; "
                   f"{recortadas} capa(s) tienen más.")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino, "PNG", optimize=True)
    return destino, adv


# ------------------------------------------------------------------ proceso
def generar(s: Solicitud) -> Resultado:
    if s.organizacion.vacio():
        raise ErrorEntrada("Indique al menos el nombre de la organización responsable.")
    carpeta = preparar_carpeta(s.carpeta_salida)

    p = proponer(s)
    s = s.model_copy(update={"proposito": p.proposito})
    adv = list(p.advertencias)
    base = _nombre_archivo(p.nombre)
    ruta_xml = carpeta / f"{base}.xml"

    ruta_miniatura = None
    if s.miniatura:
        try:
            caja = caja_del_limite(p.limite, p.gdb)
            if caja is None:
                raise ValueError("no se conoce la extensión de los datos")
            ruta_miniatura, avisos = generar_miniatura(p.gdb, carpeta / f"{base}_miniatura.png", caja)
            adv += avisos
        except Exception as e:
            adv.append(f"No se pudo generar la miniatura ({e}); el metadato se generó sin ella.")

    ctx = Contexto(
        solicitud=s, propuesta=p,
        identificador=str(uuid.uuid4()) if s.identificador_uuid else base,
        titulo=s.titulo.strip() or p.titulo,
        resumen=s.resumen.strip() or p.resumen,
        declaracion=s.declaracion_calidad.strip() or p.declaracion,
        version_epsg=_version_epsg(),
        fecha_metadato=s.fecha_metadato or date.today(),
        fecha_creacion=s.fecha_creacion or s.fecha_vuelo,
        miniatura=ruta_miniatura.name if ruta_miniatura else None,
    )
    xml = serializar(construir(ctx))
    ruta_xml.write_bytes(xml)

    ruta_pdf = None
    if s.pdf:
        try:
            from ..pdf_gdb import generar_pdf
            ruta_pdf = generar_pdf(xml, carpeta / f"{base}.pdf", p.gdb, ruta_miniatura)
        except PermissionError:
            adv.append(f"No se pudo escribir {base}.pdf: ciérrelo si está abierto en otro programa y genere de nuevo.")
        except Exception as e:
            adv.append(f"No se pudo generar el PDF ({e}); el metadato XML sí se generó.")
    return Resultado(ruta_xml, ruta_miniatura, ruta_pdf, xml, validar_xml(xml), p, adv)

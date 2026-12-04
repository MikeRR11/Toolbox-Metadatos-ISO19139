"""Metadato ISO 19139 de un Modelo Digital de Terreno (MDT).

Reutiliza el constructor de la ortoimagen (el MDT también es un ráster georrectificado) y ajusta
lo propio del producto: nombre `MDT{malla}_{DIVIPOLA}_{AAAAMMDD}`, textos, forma de presentación,
contenido (elevación en metros en vez de niveles digitales) y descripción de la fuente.
La lógica de referencia es GENERACION_EXTERNOS_MDT.py del IGAC y `Metadato_MDT` del toolbox.
"""
from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from pydantic import Field

from .. import modelos, textos
from ..constructor import NSMAP, Contexto, construir, serializar
from ..divipola import Ubicacion, resolver
from .. import sistema
from ..generador import (ErrorEntrada, Propuesta, Resultado, _nombre_archivo, _version_epsg, ajustar_a_proyecto,
                         nombre_de_archivo, preparar_carpeta, proposito_efectivo)
from ..limite import leer_limite, solapa_con_raster
from ..miniatura import MiniaturaRequiereConfirmacion, generar_miniatura
from ..raster import InfoRaster, leer_raster
from ..validador import validar_xml

# Espaciado máximo de la malla (m) -> denominador de la escala aplicable (tabla de los aplicativos del IGAC).
MALLA_A_ESCALA = [(1, 1000), (2, 2000), (5, 5000), (10, 10000), (25, 25000), (50, 50000), (100, 100000)]
MEGAPIXELES_ESTADISTICAS = 400  # por encima no se recorre el ráster para calcular mínimo y máximo

PROPOSITO = (
    "Servir como insumo básico para la realización de estudios suburbanos y rurales como análisis de riesgos y amenazas, "
    "análisis hidrológicos, planificación de ordenación y manejo ambiental, ordenamiento territorial, deslindes, "
    "análisis espacial, entre otros."
)
PALABRAS_CLAVE = ["Modelo Digital de Terreno", "MDT", "Topografía", "Cartografía Básica"]


def categorias_por_defecto() -> list[str]:
    """Las de los registros de MDT del catálogo ICDE."""
    return Solicitud.model_fields["categorias"].get_default(call_default_factory=True)


class Solicitud(modelos.Solicitud):
    """Entradas del formulario de MDT: las de la ortoimagen más lo propio del modelo de elevación."""

    puntos_lidar: bool = False  # True = generado con puntos LIDAR; False = a partir de imágenes
    estadisticas: bool = True  # calcular elevación mínima y máxima si el ráster no las trae
    proposito: str = PROPOSITO
    palabras_clave: list[str] = Field(default_factory=lambda: list(PALABRAS_CLAVE))
    categorias: list[str] = Field(default_factory=lambda: ["elevation", "boundaries", "environment", "geoscientificInformation", "imageryBaseMapsEarthCover", "location", "planningCadastre"])
    triangulacion: bool = False


# ------------------------------------------------------------------ textos
def malla_texto(malla_m: float) -> str:
    """1.0 -> '1'; 0.5 -> '0,5'."""
    return str(int(round(malla_m))) if abs(malla_m - round(malla_m)) < 0.005 else textos.numero(malla_m, 2).rstrip("0")


def escala_por_malla(malla_m: float) -> int | None:
    for umbral, denominador in MALLA_A_ESCALA:
        if malla_m <= umbral + 0.005:
            return denominador
    return None


def nombre_producto(malla_m: float, divipola: str, fecha: date) -> str:
    malla = malla_texto(malla_m).replace(",", "p")
    return f"MDT{malla}_{divipola}_{fecha:%Y%m%d}"


def titulo(u: Ubicacion, malla_m: float, fecha: date) -> str:
    partes = ["Modelo Digital de Terreno", *textos.partes_ubicacion(u)]
    partes += [f"Malla {malla_texto(malla_m)} m", f"Año {fecha.year}"]
    return ". ".join(partes)


def _unidad(malla_m: float) -> str:
    return "metro" if malla_texto(malla_m) == "1" else "metros"


def _insumo(puntos_lidar: bool) -> str:
    return "puntos LIDAR provenientes del sensor" if puntos_lidar else "imágenes provenientes del sensor"


def resumen(u: Ubicacion, malla_m: float, area_ha: float, sensor: str, puntos_lidar: bool, inicio: date,
            fin: date | None = None, escala: int | None = None, sistema_local: str | None = None) -> str:
    aplicable = f", aplicable para cartografía a escala {textos.escala_texto(escala)}" if escala else ""
    capturados = "capturados" if puntos_lidar else "capturadas"
    return (
        "El modelo digital del terreno corresponde a una malla regular de puntos o celdas ráster espaciadas cada "
        f"{malla_texto(malla_m)} {_unidad(malla_m)}{aplicable}. "
        f"Este producto contiene información {textos.ubicacion_frase(u)}, República de Colombia. "
        f"Tiene una extensión de {textos.numero(area_ha)} hectáreas. "
        f"El proceso se realizó con {_insumo(puntos_lidar)} {sensor}, {capturados} {textos.periodo_vuelo(inicio, fin)}."
        + textos.frase_sistema_local(sistema_local)
    )


def declaracion_linaje(nombre: str, u: Ubicacion, malla_m: float, area_ha: float, sensor: str, puntos_lidar: bool,
                       inicio: date, fin: date | None, crs_nombre: str, epsg: int | None,
                       sistema_local: str | None = None) -> str:
    """Declaración neutra: describe el producto sin afirmar aprobaciones que nadie ha dado."""
    crs = sistema.frase(crs_nombre, epsg, sistema_local)
    return (
        f"Modelo Digital de Terreno {nombre} {textos.ubicacion_frase(u)}, con una malla de {malla_texto(malla_m)} "
        f"{_unidad(malla_m)} y una extensión de {textos.numero(area_ha)} hectáreas, generado a partir de "
        f"{_insumo(puntos_lidar)} {sensor} {textos.periodo_vuelo(inicio, fin)}. "
        f"El producto está referido al sistema de referencia {crs}."
    )


def descripcion_fuente(sensor: str, puntos_lidar: bool, inicio: date, fin: date | None) -> str:
    que = "Puntos LIDAR capturados" if puntos_lidar else "Imágenes capturadas"
    return f"{que} con el sensor {sensor} {textos.periodo_vuelo(inicio, fin)}."


# ------------------------------------------------------------------ lectura
def rango_elevacion(ruta: str | Path) -> tuple[float, float] | None:
    """Elevación mínima y máxima leyendo el ráster por bloques (ignora los valores sin dato)."""
    minimo, maximo = np.inf, -np.inf
    with rasterio.open(ruta) as ds:
        for _, ventana in ds.block_windows(1):
            bloque = ds.read(1, window=ventana, masked=True)
            if bloque.count():
                minimo, maximo = min(minimo, float(bloque.min())), max(maximo, float(bloque.max()))
    return (minimo, maximo) if np.isfinite(minimo) and np.isfinite(maximo) else None


def _raster_de_elevacion(raster: InfoRaster, calcular: bool, adv: list[str]) -> InfoRaster:
    """Ajusta la descripción de la banda: nombre «Elevación» y rango real en vez del rango del tipo de dato."""
    if not raster.bandas:
        return raster
    if len(raster.bandas) > 1:
        adv.append(f"El ráster tiene {len(raster.bandas)} bandas; un MDT suele tener una sola. Se describe la primera.")
    banda = raster.bandas[0]
    minimo, maximo = (banda.minimo, banda.maximo) if banda.origen_rango == "estadísticas" else (None, None)
    if minimo is None and calcular:
        if raster.megapixeles > MEGAPIXELES_ESTADISTICAS:
            adv.append(f"El ráster tiene {textos.numero(raster.megapixeles, 0)} megapíxeles y no trae estadísticas: "
                       "no se calcularon la elevación mínima y máxima.")
        else:
            rango = rango_elevacion(raster.ruta)
            if rango:
                minimo, maximo = rango
            else:
                adv.append("El ráster no tiene celdas con dato: no se informan elevación mínima ni máxima.")
    return replace(raster, bandas=[replace(banda, nombre="Elevación", minimo=minimo, maximo=maximo)])


# ------------------------------------------------------------------ proceso
def proponer(s: Solicitud) -> Propuesta:
    """Lee los insumos y arma nombre, título, resumen y linaje. No escribe nada."""
    adv: list[str] = []
    raster = leer_raster(s.raster)
    limite = leer_limite(s.limite, s.capa_limite)
    ubicacion = resolver(s.departamento, s.municipio, s.centro_poblado, s.proyecto, s.tipo_proyecto)
    limite, adv = ajustar_a_proyecto(ubicacion, limite, list(raster.advertencias) + list(limite.advertencias))
    if not raster.crs_proyectado:
        raise ErrorEntrada("El MDT debe estar en un sistema de referencia proyectado (metros) para conocer el tamaño de la malla.")
    if raster.bandas and np.dtype(raster.bandas[0].tipo).kind == "u" and raster.bandas[0].bits <= 8:
        adv.append("El ráster es de 8 bits sin signo: revise que sea un modelo de elevación y no una imagen.")

    if s.fecha_vuelo > date.today():
        adv.append("La fecha de captura es posterior a hoy.")
    if s.fecha_vuelo_fin and s.fecha_vuelo_fin < s.fecha_vuelo:
        raise ErrorEntrada("La fecha final de captura es anterior a la inicial.")
    if solapa_con_raster(limite, raster.epsg, raster.limites) is False:
        adv.append("El polígono límite no se superpone con la extensión del MDT: revise que correspondan al mismo proyecto.")

    malla = raster.gsd_cm / 100
    nombre = s.nombre_producto.strip() or (nombre_de_archivo(s.raster) if ubicacion.es_proyecto else
                                           nombre_producto(malla, ubicacion.codigo, s.fecha_vuelo))
    escala = s.escala or escala_por_malla(malla)
    if escala is None:
        adv.append(f"La malla ({malla_texto(malla)} m) supera la tabla de escalas; no se declara escala aplicable.")
    raster = _raster_de_elevacion(raster, s.estadisticas, adv)

    return Propuesta(
        raster=raster, limite=limite, ubicacion=ubicacion, nombre=nombre,
        titulo=titulo(ubicacion, malla, s.fecha_vuelo),
        resumen=resumen(ubicacion, malla, limite.area_ha, s.sensor, s.puntos_lidar, s.fecha_vuelo, s.fecha_vuelo_fin, escala,
                        raster.crs_descripcion),
        declaracion=declaracion_linaje(nombre, ubicacion, malla, limite.area_ha, s.sensor, s.puntos_lidar,
                                       s.fecha_vuelo, s.fecha_vuelo_fin, raster.crs_nombre, raster.epsg,
                                       raster.crs_descripcion),
        escala=textos.escala_texto(escala) if escala else None, escala_denominador=escala,
        nombres_bandas=[b.nombre for b in raster.bandas],
        ciclos_compresion=s.ciclos_compresion if s.ciclos_compresion is not None else (1 if raster.compresion_con_perdida else 0),
        advertencias=adv, proposito=proposito_efectivo(s, ubicacion, PROPOSITO),
    )


def _q(nombre: str) -> str:
    prefijo, _, local = nombre.partition(":")
    return f"{{{NSMAP[prefijo]}}}{local}"


def _adaptar(raiz, s: Solicitud) -> None:
    """Cambia en el árbol de la ortoimagen lo que es distinto en un MDT."""
    def uno(ruta: str):
        r = raiz.xpath(ruta, namespaces=NSMAP)
        return r[0] if r else None

    forma = uno(".//gmd:presentationForm/gmd:CI_PresentationFormCode")
    if forma is not None:
        forma.set("codeListValue", "modelDigital")
        forma.text = "modelDigital"
    vista = uno(".//gmd:graphicOverview/gmd:MD_BrowseGraphic/gmd:fileDescription/gco:CharacterString")
    if vista is not None:
        vista.text = "Vista previa del modelo digital de terreno"

    atributo = uno(".//gmd:MD_ImageDescription/gmd:attributeDescription/gco:RecordType")
    if atributo is not None:
        atributo.text = "Elevación del terreno en metros"
    contenido = uno(".//gmd:MD_ImageDescription/gmd:contentType/gmd:MD_CoverageContentTypeCode")
    if contenido is not None:
        contenido.set("codeListValue", "physicalMeasurement")
        contenido.text = "physicalMeasurement"
    for unidad in raiz.xpath(".//gmd:MD_Band/gmd:units/gml:UnitDefinition", namespaces=NSMAP):
        for hijo, valor in (("gml:identifier", "metro"), ("gml:catalogSymbol", "m")):
            nodo = unidad.find(_q(hijo))
            if nodo is not None:
                nodo.text = valor

    fuente = uno(".//gmd:lineage/gmd:LI_Lineage/gmd:source/gmd:LI_Source/gmd:description/gco:CharacterString")
    if fuente is not None:
        fuente.text = descripcion_fuente(s.sensor, s.puntos_lidar, s.fecha_vuelo, s.fecha_vuelo_fin)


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
            ruta_miniatura = generar_miniatura(s.raster, carpeta / f"{base}_miniatura.png", forzar=s.forzar_miniatura)
        except MiniaturaRequiereConfirmacion:
            raise
        except Exception as e:
            adv.append(f"No se pudo generar la miniatura ({e}); el metadato se generó sin ella.")

    ctx = Contexto(
        solicitud=s, raster=p.raster, limite=p.limite, ubicacion=p.ubicacion, nombre=p.nombre,
        identificador=str(uuid.uuid4()) if s.identificador_uuid else base,
        titulo=s.titulo.strip() or p.titulo,
        resumen=s.resumen.strip() or p.resumen,
        declaracion=s.declaracion_calidad.strip() or p.declaracion,
        nombres_bandas=p.nombres_bandas, ciclos_compresion=p.ciclos_compresion, escala=p.escala_denominador,
        version_epsg=_version_epsg(),
        fecha_metadato=s.fecha_metadato or date.today(),
        fecha_creacion=s.fecha_creacion or s.fecha_vuelo,
        miniatura=ruta_miniatura.name if ruta_miniatura else None,
    )
    raiz = construir(ctx)
    _adaptar(raiz, s)
    xml = serializar(raiz)
    ruta_xml.write_bytes(xml)

    ruta_pdf = None
    if s.pdf:
        try:
            from ..pdf import generar_pdf
            ruta_pdf = generar_pdf(xml, carpeta / f"{base}.pdf", p.raster, ruta_miniatura)
        except PermissionError:
            adv.append(f"No se pudo escribir {base}.pdf: ciérrelo si está abierto en otro programa y genere de nuevo.")
        except Exception as e:
            adv.append(f"No se pudo generar el PDF ({e}); el metadato XML sí se generó.")
    return Resultado(ruta_xml, ruta_miniatura, ruta_pdf, xml, validar_xml(xml), p, adv)

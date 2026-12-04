"""Orquesta el proceso: leer ráster y límite, redactar textos, construir, guardar y validar."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from . import textos
from .constructor import Contexto, construir, serializar
from .divipola import Ubicacion, resolver
from .limite import InfoLimite, leer_limite, solapa_con_raster
from .miniatura import MiniaturaRequiereConfirmacion, generar_miniatura
from .modelos import Solicitud
from .raster import InfoRaster, leer_raster
from .validador import Reporte, validar_xml


class ErrorEntrada(ValueError):
    pass


@dataclass
class Propuesta:
    """Valores calculados y textos propuestos antes de generar."""
    raster: InfoRaster
    limite: InfoLimite
    ubicacion: Ubicacion
    nombre: str
    titulo: str
    resumen: str
    declaracion: str
    escala: str | None
    escala_denominador: int | None
    nombres_bandas: list[str]
    ciclos_compresion: int | None
    advertencias: list[str] = field(default_factory=list)
    proposito: str = ""


@dataclass
class Resultado:
    ruta_xml: Path
    ruta_miniatura: Path | None
    ruta_pdf: Path | None
    xml: bytes
    reporte: Reporte
    propuesta: Propuesta
    advertencias: list[str]


def _version_epsg() -> str | None:
    try:
        import pyproj
        return pyproj.database.get_database_metadata("EPSG.VERSION")
    except Exception:
        return None


def ajustar_a_proyecto(u: Ubicacion, limite: InfoLimite, advertencias: list[str]) -> tuple[InfoLimite, list[str]]:
    """En una ubicación de tipo proyecto el sistema local no es un defecto y el área se da en ese sistema."""
    if not u.es_proyecto:
        return limite, advertencias
    advertencias = [a for a in advertencias if "se esperaba EPSG" not in a and "se reproyectó para calcular el área" not in a]
    if limite.area_nativa_ha:
        limite = replace(limite, area_ha=limite.area_nativa_ha)
    return limite, advertencias


def proposito_efectivo(s, u: Ubicacion, por_defecto: str = "") -> str:
    """En un proyecto, si el propósito está vacío o es el genérico del producto, se redacta para el proyecto."""
    actual = (s.proposito or "").strip()
    return textos.proposito_proyecto(u) if u.es_proyecto and actual in ("", por_defecto.strip()) else actual


def nombre_de_archivo(ruta: str) -> str:
    """Nombre propio del producto de un proyecto: el del archivo, sin extensión."""
    return Path(ruta).stem


def proponer(s: Solicitud) -> Propuesta:
    """Lee los insumos (solo cabeceras) y arma nombre, título, resumen y linaje."""
    raster = leer_raster(s.raster)
    limite = leer_limite(s.limite, s.capa_limite)
    ubicacion = resolver(s.departamento, s.municipio, s.centro_poblado, s.proyecto, s.tipo_proyecto)
    limite, adv = ajustar_a_proyecto(ubicacion, limite, list(raster.advertencias) + list(limite.advertencias))

    if s.fecha_vuelo > date.today():
        adv.append("La fecha del vuelo es posterior a hoy.")
    if s.fecha_vuelo_fin and s.fecha_vuelo_fin < s.fecha_vuelo:
        raise ErrorEntrada("La fecha final del vuelo es anterior a la inicial.")
    if solapa_con_raster(limite, raster.epsg, raster.limites) is False:
        adv.append("El polígono límite no se superpone con la extensión de la ortoimagen: revise que correspondan al mismo proyecto.")

    nombre = s.nombre_producto.strip() or (nombre_de_archivo(s.raster) if ubicacion.es_proyecto else
                                           textos.nombre_producto(raster.gsd_cm, ubicacion.codigo, s.fecha_vuelo))
    escala = s.escala or (textos.escala_por_gsd(raster.gsd_cm) if raster.crs_proyectado else None)
    if raster.crs_proyectado and escala is None:
        adv.append(f"El GSD ({textos.gsd_texto(raster.gsd_cm)} cm) supera la tabla de escalas; no se declara escala aplicable.")

    nombres = [n.strip() for n in s.nombres_bandas if n.strip()]
    if len(nombres) != len(raster.bandas):
        if nombres:
            adv.append(f"Se indicaron {len(nombres)} nombres de banda pero la imagen tiene {len(raster.bandas)}; "
                       "se usaron los nombres detectados.")
        nombres = [b.nombre for b in raster.bandas]

    ciclos = s.ciclos_compresion
    if ciclos is None:
        ciclos = 1 if raster.compresion_con_perdida else 0

    return Propuesta(
        raster=raster, limite=limite, ubicacion=ubicacion, nombre=nombre,
        titulo=textos.titulo(ubicacion, raster.gsd_cm, s.fecha_vuelo),
        resumen=textos.resumen(ubicacion, raster.gsd_cm, limite.area_ha, s.sensor, s.fecha_vuelo, s.fecha_vuelo_fin, escala,
                               raster.crs_descripcion),
        declaracion=textos.declaracion_linaje(nombre, ubicacion, raster.gsd_cm, limite.area_ha, s.sensor,
                                              s.fecha_vuelo, s.fecha_vuelo_fin, raster.crs_nombre, raster.epsg,
                                              raster.crs_descripcion),
        escala=textos.escala_texto(escala) if escala else None, escala_denominador=escala,
        nombres_bandas=nombres, ciclos_compresion=ciclos, advertencias=adv,
        proposito=proposito_efectivo(s, ubicacion),
    )


def _nombre_archivo(nombre: str) -> str:
    """Orto10_15759006_20250225 -> Orto10_Metadato_15759006_20250225 (convención del toolbox)."""
    partes = nombre.split("_", 1)
    return f"{partes[0]}_Metadato_{partes[1]}" if len(partes) == 2 else f"{nombre}_Metadato"


def preparar_carpeta(ruta: str) -> Path:
    """Devuelve la carpeta de salida y la crea si no existe. Exige una ruta completa."""
    carpeta = Path(ruta.strip())
    if not carpeta.is_absolute():
        raise ErrorEntrada(f"Escriba la ruta completa de la carpeta de salida: {ruta}")
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ErrorEntrada(f"No se pudo crear la carpeta de salida: {carpeta}") from e
    return carpeta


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
    xml = serializar(construir(ctx))
    ruta_xml.write_bytes(xml)

    ruta_pdf = None
    if s.pdf:
        try:
            from .pdf import generar_pdf
            ruta_pdf = generar_pdf(xml, carpeta / f"{base}.pdf", p.raster, ruta_miniatura)
        except PermissionError:
            adv.append(f"No se pudo escribir {base}.pdf: ciérrelo si está abierto en otro programa y genere de nuevo.")
        except Exception as e:
            adv.append(f"No se pudo generar el PDF ({e}); el metadato XML sí se generó.")
    return Resultado(ruta_xml, ruta_miniatura, ruta_pdf, xml, validar_xml(xml), p, adv)

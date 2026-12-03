"""Construcción del XML ISO 19139 (gmd/gco/gml 3.2) de una ortoimagen con lxml.

El orden de los elementos sigue la secuencia que exigen los XSD oficiales; cada bloque
indica la clase ISO 19115 que implementa.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from lxml import etree

from . import textos
from .divipola import Ubicacion
from .limite import InfoLimite
from .modelos import Contacto, InformeCalidad, Solicitud
from .raster import InfoRaster

GMD = "http://www.isotc211.org/2005/gmd"
GCO = "http://www.isotc211.org/2005/gco"
GML = "http://www.opengis.net/gml/3.2"
XLINK = "http://www.w3.org/1999/xlink"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
NSMAP = {"gmd": GMD, "gco": GCO, "gml": GML, "xlink": XLINK, "xsi": XSI}

CODELISTAS = "http://standards.iso.org/iso/19139/resources/gmxCodelists.xml"
NORMA = "ISO 19139 Geographic Information - Metadata - Implementation Specification"
NORMA_VERSION = "2007"


@dataclass
class Contexto:
    """Valores ya resueltos que el constructor solo tiene que escribir."""
    solicitud: Solicitud
    raster: InfoRaster
    limite: InfoLimite
    ubicacion: Ubicacion
    nombre: str  # Orto10_15759006_20250225
    identificador: str  # fileIdentifier
    titulo: str
    resumen: str
    declaracion: str
    nombres_bandas: list[str]
    ciclos_compresion: int | None
    escala: int | None  # denominador de la escala aplicable
    version_epsg: str | None
    fecha_metadato: date
    fecha_creacion: date
    miniatura: str | None = None  # nombre del archivo PNG junto al XML


# ---------------------------------------------------------------- utilidades
def _q(nombre: str) -> str:
    prefijo, _, local = nombre.partition(":")
    return f"{{{NSMAP[prefijo]}}}{local}"


def _el(padre, nombre: str, **atributos):
    hijo = etree.SubElement(padre, _q(nombre))
    for k, v in atributos.items():
        hijo.set(_q(k) if ":" in k else k, v)
    return hijo


def _valor(padre, nombre: str, tipo: str, valor, **atributos):
    """<gmd:nombre><gco:tipo>valor</gco:tipo></gmd:nombre>"""
    contenedor = _el(padre, nombre)
    hoja = _el(contenedor, tipo, **atributos)
    hoja.text = str(valor)
    return contenedor


def _texto(padre, nombre: str, valor: str | None):
    """CharacterString; no emite nada si el valor está vacío (los elementos vacíos no aportan)."""
    if valor is not None and str(valor).strip():
        return _valor(padre, nombre, "gco:CharacterString", str(valor).strip())
    return None


def _bool(padre, nombre: str, valor: bool):
    return _valor(padre, nombre, "gco:Boolean", "true" if valor else "false")


def _fecha(padre, nombre: str, valor: date):
    return _valor(padre, nombre, "gco:Date", valor.isoformat())


def _codigo(padre, nombre: str, lista: str, valor: str):
    contenedor = _el(padre, nombre)
    hoja = _el(contenedor, f"gmd:{lista}", codeList=f"{CODELISTAS}#{lista}", codeListValue=valor,
               codeSpace="ISOTC211/19115")
    hoja.text = valor
    return contenedor


def _idioma(padre, nombre: str = "gmd:language"):
    contenedor = _el(padre, nombre)
    hoja = _el(contenedor, "gmd:LanguageCode", codeList="http://www.loc.gov/standards/iso639-2/",
               codeListValue="spa", codeSpace="ISO639-2")
    hoja.text = "spa"


def _num(valor: float, decimales: int) -> str:
    texto = f"{valor:.{decimales}f}"
    return texto.rstrip("0").rstrip(".") if "." in texto else texto


def _id_gml(prefijo: str) -> str:
    return f"{prefijo}_{uuid.uuid4().hex}"


def _unidad(padre, nombre: str, identificador: str, simbolo: str):
    """gml:UnitDefinition mínimo para MD_Band/units y DQ_QuantitativeResult/valueUnit."""
    unidad = _el(_el(padre, nombre), "gml:UnitDefinition", **{"gml:id": _id_gml("unidad")})
    ident = _el(unidad, "gml:identifier", codeSpace="http://unitsofmeasure.org/ucum")
    ident.text = identificador
    simb = _el(unidad, "gml:catalogSymbol", codeSpace="http://unitsofmeasure.org/ucum")
    simb.text = simbolo


# ------------------------------------------------------------ CI_ResponsibleParty
def _parte_responsable(padre, nombre: str, c: Contacto, rol: str):
    parte = _el(_el(padre, nombre), "gmd:CI_ResponsibleParty")
    _texto(parte, "gmd:individualName", c.persona)
    _texto(parte, "gmd:organisationName", c.organizacion)
    _texto(parte, "gmd:positionName", c.dependencia)

    tiene_direccion = any(v.strip() for v in (c.direccion, c.ciudad, c.departamento, c.codigo_postal, c.pais, c.email))
    if tiene_direccion or any(v.strip() for v in (c.telefono, c.sitio_web, c.horario, c.instrucciones)):
        contacto = _el(_el(parte, "gmd:contactInfo"), "gmd:CI_Contact")
        if c.telefono.strip():
            _texto(_el(_el(contacto, "gmd:phone"), "gmd:CI_Telephone"), "gmd:voice", c.telefono)
        if tiene_direccion:
            direccion = _el(_el(contacto, "gmd:address"), "gmd:CI_Address")
            _texto(direccion, "gmd:deliveryPoint", c.direccion)
            _texto(direccion, "gmd:city", c.ciudad)
            _texto(direccion, "gmd:administrativeArea", c.departamento)
            _texto(direccion, "gmd:postalCode", c.codigo_postal)
            if c.pais.strip():
                pais = c.pais.strip().upper()
                hoja = _el(_el(direccion, "gmd:country"), "gmd:Country", codeList=f"{CODELISTAS}#Country",
                           codeListValue=pais, codeSpace="ISO3166-1")
                hoja.text = pais
            _texto(direccion, "gmd:electronicMailAddress", c.email)
        if c.sitio_web.strip():
            recurso = _el(_el(contacto, "gmd:onlineResource"), "gmd:CI_OnlineResource")
            _el(_el(recurso, "gmd:linkage"), "gmd:URL").text = c.sitio_web.strip()
            _codigo(recurso, "gmd:function", "CI_OnLineFunctionCode", "information")
        _texto(contacto, "gmd:hoursOfService", c.horario)
        _texto(contacto, "gmd:contactInstructions", c.instrucciones)
    _codigo(parte, "gmd:role", "CI_RoleCode", rol)


# ------------------------------------------------------------ MD_Georectified
def _representacion_espacial(raiz, ctx: Contexto):
    r, s = ctx.raster, ctx.solicitud
    geo = _el(_el(raiz, "gmd:spatialRepresentationInfo"), "gmd:MD_Georectified")
    _valor(geo, "gmd:numberOfDimensions", "gco:Integer", 2)
    for eje, tamano, resolucion in (("row", r.filas, r.res_y), ("column", r.columnas, r.res_x)):
        dim = _el(_el(geo, "gmd:axisDimensionProperties"), "gmd:MD_Dimension")
        _codigo(dim, "gmd:dimensionName", "MD_DimensionNameTypeCode", eje)
        _valor(dim, "gmd:dimensionSize", "gco:Integer", tamano)
        _valor(dim, "gmd:resolution", "gco:Measure", _num(resolucion, 6), uom="m" if r.crs_proyectado else "deg")
    _codigo(geo, "gmd:cellGeometry", "MD_CellGeometryCode", "area")
    _bool(geo, "gmd:transformationParameterAvailability", s.parametros_transformacion)
    _bool(geo, "gmd:checkPointAvailability", s.puntos_control)
    if s.puntos_control:
        _texto(geo, "gmd:checkPointDescription", s.descripcion_puntos_control or "Puntos de control en terreno.")
    srs = f"EPSG:{r.epsg}" if r.epsg else None
    decimales = 4 if r.crs_proyectado else 8

    def punto(nombre, xy):
        atributos = {"gml:id": _id_gml("punto")}
        if srs:
            atributos.update(srsName=srs, srsDimension="2")
        p = _el(_el(geo, nombre), "gml:Point", **atributos)
        _el(p, "gml:pos").text = f"{xy[0]:.{decimales}f} {xy[1]:.{decimales}f}"

    for esquina in r.esquinas:  # superior izq., superior der., inferior der., inferior izq.
        punto("gmd:cornerPoints", esquina)
    punto("gmd:centerPoint", r.centro)
    _el(_el(geo, "gmd:pointInPixel"), "gmd:MD_PixelOrientationCode").text = r.punto_en_pixel
    if s.remuestreo.strip():
        _texto(geo, "gmd:transformationDimensionDescription", f"Remuestreo: {s.remuestreo.strip()}")


# ------------------------------------------------------------ MD_ReferenceSystem
def _sistema_referencia(raiz, ctx: Contexto):
    r = ctx.raster
    ident = _el(_el(_el(_el(raiz, "gmd:referenceSystemInfo"), "gmd:MD_ReferenceSystem"),
                    "gmd:referenceSystemIdentifier"), "gmd:RS_Identifier")
    if r.epsg:
        _texto(ident, "gmd:code", str(r.epsg))
        _texto(ident, "gmd:codeSpace", "EPSG")
        _texto(ident, "gmd:version", ctx.version_epsg)
    else:
        _texto(ident, "gmd:code", r.crs_nombre)


# ------------------------------------------------------------ MD_DataIdentification
def _identificacion(raiz, ctx: Contexto):
    s, r, lim, u = ctx.solicitud, ctx.raster, ctx.limite, ctx.ubicacion
    ident = _el(_el(raiz, "gmd:identificationInfo"), "gmd:MD_DataIdentification")

    # citation / CI_Citation
    cita = _el(_el(ident, "gmd:citation"), "gmd:CI_Citation")
    _texto(cita, "gmd:title", ctx.titulo)
    _texto(cita, "gmd:alternateTitle", ctx.nombre)
    for fecha, tipo in ((ctx.fecha_creacion, "creation"), (s.fecha_publicacion, "publication"), (s.fecha_revision, "revision")):
        if fecha:
            ci_fecha = _el(_el(cita, "gmd:date"), "gmd:CI_Date")
            _fecha(ci_fecha, "gmd:date", fecha)
            _codigo(ci_fecha, "gmd:dateType", "CI_DateTypeCode", tipo)
    _texto(_el(_el(cita, "gmd:identifier"), "gmd:MD_Identifier"), "gmd:code", ctx.nombre)
    _parte_responsable(cita, "gmd:citedResponsibleParty", s.organizacion, s.rol_organizacion)
    if not s.propietario.vacio():
        _parte_responsable(cita, "gmd:citedResponsibleParty", s.propietario, s.rol_propietario)
    _codigo(cita, "gmd:presentationForm", "CI_PresentationFormCode", "imageDigital")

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
        _texto(grafico, "gmd:fileDescription", "Vista previa de la ortoimagen")
        _texto(grafico, "gmd:fileType", "PNG")

    # descriptiveKeywords: lugar y tema, una palabra por elemento keyword
    for palabras, tipo in ((textos.palabras_lugar(u), "place"), ([p.strip() for p in s.palabras_clave if p.strip()], "theme")):
        if palabras:
            claves = _el(_el(ident, "gmd:descriptiveKeywords"), "gmd:MD_Keywords")
            for palabra in palabras:
                _texto(claves, "gmd:keyword", palabra)
            _codigo(claves, "gmd:type", "MD_KeywordTypeCode", tipo)

    # resourceConstraints
    limitacion = textos.limitacion_escala(ctx.escala) if s.limitacion_escala else None
    if limitacion:
        _texto(_el(_el(ident, "gmd:resourceConstraints"), "gmd:MD_Constraints"), "gmd:useLimitation", limitacion)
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

    _codigo(ident, "gmd:spatialRepresentationType", "MD_SpatialRepresentationTypeCode", "grid")
    if r.crs_proyectado:
        _valor(_el(_el(ident, "gmd:spatialResolution"), "gmd:MD_Resolution"), "gmd:distance", "gco:Distance",
               _num(r.gsd_cm / 100, 4), uom="m")
    escala = ctx.escala
    if escala:
        fraccion = _el(_el(_el(_el(ident, "gmd:spatialResolution"), "gmd:MD_Resolution"), "gmd:equivalentScale"),
                       "gmd:MD_RepresentativeFraction")
        _valor(fraccion, "gmd:denominator", "gco:Integer", escala)
    _idioma(ident)
    _codigo(ident, "gmd:characterSet", "MD_CharacterSetCode", "utf8")
    for categoria in s.categorias:
        _el(_el(ident, "gmd:topicCategory"), "gmd:MD_TopicCategoryCode").text = categoria
    _texto(ident, "gmd:environmentDescription", s.software)

    # extent / EX_Extent: rectángulo WGS 84, código DIVIPOLA y fecha(s) del vuelo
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


# ------------------------------------------------------------ MD_ImageDescription
def _contenido(raiz, ctx: Contexto):
    s, r = ctx.solicitud, ctx.raster
    imagen = _el(_el(raiz, "gmd:contentInfo"), "gmd:MD_ImageDescription")
    _valor(imagen, "gmd:attributeDescription", "gco:RecordType", "Niveles digitales")
    _codigo(imagen, "gmd:contentType", "MD_CoverageContentTypeCode", "image")
    for banda, nombre in zip(r.bandas, ctx.nombres_bandas):  # un <dimension> por banda
        md = _el(_el(imagen, "gmd:dimension"), "gmd:MD_Band")
        miembro = _el(_el(md, "gmd:sequenceIdentifier"), "gco:MemberName")
        _valor(miembro, "gco:aName", "gco:CharacterString", nombre)
        tipo = _el(_el(miembro, "gco:attributeType"), "gco:TypeName")
        _valor(tipo, "gco:aName", "gco:CharacterString", banda.tipo)
        _texto(md, "gmd:descriptor", f"Banda {banda.indice}: {nombre}")
        if banda.minimo is not None and banda.maximo is not None:
            _valor(md, "gmd:maxValue", "gco:Real", _num(banda.maximo, 4))
            _valor(md, "gmd:minValue", "gco:Real", _num(banda.minimo, 4))
            _unidad(md, "gmd:units", "Nivel digital (adimensional)", "1")
        _valor(md, "gmd:bitsPerValue", "gco:Integer", banda.bits)
    if s.nubes is not None:
        _valor(imagen, "gmd:cloudCoverPercentage", "gco:Real", _num(s.nubes, 2))
    if s.nivel_procesamiento.strip():
        _texto(_el(_el(imagen, "gmd:processingLevelCode"), "gmd:MD_Identifier"), "gmd:code", s.nivel_procesamiento)
    if ctx.ciclos_compresion is not None:
        _valor(imagen, "gmd:compressionGenerationQuantity", "gco:Integer", ctx.ciclos_compresion)
    _bool(imagen, "gmd:triangulationIndicator", s.triangulacion)
    _bool(imagen, "gmd:radiometricCalibrationDataAvailability", s.calibracion_radiometrica)
    _bool(imagen, "gmd:cameraCalibrationInformationAvailability", s.calibracion_camara)
    _bool(imagen, "gmd:filmDistortionInformationAvailability", s.distorsion_pelicula)
    _bool(imagen, "gmd:lensDistortionInformationAvailability", s.distorsion_lente)


# ------------------------------------------------------------ MD_Distribution
def _distribucion(raiz, ctx: Contexto):
    s, r = ctx.solicitud, ctx.raster
    dist = _el(_el(raiz, "gmd:distributionInfo"), "gmd:MD_Distribution")
    formato = _el(_el(dist, "gmd:distributionFormat"), "gmd:MD_Format")
    _texto(formato, "gmd:name", s.formato_nombre or "GeoTIFF")
    _texto(formato, "gmd:version", s.formato_version or "1.0")
    if r.compresion:
        calidad = f" (calidad {r.calidad_jpeg})" if r.calidad_jpeg else ""
        _texto(formato, "gmd:fileDecompressionTechnique", f"{r.compresion.upper()}{calidad}")
    distribuidor = s.organizacion if s.distribuidor.vacio() else s.distribuidor
    _parte_responsable(_el(_el(dist, "gmd:distributor"), "gmd:MD_Distributor"), "gmd:distributorContact",
                       distribuidor, "distributor")
    opciones = _el(_el(dist, "gmd:transferOptions"), "gmd:MD_DigitalTransferOptions")
    _valor(opciones, "gmd:transferSize", "gco:Real", _num(max(r.tamano_mb, 0.01), 2))  # megabytes
    if s.enlace_descarga.strip():
        recurso = _el(_el(opciones, "gmd:onLine"), "gmd:CI_OnlineResource")
        _el(_el(recurso, "gmd:linkage"), "gmd:URL").text = s.enlace_descarga.strip()
        _texto(recurso, "gmd:name", ctx.nombre)
        _codigo(recurso, "gmd:function", "CI_OnLineFunctionCode", "download")


# ------------------------------------------------------------ DQ_DataQuality
def _informe(calidad, inf: InformeCalidad):
    elem = _el(_el(calidad, "gmd:report"), f"gmd:{inf.tipo}")
    _texto(elem, "gmd:nameOfMeasure", inf.medida)
    _texto(elem, "gmd:measureDescription", inf.descripcion_medida)
    if inf.metodo_tipo:
        _codigo(elem, "gmd:evaluationMethodType", "DQ_EvaluationMethodTypeCode", inf.metodo_tipo)
    _texto(elem, "gmd:evaluationMethodDescription", inf.metodo_descripcion)
    if inf.fecha:
        _valor(elem, "gmd:dateTime", "gco:DateTime", f"{inf.fecha.isoformat()}T00:00:00")
    hay_conformidad = inf.conforme is not None
    if inf.valor is not None:
        cuant = _el(_el(elem, "gmd:result"), "gmd:DQ_QuantitativeResult")
        _unidad(cuant, "gmd:valueUnit", inf.unidad or "1", inf.unidad or "1")
        _valor(cuant, "gmd:value", "gco:Record", _num(inf.valor, 6))
    if hay_conformidad or inf.valor is None:
        conf = _el(_el(elem, "gmd:result"), "gmd:DQ_ConformanceResult")
        espec = _el(_el(conf, "gmd:specification"), "gmd:CI_Citation")
        _texto(espec, "gmd:title", inf.especificacion or inf.medida or "Especificación del producto")
        if inf.fecha_especificacion:
            ci_fecha = _el(_el(espec, "gmd:date"), "gmd:CI_Date")
            _fecha(ci_fecha, "gmd:date", inf.fecha_especificacion)
            _codigo(ci_fecha, "gmd:dateType", "CI_DateTypeCode", "publication")
        else:
            _el(espec, "gmd:date", **{"gco:nilReason": "unknown"})
        _texto(conf, "gmd:explanation", inf.explicacion or "Sin explicación adicional.")
        if inf.conforme is None:
            _el(conf, "gmd:pass", **{"gco:nilReason": "unknown"})
        else:
            _bool(conf, "gmd:pass", inf.conforme)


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
    _texto(fuente, "gmd:description", textos.descripcion_fuente(s.sensor, s.fecha_vuelo, s.fecha_vuelo_fin))


# ------------------------------------------------------------ MD_Metadata
def construir(ctx: Contexto) -> etree._Element:
    s = ctx.solicitud
    raiz = etree.Element(_q("gmd:MD_Metadata"), nsmap=NSMAP)
    raiz.set(_q("xsi:schemaLocation"),
             f"{GMD} http://schemas.opengis.net/iso/19139/20070417/gmd/gmd.xsd")
    _texto(raiz, "gmd:fileIdentifier", ctx.identificador)
    _idioma(raiz)
    _codigo(raiz, "gmd:characterSet", "MD_CharacterSetCode", "utf8")
    _codigo(raiz, "gmd:hierarchyLevel", "MD_ScopeCode", "dataset")
    _texto(raiz, "gmd:hierarchyLevelName", "Conjunto de datos")
    _parte_responsable(raiz, "gmd:contact", s.organizacion, "pointOfContact")
    _fecha(raiz, "gmd:dateStamp", ctx.fecha_metadato)
    _texto(raiz, "gmd:metadataStandardName", NORMA)
    _texto(raiz, "gmd:metadataStandardVersion", NORMA_VERSION)
    _representacion_espacial(raiz, ctx)
    _sistema_referencia(raiz, ctx)
    _identificacion(raiz, ctx)
    _contenido(raiz, ctx)
    _distribucion(raiz, ctx)
    _calidad(raiz, ctx)
    _codigo(_el(_el(raiz, "gmd:metadataMaintenance"), "gmd:MD_MaintenanceInformation"),
            "gmd:maintenanceAndUpdateFrequency", "MD_MaintenanceFrequencyCode", s.frecuencia_mantenimiento)
    return raiz


def serializar(raiz: etree._Element) -> bytes:
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", pretty_print=True)

"""Validación de metadatos ISO 19139 sin conexión.

Tres niveles:
  1. XSD: esquemas oficiales de ISO 19139 (gmd, gco, gmx, gsr, gss, gts) + GML 3.2.1,
     incluidos en `esquemas/`.
  2. Listas de códigos: cada `codeListValue` se compara con el catálogo oficial
     `gmxCodelists.xml` (el XSD no lo comprueba).
  3. Reglas de ISO 19115 que el XSD no puede expresar (condicionales de la norma).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from lxml import etree

ESQUEMAS = Path(__file__).resolve().parent / "esquemas"
XSD_RAIZ = ESQUEMAS / "iso19139.xsd"
CODELISTAS = ESQUEMAS / "codelistas" / "gmxCodelists.xml"

GMD = "http://www.isotc211.org/2005/gmd"
GCO = "http://www.isotc211.org/2005/gco"
GML = "http://www.opengis.net/gml/3.2"
GMX = "http://www.isotc211.org/2005/gmx"
NS = {"gmd": GMD, "gco": GCO, "gml": GML, "gmx": GMX}


@dataclass
class Hallazgo:
    nivel: str  # "error" | "advertencia"
    origen: str  # "XSD" | "Listas de códigos" | "ISO 19115" | "XML"
    mensaje: str
    linea: int | None = None
    ruta: str | None = None


@dataclass
class Reporte:
    valido: bool  # sin errores de ningún tipo
    valido_xsd: bool
    errores: int
    advertencias: int
    hallazgos: list[Hallazgo]

    def como_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=1)
def _esquema() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(XSD_RAIZ)))


@lru_cache(maxsize=1)
def listas_de_codigos() -> dict[str, frozenset[str]]:
    """{nombre de la lista: valores permitidos} según gmxCodelists.xml."""
    arbol = etree.parse(str(CODELISTAS))
    listas: dict[str, frozenset[str]] = {}
    for dic in arbol.iter(f"{{{GMX}}}CodeListDictionary"):
        nombre = dic.get(f"{{{GML}}}id")
        valores = {
            ident.text.strip()
            for ident in dic.iterfind(f"{{{GMX}}}codeEntry/{{{GMX}}}CodeDefinition/{{{GML}}}identifier")
            if ident.text
        }
        listas[nombre] = frozenset(valores)
    return listas


_TRADUCCIONES = [
    (re.compile(r"This element is not expected\. Expected is one of \((.*)\)\."), r"elemento no esperado en esta posición. Se esperaba uno de: \1."),
    (re.compile(r"This element is not expected\. Expected is \((.*)\)\."), r"elemento no esperado en esta posición. Se esperaba: \1."),
    (re.compile(r"This element is not expected\."), "elemento no esperado en esta posición."),
    (re.compile(r"Missing child element\(s\)\. Expected is one of \((.*)\)\."), r"faltan elementos hijos. Se esperaba uno de: \1."),
    (re.compile(r"Missing child element\(s\)\. Expected is \((.*)\)\."), r"faltan elementos hijos. Se esperaba: \1."),
    (re.compile(r"is not a valid value of the atomic type '(.*)'\."), r"no es un valor válido para el tipo '\1'."),
    (re.compile(r"is not an element of the set \{(.*)\}\."), r"no pertenece al conjunto permitido {\1}."),
    (re.compile(r"The attribute '(.*)' is required but missing\."), r"falta el atributo obligatorio '\1'."),
    (re.compile(r"The attribute '(.*)' is not allowed\."), r"el atributo '\1' no está permitido."),
    (re.compile(r"Character content other than whitespace is not allowed because the content type is 'element-only'\."), "no se permite texto aquí; solo elementos hijos."),
    (re.compile(r"Element content is not allowed, because the content type is a simple type definition\."), "no se permiten elementos hijos aquí; solo texto."),
    (re.compile(r"No matching global declaration available for the validation root\."), "el elemento raíz no pertenece a ISO 19139 (se esperaba gmd:MD_Metadata)."),
    (re.compile(r"^Element '(.*?)'"), r"Elemento '\1'"),
]
_PREFIJOS = {GMD: "gmd", GCO: "gco", GML: "gml", GMX: "gmx", "http://www.opengis.net/gml": "gml31"}


def _traducir(mensaje: str) -> str:
    for uri, prefijo in _PREFIJOS.items():
        mensaje = mensaje.replace("{" + uri + "}", prefijo + ":")
    for patron, reemplazo in _TRADUCCIONES:
        mensaje = patron.sub(reemplazo, mensaje)
    return mensaje


def _ruta(elem: etree._Element) -> str:
    partes = []
    while elem is not None and isinstance(elem.tag, str):
        q = etree.QName(elem)
        partes.append(f"{_PREFIJOS.get(q.namespace, '?')}:{q.localname}")
        elem = elem.getparent()
    return "/" + "/".join(reversed(partes))


def _texto(elem: etree._Element | None) -> str:
    return "".join(elem.itertext()).strip() if elem is not None else ""


def _revisar_codigos(raiz: etree._Element) -> list[Hallazgo]:
    hallazgos = []
    listas = listas_de_codigos()
    for elem in raiz.iter():
        if not isinstance(elem.tag, str) or elem.get("codeListValue") is None:
            continue
        nombre = etree.QName(elem).localname
        valor = elem.get("codeListValue")
        if nombre in listas and valor not in listas[nombre]:
            hallazgos.append(Hallazgo(
                "error", "Listas de códigos",
                f"'{valor}' no es un valor de la lista {nombre}. Permitidos: {', '.join(sorted(listas[nombre]))}.",
                elem.sourceline, _ruta(elem)))
        if not valor:
            hallazgos.append(Hallazgo("error", "Listas de códigos", f"{nombre} tiene codeListValue vacío.", elem.sourceline, _ruta(elem)))
    return hallazgos


def _revisar_reglas_iso(raiz: etree._Element) -> list[Hallazgo]:
    """Condicionales de ISO 19115:2003 (tabla A.1 de ISO 19139) que el XSD no cubre."""
    h: list[Hallazgo] = []

    def err(msj, elem):
        h.append(Hallazgo("error", "ISO 19115", msj, elem.sourceline, _ruta(elem)))

    def adv(msj, elem):
        h.append(Hallazgo("advertencia", "ISO 19115", msj, elem.sourceline, _ruta(elem)))

    def x(elem, ruta):
        return elem.xpath(ruta, namespaces=NS)

    niveles = x(raiz, "gmd:hierarchyLevel/gmd:MD_ScopeCode/@codeListValue") or ["dataset"]
    es_dataset = "dataset" in niveles

    if not es_dataset and not x(raiz, "gmd:hierarchyLevelName"):
        err("hierarchyLevelName es obligatorio cuando hierarchyLevel no es 'dataset'.", raiz)
    if not x(raiz, "gmd:language") :
        adv("Falta el idioma del metadato (gmd:language).", raiz)
    if not x(raiz, "gmd:fileIdentifier"):
        adv("Falta fileIdentifier; los catálogos (GeoNetwork/ICDE) lo necesitan para identificar el registro.", raiz)

    for ident in x(raiz, "gmd:identificationInfo/gmd:MD_DataIdentification"):
        if es_dataset and not x(ident, "gmd:topicCategory/gmd:MD_TopicCategoryCode"):
            err("Un conjunto de datos debe tener al menos una categoría temática (topicCategory).", ident)
        if es_dataset and not x(ident, "gmd:extent/gmd:EX_Extent/gmd:geographicElement/*[self::gmd:EX_GeographicBoundingBox or self::gmd:EX_GeographicDescription]"):
            err("Un conjunto de datos debe tener extensión geográfica (EX_GeographicBoundingBox o EX_GeographicDescription).", ident)
        if not x(ident, "gmd:pointOfContact"):
            adv("Sin punto de contacto del recurso (pointOfContact).", ident)
        if not x(ident, "gmd:resourceConstraints"):
            adv("Sin restricciones del recurso (resourceConstraints): no queda documentada la licencia ni las condiciones de uso.", ident)
        if not x(ident, "gmd:spatialRepresentationType"):
            adv("Sin spatialRepresentationType (los registros del ICDE declaran 'grid' para ortoimágenes).", ident)

    for caja in x(raiz, "//gmd:EX_GeographicBoundingBox"):
        try:
            o, e, s, n = (float(_texto(x(caja, f"gmd:{t}/gco:Decimal")[0])) for t in
                          ("westBoundLongitude", "eastBoundLongitude", "southBoundLatitude", "northBoundLatitude"))
        except (IndexError, ValueError):
            continue
        if not (-180 <= o <= 180 and -180 <= e <= 180 and -90 <= s <= 90 and -90 <= n <= 90):
            err("El rectángulo geográfico debe estar en grados (longitud ±180, latitud ±90).", caja)
        elif s > n:
            err("southBoundLatitude es mayor que northBoundLatitude.", caja)
        elif o > e:
            adv("westBoundLongitude es mayor que eastBoundLongitude.", caja)

    for parte in x(raiz, "//gmd:CI_ResponsibleParty"):
        if not any(_texto(n) for n in x(parte, "gmd:individualName|gmd:organisationName|gmd:positionName")):
            err("CI_ResponsibleParty necesita individualName, organisationName o positionName.", parte)

    for geo in x(raiz, "//gmd:MD_Georectified"):
        if _texto(next(iter(x(geo, "gmd:checkPointAvailability/gco:Boolean")), None)) in ("true", "1") \
                and not _texto(next(iter(x(geo, "gmd:checkPointDescription")), None)):
            err("checkPointDescription es obligatorio cuando checkPointAvailability es verdadero.", geo)

    for legal in x(raiz, "//gmd:MD_LegalConstraints"):
        if x(legal, "*/gmd:MD_RestrictionCode[@codeListValue='otherRestrictions']") and not any(
                _texto(n) for n in x(legal, "gmd:otherConstraints")):
            err("otherConstraints es obligatorio cuando una restricción es 'otherRestrictions'.", legal)

    for dq in x(raiz, "gmd:dataQualityInfo/gmd:DQ_DataQuality"):
        nivel = x(dq, "gmd:scope/gmd:DQ_Scope/gmd:level/gmd:MD_ScopeCode/@codeListValue")
        if nivel and nivel[0] in ("dataset", "series"):
            if not x(dq, "gmd:report") and not x(dq, "gmd:lineage"):
                err("DQ_DataQuality de un conjunto de datos necesita report o lineage.", dq)
            for linaje in x(dq, "gmd:lineage/gmd:LI_Lineage"):
                if not x(linaje, "gmd:source") and not x(linaje, "gmd:processStep") and not _texto(
                        next(iter(x(linaje, "gmd:statement")), None)):
                    err("LI_Lineage necesita statement cuando no hay source ni processStep.", linaje)
    if es_dataset and not x(raiz, "gmd:dataQualityInfo"):
        adv("Sin información de calidad/linaje (dataQualityInfo).", raiz)

    for banda in x(raiz, "//gmd:MD_Band"):
        if x(banda, "gmd:maxValue|gmd:minValue|gmd:peakResponse") and not x(banda, "gmd:units"):
            err("MD_Band necesita units cuando informa maxValue, minValue o peakResponse.", banda)

    for cadena in x(raiz, "//gco:CharacterString[not(normalize-space())]"):
        padre = cadena.getparent()
        if padre is not None and padre.get(f"{{{GCO}}}nilReason") is None:
            adv("Texto vacío (CharacterString sin contenido).", cadena)
    return h


def validar_xml(origen: str | Path | bytes) -> Reporte:
    """Valida un XML ISO 19139 (ruta o contenido en bytes)."""
    hallazgos: list[Hallazgo] = []
    analizador = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
    try:
        if isinstance(origen, bytes):
            doc = etree.fromstring(origen, analizador).getroottree()
        else:
            doc = etree.parse(str(origen), analizador)
    except etree.XMLSyntaxError as e:
        return Reporte(False, False, 1, 0, [Hallazgo("error", "XML", f"XML mal formado: {e}", getattr(e, "lineno", None))])

    esquema = _esquema()
    valido_xsd = esquema.validate(doc)
    for e in esquema.error_log:
        hallazgos.append(Hallazgo("error", "XSD", _traducir(e.message), e.line, e.path))
    if any("gml31:" in h.mensaje for h in hallazgos):
        hallazgos.append(Hallazgo(
            "advertencia", "XSD",
            "El documento usa el espacio de nombres de GML 3.1 (http://www.opengis.net/gml); los esquemas de "
            "ISO 19139 exigen GML 3.2 (http://www.opengis.net/gml/3.2). En ArcGIS corresponde a exportar con "
            "el formato ISO19139_GML32."))

    raiz = doc.getroot()
    if etree.QName(raiz).namespace == GMD and etree.QName(raiz).localname == "MD_Metadata":
        hallazgos += _revisar_codigos(raiz)
        hallazgos += _revisar_reglas_iso(raiz)

    errores = sum(1 for x in hallazgos if x.nivel == "error")
    return Reporte(errores == 0, bool(valido_xsd), errores, len(hallazgos) - errores, hallazgos)

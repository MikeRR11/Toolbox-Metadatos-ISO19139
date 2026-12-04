"""Versión PDF del metadato, con el mismo diseño de los scripts PDF_Orto / PDF_MDT / PDF_GDB.

Aquellos scripts arman el PDF con ReportLab a partir de dos XML (el ISO 19139 y el formato
interno de ArcGIS). Aquí se conserva el diseño (página, estilos, secciones, rótulos y orden) y los
valores que venían del XML de ArcGIS se toman del XML ISO generado y de la cabecera del ráster.
"""
from __future__ import annotations

import os
import platform
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .raster import InfoRaster

NS = {
    "gmd": "http://www.isotc211.org/2005/gmd",
    "gco": "http://www.isotc211.org/2005/gco",
    "gml": "http://www.opengis.net/gml/3.2",
}
_GML_ID = "{http://www.opengis.net/gml/3.2}id"
AZUL = colors.HexColor("#0079C1")
GRIS_LINEA = colors.HexColor("#CCCCCC")

# Nombres con los que el visor de metadatos de ArcGIS Pro muestra los códigos ISO.
TEMAS = {
    "farming": "Farming", "biota": "Biota", "boundaries": "Boundaries",
    "climatologyMeteorologyAtmosphere": "Climatology, Meteorology & Atmosphere", "economy": "Economy",
    "elevation": "Elevation", "environment": "Environment", "geoscientificInformation": "Geoscientific",
    "health": "Health", "imageryBaseMapsEarthCover": "Imagery & Base Maps",
    "intelligenceMilitary": "Military & Intelligence", "inlandWaters": "Inland Waters", "location": "Location",
    "oceans": "Oceans", "planningCadastre": "Planning & Cadastral", "society": "Society",
    "structure": "Structure", "transportation": "Transportation",
    "utilitiesCommunication": "Utilities & Communication",
}
ROLES = {
    "resourceProvider": "Resource Provider", "custodian": "Custodian", "owner": "Owner", "user": "User",
    "distributor": "Distributor", "originator": "Originator", "pointOfContact": "Point of Contact",
    "principalInvestigator": "Principal Investigator", "processor": "Processor", "publisher": "Publisher",
    "author": "Author",
}
ESTADOS = {
    "completed": "Completed", "historicalArchive": "Historical Archive", "obsolete": "Obsolete",
    "onGoing": "On Going", "planned": "Planned", "required": "Required", "underDevelopment": "Under Development",
}
FRECUENCIAS = {
    "continual": "Continual", "daily": "Daily", "weekly": "Weekly", "fortnightly": "Fortnightly",
    "monthly": "Monthly", "quarterly": "Quarterly", "biannually": "Biannually", "annually": "Annually",
    "asNeeded": "As Needed", "irregular": "Irregular", "notPlanned": "Not Planned", "unknown": "Unknown",
}
PRESENTACION = {
    "imageDigital": "Digital image", "imageHardcopy": "Hardcopy image", "mapDigital": "Digital map",
    "documentDigital": "Digital document", "modelDigital": "Digital model", "tableDigital": "Digital table",
}
REPRESENTACION = {"vector": "vector", "grid": "grid", "textTable": "text table", "tin": "TIN",
                  "stereoModel": "stereo model", "video": "video"}
IDIOMAS = {"spa": "Spanish; Castilian", "eng": "English"}
JUEGOS = {"utf8": "utf8 - 8 bit UCS Transfer Format"}
CONTENIDO = {"image": "Image", "thematicClassification": "Thematic classification",
             "physicalMeasurement": "Physical measurement"}
TIPOS_PIXEL = {"u": "unsigned integer", "i": "signed integer", "f": "floating point"}


def _estilos():
    """Los mismos estilos de `convert_esri_metadata_to_pdf`."""
    e = getSampleStyleSheet()

    def poner(estilo: ParagraphStyle):
        if estilo.name in e:
            for attr, valor in estilo.__dict__.items():
                if not attr.startswith("_"):
                    setattr(e[estilo.name], attr, valor)
        else:
            e.add(estilo)

    poner(ParagraphStyle(name="Title", parent=e["Heading1"], fontSize=19.5, textColor=AZUL, spaceAfter=12))
    poner(ParagraphStyle(name="Heading3", parent=e["Heading3"], fontSize=11, textColor=AZUL,
                         spaceAfter=6, spaceBefore=12))
    poner(ParagraphStyle(name="NoContent", parent=e["Normal"], textColor=colors.HexColor("#999999"),
                         fontName="Helvetica-Oblique"))
    poner(ParagraphStyle(name="SectionHeader", parent=e["Heading2"], fontSize=12, textColor=AZUL,
                         spaceAfter=8, spaceBefore=15))
    poner(ParagraphStyle(name="CategoryHeader", parent=e["Normal"], fontName="Helvetica-Bold", fontSize=10,
                         textColor=colors.HexColor("#444444"), spaceBefore=10, spaceAfter=6))
    poner(ParagraphStyle(name="Level1Item", parent=e["Normal"], leftIndent=20, fontSize=10, spaceAfter=2))
    poner(ParagraphStyle(name="Level2Item", parent=e["Normal"], leftIndent=40, fontSize=10, spaceAfter=2))
    poner(ParagraphStyle(name="Normal", parent=e["Normal"], alignment=TA_JUSTIFY))
    return e


class _Lector:
    def __init__(self, raiz):
        self.raiz = raiz

    def texto(self, xpath: str, nodo=None, defecto: str = "") -> str:
        r = (nodo if nodo is not None else self.raiz).xpath(xpath, namespaces=NS)
        if not r:
            return defecto
        v = r[0] if isinstance(r[0], str) else (r[0].text or "")
        return v.strip() or defecto

    def textos(self, xpath: str, nodo=None) -> list[str]:
        r = (nodo if nodo is not None else self.raiz).xpath(xpath, namespaces=NS)
        return [t for t in ((v if isinstance(v, str) else (v.text or "")).strip() for v in r) if t]

    def nodo(self, xpath: str):
        r = self.raiz.xpath(xpath, namespaces=NS)
        return r[0] if r else None

    def nodos(self, xpath: str):
        return self.raiz.xpath(xpath, namespaces=NS)


def _si_no(valor: str) -> str:
    return "Yes" if valor.lower() == "true" else "No"


def _fecha(valor: str) -> str:
    """2025-02-25T00:00:00 -> 2025-02-25 00:00:00 (como el script original)."""
    return valor.replace("T", " ")


def _num(v: float) -> str:
    return f"{v:.6f}".rstrip("0").rstrip(".")


def _crs(epsg: str, wkt: str = "") -> dict:
    datos = {"tipo": "Unknown", "geografico": "Unknown", "proyeccion": "Unknown", "unidades": "Unknown", "wkt": "Unknown"}
    try:
        import pyproj
        crs = pyproj.CRS.from_epsg(int(epsg)) if epsg.isdigit() else pyproj.CRS.from_wkt(wkt)
        datos["tipo"] = "Projected" if crs.is_projected else "Geographic"
        datos["geografico"] = f"GCS {crs.geodetic_crs.name}" if crs.geodetic_crs else "Unknown"
        datos["proyeccion"] = crs.name.replace(" / ", " ") if crs.is_projected else "Unknown"
        eje = crs.axis_info[0]
        nombre_unidad = {"metre": "Meter", "degree": "Degree"}.get(eje.unit_name, eje.unit_name.capitalize())
        clase = "Linear Unit" if crs.is_projected else "Angular Unit"
        datos["unidades"] = f"{clase}: {nombre_unidad} ({eje.unit_conversion_factor:.6f})"
        datos["wkt"] = crs.to_wkt("WKT1_ESRI")
    except Exception:
        pass
    return datos


def _extension_geografica(raster: InfoRaster) -> tuple[str, str, str, str] | None:
    """Extensión de la imagen en WGS84 (oeste, este, norte, sur): la «usada para búsquedas» de ArcGIS."""
    if raster.epsg is None:
        return None
    try:
        import pyproj
        t = pyproj.Transformer.from_crs(raster.epsg, 4326, always_xy=True)
        xmin, ymin, xmax, ymax = raster.limites
        oeste, sur, este, norte = t.transform_bounds(xmin, ymin, xmax, ymax)
        return _num(oeste), _num(este), _num(norte), _num(sur)
    except Exception:
        return None


def generar_pdf(xml: bytes | str | os.PathLike, ruta_pdf: str | os.PathLike, raster: InfoRaster | None = None,
                miniatura: str | os.PathLike | None = None) -> Path:
    """Escribe el PDF del metadato ISO 19139 `xml` (bytes o ruta) en `ruta_pdf`."""
    raiz = etree.fromstring(xml) if isinstance(xml, bytes) else etree.parse(str(xml)).getroot()
    x = _Lector(raiz)
    ruta_pdf = Path(ruta_pdf)
    est = _estilos()
    el: list = []
    ident = ".//gmd:identificationInfo/gmd:MD_DataIdentification"

    def p(texto: str, estilo: str = "Normal"):
        el.append(Paragraph(texto, est[estilo]))

    def esp(alto: float = 0.3):
        el.append(Spacer(1, alto * cm))

    def seccion(titulo: str):
        p(titulo, "SectionHeader")
        el.append(HRFlowable(width="100%", thickness=1, color=GRIS_LINEA))

    def campo(rotulo: str, valor: str, vacio: str | None = None, estilo: str = "Normal", espacio: float | None = 0.3):
        if not valor and vacio is None:
            return
        p(f"<b>{rotulo}</b> {escape(valor) if valor else f'<i>{vacio}</i>'}", estilo)
        if espacio:
            esp(espacio)

    def bloque(titulo: str, valor: str, vacio: str):
        p(titulo, "Heading3")
        p(escape(valor), "Normal") if valor else p(vacio, "NoContent")
        esp()

    def tabla_extension(oeste: str, este: str, norte: str, sur: str):
        t = Table([["West", oeste, "East", este], ["North", norte, "South", sur]])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
        el.append(t)

    def contacto(parte, encabezado: str):
        """Bloque de contacto idéntico en las cuatro secciones que lo usan."""
        if parte is None:
            p("There is no contact for this item.", "NoContent")
            return
        rol = x.texto("gmd:role/gmd:CI_RoleCode/@codeListValue", parte)
        p(f"{encabezado} - {ROLES.get(rol, rol)}" if rol else encabezado, "CategoryHeader")

        def linea(rotulo: str, xpath: str, estilo: str, color: bool = False):
            v = escape(x.texto(xpath, parte))
            if v:
                v = f"<font color='#0079C1'>{v}</font>" if color else v
                p(f"{rotulo} &nbsp;&nbsp; <b>{v}</b>", estilo)

        linea("Individual's name", "gmd:individualName/gco:CharacterString", "Level1Item")
        linea("Organization's name", "gmd:organisationName/gco:CharacterString", "Level1Item")
        linea("Contact's position", "gmd:positionName/gco:CharacterString", "Level1Item")
        p("Contact information", "CategoryHeader")
        c = "gmd:contactInfo/gmd:CI_Contact"
        if x.texto(f"{c}/gmd:phone/gmd:CI_Telephone/gmd:voice/gco:CharacterString", parte):
            p("Phone", "Level1Item")
            linea("Voice", f"{c}/gmd:phone/gmd:CI_Telephone/gmd:voice/gco:CharacterString", "Level2Item")
        d = f"{c}/gmd:address/gmd:CI_Address"
        p("Address", "Level1Item")
        linea("Delivery point", f"{d}/gmd:deliveryPoint/gco:CharacterString", "Level2Item")
        linea("City", f"{d}/gmd:city/gco:CharacterString", "Level2Item")
        linea("Administrative area", f"{d}/gmd:administrativeArea/gco:CharacterString", "Level2Item")
        linea("Postal code", f"{d}/gmd:postalCode/gco:CharacterString", "Level2Item")
        linea("Country", f"{d}/gmd:country/*", "Level2Item")
        linea("e-mail address", f"{d}/gmd:electronicMailAddress/gco:CharacterString", "Level2Item", color=True)
        horario = x.texto(f"{c}/gmd:hoursOfService/gco:CharacterString", parte)
        if horario:
            p("Hours of service", "Level1Item")
            p(escape(horario), "Level2Item")
        instrucciones = x.texto(f"{c}/gmd:contactInstructions/gco:CharacterString", parte)
        if instrucciones:
            p("Contact instructions", "Level1Item")
            p(escape(instrucciones), "Level2Item")

    # ---------------------------------------------------------------- Encabezado
    titulo = x.texto(f"{ident}/gmd:citation/gmd:CI_Citation/gmd:title/gco:CharacterString", defecto="Sin título")
    p(escape(titulo), "Title")
    el.append(HRFlowable(width="100%", thickness=1, color=GRIS_LINEA))
    p("<b>Type</b> Raster Dataset")
    esp()

    if miniatura and os.path.exists(miniatura):
        img = Image(str(miniatura))
        razon = min(16 * cm / img.imageWidth, 6.5 * cm / img.imageHeight)
        img.drawWidth, img.drawHeight = img.imageWidth * razon, img.imageHeight * razon
        img.hAlign = "CENTER"
        el.append(img)
        esp(0.4)

    claves = f"{ident}/gmd:descriptiveKeywords/gmd:MD_Keywords"
    etiquetas = x.textos(f"{claves}/gmd:keyword/gco:CharacterString")
    if etiquetas:
        p(f"<b>Tags</b> {escape(', '.join(etiquetas))}")
        esp(0.4)

    bloque("Summary", x.texto(f"{ident}/gmd:purpose/gco:CharacterString"), "There are no summary for this item.")
    bloque("Description", x.texto(f"{ident}/gmd:abstract/gco:CharacterString"),
           "There are no description for this item.")
    bloque("Credits", x.texto(f"{ident}/gmd:credit/gco:CharacterString"), "There are no credits for this item.")
    limitacion = x.texto(f"{ident}/gmd:resourceConstraints/gmd:MD_Constraints/gmd:useLimitation/gco:CharacterString")
    bloque("Use limitations", limitacion, "There are no use limitations for this item.")

    p("Extent", "Heading3")
    p("Geographic extent (Project Boundary)", "CategoryHeader")
    caja = f"{ident}/gmd:extent/gmd:EX_Extent/gmd:geographicElement/gmd:EX_GeographicBoundingBox"
    limites = [x.texto(f"{caja}/gmd:{lado}/gco:Decimal") for lado in
               ("westBoundLongitude", "eastBoundLongitude", "northBoundLatitude", "southBoundLatitude")]
    if all(limites):
        tabla_extension(*limites)
    else:
        p("There is no extent for this item.", "NoContent")

    p("Scale Range", "Heading3")
    p("There is no scale range for this item.", "NoContent")
    esp()

    # ---------------------------------------------------------------- Topics and Keywords
    seccion("Topics and Keywords")
    esp()
    temas = ", ".join(TEMAS.get(t, t) for t in x.textos(f"{ident}/gmd:topicCategory/gmd:MD_TopicCategoryCode"))
    campo("Themes or categories of the resource", temas, "No themes specified")
    campo("Content Type", "Downloadable Data")
    por_tipo = "/gmd:keyword/gco:CharacterString"
    tematicas = x.textos(f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='theme']{por_tipo}")
    lugares = x.textos(f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='place']{por_tipo}")
    campo("Theme keywords", ", ".join(tematicas), "No theme keywords specified")
    campo("Place keywords", ", ".join(lugares), "No place keywords specified", espacio=None)

    # ---------------------------------------------------------------- Citation
    cita = f"{ident}/gmd:citation/gmd:CI_Citation"
    seccion("Citation")
    esp()
    campo("Title", titulo, "No title specified")
    campo("Alternate titles", x.texto(f"{cita}/gmd:alternateTitle/gco:CharacterString"), "No alternate titles")

    def fecha_de(tipo: str) -> str:
        return _fecha(x.texto(f"{cita}/gmd:date/gmd:CI_Date[gmd:dateType/gmd:CI_DateTypeCode/@codeListValue='{tipo}']"
                              "/gmd:date/*"))

    campo("Creation date", fecha_de("creation"), "No creation date specified")
    campo("Publication date", fecha_de("publication"), "No publication date specified")
    campo("Revision date", fecha_de("revision"))
    forma = x.texto(f"{cita}/gmd:presentationForm/gmd:CI_PresentationFormCode/@codeListValue")
    campo("Presentation formats", PRESENTACION.get(forma, forma), "No presentation formats specified", espacio=None)

    seccion("Citation Contacts")
    contacto(x.nodo(f"{cita}/gmd:citedResponsibleParty/gmd:CI_ResponsibleParty"), "Responsible party")

    # ---------------------------------------------------------------- Locales / Resource Details
    idioma = x.texto(f"{ident}/gmd:language/gmd:LanguageCode/@codeListValue", defecto="spa")
    idioma = IDIOMAS.get(idioma, idioma)
    juego = x.texto(f"{ident}/gmd:characterSet/gmd:MD_CharacterSetCode/@codeListValue", defecto="utf8")
    juego = JUEGOS.get(juego, juego)
    seccion("Locales")
    campo("Locale", f"{idioma} (COLOMBIA)")

    seccion("Resource Details")
    campo("Dataset languages", idioma)
    campo("Dataset character set", juego)
    estado = x.texto(f"{ident}/gmd:status/gmd:MD_ProgressCode/@codeListValue")
    campo("Status", ESTADOS.get(estado, estado))
    rep = x.texto(f"{ident}/gmd:spatialRepresentationType/gmd:MD_SpatialRepresentationTypeCode/@codeListValue")
    campo("Spatial representation type", REPRESENTACION.get(rep, rep), "No spatial representation type specified")
    distancia = x.nodo(f"{ident}/gmd:spatialResolution/gmd:MD_Resolution/gmd:distance/gco:Distance")
    if distancia is not None and distancia.text:
        unidad = {"m": "m (meter)"}.get(distancia.get("uom", ""), distancia.get("uom", ""))
        campo("Spatial resolution", f"{distancia.text.strip()} {unidad}")
    entorno = x.texto(f"{ident}/gmd:environmentDescription/gco:CharacterString")
    sistema = f"{platform.system()} {platform.release()} Version {platform.version()}"
    campo("Processing environment", f"{sistema} ; {entorno}" if entorno else sistema, espacio=None)

    p("Extents", "Heading3")
    p("Geographic extent (Extent used for searching)", "CategoryHeader")
    p("Extend contains the resource - Yes")
    esp(0.2)
    busqueda = _extension_geografica(raster) if raster else (tuple(limites) if all(limites) else None)
    tabla_extension(*busqueda) if busqueda else p("There is no extent for this item.", "NoContent")
    esp()
    p("Extent in the item's coordinate system ", "CategoryHeader")
    if raster:
        xmin, ymin, xmax, ymax = raster.limites
        tabla_extension(_num(xmin), _num(xmax), _num(ymax), _num(ymin))
    else:
        p("There is no extent for this item.", "NoContent")
    esp()

    seccion("Resource Points of Contacts")
    contacto(x.nodo(f"{ident}/gmd:pointOfContact/gmd:CI_ResponsibleParty"), "Point of contact")

    # ---------------------------------------------------------------- Resource Constraints
    seccion("Resource Constraints")
    frecuencia = x.texto(f"{ident}/gmd:resourceMaintenance/gmd:MD_MaintenanceInformation"
                         "/gmd:maintenanceAndUpdateFrequency/gmd:MD_MaintenanceFrequencyCode/@codeListValue")
    p("<b>Resource maintenance</b>")
    p(FRECUENCIAS.get(frecuencia, frecuencia))
    esp()
    p("<b>Limitations of use</b>")
    p(escape(limitacion))
    esp()
    legal = f"{ident}/gmd:resourceConstraints/gmd:MD_LegalConstraints"
    licencia = x.textos(f"{legal}/gmd:useLimitation/gco:CharacterString") + \
        x.textos(f"{legal}/gmd:otherConstraints/gco:CharacterString")
    p("<b>Licence</b>")
    for parrafo in licencia:
        p(escape(parrafo))
    if not licencia:
        p("There is no licence for this item.", "NoContent")

    # ---------------------------------------------------------------- Spatial Reference
    seccion("Spatial Reference")
    rs = ".//gmd:referenceSystemInfo/gmd:MD_ReferenceSystem/gmd:referenceSystemIdentifier/gmd:RS_Identifier"
    wkid = x.texto(f"{rs}/gmd:code/gco:CharacterString", defecto="Unknown")
    crs = _crs(wkid, raster.crs_wkt if raster else "")
    local = not wkid.isdigit()  # sistema propio del proyecto: no hay código que mostrar
    p("<b>Coordinate System</b>", "CategoryHeader")
    p(f"<b>Type:</b> {crs['tipo']}", "Level1Item")
    p(f"<b>Geographic coordinate reference:</b> {escape(crs['geografico'])}", "Level1Item")
    p(f"<b>Projection:</b> {escape(crs['proyeccion'])}", "Level1Item")
    p(f"<b>Coordinate system units:</b> {escape(crs['unidades'])}", "Level1Item")
    p("<b>Coordinate Reference Details</b>", "CategoryHeader")
    p(f"<b>WKID:</b> {'Custom (sin código EPSG)' if local else wkid}", "Level1Item")
    if not local:
        p(f"<b>Latest WKID:</b> {wkid}", "Level1Item")
    wkt = crs["wkt"] if len(crs["wkt"]) <= 190 else crs["wkt"][:190] + "..."
    p(f"<b>WKT:</b> {escape(wkt)}", "Level1Item")
    p("<b>Reference System Identifier</b>", "CategoryHeader")
    p(f"<b>{'Name' if local else 'WKID'}:</b> {escape(wkid)}", "Level1Item")
    p(f"<b>Version:</b> {escape(x.texto(f'{rs}/gmd:version/gco:CharacterString'))}", "Level1Item")
    p(f"<b>Codespace:</b> {escape(x.texto(f'{rs}/gmd:codeSpace/gco:CharacterString', defecto='EPSG'))}", "Level1Item")
    esp(0.2)

    # ---------------------------------------------------------------- Spatial Data Properties
    seccion("Spatial Data Properties")
    geo = ".//gmd:spatialRepresentationInfo/gmd:MD_Georectified"
    p("Raster Properties", "CategoryHeader")
    p(f"<b>Number of Dimensions</b> {x.texto(f'{geo}/gmd:numberOfDimensions/gco:Integer')}", "Level1Item")
    esp()
    if raster:
        import numpy as np
        tipo = np.dtype(raster.bandas[0].tipo).kind if raster.bandas else ""
        propiedades = {
            "Pixel Depth": str(raster.bandas[0].bits) if raster.bandas else "No disponible",
            "Has Colormap": "FALSE",
            "Compression Type": (raster.compresion or "None").upper() if raster.compresion else "None",
            "Number of Bands": str(len(raster.bandas)),
            "Format": {"GTiff": "TIFF"}.get(raster.controlador, raster.controlador),
            "Has Pyramids": "TRUE" if raster.vistas_reducidas else "FALSE",
            "Pixel Type": TIPOS_PIXEL.get(tipo, "No disponible"),
        }
        for nombre, valor in propiedades.items():
            p(f"<b>{nombre}</b> {escape(valor)}", "Level1Item")
            esp()

    ejes = x.nodos(f"{geo}/gmd:axisDimensionProperties/gmd:MD_Dimension")
    for eje, rotulo in zip(ejes, ("Y-axis", "X-axis")):
        medida = eje.xpath("gmd:resolution/gco:Measure", namespaces=NS)
        resolucion = f"{medida[0].text} {medida[0].get('uom', '')}" if medida else ""
        p(f"<b>Axis dimensions properties - {rotulo}</b>")
        p(f"Dimension Size &nbsp;&nbsp; <b> {x.texto('gmd:dimensionSize/gco:Integer', eje)} </b>", "Level1Item")
        p(f"Resolution &nbsp;&nbsp; <b> {resolucion} </b>", "Level1Item")
        esp()

    campo("Cell geometry ", x.texto(f"{geo}/gmd:cellGeometry/gmd:MD_CellGeometryCode"), "")
    campo("Point in pixel ", x.texto(f"{geo}/gmd:pointInPixel/gmd:MD_PixelOrientationCode"), "")
    campo("Transformation parameters are available ",
          _si_no(x.texto(f"{geo}/gmd:transformationParameterAvailability/gco:Boolean")))
    campo("Transformation dimension description ",
          x.texto(f"{geo}/gmd:transformationDimensionDescription/gco:CharacterString"))
    campo("Check points are available ", _si_no(x.texto(f"{geo}/gmd:checkPointAvailability/gco:Boolean")))
    campo("Check point description ", x.texto(f"{geo}/gmd:checkPointDescription/gco:CharacterString"))

    for punto in x.nodos(f"{geo}/gmd:cornerPoints/gml:Point"):
        p(f"<b>Corner Point</b> &nbsp;&nbsp; {x.texto('gml:pos', punto)}")
        p("GML Properties", "Level1Item")
        p(f"Unique identifier {punto.get(_GML_ID, '')}", "Level2Item")
        esp(0.2)
    centro = x.nodo(f"{geo}/gmd:centerPoint/gml:Point")
    if centro is not None:
        p(f"<b>Center point</b> &nbsp;&nbsp; {x.texto('gml:pos', centro)}")
        p("GML Properties", "Level1Item")
        p(f"Unique identifier {centro.get(_GML_ID, '')}", "Level2Item")

    # ---------------------------------------------------------------- Spatial Data Content
    img = ".//gmd:contentInfo/gmd:MD_ImageDescription"
    seccion("Spatial Data Content")
    p("Image Description", "CategoryHeader")
    contenido = x.texto(f"{img}/gmd:contentType/gmd:MD_CoverageContentTypeCode/@codeListValue", defecto="image")
    p(f"<b>Type of information</b> {CONTENIDO.get(contenido, contenido)}", "Level1Item")
    esp(0.2)
    atributo = x.texto(f"{img}/gmd:attributeDescription/gco:RecordType", defecto="Niveles digitales")
    p(f"<b>Attribute described by cell values </b> {escape(atributo)}", "Level1Item")
    esp(0.2)
    for banda in x.nodos(f"{img}/gmd:dimension/gmd:MD_Band"):
        def b(xpath: str) -> str:
            return escape(x.texto(xpath, banda))
        unidad = banda.xpath("gmd:units/gml:UnitDefinition", namespaces=NS)
        identificador = unidad[0].xpath("gml:identifier", namespaces=NS) if unidad else []
        p("Band information", "CategoryHeader")
        p(f"<b>Description</b> {b('gmd:descriptor/gco:CharacterString')}", "Level1Item")
        p("Sequence identifier", "Level1Item")
        p(f"<b>Name</b> {b('gmd:sequenceIdentifier/gco:MemberName/gco:aName/gco:CharacterString')}", "Level2Item")
        p("<b>Type</b> " + b("gmd:sequenceIdentifier/gco:MemberName/gco:attributeType/gco:TypeName/gco:aName"
                             "/gco:CharacterString"), "Level2Item")
        p(f"<b>Maximum value</b> {b('gmd:maxValue/gco:Real')}", "Level1Item")
        p(f"<b>Minimum value</b> {b('gmd:minValue/gco:Real')}", "Level1Item")
        p("Units", "Level1Item")
        p(f"<b>Symbol</b> {b('gmd:units/gml:UnitDefinition/gml:catalogSymbol')}", "Level2Item")
        p("GML Properties", "Level1Item")
        p(f"<b>Unique identifier</b> {unidad[0].get(_GML_ID, '') if unidad else ''}", "Level2Item")
        p(f"<b>Identifier</b> {escape(identificador[0].text or '') if identificador else ''}", "Level2Item")
        p(f"<b>Codespace</b> {escape(identificador[0].get('codeSpace', '')) if identificador else ''}", "Level2Item")
        p(f"<b>Number of bits per value</b> {b('gmd:bitsPerValue/gco:Integer')}", "Level1Item")
        esp(0.2)

    campo("Percent Cloud Cover", x.texto(f"{img}/gmd:cloudCoverPercentage/gco:Real"))  # se omite si no aplica
    campo("Number of lossy compression cycles",
          x.texto(f"{img}/gmd:compressionGenerationQuantity/gco:Integer", defecto="No disponible"))
    indicadores = [
        ("Triangulation has been performed", "triangulationIndicator"),
        ("Radiometric calibration is available", "radiometricCalibrationDataAvailability"),
        ("Camera calibration is available", "cameraCalibrationInformationAvailability"),
        ("Film distortion information is available", "filmDistortionInformationAvailability"),
        ("Lens distortion information is available", "lensDistortionInformationAvailability"),
    ]
    for i, (rotulo, elemento) in enumerate(indicadores):
        valor = x.texto(f"{img}/gmd:{elemento}/gco:Boolean")
        campo(rotulo, _si_no(valor) if valor else "No disponible", espacio=0.3 if i < len(indicadores) - 1 else None)

    # ---------------------------------------------------------------- Lineage
    declaracion = x.texto(".//gmd:lineage/gmd:LI_Lineage/gmd:statement/gco:CharacterString")
    if declaracion:
        seccion("<b>Lineage</b>")
        esp(0.2)
        p(escape(declaracion))
        esp()
    else:
        p("No lineage statement found.")

    # ---------------------------------------------------------------- Distribution
    seccion("Distribution")
    dist = ".//gmd:distributionInfo/gmd:MD_Distribution"
    contacto(x.nodo(f"{dist}/gmd:distributor/gmd:MD_Distributor/gmd:distributorContact/gmd:CI_ResponsibleParty"),
             "Contact information")
    p("Distribution Format", "CategoryHeader")
    formato = f"{dist}/gmd:distributionFormat/gmd:MD_Format"
    p(f"<b>Type</b>  {escape(x.texto(f'{formato}/gmd:name/gco:CharacterString'))}", "Level1Item")
    p(f"<b>Version</b> {escape(x.texto(f'{formato}/gmd:version/gco:CharacterString'))}", "Level1Item")
    esp(0.2)

    # ---------------------------------------------------------------- Metadata Details
    seccion("<b>Metadata Details</b>")
    idioma_md = x.texto("gmd:language/gmd:LanguageCode/@codeListValue", defecto="spa")
    juego_md = x.texto("gmd:characterSet/gmd:MD_CharacterSetCode/@codeListValue", defecto="utf8")
    alcance = x.texto("gmd:hierarchyLevel/gmd:MD_ScopeCode/@codeListValue", defecto="dataset")
    campo("Metadata language:", IDIOMAS.get(idioma_md, idioma_md))
    campo("Metadata character set:", JUEGOS.get(juego_md, juego_md))
    campo("Metadata identifier:", x.texto("gmd:fileIdentifier/gco:CharacterString", defecto="Unknown"))
    campo("Scope of the data described by the metadata:", alcance.capitalize())
    campo("Scope name:", x.texto("gmd:hierarchyLevelName/gco:CharacterString", defecto=alcance.capitalize()))
    campo("Last update:", _fecha(x.texto("gmd:dateStamp/*", defecto="Unknown")), espacio=None)
    p("<b>Metadata properties</b>", "CategoryHeader")
    norma = " ".join(v for v in (x.texto("gmd:metadataStandardName/gco:CharacterString"),
                                 x.texto("gmd:metadataStandardVersion/gco:CharacterString")) if v)
    campo("Metadata format:", norma or "ISO 19139")
    campo("Created for the item:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    seccion("Metadata Contacts")
    contacto(x.nodo("gmd:contact/gmd:CI_ResponsibleParty"), "Metadata contact")

    doc = SimpleDocTemplate(str(ruta_pdf), pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm, title=titulo)
    doc.build(el)
    return ruta_pdf

"""Versión PDF del metadato de una base de datos vectorial, con el diseño del script PDF_GDB del IGAC.

Mismas secciones, rótulos y orden que el PDF de GDB que se genera con ArcGIS Pro: respecto al de
ortoimagen y MDT no tiene «Spatial Data Properties» ni «Spatial Data Content» y sí «Data Quality».
Los valores salen del XML ISO 19139 y de lo leído de la geodatabase; no se muestran los parámetros
internos de la geodatabase (XOrigin, XYScale, tolerancias…), que solo existen en el formato de ArcGIS.
"""
from __future__ import annotations

import os
import platform
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf import (ESTADOS, FRECUENCIAS, GRIS_LINEA, IDIOMAS, JUEGOS, PRESENTACION, REPRESENTACION, ROLES, TEMAS,
                  _crs, _estilos, _fecha, _Lector, _num)

OBJETOS = {"point": "Point", "curve": "Curve", "surface": "Surface", "complex": "Complex", "composite": "Composite",
           "solid": "Solid"}
TOPOLOGIA = {"geometryOnly": "Geometry only", "topology1D": "Topology 1D", "planarGraph": "Planar graph",
             "fullPlanarGraph": "Full planar graph", "surfaceGraph": "Surface graph", "abstract": "Abstract"}
TIPOS_INFORME = {
    "DQ_CompletenessCommission": "Completeness commission", "DQ_CompletenessOmission": "Completeness omission",
    "DQ_ConceptualConsistency": "Conceptual consistency", "DQ_DomainConsistency": "Domain consistency",
    "DQ_FormatConsistency": "Format consistency", "DQ_TopologicalConsistency": "Topological consistency",
    "DQ_AbsoluteExternalPositionalAccuracy": "Absolute external positional accuracy",
    "DQ_RelativeInternalPositionalAccuracy": "Relative internal positional accuracy",
    "DQ_GriddedDataPositionalAccuracy": "Gridded data positional accuracy",
    "DQ_AccuracyOfATimeMeasurement": "Accuracy of a time measurement", "DQ_TemporalConsistency": "Temporal consistency",
    "DQ_TemporalValidity": "Temporal validity", "DQ_ThematicClassificationCorrectness": "Thematic classification correctness",
    "DQ_NonQuantitativeAttributeAccuracy": "Non quantitative attribute accuracy",
    "DQ_QuantitativeAttributeAccuracy": "Quantitative attribute accuracy",
}


def generar_pdf(xml: bytes | str | os.PathLike, ruta_pdf: str | os.PathLike, gdb=None,
                miniatura: str | os.PathLike | None = None) -> Path:
    """Escribe el PDF del metadato ISO 19139 `xml` (bytes o ruta). `gdb` es el `InfoGdb` leído, si se tiene."""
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

    def contactos(xpath: str, encabezado: str):
        """Todas las partes responsables de la sección (creador y, si existe, propietario o custodio)."""
        partes = x.nodos(xpath)
        if not partes:
            p("There is no contact for this item.", "NoContent")
        for i, parte in enumerate(partes):
            if i:
                esp(0.2)
            contacto(parte, encabezado)

    # ---------------------------------------------------------------- Encabezado
    titulo = x.texto(f"{ident}/gmd:citation/gmd:CI_Citation/gmd:title/gco:CharacterString", defecto="Sin título")
    formato = ".//gmd:distributionInfo/gmd:MD_Distribution/gmd:distributionFormat/gmd:MD_Format"
    tipo = x.texto(f"{formato}/gmd:name/gco:CharacterString") or (gdb.formato if gdb else "File Geodatabase")
    p(escape(titulo), "Title")
    el.append(HRFlowable(width="100%", thickness=1, color=GRIS_LINEA))
    p(f"<b>Type</b> {escape(tipo)}")
    esp()

    if miniatura and os.path.exists(miniatura):
        img = Image(str(miniatura))
        razon = min(16 * cm / img.imageWidth, 6.5 * cm / img.imageHeight)
        img.drawWidth, img.drawHeight = img.imageWidth * razon, img.imageHeight * razon
        img.hAlign = "CENTER"
        el.append(img)
        esp(0.4)

    claves = f"{ident}/gmd:descriptiveKeywords/gmd:MD_Keywords"
    por_tipo = "/gmd:keyword/gco:CharacterString"
    tematicas = x.textos(f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='theme']{por_tipo}")
    lugares = x.textos(f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='place']{por_tipo}")
    etiquetas = x.textos(f"{claves}{por_tipo}")
    if etiquetas:
        p(f"<b>Tags</b> {escape(', '.join(etiquetas))}.")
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
    campo("Theme keywords", ", ".join(tematicas), "No theme keywords specified")
    campo("Place keywords", ", ".join(lugares), "No place keywords specified", espacio=None)

    # ---------------------------------------------------------------- Citation
    cita = f"{ident}/gmd:citation/gmd:CI_Citation"
    seccion("Citation")
    esp()
    campo("Title", titulo, "No title specified")
    campo("Alternate titles", x.texto(f"{cita}/gmd:alternateTitle/gco:CharacterString"), "No alternate titles")

    def fecha_de(tipo_fecha: str) -> str:
        return _fecha(x.texto(f"{cita}/gmd:date/gmd:CI_Date[gmd:dateType/gmd:CI_DateTypeCode/@codeListValue='{tipo_fecha}']"
                              "/gmd:date/*"))

    campo("Creation date", fecha_de("creation"), "No creation date specified")
    campo("Publication date", fecha_de("publication"), "No publication date specified")
    campo("Revision date", fecha_de("revision"))
    forma = x.texto(f"{cita}/gmd:presentationForm/gmd:CI_PresentationFormCode/@codeListValue")
    campo("Presentation formats", PRESENTACION.get(forma, forma), "No presentation formats specified", espacio=None)

    seccion("Citation Contacts")
    contactos(f"{cita}/gmd:citedResponsibleParty/gmd:CI_ResponsibleParty", "Responsible party")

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
    denominador = x.texto(f"{ident}/gmd:spatialResolution/gmd:MD_Resolution/gmd:equivalentScale"
                          "/gmd:MD_RepresentativeFraction/gmd:denominator/gco:Integer")
    campo("Dataset's scale", denominador, "No scale specified")
    entorno = x.texto(f"{ident}/gmd:environmentDescription/gco:CharacterString")
    sistema = f"{platform.system()} {platform.release()} Version {platform.version()}"
    campo("Processing environment", f"{sistema} ; {entorno}" if entorno else sistema, espacio=None)

    p("Extents", "Heading3")
    p("Geographic extent (Project Boundary)", "CategoryHeader")
    p("Extend contains the resource - Yes")
    esp(0.2)
    tabla_extension(*limites) if all(limites) else p("There is no extent for this item.", "NoContent")
    esp()
    p("Extent in the item's coordinate system ", "CategoryHeader")
    if gdb is not None and gdb.limites:
        xmin, ymin, xmax, ymax = gdb.limites
        tabla_extension(_num(xmin), _num(xmax), _num(ymax), _num(ymin))
    else:
        p("There is no extent for this item.", "NoContent")
    esp()

    seccion("Resource Points of Contacts")
    contactos(f"{ident}/gmd:pointOfContact/gmd:CI_ResponsibleParty", "Point of contact")

    # ---------------------------------------------------------------- Resource Constraints
    seccion("Resource Constraints")
    frecuencia = x.texto(f"{ident}/gmd:resourceMaintenance/gmd:MD_MaintenanceInformation"
                         "/gmd:maintenanceAndUpdateFrequency/gmd:MD_MaintenanceFrequencyCode/@codeListValue")
    p("<b>Resource maintenance</b>")
    p(FRECUENCIAS.get(frecuencia, frecuencia))
    esp()
    p("<b>Limitations of use</b>")
    p(escape(limitacion)) if limitacion else p("There are no use limitations for this item.", "NoContent")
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
    crs = _crs(wkid)
    p("<b>Coordinate System</b>", "CategoryHeader")
    p(f"<b>Type:</b> {crs['tipo']}", "Level1Item")
    p(f"<b>Geographic coordinate reference:</b> {escape(crs['geografico'])}", "Level1Item")
    p(f"<b>Projection:</b> {escape(crs['proyeccion'])}", "Level1Item")
    p(f"<b>Coordinate system units:</b> {escape(crs['unidades'])}", "Level1Item")
    p("<b>Coordinate Reference Details</b>", "CategoryHeader")
    p(f"<b>WKID:</b> {escape(wkid)}", "Level1Item")
    p(f"<b>Latest WKID:</b> {escape(wkid)}", "Level1Item")
    wkt = crs["wkt"] if len(crs["wkt"]) <= 190 else crs["wkt"][:190] + "..."
    p(f"<b>WKT:</b> {escape(wkt)}", "Level1Item")
    p("<b>Reference System Identifier</b>", "CategoryHeader")
    p(f"<b>WKID:</b> {escape(wkid)}", "Level1Item")
    p(f"<b>Version:</b> {escape(x.texto(f'{rs}/gmd:version/gco:CharacterString'))}", "Level1Item")
    p(f"<b>Codespace:</b> {escape(x.texto(f'{rs}/gmd:codeSpace/gco:CharacterString', defecto='EPSG'))}", "Level1Item")
    esp(0.2)

    # ---------------------------------------------------------------- Data Quality
    calidad = ".//gmd:dataQualityInfo/gmd:DQ_DataQuality"
    seccion("Data Quality")
    p("<b>Scope of quality information</b>", "CategoryHeader")
    alcance_calidad = x.texto(f"{calidad}/gmd:scope/gmd:DQ_Scope/gmd:level/gmd:MD_ScopeCode/@codeListValue",
                              defecto="dataset")
    p(f"<b>Resource level:</b> {escape(alcance_calidad.capitalize())}", "Level1Item")
    vector = ".//gmd:spatialRepresentationInfo/gmd:MD_VectorSpatialRepresentation"
    topologia = x.texto(f"{vector}/gmd:topologyLevel/gmd:MD_TopologyLevelCode/@codeListValue")
    objetos = x.nodos(f"{vector}/gmd:geometricObjects/gmd:MD_GeometricObjects")
    if topologia or objetos:
        p("<b>Vector data</b>", "CategoryHeader")
        if topologia:
            p(f"<b>Level of topology:</b> {escape(TOPOLOGIA.get(topologia, topologia))}", "Level1Item")
        for objeto in objetos:
            tipo_objeto = x.texto("gmd:geometricObjectType/gmd:MD_GeometricObjectTypeCode/@codeListValue", objeto)
            cantidad = x.texto("gmd:geometricObjectCount/gco:Integer", objeto)
            p(f"<b>{escape(OBJETOS.get(tipo_objeto, tipo_objeto))}:</b> {escape(cantidad)} objects", "Level1Item")
    for informe in x.nodos(f"{calidad}/gmd:report/*"):
        nombre_informe = TIPOS_INFORME.get(etree.QName(informe).localname, etree.QName(informe).localname)
        p(f"<b>Report - {escape(nombre_informe)}</b>", "CategoryHeader")
        for rotulo, xpath in (("Measure", "gmd:nameOfMeasure/gco:CharacterString"),
                              ("Measure description", "gmd:measureDescription/gco:CharacterString"),
                              ("Evaluation method", "gmd:evaluationMethodDescription/gco:CharacterString"),
                              ("Date", "gmd:dateTime/gco:DateTime"),
                              ("Value", "gmd:result/gmd:DQ_QuantitativeResult/gmd:value/gco:Record"),
                              ("Specification", "gmd:result/gmd:DQ_ConformanceResult/gmd:specification/gmd:CI_Citation"
                                                "/gmd:title/gco:CharacterString"),
                              ("Explanation", "gmd:result/gmd:DQ_ConformanceResult/gmd:explanation/gco:CharacterString")):
            valor = x.texto(xpath, informe)
            if valor:
                p(f"<b>{rotulo}:</b> {escape(_fecha(valor) if rotulo == 'Date' else valor)}", "Level1Item")
        conforme = x.texto("gmd:result/gmd:DQ_ConformanceResult/gmd:pass/gco:Boolean", informe)
        if conforme:
            p(f"<b>Conformance:</b> {'Pass' if conforme.lower() == 'true' else 'Fail'}", "Level1Item")
    esp(0.2)

    # ---------------------------------------------------------------- Lineage
    declaracion = x.texto(".//gmd:lineage/gmd:LI_Lineage/gmd:statement/gco:CharacterString")
    if declaracion:
        seccion("<b>Lineage</b>")
        esp(0.2)
        p(escape(declaracion))
        for paso in x.nodos(".//gmd:lineage/gmd:LI_Lineage/gmd:processStep/gmd:LI_ProcessStep"):
            cuando = _fecha(x.texto("gmd:dateTime/gco:DateTime", paso))
            descripcion = escape(x.texto("gmd:description/gco:CharacterString", paso))
            p(f"<b>Process step</b> {descripcion}" + (f" ({cuando})" if cuando else ""), "Level1Item")
        fuente = x.texto(".//gmd:lineage/gmd:LI_Lineage/gmd:source/gmd:LI_Source/gmd:description/gco:CharacterString")
        if fuente:
            p(f"<b>Source data</b> {escape(fuente)}", "Level1Item")
        esp()
    else:
        p("No lineage statement found.")

    # ---------------------------------------------------------------- Distribution
    seccion("Distribution")
    dist = ".//gmd:distributionInfo/gmd:MD_Distribution"
    contactos(f"{dist}/gmd:distributor/gmd:MD_Distributor/gmd:distributorContact/gmd:CI_ResponsibleParty",
              "Contact information")
    p("Distribution Format", "CategoryHeader")
    for nodo in x.nodos(formato):
        p(f"<b>Type</b>  {escape(x.texto('gmd:name/gco:CharacterString', nodo))}", "Level1Item")
        p(f"<b>Version</b> {escape(x.texto('gmd:version/gco:CharacterString', nodo))}", "Level1Item")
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
    contactos("gmd:contact/gmd:CI_ResponsibleParty", "Metadata contact")

    doc = SimpleDocTemplate(str(ruta_pdf), pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm, title=titulo)
    doc.build(el)
    return ruta_pdf

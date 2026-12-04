"""El metadato con el diseño del PDF, para editarlo campo a campo desde la interfaz.

`documento()` recorre el XML ISO 19139 en el mismo orden y con los mismos rótulos que el PDF
(`pdf.py` para ortoimagen y MDT, `pdf_gdb.py` para la base vectorial) y devuelve secciones con
campos. Cada campo editable lleva la ruta exacta del nodo en el XML; `aplicar()` escribe los valores
cambiados en esos nodos y conserva todo lo demás del archivo (orden, sangría, elementos que la vista
no muestra). Los valores que el PDF calcula a partir del ráster o del sistema de referencia no están
en el XML y se muestran como solo lectura.
"""
from __future__ import annotations

from lxml import etree

from .modelos import CLASIFICACIONES, RESTRICCIONES
from .pdf import (CONTENIDO, ESTADOS, FRECUENCIAS, IDIOMAS, JUEGOS, NS, PRESENTACION, REPRESENTACION, ROLES,
                  TEMAS)
from .pdf_gdb import TIPOS_INFORME

_SEP_ATRIBUTO = "/@"
ALCANCES = {"dataset": "Dataset", "series": "Series", "service": "Service", "featureType": "Feature type",
            "nonGeographicDataset": "Non geographic dataset", "tile": "Tile"}
CELDAS = {"point": "Point", "area": "Area"}
PIXEL = {"center": "Center", "lowerLeft": "Lower left", "lowerRight": "Lower right", "upperRight": "Upper right",
         "upperLeft": "Upper left"}
_NUMEROS = {"Decimal", "Real", "Integer", "Distance", "Measure", "Scale", "Length", "Angle"}


class ErrorDocumento(ValueError):
    pass


def _parsear(contenido: bytes):
    try:
        return etree.fromstring(contenido)
    except etree.XMLSyntaxError as e:
        raise ErrorDocumento(f"El XML está mal formado: {e}") from e


def _ruta(nodo) -> str:
    return nodo.getroottree().getelementpath(nodo)


class _Vista:
    def __init__(self, raiz):
        self.raiz = raiz
        self.secciones: list[dict] = []
        self.actual: list = []

    # ------------------------------------------------------------ lectura
    def nodos(self, xpath: str, nodo=None) -> list:
        return (nodo if nodo is not None else self.raiz).xpath(xpath, namespaces=NS)

    def nodo(self, xpath: str, nodo=None):
        r = self.nodos(xpath, nodo)
        return r[0] if r else None

    def texto(self, xpath: str, nodo=None, defecto: str = "") -> str:
        r = self.nodos(xpath, nodo)
        if not r:
            return defecto
        v = r[0] if isinstance(r[0], str) else (r[0].text or "")
        return v.strip() or defecto

    # ------------------------------------------------------------ estructura
    def seccion(self, titulo: str):
        self.actual = []
        self.secciones.append({"titulo": titulo, "elementos": self.actual})

    def subtitulo(self, texto: str, nivel: int = 1):
        self.actual.append({"tipo": "subtitulo", "texto": texto, "nivel": nivel})

    def vacio(self, texto: str):
        self.actual.append({"tipo": "vacio", "texto": texto})

    def info(self, rotulo: str, valor: str, nivel: int = 0):
        self.actual.append({"tipo": "info", "rotulo": rotulo, "valor": valor, "nivel": nivel})

    def rejilla(self, campos: list[dict]):
        self.actual.append({"tipo": "rejilla", "campos": campos})

    # ------------------------------------------------------------ campos editables
    def describir(self, rotulo: str, el, opciones: dict | None = None, parrafo: bool = False, nivel: int = 0) -> dict:
        """Campo editable para el elemento `el`: la ruta y el control dependen de su tipo."""
        local = etree.QName(el).localname
        if el.get("codeListValue") is not None:
            ruta, valor = f"{_ruta(el)}{_SEP_ATRIBUTO}codeListValue", el.get("codeListValue")
            control = "opciones" if opciones else "texto"
        else:
            ruta, valor = _ruta(el), (el.text or "").strip()
            if opciones:
                control = "opciones"
            elif local in _NUMEROS:
                control = "numero"
            elif local == "Boolean":
                control = "booleano"
            elif local == "Date":
                control = "fecha"
            elif local == "DateTime":
                control = "fechahora"
            elif parrafo or len(valor) > 110:
                control = "parrafo"
            else:
                control = "texto"
        campo = {"tipo": "campo", "rotulo": rotulo, "ruta": ruta, "valor": valor, "control": control, "nivel": nivel}
        if opciones:
            campo["opciones"] = dict(opciones) if valor in opciones or not valor else {valor: valor, **opciones}
        if el.get("uom"):
            campo["unidad"] = el.get("uom")
        return campo

    def campo(self, rotulo: str, xpath: str, nodo=None, vacio: str | None = "No especificado", **kw) -> bool:
        el = self.nodo(xpath, nodo)
        if el is None or len(el):  # inexistente o con hijos: no hay un valor simple que editar
            if vacio is not None:
                self.actual.append({"tipo": "info", "rotulo": rotulo, "valor": "", "vacio": vacio,
                                    "nivel": kw.get("nivel", 0)})
            return False
        self.actual.append(self.describir(rotulo, el, **kw))
        return True

    def campos(self, rotulo: str, xpath: str, nodo=None, vacio: str | None = None, **kw) -> int:
        """Un campo por cada nodo (palabras clave, párrafos de la licencia, categorías…)."""
        nodos = [n for n in self.nodos(xpath, nodo) if not len(n)]
        if not nodos:
            if vacio is not None:
                self.actual.append({"tipo": "info", "rotulo": rotulo, "valor": "", "vacio": vacio,
                                    "nivel": kw.get("nivel", 0)})
            return 0
        self.actual.append({"tipo": "lista", "rotulo": rotulo, "nivel": kw.get("nivel", 0),
                            "campos": [self.describir("", n, **kw) for n in nodos]})
        return len(nodos)

    def extension(self, caja: str):
        """Tabla West / East / North / South como la del PDF."""
        lados = (("West", "westBoundLongitude"), ("East", "eastBoundLongitude"),
                 ("North", "northBoundLatitude"), ("South", "southBoundLatitude"))
        campos = []
        for rotulo, lado in lados:
            el = self.nodo(f"{caja}/gmd:{lado}/gco:Decimal")
            if el is not None:
                campos.append(self.describir(rotulo, el))
        self.rejilla(campos) if campos else self.vacio("There is no extent for this item.")

    def contacto(self, parte, encabezado: str):
        """El bloque de contacto del PDF (cita, punto de contacto, distribuidor, metadato)."""
        rol = self.nodo("gmd:role/gmd:CI_RoleCode", parte)
        self.subtitulo(encabezado)
        if rol is not None:
            self.actual.append(self.describir("Role", rol, opciones=ROLES, nivel=1))
        for rotulo, xpath in (("Individual's name", "gmd:individualName/gco:CharacterString"),
                              ("Organization's name", "gmd:organisationName/gco:CharacterString"),
                              ("Contact's position", "gmd:positionName/gco:CharacterString")):
            self.campo(rotulo, xpath, parte, vacio=None, nivel=1)
        self.subtitulo("Contact information", 2)
        c = "gmd:contactInfo/gmd:CI_Contact"
        self.campo("Phone · Voice", f"{c}/gmd:phone/gmd:CI_Telephone/gmd:voice/gco:CharacterString", parte,
                   vacio=None, nivel=1)
        d = f"{c}/gmd:address/gmd:CI_Address"
        for rotulo, xpath in (("Delivery point", "gmd:deliveryPoint/gco:CharacterString"),
                              ("City", "gmd:city/gco:CharacterString"),
                              ("Administrative area", "gmd:administrativeArea/gco:CharacterString"),
                              ("Postal code", "gmd:postalCode/gco:CharacterString"),
                              ("Country", "gmd:country/*"),
                              ("e-mail address", "gmd:electronicMailAddress/gco:CharacterString")):
            self.campo(rotulo, f"{d}/{xpath}", parte, vacio=None, nivel=1)
        self.campo("Online resource", f"{c}/gmd:onlineResource/gmd:CI_OnlineResource/gmd:linkage/gmd:URL", parte,
                   vacio=None, nivel=1)
        self.campo("Hours of service", f"{c}/gmd:hoursOfService/gco:CharacterString", parte, vacio=None, nivel=1)
        self.campo("Contact instructions", f"{c}/gmd:contactInstructions/gco:CharacterString", parte, vacio=None,
                   nivel=1)

    def contactos(self, xpath: str, encabezado: str):
        partes = self.nodos(xpath)
        if not partes:
            self.vacio("There is no contact for this item.")
        for parte in partes:
            self.contacto(parte, encabezado)


def documento(contenido: bytes) -> dict:
    """Secciones del PDF con sus campos, listas para pintarse y editarse en la interfaz."""
    raiz = _parsear(contenido)
    if not raiz.tag.endswith("}MD_Metadata"):
        raise ErrorDocumento("El archivo no es un metadato ISO 19139 (la raíz no es gmd:MD_Metadata).")
    v = _Vista(raiz)
    ident = ".//gmd:identificationInfo/gmd:MD_DataIdentification"
    cita = f"{ident}/gmd:citation/gmd:CI_Citation"
    vectorial = v.texto(f"{ident}/gmd:spatialRepresentationType/gmd:MD_SpatialRepresentationTypeCode"
                        "/@codeListValue") == "vector"
    titulo = v.texto(f"{cita}/gmd:title/gco:CharacterString", defecto="Sin título")

    # ---------------------------------------------------------------- Encabezado
    v.seccion("")
    v.campo("Title", f"{cita}/gmd:title/gco:CharacterString", parrafo=True)
    formato = v.texto(".//gmd:distributionInfo/gmd:MD_Distribution/gmd:distributionFormat/gmd:MD_Format"
                      "/gmd:name/gco:CharacterString")
    v.info("Type", (formato or "Vector dataset") if vectorial else "Raster Dataset")
    claves = f"{ident}/gmd:descriptiveKeywords/gmd:MD_Keywords"
    etiquetas = [t.strip() for t in v.nodos(f"{claves}/gmd:keyword/gco:CharacterString/text()") if t.strip()]
    if etiquetas:
        v.info("Tags", ", ".join(etiquetas))
    v.campo("Summary", f"{ident}/gmd:purpose/gco:CharacterString", vacio="There are no summary for this item.",
            parrafo=True)
    v.campo("Description", f"{ident}/gmd:abstract/gco:CharacterString",
            vacio="There are no description for this item.", parrafo=True)
    v.campo("Credits", f"{ident}/gmd:credit/gco:CharacterString", vacio="There are no credits for this item.",
            parrafo=True)
    v.campos("Use limitations", f"{ident}/gmd:resourceConstraints/gmd:MD_Constraints/gmd:useLimitation"
             "/gco:CharacterString", vacio="There are no use limitations for this item.", parrafo=True)
    v.subtitulo("Extent")
    v.subtitulo("Geographic extent (Project Boundary)", 2)
    caja = f"{ident}/gmd:extent/gmd:EX_Extent/gmd:geographicElement/gmd:EX_GeographicBoundingBox"
    v.extension(caja)

    # ---------------------------------------------------------------- Topics and Keywords
    v.seccion("Topics and Keywords")
    v.campos("Themes or categories of the resource", f"{ident}/gmd:topicCategory/gmd:MD_TopicCategoryCode",
             vacio="No themes specified", opciones=TEMAS)
    v.info("Content Type", "Downloadable Data")
    por_tipo = "/gmd:keyword/gco:CharacterString"
    v.campos("Theme keywords", f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='theme']{por_tipo}",
             vacio="No theme keywords specified")
    v.campos("Place keywords", f"{claves}[gmd:type/gmd:MD_KeywordTypeCode/@codeListValue='place']{por_tipo}",
             vacio="No place keywords specified")
    otras = f"{claves}[not(gmd:type) or gmd:type/gmd:MD_KeywordTypeCode/@codeListValue!='theme' and " \
            f"gmd:type/gmd:MD_KeywordTypeCode/@codeListValue!='place']{por_tipo}"
    v.campos("Other keywords", otras)

    # ---------------------------------------------------------------- Citation
    v.seccion("Citation")
    v.campo("Title", f"{cita}/gmd:title/gco:CharacterString", parrafo=True)
    v.campo("Alternate titles", f"{cita}/gmd:alternateTitle/gco:CharacterString", vacio="No alternate titles")
    for rotulo, tipo, vacio in (("Creation date", "creation", "No creation date specified"),
                                ("Publication date", "publication", "No publication date specified"),
                                ("Revision date", "revision", None)):
        v.campo(rotulo, f"{cita}/gmd:date/gmd:CI_Date[gmd:dateType/gmd:CI_DateTypeCode/@codeListValue='{tipo}']"
                "/gmd:date/*", vacio=vacio)
    v.campo("Presentation formats", f"{cita}/gmd:presentationForm/gmd:CI_PresentationFormCode",
            vacio="No presentation formats specified", opciones=PRESENTACION)
    v.campo("Identifier", f"{cita}/gmd:identifier/*/gmd:code/gco:CharacterString", vacio=None)

    v.seccion("Citation Contacts")
    v.contactos(f"{cita}/gmd:citedResponsibleParty/gmd:CI_ResponsibleParty", "Responsible party")

    # ---------------------------------------------------------------- Resource Details
    v.seccion("Resource Details")
    v.campo("Dataset languages", f"{ident}/gmd:language/gmd:LanguageCode", opciones=IDIOMAS)
    v.campo("Dataset character set", f"{ident}/gmd:characterSet/gmd:MD_CharacterSetCode", opciones=JUEGOS)
    v.campo("Status", f"{ident}/gmd:status/gmd:MD_ProgressCode", opciones=ESTADOS)
    v.campo("Spatial representation type",
            f"{ident}/gmd:spatialRepresentationType/gmd:MD_SpatialRepresentationTypeCode", opciones=REPRESENTACION)
    v.campo("Spatial resolution", f"{ident}/gmd:spatialResolution/gmd:MD_Resolution/gmd:distance/gco:Distance",
            vacio=None)
    v.campo("Dataset's scale", f"{ident}/gmd:spatialResolution/gmd:MD_Resolution/gmd:equivalentScale"
            "/gmd:MD_RepresentativeFraction/gmd:denominator/gco:Integer", vacio=None)
    v.campo("Processing environment", f"{ident}/gmd:environmentDescription/gco:CharacterString",
            vacio="Se completa con el sistema operativo al generar el PDF")
    v.subtitulo("Extents")
    v.subtitulo("Geographic extent (Extent used for searching)", 2)
    v.info("Extend contains the resource", "Yes")
    v.extension(caja)
    v.subtitulo("Extent in the item's coordinate system", 2)
    v.vacio("Se calcula del " + ("archivo vectorial" if vectorial else "ráster") + " al generar el PDF.")

    v.seccion("Resource Points of Contacts")
    v.contactos(f"{ident}/gmd:pointOfContact/gmd:CI_ResponsibleParty", "Point of contact")

    # ---------------------------------------------------------------- Resource Constraints
    v.seccion("Resource Constraints")
    v.campo("Resource maintenance", f"{ident}/gmd:resourceMaintenance/gmd:MD_MaintenanceInformation"
            "/gmd:maintenanceAndUpdateFrequency/gmd:MD_MaintenanceFrequencyCode", opciones=FRECUENCIAS)
    v.campos("Limitations of use", f"{ident}/gmd:resourceConstraints/gmd:MD_Constraints/gmd:useLimitation"
             "/gco:CharacterString", vacio="There are no use limitations for this item.", parrafo=True)
    legal = f"{ident}/gmd:resourceConstraints/gmd:MD_LegalConstraints"
    n = v.campos("Licence", f"{legal}/gmd:useLimitation/gco:CharacterString", parrafo=True)
    n += v.campos("Other constraints", f"{legal}/gmd:otherConstraints/gco:CharacterString", parrafo=True)
    if not n:
        v.vacio("There is no licence for this item.")
    v.campos("Access constraints", f"{legal}/gmd:accessConstraints/gmd:MD_RestrictionCode", opciones=RESTRICCIONES)
    v.campos("Use constraints", f"{legal}/gmd:useConstraints/gmd:MD_RestrictionCode", opciones=RESTRICCIONES)
    v.campo("Security classification", f"{ident}/gmd:resourceConstraints/gmd:MD_SecurityConstraints"
            "/gmd:classification/gmd:MD_ClassificationCode", vacio=None, opciones=CLASIFICACIONES)

    # ---------------------------------------------------------------- Spatial Reference
    v.seccion("Spatial Reference")
    rs = ".//gmd:referenceSystemInfo/gmd:MD_ReferenceSystem/gmd:referenceSystemIdentifier/gmd:RS_Identifier"
    v.subtitulo("Reference System Identifier", 2)
    v.campo("WKID", f"{rs}/gmd:code/gco:CharacterString", nivel=1)
    v.campo("Version", f"{rs}/gmd:version/gco:CharacterString", vacio=None, nivel=1)
    v.campo("Codespace", f"{rs}/gmd:codeSpace/gco:CharacterString", vacio=None, nivel=1)
    v.vacio("El tipo, la proyección, las unidades y el WKT se calculan del código al generar el PDF.")

    if vectorial:
        # ------------------------------------------------------------ Data Quality (vectorial)
        v.seccion("Data Quality")
        calidad = ".//gmd:dataQualityInfo/gmd:DQ_DataQuality"
        v.campo("Resource level", f"{calidad}/gmd:scope/gmd:DQ_Scope/gmd:level/gmd:MD_ScopeCode", opciones=ALCANCES)
        vector = ".//gmd:spatialRepresentationInfo/gmd:MD_VectorSpatialRepresentation"
        for objeto in v.nodos(f"{vector}/gmd:geometricObjects/gmd:MD_GeometricObjects"):
            tipo = v.texto("gmd:geometricObjectType/gmd:MD_GeometricObjectTypeCode/@codeListValue", objeto)
            v.campo(f"{tipo.capitalize()} objects", "gmd:geometricObjectCount/gco:Integer", objeto, vacio=None)
        _informes(v, calidad)
    else:
        # ------------------------------------------------------------ Spatial Data Properties (ráster)
        v.seccion("Spatial Data Properties")
        geo = ".//gmd:spatialRepresentationInfo/gmd:MD_Georectified"
        v.subtitulo("Raster Properties", 2)
        v.campo("Number of Dimensions", f"{geo}/gmd:numberOfDimensions/gco:Integer", nivel=1)
        for eje, rotulo in zip(v.nodos(f"{geo}/gmd:axisDimensionProperties/gmd:MD_Dimension"), ("Y-axis", "X-axis")):
            v.subtitulo(f"Axis dimensions properties - {rotulo}", 2)
            v.campo("Dimension Size", "gmd:dimensionSize/gco:Integer", eje, nivel=1)
            v.campo("Resolution", "gmd:resolution/gco:Measure", eje, nivel=1)
        v.campo("Cell geometry", f"{geo}/gmd:cellGeometry/gmd:MD_CellGeometryCode", opciones=CELDAS)
        v.campo("Point in pixel", f"{geo}/gmd:pointInPixel/gmd:MD_PixelOrientationCode", vacio=None, opciones=PIXEL)
        v.campo("Transformation parameters are available", f"{geo}/gmd:transformationParameterAvailability/gco:Boolean")
        v.campo("Transformation dimension description",
                f"{geo}/gmd:transformationDimensionDescription/gco:CharacterString", vacio=None)
        v.campo("Check points are available", f"{geo}/gmd:checkPointAvailability/gco:Boolean")
        v.campo("Check point description", f"{geo}/gmd:checkPointDescription/gco:CharacterString", vacio=None)
        for punto in v.nodos(f"{geo}/gmd:cornerPoints/gml:Point"):
            v.campo("Corner Point", "gml:pos", punto)
        v.campo("Center point", f"{geo}/gmd:centerPoint/gml:Point/gml:pos", vacio=None)

        # ------------------------------------------------------------ Spatial Data Content (ráster)
        img = ".//gmd:contentInfo/gmd:MD_ImageDescription"
        v.seccion("Spatial Data Content")
        v.subtitulo("Image Description", 2)
        v.campo("Type of information", f"{img}/gmd:contentType/gmd:MD_CoverageContentTypeCode", opciones=CONTENIDO,
                nivel=1)
        v.campo("Attribute described by cell values", f"{img}/gmd:attributeDescription/gco:RecordType", nivel=1)
        for banda in v.nodos(f"{img}/gmd:dimension/gmd:MD_Band"):
            v.subtitulo("Band information", 2)
            v.campo("Description", "gmd:descriptor/gco:CharacterString", banda, nivel=1)
            v.campo("Name", "gmd:sequenceIdentifier/gco:MemberName/gco:aName/gco:CharacterString", banda, nivel=1)
            v.campo("Maximum value", "gmd:maxValue/gco:Real", banda, vacio=None, nivel=1)
            v.campo("Minimum value", "gmd:minValue/gco:Real", banda, vacio=None, nivel=1)
            v.campo("Number of bits per value", "gmd:bitsPerValue/gco:Integer", banda, vacio=None, nivel=1)
        v.campo("Percent Cloud Cover", f"{img}/gmd:cloudCoverPercentage/gco:Real", vacio=None)
        v.campo("Number of lossy compression cycles", f"{img}/gmd:compressionGenerationQuantity/gco:Integer",
                vacio="No disponible")
        for rotulo, elemento in (("Triangulation has been performed", "triangulationIndicator"),
                                 ("Radiometric calibration is available", "radiometricCalibrationDataAvailability"),
                                 ("Camera calibration is available", "cameraCalibrationInformationAvailability"),
                                 ("Film distortion information is available", "filmDistortionInformationAvailability"),
                                 ("Lens distortion information is available", "lensDistortionInformationAvailability")):
            v.campo(rotulo, f"{img}/gmd:{elemento}/gco:Boolean", vacio="No disponible")
        informes = ".//gmd:dataQualityInfo/gmd:DQ_DataQuality"
        if v.nodos(f"{informes}/gmd:report/*"):
            v.seccion("Data Quality")
            _informes(v, informes)

    # ---------------------------------------------------------------- Lineage
    v.seccion("Lineage")
    linaje = ".//gmd:lineage/gmd:LI_Lineage"
    v.campo("Statement", f"{linaje}/gmd:statement/gco:CharacterString", vacio="No lineage statement found.",
            parrafo=True)
    for paso in v.nodos(f"{linaje}/gmd:processStep/gmd:LI_ProcessStep"):
        v.subtitulo("Process step", 2)
        v.campo("Description", "gmd:description/gco:CharacterString", paso, nivel=1)
        v.campo("Date", "gmd:dateTime/gco:DateTime", paso, vacio=None, nivel=1)
    v.campos("Source data", f"{linaje}/gmd:source/gmd:LI_Source/gmd:description/gco:CharacterString", parrafo=True)

    # ---------------------------------------------------------------- Distribution
    v.seccion("Distribution")
    dist = ".//gmd:distributionInfo/gmd:MD_Distribution"
    v.contactos(f"{dist}/gmd:distributor/gmd:MD_Distributor/gmd:distributorContact/gmd:CI_ResponsibleParty",
                "Contact information")
    for formato in v.nodos(f"{dist}/gmd:distributionFormat/gmd:MD_Format"):
        v.subtitulo("Distribution Format", 2)
        v.campo("Type", "gmd:name/gco:CharacterString", formato, nivel=1)
        v.campo("Version", "gmd:version/gco:CharacterString", formato, nivel=1)
    for enlace in v.nodos(f"{dist}/gmd:transferOptions/gmd:MD_DigitalTransferOptions/gmd:onLine"
                          "/gmd:CI_OnlineResource"):
        v.subtitulo("Online resource", 2)
        v.campo("Linkage", "gmd:linkage/gmd:URL", enlace, nivel=1)
        v.campo("Name", "gmd:name/gco:CharacterString", enlace, vacio=None, nivel=1)

    # ---------------------------------------------------------------- Metadata Details
    v.seccion("Metadata Details")
    v.campo("Metadata language", "gmd:language/gmd:LanguageCode", opciones=IDIOMAS)
    v.campo("Metadata character set", "gmd:characterSet/gmd:MD_CharacterSetCode", opciones=JUEGOS)
    v.campo("Metadata identifier", "gmd:fileIdentifier/gco:CharacterString")
    v.campo("Scope of the data described by the metadata", "gmd:hierarchyLevel/gmd:MD_ScopeCode", opciones=ALCANCES)
    v.campo("Scope name", "gmd:hierarchyLevelName/gco:CharacterString", vacio=None)
    v.campo("Last update", "gmd:dateStamp/*")
    v.subtitulo("Metadata properties", 2)
    v.campo("Metadata format", "gmd:metadataStandardName/gco:CharacterString", vacio="ISO 19139", nivel=1)
    v.campo("Standard version", "gmd:metadataStandardVersion/gco:CharacterString", vacio=None, nivel=1)

    v.seccion("Metadata Contacts")
    v.contactos("gmd:contact/gmd:CI_ResponsibleParty", "Metadata contact")

    return {"titulo": titulo, "vectorial": vectorial, "secciones": [s for s in v.secciones if s["elementos"]]}


def _informes(v: _Vista, calidad: str):
    for informe in v.nodos(f"{calidad}/gmd:report/*"):
        local = etree.QName(informe).localname
        v.subtitulo(f"Report - {TIPOS_INFORME.get(local, local)}", 2)
        for rotulo, xpath in (("Measure", "gmd:nameOfMeasure/gco:CharacterString"),
                              ("Measure description", "gmd:measureDescription/gco:CharacterString"),
                              ("Evaluation method", "gmd:evaluationMethodDescription/gco:CharacterString"),
                              ("Date", "gmd:dateTime/gco:DateTime"),
                              ("Value", "gmd:result/gmd:DQ_QuantitativeResult/gmd:value/gco:Record"),
                              ("Specification", "gmd:result/gmd:DQ_ConformanceResult/gmd:specification"
                                                "/gmd:CI_Citation/gmd:title/gco:CharacterString"),
                              ("Explanation", "gmd:result/gmd:DQ_ConformanceResult/gmd:explanation"
                                              "/gco:CharacterString"),
                              ("Conformance (pass)", "gmd:result/gmd:DQ_ConformanceResult/gmd:pass/gco:Boolean")):
            v.campo(rotulo, xpath, informe, vacio=None, nivel=1)


def aplicar(contenido: bytes, cambios: list[dict]) -> bytes:
    """Escribe los valores editados en sus nodos y devuelve el XML completo.

    Solo cambia el texto (o el `codeListValue`) de los nodos indicados; el resto del archivo queda igual.
    """
    raiz = _parsear(contenido)
    for cambio in cambios:
        ruta, valor = str(cambio.get("ruta", "")), str(cambio.get("valor", ""))
        atributo = None
        if _SEP_ATRIBUTO in ruta:
            ruta, atributo = ruta.rsplit(_SEP_ATRIBUTO, 1)
        try:
            el = raiz if ruta in ("", ".") else raiz.find(ruta)
        except SyntaxError:
            el = None
        if el is None or (atributo and atributo != "codeListValue"):
            raise ErrorDocumento(f"No se encontró en el XML el elemento editado ({ruta}). "
                                 "Vuelva a cargar la vista de documento.")
        if atributo:
            anterior = el.get(atributo) or ""
            el.set(atributo, valor)
            if (el.text or "").strip() in ("", anterior):  # el texto visible del código acompaña al valor
                el.text = valor
        else:
            if len(el):
                raise ErrorDocumento(f"El elemento {etree.QName(el).localname} tiene elementos hijos; "
                                     "edítelo en la pestaña XML.")
            el.text = valor
    salida = etree.tostring(raiz.getroottree(), xml_declaration=True, encoding="UTF-8")
    return salida + b"\n" if contenido.endswith(b"\n") and not salida.endswith(b"\n") else salida

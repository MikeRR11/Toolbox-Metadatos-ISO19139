"""Prueba principal: el XML generado pasa los XSD oficiales de ISO 19139."""
from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from lxml import etree

from conftest import crear_geotiff, crear_limite
from metadatos_orto.generador import ErrorEntrada, generar, proponer
from metadatos_orto.miniatura import MiniaturaRequiereConfirmacion
from metadatos_orto.modelos import Solicitud
from metadatos_orto.validador import validar_xml

NS = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco",
      "gml": "http://www.opengis.net/gml/3.2"}


def _x(xml: bytes, ruta: str):
    return etree.fromstring(xml).xpath(ruta, namespaces=NS)


def _sin_errores(reporte):
    assert reporte.valido, [f"{h.origen} L{h.linea}: {h.mensaje}" for h in reporte.hallazgos if h.nivel == "error"]
    assert reporte.valido_xsd


def test_xml_minimo_es_valido(datos):
    r = generar(Solicitud(**datos))
    _sin_errores(r.reporte)
    assert r.ruta_xml.name == "Orto10_Metadato_15759006_20250225.xml"
    assert r.ruta_xml.read_bytes() == r.xml
    assert _x(r.xml, "string(gmd:fileIdentifier/gco:CharacterString)") == "Orto10_Metadato_15759006_20250225"


def test_xml_completo_es_valido(datos, tmp_path):
    datos.update(
        raster=str(crear_geotiff(tmp_path / "jpeg.tif", vistas=True, compresion="JPEG")),
        fecha_vuelo_fin="2025-02-27", nubes=1.5, miniatura=True, identificador_uuid=True,
        proposito="Insumo para catastro.", credito="Equipo de vuelo", software="Metashape 2.1",
        categorias=["imageryBaseMapsEarthCover", "planningCadastre"],
        propietario={"organizacion": "Alcaldía de Sogamoso", "ciudad": "Sogamoso", "sitio_web": "https://ejemplo.gov.co"},
        distribuidor={"organizacion": "Distribuciones Geo", "direccion": "Carrera 9 # 9 - 9", "email": "d@ejemplo.co"},
        licencia="Todos los derechos reservados.", restriccion_acceso="restricted", restriccion_uso="copyright",
        otras_restricciones="Uso interno del contratante.", clasificacion_seguridad="unclassified",
        remuestreo="Bilineal", puntos_control=True, descripcion_puntos_control="12 puntos GNSS",
        calibracion_camara=True, nivel_procesamiento="Ortorrectificado",
        fecha_publicacion="2025-05-15", fecha_revision="2025-06-01", fecha_metadato="2025-06-02",
        enlace_descarga="https://ejemplo.com.co/orto.tif",
        declaracion_calidad="Producto revisado internamente.",
        pasos_proceso=[{"descripcion": "Aerotriangulación", "fecha": "2025-03-01"}, {"descripcion": "Mosaico"}],
        informes=[
            {"tipo": "DQ_AbsoluteExternalPositionalAccuracy", "medida": "RMSE horizontal", "valor": 0.12, "unidad": "m",
             "metodo_tipo": "directExternal", "fecha": "2025-03-10", "conforme": True,
             "especificacion": "Especificación técnica del contrato", "fecha_especificacion": "2024-01-01",
             "explicacion": "RMSE menor que 0,30 m"},
            {"tipo": "DQ_CompletenessOmission", "medida": "Totalidad"},
        ],
    )
    r = generar(Solicitud(**datos))
    _sin_errores(r.reporte)
    assert r.reporte.advertencias == 0
    assert r.ruta_miniatura and r.ruta_miniatura.is_file()
    assert _x(r.xml, "string(//gmd:graphicOverview//gmd:fileName/gco:CharacterString)") == r.ruta_miniatura.name
    assert len(_x(r.xml, "//gmd:citedResponsibleParty")) == 2
    assert _x(r.xml, "string(//gmd:distributorContact//gmd:organisationName/gco:CharacterString)") == "Distribuciones Geo"
    assert _x(r.xml, "string(//gml:TimePeriod/gml:endPosition)") == "2025-02-27"
    assert _x(r.xml, "string(//gmd:compressionGenerationQuantity/gco:Integer)") == "1"  # JPEG = 1 ciclo con pérdida
    assert len(_x(r.xml, "//gmd:dataQualityInfo//gmd:report")) == 2
    assert len(_x(r.xml, "string(gmd:fileIdentifier/gco:CharacterString)")) == 36


def test_corrige_los_defectos_del_toolbox(datos):
    """Cada defecto del XML armado a mano por el toolbox queda corregido."""
    r = generar(Solicitud(**datos))
    raiz = etree.fromstring(r.xml)
    hijos = [etree.QName(e).localname for e in raiz]
    assert hijos.index("contact") < hijos.index("dateStamp")
    ident = [etree.QName(e).localname for e in raiz.find("gmd:identificationInfo/gmd:MD_DataIdentification", NS)]
    assert ident.index("spatialResolution") < ident.index("language") < ident.index("topicCategory") < ident.index("extent")
    assert _x(r.xml, "string(//gmd:pointInPixel/gmd:MD_PixelOrientationCode)") == "upperLeft"
    assert _x(r.xml, "string(//gmd:cellGeometry/gmd:MD_CellGeometryCode/@codeListValue)") == "area"
    assert _x(r.xml, "string(//gmd:EX_TemporalExtent/gmd:extent/gml:TimeInstant/gml:timePosition)") == "2025-02-25"
    # una banda por <dimension>, no todas dentro de uno solo
    assert len(_x(r.xml, "//gmd:contentInfo//gmd:dimension")) == 3
    assert all(len(d) == 1 for d in _x(r.xml, "//gmd:contentInfo//gmd:dimension"))
    # mes en español y números con formato colombiano, sin depender del locale
    resumen = _x(r.xml, "string(//gmd:abstract/gco:CharacterString)")
    assert "25 de febrero de 2025" in resumen and "0,09 hectáreas" in resumen and "1:1.000" in resumen
    # nada del IGAC ni aprobaciones no declaradas, ni la dirección fija del distribuidor
    texto = r.xml.decode("utf-8")
    for fijo in ("APROBADO", "471-2020", "Carrera 30 # 48", "Creative Commons"):
        assert fijo not in texto
    assert _x(r.xml, "string(//gmd:spatialRepresentationType/*/@codeListValue)") == "grid"
    assert _x(r.xml, "string(//gmd:dateStamp/gco:Date)") == date.today().isoformat()


def test_valores_calculados(datos):
    p = proponer(Solicitud(**datos))
    assert p.raster.epsg == 9377 and p.raster.gsd_cm == pytest.approx(10.0)
    assert (p.raster.columnas, p.raster.filas, len(p.raster.bandas)) == (400, 300, 3)
    assert p.limite.area_ha == pytest.approx(36 * 26 / 10_000)  # 40×30 m menos 2 m de margen
    assert -73.0 < p.limite.oeste < p.limite.este < -72.9 and 5.7 < p.limite.sur < p.limite.norte < 5.8
    assert p.nombre == "Orto10_15759006_20250225"
    assert p.titulo == "Ortoimagen. Departamento de Boyacá. Municipio de Sogamoso. Centro Poblado Alcaparral. GSD 10 cm. Año 2025"
    assert p.escala == "1:1.000" and p.ciclos_compresion == 0 and not p.advertencias


def test_ubicaciones(datos):
    datos.update(municipio="", centro_poblado="")
    assert proponer(Solicitud(**datos)).titulo.startswith("Ortoimagen. Departamento de Boyacá. GSD")
    datos.update(municipio="15759", centro_poblado="15759000")
    p = proponer(Solicitud(**datos))
    assert "Cabecera Municipal de Sogamoso" in p.titulo and "Municipio de Sogamoso" not in p.titulo
    datos.update(centro_poblado="25001000")
    with pytest.raises(ValueError):
        proponer(Solicitud(**datos))


def test_advertencias_de_insumos(datos, tmp_path):
    datos["limite"] = str(crear_limite(tmp_path / "lejos.geojson", desplazamiento=100_000))
    datos["nombres_bandas"] = ["R", "G"]
    p = proponer(Solicitud(**datos))
    assert any("nombres de banda" in a for a in p.advertencias)
    assert any("no se superpone" in a for a in p.advertencias)
    import rasterio
    from rasterio.transform import from_origin
    otro = tmp_path / "wgs84.tif"
    with rasterio.open(otro, "w", driver="GTiff", width=10, height=10, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_origin(-72.9, 5.7, 1e-5, 1e-5)) as ds:
        ds.write(np.zeros((1, 10, 10), dtype="uint8"))
    datos["raster"] = str(otro)
    p = proponer(Solicitud(**datos))
    assert any("EPSG:9377" in a for a in p.advertencias) and any("geográfico" in a for a in p.advertencias)
    _sin_errores(generar(Solicitud(**datos)).reporte)  # aun así el XML es válido


def test_errores_de_entrada(datos, tmp_path):
    with pytest.raises(ValueError, match="No existe el archivo ráster"):
        proponer(Solicitud(**{**datos, "raster": str(tmp_path / "no.tif")}))
    with pytest.raises(ErrorEntrada, match="carpeta de salida"):
        generar(Solicitud(**{**datos, "carpeta_salida": "relativa"}))
    with pytest.raises(ValueError):
        Solicitud(**{**datos, "categorias": ["inventada"]})
    with pytest.raises(ValueError):
        Solicitud(**{**datos, "sensor": "  "})


def test_crea_la_carpeta_de_salida(datos, tmp_path):
    carpeta = tmp_path / "nueva" / "metadatos"
    generar(Solicitud(**{**datos, "carpeta_salida": str(carpeta)}))
    assert list(carpeta.glob("*.xml"))


def test_miniatura_pide_confirmacion_sin_vistas_reducidas(datos, tmp_path, monkeypatch):
    import metadatos_orto.miniatura as m
    monkeypatch.setattr(m, "MEGAPIXELES_SIN_AVISO", 0.01)
    datos["miniatura"] = True
    with pytest.raises(MiniaturaRequiereConfirmacion):
        generar(Solicitud(**datos))
    assert generar(Solicitud(**{**datos, "forzar_miniatura": True})).ruta_miniatura.is_file()
    con_vistas = crear_geotiff(tmp_path / "vistas.tif", vistas=True)
    assert generar(Solicitud(**{**datos, "raster": str(con_vistas)})).ruta_miniatura.is_file()


def test_imagen_de_16_bits_y_cuatro_bandas(datos, tmp_path):
    datos["raster"] = str(crear_geotiff(tmp_path / "rgbn.tif", bandas=4, tipo="uint16", vistas=True))
    datos["miniatura"] = True
    r = generar(Solicitud(**datos))
    _sin_errores(r.reporte)
    assert _x(r.xml, "//gmd:MD_Band/gmd:bitsPerValue/gco:Integer/text()") == ["16"] * 4
    assert _x(r.xml, "string((//gmd:MD_Band)[4]//gco:aName/gco:CharacterString)") == "Infrarrojo"


def _texto_pdf(ruta):
    from pypdf import PdfReader
    return "\n".join(pagina.extract_text() for pagina in PdfReader(str(ruta)).pages)


def test_pdf_minimo(datos):
    assert generar(Solicitud(**datos)).ruta_pdf is None
    r = generar(Solicitud(**{**datos, "pdf": True}))
    assert r.ruta_pdf == r.ruta_xml.with_suffix(".pdf") and r.ruta_pdf.read_bytes().startswith(b"%PDF")
    texto = _texto_pdf(r.ruta_pdf)
    # mismas secciones y en el mismo orden que el PDF de los scripts de ArcGIS
    secciones = ["Summary", "Description", "Credits", "Use limitations", "Extent", "Scale Range",
                 "Topics and Keywords", "Citation", "Citation Contacts", "Locales", "Resource Details", "Extents",
                 "Resource Points of Contacts", "Resource Constraints", "Spatial Reference",
                 "Spatial Data Properties", "Spatial Data Content", "Lineage", "Distribution", "Metadata Details",
                 "Metadata Contacts"]
    posiciones = [texto.index(s, 0) for s in secciones]
    assert all(texto.index(s, posiciones[i - 1] if i else 0) >= 0 for i, s in enumerate(secciones))
    assert "Sogamoso" in texto and "9377" in texto and "Number of Bands 3" in texto
    assert "Orto10_Metadato_15759006_20250225" in texto


def test_pdf_completo_con_miniatura(datos, tmp_path):
    datos.update(raster=str(crear_geotiff(tmp_path / "v.tif", vistas=True)), miniatura=True, pdf=True,
                 proposito="Insumo para catastro <urbano> & rural.", credito="Equipo de vuelo",
                 distribuidor={"organizacion": "Distribuciones Geo", "email": "d@ejemplo.co"})
    r = generar(Solicitud(**datos))
    assert not [a for a in r.advertencias if "PDF" in a]
    from pypdf import PdfReader
    lector = PdfReader(str(r.ruta_pdf))
    assert len(lector.pages[0].images) == 1
    texto = _texto_pdf(r.ruta_pdf)
    assert "Insumo para catastro <urbano> & rural." in texto and "Distribuciones Geo" in texto
    assert "Has Pyramids TRUE" in texto


def test_limite_con_wkt_de_esri_no_se_reproyecta(tmp_path):
    """Una capa con el WKT de Esri de Origen-Nacional (shapefile, .gdb) se reconoce como EPSG:9377."""
    import numpy as np
    import pyogrio
    import pyproj
    import shapely
    from metadatos_orto.limite import leer_limite

    wkt = pyproj.CRS.from_epsg(9377).to_wkt("WKT1_ESRI")
    poligono = shapely.box(5006002, 2192972, 5006038, 2192998)
    ruta = tmp_path / "limite_esri.shp"
    pyogrio.raw.write(str(ruta), geometry=np.array([shapely.to_wkb(poligono)], dtype=object), field_data=[],
                      fields=[], crs=wkt, geometry_type="Polygon")
    info = leer_limite(ruta)
    assert info.epsg == 9377 and not [a for a in info.advertencias if "reproyectó" in a]
    assert abs(info.area_ha - poligono.area / 10_000) < 1e-9

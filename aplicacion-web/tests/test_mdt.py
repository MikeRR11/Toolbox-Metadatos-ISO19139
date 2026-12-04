"""Metadato de MDT: XML válido, textos y contenido propios del modelo de elevación."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from lxml import etree
from rasterio.transform import from_origin

from conftest import X0, Y0, crear_limite
from metadatos_orto.generador import ErrorEntrada
from metadatos_orto.productos import mdt, sensores

NS = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco",
      "gml": "http://www.opengis.net/gml/3.2"}
MALLA, ANCHO, ALTO = 1.0, 60, 40  # 60 m × 40 m: contiene el límite de conftest (36 m × 26 m)


def crear_mdt(ruta: Path, malla: float = MALLA, epsg: int = 9377, nodata: float | None = -9999.0) -> Path:
    filas, columnas = np.mgrid[0:ALTO, 0:ANCHO]
    datos = (2500 + filas * 1.5 + columnas * 0.25).astype("float32")  # 2500,00 a 2573,25 m
    if nodata is not None:
        datos[0, 0] = nodata
    transformacion = from_origin(X0, Y0, malla, malla) if epsg == 9377 else from_origin(-72.93, 5.72, 1e-5, 1e-5)
    with rasterio.open(ruta, "w", driver="GTiff", width=ANCHO, height=ALTO, count=1, dtype="float32",
                       crs=f"EPSG:{epsg}", transform=transformacion, nodata=nodata) as ds:
        ds.write(datos, 1)
    return ruta


@pytest.fixture()
def datos_mdt(tmp_path, datos) -> dict:
    datos.update(raster=str(crear_mdt(tmp_path / "mdt.tif")), limite=str(crear_limite(tmp_path / "limite_mdt.geojson")),
                 sensor="Leica ALS 80-HP", puntos_lidar=True)
    return datos


def _x(xml: bytes, ruta: str):
    return etree.fromstring(xml).xpath(ruta, namespaces=NS)


def _sin_errores(reporte):
    assert reporte.valido, [f"{h.origen} L{h.linea}: {h.mensaje}" for h in reporte.hallazgos if h.nivel == "error"]
    assert reporte.valido_xsd


def test_xml_de_mdt_es_valido(datos_mdt):
    r = mdt.generar(mdt.Solicitud(**datos_mdt))
    _sin_errores(r.reporte)
    assert r.ruta_xml.name == "MDT1_Metadato_15759006_20250225.xml"
    assert r.ruta_xml.read_bytes() == r.xml
    assert _x(r.xml, "string(//gmd:alternateTitle/gco:CharacterString)") == "MDT1_15759006_20250225"
    assert _x(r.xml, "string(//gmd:CI_Citation/gmd:title/gco:CharacterString)").startswith("Modelo Digital de Terreno. ")
    assert "Malla 1 m" in r.propuesta.titulo and "Año 2025" in r.propuesta.titulo


def test_contenido_propio_del_mdt(datos_mdt):
    xml = mdt.generar(mdt.Solicitud(**datos_mdt)).xml
    assert _x(xml, "string(//gmd:CI_PresentationFormCode/@codeListValue)") == "modelDigital"
    assert _x(xml, "string(//gmd:MD_CoverageContentTypeCode/@codeListValue)") == "physicalMeasurement"
    assert _x(xml, "string(//gmd:topicCategory/gmd:MD_TopicCategoryCode)") == "elevation"
    assert _x(xml, "string(//gmd:MD_Band//gco:MemberName/gco:aName/gco:CharacterString)") == "Elevación"
    # El rango sale de las celdas con dato (el valor sin dato -9999 no cuenta) y va en metros.
    assert float(_x(xml, "string(//gmd:MD_Band/gmd:minValue/gco:Real)")) == pytest.approx(2500.25)
    assert float(_x(xml, "string(//gmd:MD_Band/gmd:maxValue/gco:Real)")) == pytest.approx(2573.25)
    assert _x(xml, "string(//gmd:MD_Band/gmd:units/gml:UnitDefinition/gml:catalogSymbol)") == "m"
    assert not _x(xml, "//gmd:cloudCoverPercentage")
    assert _x(xml, "string(//gmd:MD_Resolution/gmd:distance/gco:Distance)") == "1"
    assert _x(xml, "string(//gmd:MD_RepresentativeFraction/gmd:denominator/gco:Integer)") == "1000"
    palabras = _x(xml, "//gmd:MD_Keywords[gmd:type/*/@codeListValue='theme']/gmd:keyword/gco:CharacterString/text()")
    assert "Modelo Digital de Terreno" in palabras


@pytest.mark.parametrize("lidar, esperado", [(True, "puntos LIDAR provenientes del sensor"),
                                             (False, "imágenes provenientes del sensor")])
def test_textos_segun_insumo(datos_mdt, lidar, esperado):
    datos_mdt["puntos_lidar"] = lidar
    r = mdt.generar(mdt.Solicitud(**datos_mdt))
    resumen = _x(r.xml, "string(//gmd:abstract/gco:CharacterString)")
    assert esperado in resumen and "espaciadas cada 1 metro," in resumen and "escala 1:1.000" in resumen
    fuente = _x(r.xml, "string(//gmd:LI_Source/gmd:description/gco:CharacterString)")
    assert fuente.startswith("Puntos LIDAR capturados" if lidar else "Imágenes capturadas")
    assert "APROBADO" not in _x(r.xml, "string(//gmd:LI_Lineage/gmd:statement/gco:CharacterString)")


def test_malla_fraccionaria_y_escala(tmp_path, datos_mdt):
    datos_mdt["raster"] = str(crear_mdt(tmp_path / "mdt_05.tif", malla=0.5))
    p = mdt.proponer(mdt.Solicitud(**datos_mdt))
    assert p.nombre == "MDT0p5_15759006_20250225"
    assert "Malla 0,5 m" in p.titulo and "cada 0,5 metros" in p.resumen
    assert p.escala_denominador == 1000
    assert mdt.escala_por_malla(2) == 2000 and mdt.escala_por_malla(30) == 50000 and mdt.escala_por_malla(500) is None


def test_estadisticas_opcionales(datos_mdt):
    datos_mdt["estadisticas"] = False
    xml = mdt.generar(mdt.Solicitud(**datos_mdt)).xml
    assert not _x(xml, "//gmd:MD_Band/gmd:minValue") and not _x(xml, "//gmd:MD_Band/gmd:units")


def test_mdt_geografico_se_rechaza(tmp_path, datos_mdt):
    datos_mdt["raster"] = str(crear_mdt(tmp_path / "mdt_geo.tif", epsg=4326))
    with pytest.raises(ErrorEntrada, match="proyectado"):
        mdt.proponer(mdt.Solicitud(**datos_mdt))


def test_miniatura_y_pdf(datos_mdt):
    pypdf = pytest.importorskip("pypdf")
    datos_mdt.update(miniatura=True, pdf=True)
    r = mdt.generar(mdt.Solicitud(**datos_mdt))
    _sin_errores(r.reporte)
    assert r.advertencias == [] or all("PDF" not in a and "miniatura" not in a for a in r.advertencias)
    assert r.ruta_miniatura.is_file() and r.ruta_pdf.is_file()
    texto = " ".join(pagina.extract_text() for pagina in pypdf.PdfReader(str(r.ruta_pdf)).pages)
    assert "Modelo Digital de Terreno" in texto and "Elevación" in texto


def test_lista_de_sensores():
    lista = sensores()
    assert len(lista) == 50 and "Zenmuse P1" in lista and "Otro" not in lista
    assert all(s == s.strip() and "\xa0" not in s for s in lista)

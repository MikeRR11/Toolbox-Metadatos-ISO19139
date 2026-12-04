"""Ubicación de tipo proyecto (un sitio puntual en un sistema de referencia local) para los tres productos."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pyproj
import pytest
import rasterio
from lxml import etree
from rasterio.transform import from_origin

from metadatos_orto import sistema, textos
from metadatos_orto.divipola import resolver
from metadatos_orto.generador import generar
from metadatos_orto.modelos import Solicitud
from metadatos_orto.productos import gdb, mdt
from test_gdb import crear_gdb

NS = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco"}
# Transversa de Mercator local sobre SIRGAS 2000, como la del proyecto real que motivó la función (sin código EPSG).
WKT_LOCAL = ('PROJCS["TRANSVERSE_MERCATOR_M_SIRGAS",GEOGCS["GCS_SIRGAS_2000",DATUM["D_SIRGAS_2000",'
             'SPHEROID["GRS_1980",6378137.0,298.257222101004]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],'
             'PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",1039596.63],PARAMETER["False_Northing",996482.083],'
             'PARAMETER["Central_Meridian",-73.7206838889006],PARAMETER["Scale_Factor",1.00047036],'
             'PARAMETER["Latitude_Of_Origin",4.56429979739995],UNIT["Meter",1.0]]')
X0, Y0 = 1_039_500.0, 996_600.0
SITIO = "el portal de salida del túnel Guatiquía, Chingaza"
PROYECTO = dict(departamento="25", municipio="25279", centro_poblado="", proyecto=SITIO,
                tipo_proyecto="Proyecto de ingeniería")
FRASE = "del proyecto de ingeniería en el portal de salida del túnel Guatiquía, Chingaza, municipio de Fómeque, " \
        "departamento de Cundinamarca"


def _raster_local(ruta: Path, gsd: float, bandas: int = 3, tipo: str = "uint8") -> Path:
    datos = np.full((bandas, 200, 300), 120, dtype=tipo)
    with rasterio.open(ruta, "w", driver="GTiff", width=300, height=200, count=bandas, dtype=tipo, crs=WKT_LOCAL,
                       transform=from_origin(X0, Y0, gsd, gsd)) as ds:
        ds.write(datos)
    return ruta


def _limite_local(ruta: Path, gsd: float) -> Path:
    import pyogrio
    import shapely
    poligono = shapely.box(X0 + 10 * gsd, Y0 - 190 * gsd, X0 + 290 * gsd, Y0 - 10 * gsd)
    pyogrio.raw.write(str(ruta), geometry=np.array([shapely.to_wkb(poligono)], dtype=object), field_data=[],
                      fields=[], crs=WKT_LOCAL, geometry_type="Polygon")
    return ruta


def _x(xml: bytes, ruta: str):
    return etree.fromstring(xml).xpath(ruta, namespaces=NS)


@pytest.fixture()
def datos_proyecto(tmp_path, datos) -> dict:
    datos.update(PROYECTO, raster=str(_raster_local(tmp_path / "OFM_Chingaza_PTL_TIFF.tif", 0.0281)),
                 limite=str(_limite_local(tmp_path / "limite_local.shp", 0.0281)), fecha_vuelo="2026-08-26",
                 sensor="DJI Zenmuse L2")
    return datos


def test_sistema_local_no_recibe_un_epsg_parecido():
    """Con baja confianza PROJ propone un sistema de otro país: solo se acepta si los parámetros coinciden."""
    assert sistema.epsg_de(WKT_LOCAL) is None
    assert sistema.epsg_de(pyproj.CRS.from_epsg(9377).to_wkt("WKT1_ESRI")) == 9377
    assert sistema.describir(WKT_LOCAL) == (
        "proyección Transversa de Mercator sobre SIRGAS 2000 (latitud de origen 4,5642997974°, meridiano central "
        "-73,7206838889°, factor de escala 1,00047036, falso este 1039596,63 m, falso norte 996482,083 m)")


def test_frases_de_proyecto():
    u = resolver("25", "25279", "", SITIO, "Proyecto de ingeniería")
    assert textos.ubicacion_frase(u) == FRASE
    assert textos.palabras_lugar(u)[-2:] == ["Portal de salida del túnel Guatiquía", "Chingaza"]
    propio = resolver("25", "25279", "", "Hidroituango", "Proyecto hidroeléctrico")  # nombre propio: sin «en»
    assert textos.ubicacion_frase(propio).startswith("del proyecto hidroeléctrico Hidroituango, municipio de")
    sin_tipo = resolver("25", "25279", "", "la vía Fómeque - Choachí", "")
    assert textos.ubicacion_frase(sin_tipo).startswith("del proyecto en la vía Fómeque - Choachí, ")
    assert textos.titulo(sin_tipo, 10, __import__("datetime").date(2026, 1, 1)).startswith(
        "Ortoimagen. Proyecto. Vía Fómeque - Choachí. Departamento de Cundinamarca")
    assert [textos.gsd_texto(v) for v in (10, 2.81, 7.5, 12.34, 5.0)] == ["10", "2,81", "7,5", "12,3", "5"]


def test_ortoimagen_de_proyecto(datos_proyecto):
    r = generar(Solicitud(**{**datos_proyecto, "pdf": True}))
    p = r.propuesta
    assert r.reporte.valido and r.reporte.valido_xsd
    # El producto conserva el nombre de su archivo y el sistema local no es un defecto.
    assert p.nombre == "OFM_Chingaza_PTL_TIFF" and r.ruta_xml.name == "OFM_Metadato_Chingaza_PTL_TIFF.xml"
    assert not [a for a in r.advertencias if "EPSG" in a or "reproyectó" in a]
    assert p.titulo == ("Ortoimagen. Proyecto de ingeniería. Portal de salida del túnel Guatiquía, Chingaza. "
                        "Departamento de Cundinamarca. Municipio de Fómeque. GSD 2,81 cm. Año 2026")
    assert f"contiene información {FRASE}, República de Colombia." in p.resumen
    assert "sistema de referencia local del proyecto: proyección Transversa de Mercator sobre SIRGAS 2000" in p.resumen
    assert p.declaracion.startswith(f"Ortoimagen OFM_Chingaza_PTL_TIFF {FRASE}")
    assert "referido al sistema de referencia local del proyecto, proyección Transversa" in p.declaracion
    # El área se da en el sistema del proyecto (plana), no reproyectada a Origen-Nacional.
    assert p.limite.area_ha == pytest.approx(280 * 0.0281 * 180 * 0.0281 / 10_000, rel=1e-9)
    assert p.limite.area_ha != pytest.approx(p.limite.area_geodesica_ha, rel=1e-6)
    assert _x(r.xml, "string(//gmd:purpose/gco:CharacterString)") == (
        "Servir como insumo básico para los estudios, diseños y seguimiento del proyecto de ingeniería en el portal de "
        "salida del túnel Guatiquía, Chingaza, así como para planificación de ordenación y manejo ambiental, análisis "
        "espacial, entre otros.")
    lugares = _x(r.xml, "//gmd:MD_Keywords[gmd:type/*/@codeListValue='place']/gmd:keyword/gco:CharacterString/text()")
    assert lugares == ["República de Colombia", "Departamento de Cundinamarca", "Municipio de Fómeque",
                       "Portal de salida del túnel Guatiquía", "Chingaza"]
    assert _x(r.xml, "string(//gmd:geographicIdentifier//gmd:code/gco:CharacterString)") == "25279"
    assert r.ruta_pdf.read_bytes().startswith(b"%PDF")

    propio = generar(Solicitud(**{**datos_proyecto, "proposito": "Texto propio.", "nombre_producto": "Orto3_X_2026"}))
    assert _x(propio.xml, "string(//gmd:purpose/gco:CharacterString)") == "Texto propio."
    assert propio.propuesta.nombre == "Orto3_X_2026"


def test_sin_proyecto_nada_cambia(datos):
    r = generar(Solicitud(**datos))
    assert r.propuesta.nombre == "Orto10_15759006_20250225" and r.propuesta.proposito == ""
    assert not _x(r.xml, "//gmd:purpose")


def test_mdt_de_proyecto(tmp_path, datos):
    datos.update(PROYECTO, raster=str(_raster_local(tmp_path / "MDT_Chingaza_PTL.tif", 0.5, bandas=1, tipo="float32")),
                 limite=str(_limite_local(tmp_path / "limite_mdt.shp", 0.5)), fecha_vuelo="2026-08-26",
                 sensor="DJI Zenmuse L2", puntos_lidar=True, pdf=True)
    r = mdt.generar(mdt.Solicitud(**datos))
    p = r.propuesta
    assert r.reporte.valido and p.nombre == "MDT_Chingaza_PTL" and r.ruta_xml.name == "MDT_Metadato_Chingaza_PTL.xml"
    assert p.titulo == ("Modelo Digital de Terreno. Proyecto de ingeniería. Portal de salida del túnel Guatiquía, Chingaza. "
                        "Departamento de Cundinamarca. Municipio de Fómeque. Malla 0,5 m. Año 2026")
    assert f"contiene información {FRASE}" in p.resumen and "sistema de referencia local del proyecto" in p.resumen
    assert "seguimiento del proyecto de ingeniería en el portal" in _x(r.xml, "string(//gmd:purpose/gco:CharacterString)")
    assert not [a for a in r.advertencias if "se esperaba EPSG" in a] and r.ruta_pdf.is_file()


def test_gdb_de_proyecto(tmp_path, datos):
    datos.pop("raster")
    limite = tmp_path / "limite_gdb.geojson"
    from conftest import crear_limite
    datos.update(PROYECTO, gdb=str(crear_gdb(tmp_path / "Cartografia_Chingaza_PTL.gdb")), limite=str(crear_limite(limite)),
                 sensor="Vexcel Ultracam Eagle Mark 3", anio_captura=2025, pdf=True)
    with pytest.raises(Exception, match="escala"):  # el nombre propio no trae la escala: hay que indicarla
        gdb.proponer(gdb.Solicitud(**datos))
    r = gdb.generar(gdb.Solicitud(**{**datos, "escala": 2000}))
    p = r.propuesta
    assert r.reporte.valido and p.nombre == "Cartografia_Chingaza_PTL"
    assert r.ruta_xml.name == "Cartografia_Metadato_Chingaza_PTL.xml" and r.ruta_pdf.is_file()
    assert p.titulo.startswith("Cartografía Básica Digital. Proyecto de ingeniería. Portal de salida del túnel Guatiquía, "
                               "Chingaza. Departamento de Cundinamarca. Municipio de Fómeque. Escala 1:2.000")
    assert "b) El proyecto de ingeniería en el portal de salida del túnel Guatiquía, Chingaza, municipio de Fómeque" in p.resumen
    assert "seguimiento del proyecto de ingeniería" in _x(r.xml, "string(//gmd:purpose/gco:CharacterString)")
    lugares = _x(r.xml, "//gmd:MD_Keywords[gmd:type/*/@codeListValue='place']/gmd:keyword/gco:CharacterString/text()")
    assert "Chingaza" in lugares and "Portal de salida del túnel Guatiquía" in lugares


def test_proyecto_por_la_api(tmp_path, monkeypatch, datos_proyecto):
    from fastapi.testclient import TestClient
    from metadatos_orto.servidor import app
    monkeypatch.setenv("METADATOS_ORTO_DATOS", str(tmp_path / "perfil"))
    cliente = TestClient(app)
    a = cliente.post("/api/analizar", json={"raster": datos_proyecto["raster"], "limite": datos_proyecto["limite"]}).json()
    assert a["raster"]["epsg"] is None and a["raster"]["crs_descripcion"].startswith("proyección Transversa de Mercator")
    assert a["limite"]["epsg"] is None and a["limite"]["area_nativa_ha"] > 0
    p = cliente.post("/api/proponer", json=datos_proyecto).json()
    assert p["nombre"] == "OFM_Chingaza_PTL_TIFF" and p["proposito"].startswith("Servir como insumo básico")
    assert json.dumps(p["advertencias"], ensure_ascii=False).count("EPSG") == 0

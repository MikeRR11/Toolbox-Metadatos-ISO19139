"""Metadato de base de datos vectorial: lectura de la geodatabase, topónimos, XML válido, miniatura y PDF."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pyogrio
import pytest
import shapely
from lxml import etree

from conftest import X0, Y0, crear_limite
from metadatos_orto.generador import ErrorEntrada
from metadatos_orto.productos import gdb

NS = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco",
      "gml": "http://www.opengis.net/gml/3.2"}

# (categoría, subcategoría, nombre): los dos últimos válidos solo con detalle de centro poblado.
TOPONIMOS = [
    (1, 3, "Río Chicamocha"), (1, 3, "RÍO CHICAMOCHA"), (10, 2, "Vereda Morcá"), (9, 5, "Vía  a  Monguí"),
    (10, 2, "Sogamoso"), (1, 99, "Cerro Sin Criterio"), (1, 3, None), (1, 3, "Sin nombre"),
    (5, 1, "Colegio Sugamuxi"), (7, 0, "Hospital Regional"),
]


def _escribir(ruta: Path, capa: str, geometrias, tipo: str, conjunto: str, campos: dict | None = None, primera=False):
    campos = campos or {"Tipo": np.arange(len(geometrias), dtype="int32")}
    pyogrio.raw.write(str(ruta), np.array(shapely.to_wkb(geometrias), dtype=object), list(campos.values()),
                      list(campos), layer=capa, driver="OpenFileGDB", geometry_type=tipo, crs="EPSG:9377",
                      append=not primera, layer_options={"FEATURE_DATASET": conjunto})


def crear_gdb(ruta: Path, toponimos: bool = True) -> Path:
    edificios = [shapely.box(X0 + 5 + i * 6, Y0 - 12, X0 + 9 + i * 6, Y0 - 8) for i in range(4)]
    vias = [shapely.LineString([(X0 + 2, Y0 - 5), (X0 + 38, Y0 - 5)]), shapely.LineString([(X0 + 20, Y0 - 2), (X0 + 20, Y0 - 28)])]
    _escribir(ruta, "Constr_P", edificios, "Polygon", "ViviendaCiudadTerritorio", primera=True)
    _escribir(ruta, "Via", vias, "LineString", "Transporte")
    _escribir(ruta, "Bosque", [], "Polygon", "CoberturaTierra", campos={"Tipo": np.array([], dtype="int32")})
    if toponimos:
        puntos = [shapely.Point(X0 + 3 + i * 3, Y0 - 20) for i in range(len(TOPONIMOS))]
        _escribir(ruta, "NGeogr", puntos, "Point", "NombresGeograficos", campos={
            "NGCategori": np.array([t[0] for t in TOPONIMOS], dtype="int32"),
            "NGSubcateg": np.array([t[1] for t in TOPONIMOS], dtype="int32"),
            "NGNPrincip": np.array([t[2] for t in TOPONIMOS], dtype=object),
        })
    return ruta


@pytest.fixture()
def datos_gdb(tmp_path, datos) -> dict:
    datos.pop("raster")
    datos.update(gdb=str(crear_gdb(tmp_path / "Carto2000_15759000_20250225.gdb")),
                 limite=str(crear_limite(tmp_path / "limite_gdb.geojson")),
                 centro_poblado="15759000", sensor="Vexcel Ultracam Eagle Mark 3", anio_captura=2025,
                 compilacion_toponimica="IGAC, 2019 y 2024")
    return datos


def _x(xml: bytes, ruta: str):
    return etree.fromstring(xml).xpath(ruta, namespaces=NS)


def _sin_errores(reporte):
    assert reporte.valido, [f"{h.origen} L{h.linea}: {h.mensaje}" for h in reporte.hallazgos if h.nivel == "error"]
    assert reporte.valido_xsd


def test_lectura_de_la_geodatabase(datos_gdb):
    info = gdb.leer_gdb(datos_gdb["gdb"])
    assert info.formato == "File Geodatabase" and info.epsg == 9377 and info.escala_del_nombre == 2000
    assert {c.nombre: c.entidades for c in info.capas} == {"Constr_P": 4, "Via": 2, "Bosque": 0, "NGeogr": len(TOPONIMOS)}
    assert info.objetos_geometricos() == {"surface": 4, "curve": 2, "point": len(TOPONIMOS)}
    assert info.limites == pytest.approx((X0 + 2, Y0 - 28, X0 + 38, Y0 - 2))
    assert info.tamano_mb > 0
    assert any("no tienen entidades" in a for a in info.advertencias)


def test_xml_de_gdb_es_valido(datos_gdb):
    r = gdb.generar(gdb.Solicitud(**datos_gdb))
    _sin_errores(r.reporte)
    assert r.ruta_xml.name == "Carto2000_Metadato_15759000_20250225.xml"
    assert r.ruta_xml.read_bytes() == r.xml
    assert _x(r.xml, "string(//gmd:alternateTitle/gco:CharacterString)") == "Carto2000_15759000_20250225"
    titulo = _x(r.xml, "string(//gmd:CI_Citation/gmd:title/gco:CharacterString)")
    assert titulo.startswith("Cartografía Básica Digital. ") and "Escala 1:2.000. Año 2025" in titulo
    assert _x(r.xml, "string(//gmd:MD_SpatialRepresentationTypeCode/@codeListValue)") == "vector"
    assert _x(r.xml, "string(//gmd:CI_PresentationFormCode/@codeListValue)") == "mapDigital"
    assert _x(r.xml, "string(//gmd:MD_RepresentativeFraction/gmd:denominator/gco:Integer)") == "2000"
    assert _x(r.xml, "string(//gmd:RS_Identifier[gmd:codeSpace/gco:CharacterString='EPSG']/gmd:code/gco:CharacterString)") == "9377"
    objetos = {o.xpath("string(gmd:geometricObjectType/*/@codeListValue)", namespaces=NS):
               o.xpath("string(gmd:geometricObjectCount/gco:Integer)", namespaces=NS)
               for o in _x(r.xml, "//gmd:MD_GeometricObjects")}
    assert objetos == {"surface": "4", "curve": "2", "point": str(len(TOPONIMOS))}
    assert not _x(r.xml, "//gmd:contentInfo")
    assert _x(r.xml, "string(//gmd:distributionFormat/gmd:MD_Format/gmd:name/gco:CharacterString)") == "File Geodatabase"


def test_resumen_segun_modo_de_captura(datos_gdb):
    r = gdb.proponer(gdb.Solicitud(**datos_gdb))
    assert "a escala 1:2.000" in r.resumen and "b) La cabecera municipal de Sogamoso" in r.resumen
    assert "fotografías aéreas del sensor Vexcel Ultracam Eagle Mark 3 el día 25 de febrero de 2025" in r.resumen
    assert "d) Elementos altimétricos" in r.resumen
    assert "intermedias cada 2 metros, curvas de nivel índice cada 10 metros" in r.resumen
    assert r.resumen.endswith("Compilación toponímica insumo de: IGAC, 2019 y 2024. Restitución fotogramétrica en 2025.")
    assert "Elevación" in r.palabras_clave and r.categorias[0] == "elevation"

    datos_gdb.update(modo_captura="digitalizacion_sin_curvas", tipo_imagen="satelital")
    r = gdb.proponer(gdb.Solicitud(**datos_gdb))
    assert "d) Elementos altimétricos" not in r.resumen and "curvas de nivel" not in r.resumen
    assert "imágenes satelitales del sensor" in r.resumen and r.resumen.endswith("Digitalización en 2025.")
    assert "Elevación" not in r.palabras_clave and "elevation" not in r.categorias

    datos_gdb.update(modo_captura="digitalizacion_curvas", curva_indice=20, curva_intermedia=4)
    r = gdb.proponer(gdb.Solicitud(**datos_gdb))
    assert "intermedias cada 4 metros, curvas de nivel índice cada 20 metros" in r.resumen
    assert "APROBADO" not in r.declaracion and "2 capas" not in r.declaracion and "4 capas" in r.declaracion


def test_toponimos_como_palabras_de_lugar(datos_gdb):
    r = gdb.generar(gdb.Solicitud(**datos_gdb))
    # Sin repetidos, sin nulos, sin el nombre del municipio, espacios normalizados y orden alfabético.
    assert r.propuesta.toponimos == ["Colegio Sugamuxi", "Hospital Regional", "Río Chicamocha", "Vereda Morcá", "Vía a Monguí"]
    lugares = _x(r.xml, "//gmd:MD_Keywords[gmd:type/*/@codeListValue='place']/gmd:keyword/gco:CharacterString/text()")
    assert lugares[0] == "República de Colombia" and lugares[-5:] == r.propuesta.toponimos

    # Para un municipio completo (sin centro poblado) solo entran las categorías generales.
    datos_gdb.update(centro_poblado="")
    assert gdb.proponer(gdb.Solicitud(**datos_gdb)).toponimos == ["Río Chicamocha", "Vereda Morcá", "Vía a Monguí"]
    datos_gdb.update(toponimos=False)
    assert gdb.proponer(gdb.Solicitud(**datos_gdb)).toponimos == []


def test_sin_capa_de_nombres_geograficos(tmp_path, datos_gdb):
    datos_gdb["gdb"] = str(crear_gdb(tmp_path / "Carto5000_15759_20250225.gdb", toponimos=False))
    r = gdb.generar(gdb.Solicitud(**datos_gdb))
    _sin_errores(r.reporte)
    assert r.propuesta.toponimos == [] and any("NGeogr" in a for a in r.advertencias)
    assert r.propuesta.escala_denominador == 5000


def test_escala_obligatoria_si_el_nombre_no_la_trae(tmp_path, datos_gdb):
    datos_gdb["gdb"] = str(crear_gdb(tmp_path / "base_municipal.gdb"))
    with pytest.raises(ErrorEntrada, match="escala"):
        gdb.proponer(gdb.Solicitud(**datos_gdb))
    datos_gdb["escala"] = 10000
    p = gdb.proponer(gdb.Solicitud(**datos_gdb))
    assert p.nombre == "Carto10000_15759000_20250225" and "índice cada 50 metros" in p.resumen


def test_entradas_invalidas(datos_gdb):
    with pytest.raises(ValueError, match="Modo de captura"):
        gdb.Solicitud(**{**datos_gdb, "modo_captura": "otro"})
    with pytest.raises(ErrorEntrada, match="No existe"):
        gdb.proponer(gdb.Solicitud(**{**datos_gdb, "gdb": datos_gdb["gdb"] + "x"}))
    aviso = gdb.proponer(gdb.Solicitud(**{**datos_gdb, "escala": 1000})).advertencias
    assert any("no coincide con la del nombre" in a for a in aviso)


def test_completo_con_miniatura_y_pdf(datos_gdb):
    pypdf = pytest.importorskip("pypdf")
    from PIL import Image
    datos_gdb.update(
        miniatura=True, pdf=True, fecha_vuelo_fin="2025-02-27", identificador_uuid=True, credito="Equipo de restitución",
        propietario={"organizacion": "Alcaldía de Sogamoso", "ciudad": "Sogamoso"},
        licencia="Todos los derechos reservados.", restriccion_acceso="restricted", otras_restricciones="Uso interno.",
        clasificacion_seguridad="unclassified", fecha_publicacion="2025-05-15", enlace_descarga="https://ejemplo.com.co/carto.zip",
        pasos_proceso=[{"descripcion": "Restitución", "fecha": "2025-03-01"}],
        informes=[{"tipo": "DQ_TopologicalConsistency", "medida": "Consistencia topológica", "conforme": True,
                   "especificacion": "Especificación técnica", "explicacion": "Sin errores de topología"}],
    )
    r = gdb.generar(gdb.Solicitud(**datos_gdb))
    _sin_errores(r.reporte)
    assert all("PDF" not in a and "miniatura" not in a for a in r.advertencias), r.advertencias
    with Image.open(r.ruta_miniatura) as imagen:
        assert imagen.width == 1024 and len(imagen.getcolors(maxcolors=100_000)) > 3  # no es un lienzo en blanco
    assert _x(r.xml, "string(//gmd:MD_BrowseGraphic/gmd:fileName/gco:CharacterString)") == r.ruta_miniatura.name
    texto = " ".join(pagina.extract_text() for pagina in pypdf.PdfReader(str(r.ruta_pdf)).pages)
    for esperado in ("Cartografía Básica Digital", "File Geodatabase", "Data Quality", "Dataset's scale", "2000",
                     "Río Chicamocha", "Responsible party - Owner", "Topological consistency", "Surface"):
        assert esperado in texto, esperado
    assert "Spatial Data Properties" not in texto and "Spatial Data Content" not in texto


def test_vista_de_documento_de_gdb(datos_gdb):
    """La vista editable sigue el PDF vectorial: «Data Quality» en lugar de las secciones de ráster."""
    from metadatos_orto.documento import aplicar, documento
    from metadatos_orto.validador import validar_xml
    r = gdb.generar(gdb.Solicitud(**datos_gdb))
    d = documento(r.xml)
    titulos = [s["titulo"] for s in d["secciones"]]
    assert d["vectorial"] and "Data Quality" in titulos and "Spatial Data Content" not in titulos
    campos = {e["rotulo"]: e for s in d["secciones"] for e in s["elementos"] if e["tipo"] == "campo"}
    nuevo = aplicar(r.xml, [{"ruta": campos["Dataset's scale"]["ruta"], "valor": "2000"},
                            {"ruta": campos["Title"]["ruta"], "valor": "Cartografía corregida"}])
    assert b"Cartograf\xc3\xada corregida" in nuevo and validar_xml(nuevo).valido

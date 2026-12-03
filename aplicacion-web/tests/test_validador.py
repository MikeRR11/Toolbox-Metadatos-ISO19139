"""El validador detecta errores reales y acepta los registros de referencia del ICDE."""
from __future__ import annotations

from pathlib import Path

import pytest

from metadatos_orto.generador import generar
from metadatos_orto.modelos import Solicitud
from metadatos_orto.validador import listas_de_codigos, validar_xml

REFERENCIA = Path(__file__).resolve().parent.parent / "referencia"
# Registros del ICDE exportados con GML 3.2: pasan los XSD tal como se descargaron.
VALIDOS = ["icde_f1a61808-ccf3-415f-acb0-e47db72a817f.xml", "icde_7e971438-2a9e-4780-b2d0-a864ad5743e2.xml"]
# Registros exportados con el espacio de nombres antiguo de GML 3.1 (http://www.opengis.net/gml).
GML31 = ["icde_23c5af29-06eb-4571-b46a-70fffc477047.xml", "icde_a39429d5-37e7-4e2d-91ab-f14083bd7ada.xml"]


@pytest.mark.parametrize("nombre", VALIDOS)
def test_referencias_icde_validas(nombre):
    rep = validar_xml(REFERENCIA / nombre)
    assert rep.valido and rep.valido_xsd, [h.mensaje for h in rep.hallazgos]


@pytest.mark.parametrize("nombre", GML31)
def test_referencias_icde_con_gml31_se_reportan(nombre):
    rep = validar_xml(REFERENCIA / nombre)
    assert not rep.valido_xsd
    assert all("gml31:" in h.mensaje for h in rep.hallazgos if h.nivel == "error")
    assert any("GML 3.2" in h.mensaje for h in rep.hallazgos if h.nivel == "advertencia")


def test_listas_de_codigos_cargadas():
    listas = listas_de_codigos()
    assert "originator" in listas["CI_RoleCode"] and "grid" in listas["MD_SpatialRepresentationTypeCode"]


def _xml(datos) -> str:
    return generar(Solicitud(**datos)).xml.decode("utf-8")


def test_detecta_orden_incorrecto(datos):
    """El defecto del toolbox: dateStamp antes de contact."""
    xml = _xml(datos)
    i, j = xml.index("<gmd:contact>"), xml.index("<gmd:dateStamp>")
    k = xml.index("</gmd:dateStamp>") + len("</gmd:dateStamp>")
    malo = xml[:i] + xml[j:k] + xml[i:j] + xml[k:]
    rep = validar_xml(malo.encode("utf-8"))
    assert not rep.valido_xsd and any("no esperado" in h.mensaje for h in rep.hallazgos)


def test_detecta_espacio_de_nombres_y_tipos_incorrectos(datos):
    xml = _xml(datos)
    en_gmd = xml.replace("gml:TimeInstant", "gmd:TimeInstant").replace("gml:timePosition", "gmd:timePosition")
    assert not validar_xml(en_gmd.encode("utf-8")).valido_xsd
    texto_plano = xml.replace("<gco:Integer>2</gco:Integer>", "<gco:Integer>dos</gco:Integer>")
    assert not validar_xml(texto_plano.encode("utf-8")).valido_xsd


def test_detecta_codigo_fuera_de_lista(datos):
    xml = _xml(datos).replace('codeListValue="pointOfContact"', 'codeListValue="jefe"')
    rep = validar_xml(xml.encode("utf-8"))
    assert rep.valido_xsd and not rep.valido  # el XSD no revisa codeListValue; la segunda capa sí
    assert any(h.origen == "Listas de códigos" and "jefe" in h.mensaje for h in rep.hallazgos)


def test_detecta_reglas_iso_19115(datos):
    xml = _xml(datos)
    i = xml.index("<gmd:topicCategory>")
    j = xml.rindex("</gmd:topicCategory>") + len("</gmd:topicCategory>")
    rep = validar_xml((xml[:i] + xml[j:]).encode("utf-8"))
    assert rep.valido_xsd and not rep.valido
    assert any(h.origen == "ISO 19115" and "categoría temática" in h.mensaje for h in rep.hallazgos)


def test_xml_mal_formado_y_raiz_ajena():
    assert validar_xml(b"<a><b></a>").hallazgos[0].origen == "XML"
    assert not validar_xml(b"<otra/>").valido_xsd

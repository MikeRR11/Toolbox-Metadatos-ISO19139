"""Los tres productos por la API, como los usa la interfaz."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from metadatos_orto.servidor import app
from test_gdb import datos_gdb  # noqa: F401 - fixture
from test_mdt import datos_mdt  # noqa: F401 - fixture


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("METADATOS_ORTO_DATOS", str(tmp_path / "perfil"))
    return TestClient(app)


def _texto(ruta) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(str(ruta)).pages)


def test_catalogos_por_producto(cliente):
    opc = cliente.get("/api/opciones").json()
    assert set(opc["productos"]) == {"orto", "mdt", "gdb"} and len(opc["sensores"]) >= 50
    assert opc["productos"]["mdt"]["categorias"][0] == "elevation" and "restitucion" in opc["productos"]["gdb"]["modos_captura"]


def test_mdt_por_la_api(cliente, datos_mdt):  # noqa: F811
    p = cliente.post("/api/mdt/proponer", json=datos_mdt)
    assert p.status_code == 200, p.text
    assert p.json()["nombre"].startswith("MDT")
    r = cliente.post("/api/mdt/generar", json={**datos_mdt, "pdf": True})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["reporte"]["valido"] and Path(r["ruta_xml"]).name.startswith("MDT") and Path(r["ruta_pdf"]).is_file()
    assert "Physical measurement" in _texto(r["ruta_pdf"])
    solo = cliente.post("/api/xml/pdf", json={"ruta": r["ruta_xml"], "raster": datos_mdt["raster"]}).json()
    assert not solo["advertencias"] and "Number of Bands 1" in _texto(solo["ruta_pdf"])


def test_gdb_por_la_api(cliente, datos_gdb):  # noqa: F811
    a = cliente.post("/api/analizar", json={"gdb": datos_gdb["gdb"], "limite": datos_gdb["limite"]}).json()
    assert a["gdb"]["escala_del_nombre"] == 2000 and a["raster"] is None and not a["errores"]
    assert cliente.post("/api/analizar", json={"gdb": datos_gdb["limite"] + ".no"}).json()["errores"]["gdb"]

    p = cliente.post("/api/gdb/proponer", json=datos_gdb)
    assert p.status_code == 200, p.text
    assert p.json()["nombre"] == "Carto2000_15759000_20250225" and p.json()["gsd_cm"] is None
    r = cliente.post("/api/gdb/generar", json={**datos_gdb, "pdf": True, "miniatura": True})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["reporte"]["valido"] and Path(r["ruta_pdf"]).is_file() and Path(r["ruta_miniatura"]).is_file()
    assert cliente.get("/api/miniatura", params={"ruta": r["ruta_miniatura"]}).status_code == 200

    # «Generar solo el PDF» elige el diseño vectorial por el contenido del XML, con o sin la GDB
    Path(r["ruta_pdf"]).unlink()
    sin = cliente.post("/api/xml/pdf", json={"ruta": r["ruta_xml"]}).json()
    assert "GDB" in sin["advertencias"][0] and "Data Quality" in _texto(sin["ruta_pdf"])
    con = cliente.post("/api/xml/pdf", json={"ruta": r["ruta_xml"], "raster": datos_gdb["gdb"]}).json()
    assert not con["advertencias"] and con["con_miniatura"] and "Data Quality" in _texto(con["ruta_pdf"])

    faltan = cliente.post("/api/gdb/generar", json={**datos_gdb, "sensor": ""})
    assert faltan.status_code == 422 and faltan.json()["codigo"] == "campos"

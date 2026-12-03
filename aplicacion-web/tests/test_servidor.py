"""La API local: el mismo recorrido que hace la interfaz web."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from metadatos_orto.servidor import app


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("METADATOS_ORTO_DATOS", str(tmp_path / "perfil"))
    return TestClient(app)


def test_pagina_y_catalogos(cliente):
    assert "Metadatos ISO 19139" in cliente.get("/").text
    assert cliente.get("/app.js").status_code == 200
    opc = cliente.get("/api/opciones").json()
    assert len(opc["departamentos"]) == 33 and "originator" in opc["roles"]
    municipios = cliente.get("/api/divipola/municipios", params={"depto": "15"}).json()
    assert {"codigo": "15759", "nombre": "Sogamoso"} in municipios
    centros = cliente.get("/api/divipola/centros", params={"mpio": "15759"}).json()
    assert centros[0]["cabecera"] and any(c["codigo"] == "15759006" for c in centros)


def test_analizar_proponer_generar_validar(cliente, datos):
    a = cliente.post("/api/analizar", json={"raster": datos["raster"], "limite": datos["limite"]}).json()
    assert a["raster"]["epsg"] == 9377 and a["limite"]["area_ha"] > 0 and not a["errores"]

    p = cliente.post("/api/proponer", json=datos).json()
    assert p["nombre"] == "Orto10_15759006_20250225" and p["escala"] == "1:1.000"

    r = cliente.post("/api/generar", json={**datos, "miniatura": True})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["reporte"]["valido"] and r["reporte"]["valido_xsd"]
    assert Path(r["ruta_xml"]).is_file() and r["xml"].startswith("<?xml")
    assert cliente.get("/api/miniatura", params={"ruta": r["ruta_miniatura"]}).headers["content-type"] == "image/png"

    v = cliente.post("/api/validar", json={"ruta": r["ruta_xml"]}).json()
    assert v["valido"]


def test_errores_en_espanol(cliente, datos):
    a = cliente.post("/api/analizar", json={"raster": "Z:/no/existe.tif", "limite": ""}).json()
    assert "No existe el archivo ráster" in a["errores"]["raster"]
    r = cliente.post("/api/generar", json={**datos, "sensor": "", "fecha_vuelo": "ayer"})
    assert r.status_code == 422 and r.json()["codigo"] == "campos"
    assert {c["campo"] for c in r.json()["campos"]} == {"sensor", "fecha_vuelo"}
    r = cliente.post("/api/generar", json={**datos, "raster": "Z:/no/existe.tif"})
    assert r.status_code == 422 and "No existe" in r.json()["detalle"]
    assert cliente.post("/api/validar", json={"ruta": "Z:/no.xml"}).status_code == 404


def test_perfil_no_guarda_datos_del_producto(cliente, datos):
    cliente.put("/api/perfil", json={**datos, "licencia": "Reservados"})
    guardado = cliente.get("/api/perfil").json()["datos"]
    assert guardado["organizacion"]["organizacion"] == "Geomática de Prueba S.A.S."
    assert guardado["licencia"] == "Reservados" and guardado["sensor"] == "DJI Zenmuse P1"
    assert not {"raster", "limite", "fecha_vuelo", "departamento"} & guardado.keys()


def test_explorador_y_proteccion_local(cliente, datos):
    carpeta = str(Path(datos["raster"]).parent)
    e = cliente.get("/api/explorar", params={"ruta": carpeta, "tipo": "raster"}).json()
    assert [a["nombre"] for a in e["archivos"]] == ["orto.tif"] and any(c["nombre"] == "salida" for c in e["carpetas"])
    assert cliente.get("/api/explorar", params={"ruta": "", "tipo": "carpeta"}).json()["carpetas"]
    assert cliente.get("/api/opciones", headers={"host": "sitio-externo.example"}).status_code == 403
    assert cliente.post("/api/analizar", json={}, headers={"origin": "https://sitio-externo.example"}).status_code == 403

import numpy as np
import pyogrio
import pytest
import shapely

from metadatos_orto import divipola, igac


@pytest.fixture()
def datos_locales(tmp_path, monkeypatch):
    monkeypatch.setenv("METADATOS_ORTO_DATOS", str(tmp_path / "datos"))
    monkeypatch.setattr(igac, "INCLUIDA", tmp_path / "sin_copia.json.gz")
    divipola.recargar()
    yield tmp_path
    monkeypatch.undo()
    divipola.recargar()


def _origen(ruta):
    """Simula el servicio con una capa de municipios (campos con nombres al estilo IGAC)."""
    g = np.array([shapely.to_wkb(shapely.box(-73, 5.7, -72.9, 5.8))], dtype=object)
    campos = ["DeCodigo", "DeNombre", "MpCodigo", "MpNombre"]
    valores = [np.array([v], dtype=object) for v in ("15", "Boyacá", "15759", "Sogamoso")]
    pyogrio.raw.write(str(ruta), g, valores, campos, layer="Municipio", driver="GPKG", geometry_type="Polygon", crs="EPSG:4326")
    return str(ruta)


def test_sin_copia_ni_servicio(datos_locales):
    with pytest.raises(igac.ErrorIgac, match="no hay copia"):
        igac.ubicar(-72.95, 5.75)
    with pytest.raises(igac.ErrorIgac, match="no está disponible"):
        igac.descargar(str(datos_locales / "no_existe.gpkg"))
    assert igac.estado()["copia"] is None and divipola.municipios("15")


def test_copia_local_ubica_y_sobrevive_a_un_fallo(datos_locales):
    assert igac.descargar(_origen(datos_locales / "wfs.gpkg"))["niveles"] == ["municipio"]
    with pytest.raises(igac.ErrorIgac):
        igac.descargar(str(datos_locales / "no_existe.gpkg"))
    u = igac.ubicar(-72.95, 5.75)
    assert (u["departamento"], u["municipio"]) == ("15", "15759")
    with pytest.raises(igac.ErrorIgac, match="ningún municipio"):
        igac.ubicar(-60.0, 0.0)


def test_copia_incluida_en_la_aplicacion(tmp_path, monkeypatch):
    monkeypatch.setenv("METADATOS_ORTO_DATOS", str(tmp_path))
    u = igac.ubicar(-72.933, 5.715)  # casco urbano de Sogamoso
    assert (u["departamento"], u["municipio"]) == ("15", "15759")

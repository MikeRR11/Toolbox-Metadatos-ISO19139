"""Descarga registros ISO 19139 de ortoimágenes del catálogo ICDE (GeoNetwork).

Solo hace consultas de lectura; no envía ningún dato local.

Uso:
    python scripts/descargar_referencias.py            # descarga la lista fija UUIDS
    python scripts/descargar_referencias.py --buscar   # lista candidatos sin descargar
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://metadatos.icde.gov.co/geonetwork/srv"
DESTINO = Path(__file__).resolve().parent.parent / "referencia"

# Registros elegidos para cubrir años, GSD y niveles territoriales distintos.
UUIDS = [
    "f1a61808-ccf3-415f-acb0-e47db72a817f",  # Sogamoso, CP Alcaparral, GSD 10 cm, 2025
    "7e971438-2a9e-4780-b2d0-a864ad5743e2",  # Supatá, cabecera municipal, GSD 10 cm
    "a39429d5-37e7-4e2d-91ab-f14083bd7ada",  # El Tambo, CP Los Anayes, GSD 10 cm, 2023
    "23c5af29-06eb-4571-b46a-70fffc477047",  # Guatavita, municipio, GSD 25 cm, 2022
    "aec48d8f-59d5-4eeb-b099-637dc8164242",  # Santa Rosa del Sur, GSD 100 cm, 2022
    "21504396-3733-4dad-a57e-ef64b8be044b",  # Marsella, 5 cm, 2020
    "6ba5e7e4-9086-4ab4-bf7c-c4ad6bcc53d0",  # Córdoba (Bolívar), 50 cm, 2017
    "4046c581-6ed2-4597-aeec-b2e25eed4fb5",  # Montecristo, CP Betania, GSD 20 cm, 2023
]


def _pedir(url: str, datos: bytes | None = None, acepta: str = "application/xml") -> bytes:
    cabeceras = {"Accept": acepta, "User-Agent": "metadatos-orto/1.0"}
    if datos is not None:
        cabeceras["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=datos, headers=cabeceras), timeout=90) as r:
        return r.read()


def buscar(texto: str = "ortoimagen OR ortofotomosaico OR ortofoto", cuantos: int = 40) -> None:
    consulta = {
        "from": 0,
        "size": cuantos,
        "query": {"query_string": {"query": texto}},
        "_source": ["resourceTitleObject.default", "uuid", "documentStandard"],
    }
    r = json.loads(_pedir(f"{BASE}/api/search/records/_search", json.dumps(consulta).encode(), "application/json"))
    print("Total:", r["hits"]["total"]["value"])
    for h in r["hits"]["hits"]:
        s = h["_source"]
        print(s["uuid"], s.get("documentStandard"), "|", s["resourceTitleObject"]["default"])


def descargar() -> None:
    DESTINO.mkdir(exist_ok=True)
    for uuid in UUIDS:
        xml = _pedir(f"{BASE}/api/records/{uuid}/formatters/xml")
        (DESTINO / f"icde_{uuid}.xml").write_bytes(xml)
        print(f"{uuid}: {len(xml):,} bytes")


if __name__ == "__main__":
    buscar() if "--buscar" in sys.argv else descargar()

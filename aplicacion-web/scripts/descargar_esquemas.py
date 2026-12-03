"""Descarga los XSD oficiales de ISO 19139 (gmd, gco, gmx, gsr, gss, gts), GML 3.2.1
y xlink, siguiendo los import/include, y los deja en metadatos_orto/esquemas/ con
rutas relativas para poder validar sin conexión.

Solo hace falta ejecutarlo una vez (los esquemas ya vienen incluidos en el proyecto).
"""
from __future__ import annotations

import os
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

from lxml import etree

RAIZ = Path(__file__).resolve().parent.parent / "metadatos_orto" / "esquemas"
SEMILLAS = [
    "https://schemas.opengis.net/iso/19139/20070417/gmd/gmd.xsd",
    "https://schemas.opengis.net/iso/19139/20070417/gmx/gmx.xsd",
]
XS = "{http://www.w3.org/2001/XMLSchema}"


def ruta_local(url: str) -> Path:
    p = urlparse(url)
    return RAIZ / p.netloc / p.path.lstrip("/")


def main() -> None:
    pendientes, vistos = list(SEMILLAS), set()
    while pendientes:
        url = pendientes.pop()
        url = url.replace("http://", "https://")
        if url in vistos:
            continue
        vistos.add(url)
        peticion = urllib.request.Request(url, headers={"User-Agent": "metadatos-orto/1.0"})
        with urllib.request.urlopen(peticion, timeout=90) as r:
            contenido = r.read()
        arbol = etree.fromstring(contenido).getroottree()
        destino = ruta_local(url)
        for nodo in arbol.iter(XS + "import", XS + "include"):
            ubicacion = nodo.get("schemaLocation")
            if not ubicacion:
                continue
            absoluta = urljoin(url, ubicacion).replace("http://", "https://")
            pendientes.append(absoluta)
            relativa = os.path.relpath(ruta_local(absoluta), destino.parent).replace("\\", "/")
            nodo.set("schemaLocation", relativa)
        destino.parent.mkdir(parents=True, exist_ok=True)
        arbol.write(str(destino), xml_declaration=True, encoding="UTF-8")
        print(url)
    print(f"{len(vistos)} esquemas en {RAIZ}")


if __name__ == "__main__":
    main()

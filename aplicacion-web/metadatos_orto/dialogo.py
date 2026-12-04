"""Selector nativo del Explorador de Windows. El navegador no entrega rutas completas, así que lo abre el servidor
local, en un proceso aparte (tkinter exige su propio hilo principal).

Uso interno:  python -m metadatos_orto.dialogo <tipo> [ruta_inicial]   (imprime la ruta elegida, o nada si se cancela)
"""
from __future__ import annotations

import sys
from pathlib import Path

_TODOS = ("Todos los archivos", "*.*")
# tipo -> (título, filtros). Dentro de una carpeta .gdb se elige cualquier archivo y se devuelve la .gdb.
_DENTRO_GDB = " — para una .gdb, entre en ella y abra cualquier archivo"
TIPOS = {
    "raster": ("Seleccionar el GeoTIFF", [("GeoTIFF", "*.tif *.tiff")]),
    "limite": ("Seleccionar el polígono límite" + _DENTRO_GDB,
               [("Polígonos y geodatabases", "*.shp *.gpkg *.geojson *.json *.kml *.gml *.fgb *.gdbtable"), _TODOS]),
    "gpkg": ("Seleccionar el GeoPackage", [("GeoPackage", "*.gpkg")]),
    "gdb": ("Seleccionar la carpeta .gdb", []),
    "insumo": ("Seleccionar la ortoimagen, el MDT o la base vectorial" + _DENTRO_GDB,
               [("Insumos", "*.tif *.tiff *.gpkg *.gdbtable"), _TODOS]),
    "xml": ("Seleccionar el archivo XML", [("XML", "*.xml")]),
    "carpeta": ("Seleccionar la carpeta de salida", []),
}


def normalizar(ruta: str) -> str:
    """Ruta con el formato del sistema; un archivo interno de una geodatabase equivale a su carpeta .gdb."""
    if not ruta:
        return ""
    p = Path(ruta)
    for carpeta in (p, *p.parents):
        if carpeta.suffix.lower() == ".gdb" and carpeta.is_dir():
            return str(carpeta)
    return str(p)


def carpeta_inicial(ruta: str) -> str:
    """Carpeta existente más cercana a la ruta conocida (fuera de cualquier .gdb); si no hay, la del usuario."""
    if ruta.strip():
        p = Path(ruta.strip())
        for c in (p, *p.parents):
            if c.is_dir() and c.suffix.lower() != ".gdb" and c.is_absolute():
                return str(c)
    return str(Path.home())


def elegir(tipo: str, inicial: str) -> str:
    import tkinter
    from tkinter import filedialog

    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texto nítido en pantallas con escala
        except (AttributeError, OSError):
            pass
    raiz = tkinter.Tk()
    raiz.withdraw()
    raiz.attributes("-topmost", True)  # que el diálogo quede encima del navegador
    titulo, filtros = TIPOS[tipo]
    comunes = {"parent": raiz, "title": titulo, "initialdir": carpeta_inicial(inicial)}
    ruta = filedialog.askopenfilename(filetypes=filtros, **comunes) if filtros else filedialog.askdirectory(mustexist=True, **comunes)
    raiz.destroy()
    return normalizar(ruta or "")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(elegir(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""), end="")

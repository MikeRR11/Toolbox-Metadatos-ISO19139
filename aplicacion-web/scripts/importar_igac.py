"""Genera la copia local incluida en la aplicación (datos/division_igac.json.gz) desde el shapefile del IGAC.

Uso:  python scripts/importar_igac.py "ruta/a/Div_Pol.shp" AAAA-MM-DD
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from metadatos_orto import igac  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    areas = igac.leer_origen(sys.argv[1])
    igac.guardar(igac.INCLUIDA, areas, date.fromisoformat(sys.argv[2]), f"Shapefile {Path(sys.argv[1]).name} del IGAC")
    print(f"{len(areas)} áreas -> {igac.INCLUIDA} ({igac.INCLUIDA.stat().st_size / 1e6:.1f} MB)")

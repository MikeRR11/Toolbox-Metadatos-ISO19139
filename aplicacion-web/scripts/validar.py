"""Valida uno o varios XML ISO 19139 desde la línea de comandos.

Uso:
    python scripts/validar.py referencia/*.xml
    python scripts/validar.py C:/salida/Orto10_Metadato_15759006_20250225.xml
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from metadatos_orto.validador import validar_xml  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rutas = [r for patron in sys.argv[1:] for r in (glob.glob(patron) or [patron])]
    if not rutas:
        print(__doc__)
        return 2
    fallos = 0
    for ruta in rutas:
        rep = validar_xml(ruta)
        estado = "VÁLIDO" if rep.valido else "NO VÁLIDO"
        print(f"\n{ruta}: {estado}  (XSD {'ok' if rep.valido_xsd else 'con errores'}, "
              f"{rep.errores} errores, {rep.advertencias} advertencias)")
        for h in rep.hallazgos:
            print(f"  [{h.nivel}] {h.origen} línea {h.linea}: {h.mensaje}")
        fallos += not rep.valido
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main())

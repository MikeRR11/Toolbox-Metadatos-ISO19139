"""Extrae `dane_dict` (DIVIPOLA) del toolbox original a datos/divipola.json.

Uso:
    python scripts/extraer_dane.py "ruta/a/Generacion Metadatos.pyt"

El toolbox solo se lee: se localiza la asignación `dane_dict = {...}` con `ast`
y se evalúa como literal, sin ejecutar nada del archivo (no hace falta arcpy).
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

SALIDA = Path(__file__).resolve().parent.parent / "metadatos_orto" / "datos" / "divipola.json"


def extraer(ruta_pyt: Path) -> dict:
    arbol = ast.parse(ruta_pyt.read_text(encoding="utf-8"))
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "dane_dict" for t in nodo.targets
        ):
            return ast.literal_eval(nodo.value)
    raise SystemExit("No se encontró `dane_dict` en el archivo.")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    dane = extraer(Path(sys.argv[1]))
    deptos, mpios, cpobs, raros = {}, {}, {}, []
    for codigo, valor in dane.items():
        if "Departamento" in valor and len(codigo) == 2:
            deptos[codigo] = valor["Departamento"]
        elif "Municipio" in valor and len(codigo) == 5:
            mpios[codigo] = valor["Municipio"]
        elif "Centro Poblado" in valor and len(codigo) == 8:
            cpobs[codigo] = valor["Centro Poblado"]
        else:
            raros.append((codigo, valor))
    datos = {
        "fuente": "dane_dict del toolbox Generacion Metadatos.pyt (DIVIPOLA - DANE)",
        "departamentos": dict(sorted(deptos.items())),
        "municipios": dict(sorted(mpios.items())),
        "centros_poblados": dict(sorted(cpobs.items())),
    }
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(dane)} entradas leídas -> {SALIDA}")
    print(f"  departamentos={len(deptos)} municipios={len(mpios)} centros poblados={len(cpobs)}")
    if raros:
        print(f"  {len(raros)} entradas con forma inesperada (omitidas): {raros[:10]}")


if __name__ == "__main__":
    main()

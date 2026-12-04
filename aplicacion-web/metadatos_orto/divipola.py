"""Consulta de la DIVIPOLA (departamentos, municipios y centros poblados del DANE).

Los datos se extrajeron de `dane_dict` del toolbox original con scripts/extraer_dane.py.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATOS = Path(__file__).resolve().parent / "datos" / "divipola.json"
_MINUSCULAS = {"de", "del", "la", "las", "los", "y", "e", "o", "u", "el"}


@lru_cache(maxsize=1)
def _datos() -> dict:
    """DIVIPOLA incluida en la aplicación, completada y actualizada con la copia local del IGAC si existe."""
    from . import igac  # importación diferida: igac usa este módulo
    d = json.loads(DATOS.read_text(encoding="utf-8"))
    n = igac.nombres()
    d["departamentos"].update({c: v.upper() for c, v in n["departamento"].items() if c not in d["departamentos"]})
    d["municipios"].update({c: v.upper() for c, v in n["municipio"].items()})
    d["centros_poblados"].update({c: v.upper() for c, v in n["centro_poblado"].items()})
    return d


def recargar() -> None:
    _datos.cache_clear()


def nombre_propio(texto: str, conservar_inicial: bool = True) -> str:
    """'DE BOGOTÁ D.C.' -> 'de Bogotá D.C.'; 'SANTA ROSA DEL SUR' -> 'Santa Rosa del Sur'."""
    palabras = []
    for i, p in enumerate(texto.strip().split()):
        if p.lower() in _MINUSCULAS and (i > 0 or not conservar_inicial):
            palabras.append(p.lower())
        elif "." in p:  # siglas como D.C.
            palabras.append(p.upper())
        else:
            palabras.append("-".join(s.capitalize() for s in p.split("-")))
    return " ".join(palabras)


def departamentos() -> list[dict]:
    return [{"codigo": c, "nombre": nombre_propio(n, conservar_inicial=False)} for c, n in _datos()["departamentos"].items()]


def municipios(depto: str) -> list[dict]:
    lista = [{"codigo": c, "nombre": nombre_propio(n)} for c, n in _datos()["municipios"].items() if c.startswith(depto[:2])]
    return sorted(lista, key=lambda x: x["nombre"])


def centros_poblados(mpio: str) -> list[dict]:
    lista = [{"codigo": c, "nombre": nombre_propio(n), "cabecera": c.endswith("000")}
             for c, n in _datos()["centros_poblados"].items() if c.startswith(mpio[:5])]
    return sorted(lista, key=lambda x: (not x["cabecera"], x["nombre"]))


@dataclass
class Ubicacion:
    codigo: str  # DIVIPOLA más específico disponible (2, 5 u 8 dígitos)
    departamento: str  # con artículo: "de Boyacá", "del Cauca"
    municipio: str | None
    centro_poblado: str | None
    es_cabecera: bool
    proyecto: str = ""  # sitio o nombre del proyecto; si se indica, la ubicación se redacta como proyecto
    tipo_proyecto: str = ""  # p. ej. "Proyecto de ingeniería"

    @property
    def es_proyecto(self) -> bool:
        return bool(self.proyecto)


def resolver(depto: str, mpio: str = "", cpob: str = "", proyecto: str = "", tipo_proyecto: str = "") -> Ubicacion:
    """Valida los códigos y devuelve los nombres con formato de nombre propio."""
    d = _datos()
    depto, mpio, cpob = depto.strip(), (mpio or "").strip(), (cpob or "").strip()
    if depto not in d["departamentos"]:
        raise ValueError(f"Departamento DIVIPOLA desconocido: {depto!r}")
    if mpio and (mpio not in d["municipios"] or not mpio.startswith(depto)):
        raise ValueError(f"El municipio {mpio!r} no existe o no pertenece al departamento {depto}.")
    if cpob and not mpio:
        raise ValueError("Para indicar un centro poblado debe indicar el municipio.")
    if cpob and (cpob not in d["centros_poblados"] or not cpob.startswith(mpio)):
        raise ValueError(f"El centro poblado {cpob!r} no existe o no pertenece al municipio {mpio}.")
    return Ubicacion(
        codigo=cpob or mpio or depto,
        departamento=nombre_propio(d["departamentos"][depto], conservar_inicial=False),
        municipio=nombre_propio(d["municipios"][mpio]) if mpio else None,
        centro_poblado=nombre_propio(d["centros_poblados"][cpob]) if cpob else None,
        es_cabecera=bool(cpob) and cpob.endswith("000"),
        proyecto=" ".join((proyecto or "").split()), tipo_proyecto=" ".join((tipo_proyecto or "").split()),
    )

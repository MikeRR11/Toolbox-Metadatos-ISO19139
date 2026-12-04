"""Productos distintos de la ortoimagen: un módulo por producto.

Cada módulo expone `Solicitud` (entradas del formulario), `proponer(s)` (lee los insumos y redacta
nombre, título, resumen y linaje sin escribir nada) y `generar(s)` (escribe XML, miniatura y PDF y
devuelve `generador.Resultado`). Los errores de entrada se lanzan como `generador.ErrorEntrada`.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_SENSORES = Path(__file__).resolve().parent.parent / "datos" / "sensores.json"


@lru_cache(maxsize=1)
def sensores() -> list[str]:
    """Sensores predefinidos de los aplicativos del IGAC (el formulario admite además texto libre)."""
    return json.loads(_SENSORES.read_text(encoding="utf-8"))["sensores"]

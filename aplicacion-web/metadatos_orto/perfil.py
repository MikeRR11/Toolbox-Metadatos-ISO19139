"""Perfil de la organización: lo que no cambia de un producto a otro.

Se guarda como JSON en la carpeta del usuario (%USERPROFILE%/.metadatos-orto/perfil.json)
o en la carpeta indicada por la variable de entorno METADATOS_ORTO_DATOS.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# Campos del formulario que pertenecen al producto y por eso no se guardan en el perfil.
CAMPOS_DE_PRODUCTO = {
    "raster", "limite", "capa_limite", "departamento", "municipio", "centro_poblado",
    "fecha_vuelo", "fecha_vuelo_fin", "nubes", "escala", "nombre_producto", "titulo", "resumen", "declaracion_calidad",
    "fecha_creacion", "fecha_publicacion", "fecha_revision", "fecha_metadato", "nombres_bandas",
    "ciclos_compresion", "informes", "forzar_miniatura", "enlace_descarga",
    "gdb", "proyecto", "tipo_proyecto", "anio_captura", "compilacion_toponimica", "curva_indice", "curva_intermedia", "puntos_lidar",
}


def carpeta_datos() -> Path:
    return Path(os.environ.get("METADATOS_ORTO_DATOS") or Path.home() / ".metadatos-orto")


def ruta_perfil() -> Path:
    return carpeta_datos() / "perfil.json"


def cargar() -> dict:
    try:
        return json.loads(ruta_perfil().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar(datos: dict) -> Path:
    limpio = {k: v for k, v in datos.items() if k not in CAMPOS_DE_PRODUCTO}
    ruta = ruta_perfil()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(limpio, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta

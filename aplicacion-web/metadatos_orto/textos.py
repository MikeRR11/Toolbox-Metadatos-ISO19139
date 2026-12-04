"""Redacción en español de títulos, resúmenes y demás textos del metadato.

No depende del locale del sistema: meses y formato numérico están definidos aquí.
"""
from __future__ import annotations

import unicodedata
from datetime import date

from . import sistema
from .divipola import Ubicacion

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

# GSD máximo (cm) -> denominador de la escala cartográfica aplicable. Es la relación que
# muestran los registros del ICDE (10 cm -> 1:1.000, 20 -> 1:2.000, 25 -> 1:5.000,
# 100 -> 1:10.000). La tabla del toolbox público (10 cm -> 1:10.000) está desplazada.
GSD_A_ESCALA = [(10, 1000), (20, 2000), (50, 5000), (100, 10000), (250, 25000), (500, 50000), (1000, 100000)]


def fecha_larga(f: date) -> str:
    return f"{f.day} de {MESES[f.month - 1]} de {f.year}"


def numero(valor: float, decimales: int = 2) -> str:
    """1234567.891 -> '1.234.567,89' (convención colombiana)."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def gsd_texto(gsd_cm: float) -> str:
    """10.0 -> '10'; 7.5 -> '7,5'; 2.81 -> '2,81' (por debajo de 10 cm se conservan dos decimales)."""
    if abs(gsd_cm - round(gsd_cm)) < 0.05 and gsd_cm >= 10 or abs(gsd_cm - round(gsd_cm)) < 0.005:
        return str(int(round(gsd_cm)))
    return numero(gsd_cm, 2 if gsd_cm < 10 else 1).rstrip("0").rstrip(",")


def escala_por_gsd(gsd_cm: float) -> int | None:
    """Denominador de la escala aplicable, o None si el GSD supera la tabla."""
    for umbral, denominador in GSD_A_ESCALA:
        if gsd_cm <= umbral + 0.05:
            return denominador
    return None


def escala_texto(denominador: int) -> str:
    return "1:" + f"{denominador:,}".replace(",", ".")


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in texto if not unicodedata.combining(c)).strip().lower()


def _cabecera_redundante(u: Ubicacion) -> bool:
    return bool(u.es_cabecera and u.municipio and u.centro_poblado
                and _normalizar(u.municipio) == _normalizar(u.centro_poblado))


def nombre_producto(gsd_cm: float, divipola: str, fecha: date) -> str:
    gsd = str(int(round(gsd_cm))) if gsd_cm >= 1 else gsd_texto(gsd_cm).replace(",", "p")
    return f"Orto{gsd}_{divipola}_{fecha:%Y%m%d}"


_ARTICULOS = ("el ", "la ", "los ", "las ")


def _inicial(texto: str, mayuscula: bool) -> str:
    return (texto[:1].upper() if mayuscula else texto[:1].lower()) + texto[1:] if texto else texto


def nombre_proyecto(u: Ubicacion) -> str:
    """El sitio del proyecto como nombre propio: sin artículo inicial y con mayúscula ('Portal de salida del túnel …')."""
    nombre = u.proyecto
    for articulo in _ARTICULOS:
        if nombre.lower().startswith(articulo):
            nombre = nombre[len(articulo):]
            break
    return _inicial(nombre, True)


def proyecto_frase(u: Ubicacion) -> str:
    """'del proyecto de ingeniería en el portal de salida del túnel Guatiquía, Chingaza'.

    Si el sitio se escribió con artículo ('el portal…') se enlaza con «en»; si es un nombre propio, va en aposición.
    """
    tipo = _inicial(u.tipo_proyecto, False) or "proyecto"
    con_articulo = u.proyecto.lower().startswith(_ARTICULOS)
    sitio = f"en {_inicial(u.proyecto, False)}" if con_articulo else u.proyecto
    if _normalizar(tipo).startswith("proyecto"):
        return f"del {tipo} {sitio}"
    return f"del proyecto {sitio} ({tipo})"


def partes_ubicacion(u: Ubicacion) -> list[str]:
    """Las partes de ubicación de un título: proyecto (si lo es), departamento, municipio y centro poblado."""
    partes = []
    if u.es_proyecto:
        partes += [_inicial(u.tipo_proyecto, True) or "Proyecto", nombre_proyecto(u)]
    partes.append(f"Departamento {u.departamento}")
    if u.es_cabecera:
        if not _cabecera_redundante(u):
            partes.append(f"Municipio de {u.municipio}")
        partes.append(f"Cabecera Municipal de {u.centro_poblado}")
    else:
        if u.municipio:
            partes.append(f"Municipio de {u.municipio}")
        if u.centro_poblado:
            partes.append(f"Centro Poblado {u.centro_poblado}")
    return partes


def titulo(u: Ubicacion, gsd_cm: float, fecha: date) -> str:
    return ". ".join(["Ortoimagen", *partes_ubicacion(u), f"GSD {gsd_texto(gsd_cm)} cm", f"Año {fecha.year}"])


def proposito_proyecto(u: Ubicacion) -> str:
    return (f"Servir como insumo básico para los estudios, diseños y seguimiento {proyecto_frase(u)}, así como para "
            "planificación de ordenación y manejo ambiental, análisis espacial, entre otros.")


def frase_sistema_local(descripcion: str | None) -> str:
    """Oración que se añade al resumen cuando el producto está en un sistema local sin código EPSG."""
    return f" El producto se encuentra en el sistema de referencia local del proyecto: {descripcion}." if descripcion else ""


def ubicacion_frase(u: Ubicacion) -> str:
    """'de la cabecera municipal de Supatá, departamento de Cundinamarca'."""
    if u.es_proyecto:
        partes = [proyecto_frase(u)]
        if u.es_cabecera:
            partes.append(f"cabecera municipal de {u.centro_poblado}")
        elif u.centro_poblado:
            partes.append(f"centro poblado {u.centro_poblado}")
        if u.municipio and not _cabecera_redundante(u):
            partes.append(f"municipio de {u.municipio}")
        partes.append(f"departamento {u.departamento}")
        return ", ".join(partes)
    if u.es_cabecera:
        partes = [f"de la cabecera municipal de {u.centro_poblado}"]
        if not _cabecera_redundante(u):
            partes.append(f"municipio de {u.municipio}")
    elif u.centro_poblado:
        partes = [f"del centro poblado {u.centro_poblado}", f"municipio de {u.municipio}"]
    elif u.municipio:
        partes = [f"del municipio de {u.municipio}"]
    else:
        return f"del departamento {u.departamento}"
    partes.append(f"departamento {u.departamento}")
    return ", ".join(partes)


def palabras_lugar(u: Ubicacion) -> list[str]:
    lugares = ["República de Colombia", f"Departamento {u.departamento}"]
    if u.municipio and not _cabecera_redundante(u):
        lugares.append(f"Municipio de {u.municipio}")
    if u.es_cabecera:
        lugares.append(f"Cabecera Municipal de {u.centro_poblado}")
    elif u.centro_poblado:
        lugares.append(f"Centro Poblado {u.centro_poblado}")
    if u.es_proyecto:  # 'Portal de salida del túnel Guatiquía, Chingaza' -> dos palabras clave de lugar
        lugares += [_inicial(parte.strip(), True) for parte in nombre_proyecto(u).split(",") if parte.strip()]
    return lugares


def periodo_vuelo(inicio: date, fin: date | None) -> str:
    if fin and fin != inicio:
        return f"entre el {fecha_larga(inicio)} y el {fecha_larga(fin)}"
    return f"el día {fecha_larga(inicio)}"


def resumen(u: Ubicacion, gsd_cm: float, area_ha: float, sensor: str, inicio: date, fin: date | None = None,
            escala: int | None = None, sistema_local: str | None = None) -> str:
    aplicable = f", aplicable para cartografía a escala {escala_texto(escala)}" if escala else ""
    return (
        "Ortoimagen compuesta de imágenes ortorrectificadas, a las cuales se les aplicó un proceso de balance radiométrico "
        "y edición de líneas de costura, garantizando la continuidad cromática y geométrica de los elementos. "
        f"Este producto contiene información {ubicacion_frase(u)}, República de Colombia. "
        f"Tiene un área de {numero(area_ha)} hectáreas. "
        f"Cuenta con un GSD de {gsd_texto(gsd_cm)} cm{aplicable}; "
        f"los insumos fueron capturados con el sensor {sensor} {periodo_vuelo(inicio, fin)}."
        + frase_sistema_local(sistema_local)
    )


def limitacion_escala(escala: int | None) -> str | None:
    return f"Producto generado para escalas iguales o menores a escala {escala_texto(escala)}." if escala else None


def declaracion_linaje(nombre: str, u: Ubicacion, gsd_cm: float, area_ha: float, sensor: str,
                       inicio: date, fin: date | None, crs_nombre: str, epsg: int | None,
                       sistema_local: str | None = None) -> str:
    """Declaración neutra: describe el producto sin afirmar aprobaciones que nadie ha dado."""
    crs = sistema.frase(crs_nombre, epsg, sistema_local)
    return (
        f"Ortoimagen {nombre} {ubicacion_frase(u)}, con un GSD de {gsd_texto(gsd_cm)} cm y un área de "
        f"{numero(area_ha)} hectáreas, generada a partir de imágenes capturadas con el sensor {sensor} "
        f"{periodo_vuelo(inicio, fin)}. El producto está referido al sistema de referencia {crs}."
    )


def descripcion_fuente(sensor: str, inicio: date, fin: date | None) -> str:
    return f"Imágenes capturadas con el sensor {sensor} {periodo_vuelo(inicio, fin)}."

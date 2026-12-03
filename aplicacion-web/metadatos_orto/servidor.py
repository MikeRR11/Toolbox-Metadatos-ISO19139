"""Servidor web local (FastAPI). Solo escucha en 127.0.0.1: nada sale del equipo."""
from __future__ import annotations

import os
import string
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, divipola, perfil
from .generador import ErrorEntrada, generar, proponer
from .limite import ErrorLimite, leer_limite, listar_capas
from .miniatura import MiniaturaRequiereConfirmacion, puede_tardar
from .modelos import Solicitud, opciones
from .raster import ErrorRaster, leer_raster
from .validador import validar_xml

WEB = Path(__file__).resolve().parent / "web"
ANFITRIONES = {"127.0.0.1", "localhost", "[::1]", "testserver"}
EXTENSIONES = {
    "raster": {".tif", ".tiff"},
    "limite": {".shp", ".gpkg", ".geojson", ".json", ".kml", ".gml", ".fgb"},
    "xml": {".xml"},
    "carpeta": set(),
}

app = FastAPI(title="Metadatos ISO 19139 de ortoimágenes", version=__version__, docs_url=None, redoc_url=None)


class ErrorApi(Exception):
    def __init__(self, mensaje: str, estado: int = 422, codigo: str = "entrada"):
        self.mensaje, self.estado, self.codigo = mensaje, estado, codigo


@app.middleware("http")
async def solo_local(request: Request, call_next):
    """Rechaza peticiones cuyo Host no sea local (protege de páginas externas vía DNS rebinding)
    y las escrituras lanzadas desde otro origen."""
    anfitrion = (request.headers.get("host") or "").rsplit(":", 1)[0]
    if anfitrion not in ANFITRIONES:
        return JSONResponse({"detalle": "Solo se admiten conexiones locales."}, status_code=403)
    origen = request.headers.get("origin")
    if request.method != "GET" and origen and origen.split("//")[-1].rsplit(":", 1)[0] not in ANFITRIONES:
        return JSONResponse({"detalle": "Origen no permitido."}, status_code=403)
    respuesta = await call_next(request)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


@app.exception_handler(ErrorApi)
async def _error_api(_r, e: ErrorApi):
    return JSONResponse({"detalle": e.mensaje, "codigo": e.codigo}, status_code=e.estado)


@app.exception_handler(RequestValidationError)
async def _error_validacion(_r, e: RequestValidationError):
    mensajes = []
    for err in e.errors():
        campo = ".".join(str(p) for p in err["loc"] if p != "body")
        texto = err["msg"].replace("Value error, ", "")
        texto = {"Field required": "Este campo es obligatorio."}.get(texto, texto)
        if err["type"].startswith(("date", "int", "float")):
            texto = "Valor no válido."
        mensajes.append({"campo": campo, "mensaje": texto})
    return JSONResponse({"detalle": "Revise los campos marcados.", "codigo": "campos", "campos": mensajes}, status_code=422)


def _traducir_errores(fn):
    try:
        return fn()
    except MiniaturaRequiereConfirmacion as e:
        raise ErrorApi(str(e), 409, "miniatura") from e
    except (ErrorRaster, ErrorLimite, ErrorEntrada, ValueError) as e:
        raise ErrorApi(str(e)) from e
    except PermissionError as e:
        raise ErrorApi(f"Sin permiso para leer o escribir: {e.filename or e}") from e


# ------------------------------------------------------------------ catálogos
@app.get("/api/opciones")
def api_opciones():
    return {**opciones(), "version": __version__, "departamentos": divipola.departamentos(),
            "carpeta_inicial": str(Path.home())}


@app.get("/api/divipola/municipios")
def api_municipios(depto: str):
    return divipola.municipios(depto)


@app.get("/api/divipola/centros")
def api_centros(mpio: str):
    return divipola.centros_poblados(mpio)


# ------------------------------------------------------------------ perfil
@app.get("/api/perfil")
def api_perfil():
    return {"ruta": str(perfil.ruta_perfil()), "datos": perfil.cargar()}


@app.put("/api/perfil")
def api_guardar_perfil(datos: dict):
    return {"ruta": str(perfil.guardar(datos))}


# ------------------------------------------------------------------ rutas locales
def _unidades() -> list[str]:
    if os.name != "nt":
        return ["/"]
    return [f"{letra}:\\" for letra in string.ascii_uppercase if os.path.exists(f"{letra}:\\")]


@app.get("/api/explorar")
def api_explorar(ruta: str = "", tipo: str = "raster"):
    """Lista carpetas y archivos del equipo para elegir rutas desde el navegador."""
    if tipo not in EXTENSIONES:
        raise ErrorApi("Tipo de selección desconocido.")
    if not ruta:
        return {"ruta": "", "padre": None, "carpetas": [{"nombre": u, "ruta": u} for u in _unidades()],
                "archivos": [], "accesos": [{"nombre": "Carpeta de usuario", "ruta": str(Path.home())}]}
    carpeta = Path(ruta)
    if carpeta.is_file():
        carpeta = carpeta.parent
    if not carpeta.is_dir():
        raise ErrorApi(f"La carpeta no existe: {ruta}", 404)
    carpetas, archivos = [], []
    try:
        with os.scandir(carpeta) as entradas:
            for e in entradas:
                if e.name.startswith((".", "$")):
                    continue
                try:
                    if e.is_dir():
                        if tipo == "limite" and e.name.lower().endswith(".gdb"):
                            archivos.append({"nombre": e.name, "ruta": e.path, "tamano": None})
                        else:
                            carpetas.append({"nombre": e.name, "ruta": e.path})
                    elif Path(e.name).suffix.lower() in EXTENSIONES[tipo]:
                        archivos.append({"nombre": e.name, "ruta": e.path, "tamano": e.stat().st_size})
                except OSError:
                    continue
    except PermissionError as e:
        raise ErrorApi("Sin permiso para leer esa carpeta.", 403) from e
    orden = lambda x: x["nombre"].lower()  # noqa: E731
    padre = str(carpeta.parent) if carpeta.parent != carpeta else ""
    return {"ruta": str(carpeta), "padre": padre, "carpetas": sorted(carpetas, key=orden),
            "archivos": sorted(archivos, key=orden), "accesos": []}


class PeticionRuta(BaseModel):
    ruta: str


@app.post("/api/abrir")
def api_abrir(p: PeticionRuta):
    """Abre una carpeta en el Explorador de Windows."""
    carpeta = Path(p.ruta)
    carpeta = carpeta if carpeta.is_dir() else carpeta.parent
    if not carpeta.is_dir():
        raise ErrorApi("La carpeta no existe.", 404)
    if hasattr(os, "startfile"):
        os.startfile(str(carpeta))  # noqa: S606 - carpeta local elegida por el usuario
    return {"ok": True}


@app.get("/api/miniatura")
def api_miniatura(ruta: str):
    archivo = Path(ruta)
    if not archivo.name.endswith("_miniatura.png") or not archivo.is_file():
        raise ErrorApi("Miniatura no encontrada.", 404)
    return FileResponse(archivo, media_type="image/png")


@app.get("/api/pdf")
def api_pdf(ruta: str):
    """Sirve el PDF recién generado para verlo en el navegador."""
    archivo = Path(ruta)
    # solo PDF de metadatos: los que están junto al XML del mismo nombre
    if archivo.suffix.lower() != ".pdf" or not archivo.is_file() or not archivo.with_suffix(".xml").is_file():
        raise ErrorApi("PDF no encontrado.", 404)
    return FileResponse(archivo, media_type="application/pdf", content_disposition_type="inline", filename=archivo.name)


# ------------------------------------------------------------------ análisis y generación
class PeticionAnalisis(BaseModel):
    raster: str = ""
    limite: str = ""
    capa_limite: str = ""


@app.post("/api/analizar")
def api_analizar(p: PeticionAnalisis):
    """Lee cabeceras del ráster y del límite; cada uno informa su propio error."""
    salida: dict = {"raster": None, "limite": None, "capas": [], "errores": {}}
    if p.raster.strip():
        try:
            info = leer_raster(p.raster.strip())
            salida["raster"] = {**info.como_dict(),
                                "miniatura_lenta": puede_tardar(info.megapixeles, info.vistas_reducidas)}
        except ErrorRaster as e:
            salida["errores"]["raster"] = str(e)
    if p.limite.strip():
        try:
            salida["capas"] = listar_capas(p.limite.strip()) if Path(p.limite.strip()).exists() else []
            salida["limite"] = leer_limite(p.limite.strip(), p.capa_limite).como_dict()
        except ErrorLimite as e:
            salida["errores"]["limite"] = str(e)
    return salida


def _calculado(p) -> dict:
    return {"nombre": p.nombre, "titulo": p.titulo, "resumen": p.resumen, "declaracion": p.declaracion,
            "escala": p.escala, "nombres_bandas": p.nombres_bandas, "ciclos_compresion": p.ciclos_compresion,
            "gsd_cm": p.raster.gsd_cm, "area_ha": p.limite.area_ha, "advertencias": p.advertencias}


@app.post("/api/proponer")
def api_proponer(s: Solicitud):
    return _calculado(_traducir_errores(lambda: proponer(s)))


@app.post("/api/generar")
def api_generar(s: Solicitud):
    r = _traducir_errores(lambda: generar(s))
    return {"ruta_xml": str(r.ruta_xml), "ruta_miniatura": str(r.ruta_miniatura) if r.ruta_miniatura else None,
            "ruta_pdf": str(r.ruta_pdf) if r.ruta_pdf else None,
            "xml": r.xml.decode("utf-8"), "reporte": r.reporte.como_dict(), "advertencias": r.advertencias,
            "calculado": _calculado(r.propuesta)}


class PeticionValidar(BaseModel):
    ruta: str = ""
    contenido: str = ""


@app.post("/api/validar")
def api_validar(p: PeticionValidar):
    if p.contenido.strip():
        return validar_xml(p.contenido.encode("utf-8")).como_dict()
    archivo = Path(p.ruta.strip())
    if not p.ruta.strip() or not archivo.is_file():
        raise ErrorApi("Indique la ruta de un archivo XML existente.", 404)
    return validar_xml(archivo).como_dict()


def _archivo_xml(ruta: str) -> Path:
    archivo = Path(ruta.strip())
    if not ruta.strip() or archivo.suffix.lower() != ".xml" or not archivo.is_file():
        raise ErrorApi("Indique la ruta de un archivo XML existente.", 404)
    return archivo


def _raiz_xml(contenido: bytes):
    from lxml import etree
    try:
        return etree.fromstring(contenido)
    except etree.XMLSyntaxError as e:
        raise ErrorApi(f"El XML está mal formado: {e}") from e


@app.post("/api/xml/leer")
def api_xml_leer(p: PeticionRuta):
    """Carga un metadato existente en el editor."""
    archivo = _archivo_xml(p.ruta)
    contenido = archivo.read_bytes()
    pdf = archivo.with_suffix(".pdf")
    return {"ruta_xml": str(archivo), "xml": contenido.decode("utf-8", errors="replace"),
            "reporte": validar_xml(contenido).como_dict(), "ruta_pdf": str(pdf) if pdf.is_file() else None}


class PeticionGuardar(BaseModel):
    ruta: str
    contenido: str


@app.post("/api/xml/guardar")
def api_xml_guardar(p: PeticionGuardar):
    """Sobrescribe un XML existente con el texto editado (solo si está bien formado)."""
    archivo = _archivo_xml(p.ruta)
    contenido = p.contenido.encode("utf-8")
    _raiz_xml(contenido)
    try:
        archivo.write_bytes(contenido)
    except OSError as e:
        raise ErrorApi(f"No se pudo guardar el archivo ({e}).") from e
    return {"ruta_xml": str(archivo), "reporte": validar_xml(contenido).como_dict()}


class PeticionPdf(BaseModel):
    ruta: str
    raster: str = ""


@app.post("/api/xml/pdf")
def api_xml_pdf(p: PeticionPdf):
    """Genera solo el PDF a partir de un XML ya guardado (el metadato no se regenera)."""
    from .pdf import NS, generar_pdf
    archivo = _archivo_xml(p.ruta)
    contenido = archivo.read_bytes()
    raiz = _raiz_xml(contenido)
    if not raiz.tag.endswith("}MD_Metadata"):
        raise ErrorApi("El archivo no es un metadato ISO 19139 (la raíz no es gmd:MD_Metadata).")
    advertencias = []
    raster = None
    if p.raster.strip():
        raster = _traducir_errores(lambda: leer_raster(p.raster.strip()))
    else:
        advertencias.append("No se indicó la ortoimagen: el PDF no incluye las propiedades del ráster "
                            "ni la extensión en su sistema de coordenadas.")
    nombres = raiz.xpath("string(.//gmd:graphicOverview/gmd:MD_BrowseGraphic/gmd:fileName/gco:CharacterString)",
                         namespaces=NS).strip()
    candidatas = [archivo.parent / Path(nombres).name] if nombres else []
    candidatas.append(archivo.with_name(f"{archivo.stem}_miniatura.png"))
    miniatura = next((c for c in candidatas if c.is_file() and c.suffix.lower() in {".png", ".jpg", ".jpeg"}), None)
    try:
        ruta_pdf = generar_pdf(contenido, archivo.with_suffix(".pdf"), raster, miniatura)
    except PermissionError as e:
        raise ErrorApi("No se pudo escribir el PDF: ciérrelo si está abierto en otro programa.") from e
    return {"ruta_pdf": str(ruta_pdf), "advertencias": advertencias, "con_miniatura": miniatura is not None}


@app.get("/")
def inicio():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")

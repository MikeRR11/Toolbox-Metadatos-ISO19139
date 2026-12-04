"""Servidor web local (FastAPI). Solo escucha en 127.0.0.1: nada sale del equipo."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, dialogo, divipola, igac, perfil
from .generador import ErrorEntrada, generar, proponer
from .limite import ErrorLimite, leer_limite, listar_capas
from .miniatura import MiniaturaRequiereConfirmacion, puede_tardar
from .modelos import Solicitud, opciones
from .productos import gdb as prod_gdb, mdt as prod_mdt, sensores
from .raster import ErrorRaster, leer_raster
from .validador import validar_xml

WEB = Path(__file__).resolve().parent / "web"
ANFITRIONES = {"127.0.0.1", "localhost", "[::1]", "testserver"}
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
    base = Solicitud.model_fields
    productos = {
        "orto": {"palabras_clave": base["palabras_clave"].get_default(call_default_factory=True),
                 "categorias": base["categorias"].get_default(call_default_factory=True), "proposito": "",
                 "formato": "GeoTIFF"},
        "mdt": {"palabras_clave": list(prod_mdt.PALABRAS_CLAVE), "categorias": prod_mdt.categorias_por_defecto(),
                "proposito": prod_mdt.PROPOSITO, "formato": "GeoTIFF"},
        "gdb": {"palabras_clave": [], "categorias": [], "formato": "", **prod_gdb.opciones()},
    }
    return {**opciones(), "version": __version__, "departamentos": divipola.departamentos(),
            "sensores": sensores(), "productos": productos}


@app.get("/api/divipola/municipios")
def api_municipios(depto: str):
    return divipola.municipios(depto)


@app.get("/api/divipola/centros")
def api_centros(mpio: str):
    return divipola.centros_poblados(mpio)


# ------------------------------------------------------------------ división político-administrativa (IGAC)
@app.get("/api/igac")
def api_igac():
    return igac.estado()


@app.post("/api/igac/actualizar")
def api_igac_actualizar():
    return _traducir_errores(igac.descargar)


@app.get("/api/ubicar")
def api_ubicar(lon: float, lat: float):
    return _traducir_errores(lambda: igac.ubicar(lon, lat))


# ------------------------------------------------------------------ perfil
@app.get("/api/perfil")
def api_perfil():
    return {"ruta": str(perfil.ruta_perfil()), "datos": perfil.cargar()}


@app.put("/api/perfil")
def api_guardar_perfil(datos: dict):
    return {"ruta": str(perfil.guardar(datos))}


# ------------------------------------------------------------------ rutas locales
_DIALOGO = threading.Lock()


class PeticionDialogo(BaseModel):
    tipo: str
    inicial: str = ""


@app.post("/api/dialogo")
def api_dialogo(p: PeticionDialogo):
    """Abre el selector de archivos o carpetas de Windows y devuelve la ruta elegida ("" si se cancela)."""
    if p.tipo not in dialogo.TIPOS:
        raise ErrorApi("Tipo de selección desconocido.")
    if not _DIALOGO.acquire(blocking=False):
        raise ErrorApi("Ya hay un selector abierto: revise la barra de tareas.", 409)
    try:
        r = subprocess.run([sys.executable, "-m", "metadatos_orto.dialogo", p.tipo, p.inicial], capture_output=True,
                           encoding="utf-8", cwd=Path(__file__).resolve().parent.parent,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        _DIALOGO.release()
    if r.returncode:
        raise ErrorApi("No se pudo abrir el selector de Windows. Pegue la ruta en el campo.", 500)
    return {"ruta": r.stdout.strip()}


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
    gdb: str = ""
    limite: str = ""
    capa_limite: str = ""


@app.post("/api/analizar")
def api_analizar(p: PeticionAnalisis):
    """Lee cabeceras del ráster y del límite; cada uno informa su propio error."""
    salida: dict = {"raster": None, "gdb": None, "limite": None, "capas": [], "errores": {}}
    if p.gdb.strip():
        try:
            salida["gdb"] = prod_gdb.leer_gdb(p.gdb.strip()).como_dict()
        except ValueError as e:
            salida["errores"]["gdb"] = str(e)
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
    """Valores propuestos, comunes a los tres productos (lo que no aplica queda en None)."""
    raster = getattr(p, "raster", None)
    return {"nombre": p.nombre, "titulo": p.titulo, "resumen": p.resumen, "declaracion": p.declaracion,
            "escala": p.escala, "nombres_bandas": getattr(p, "nombres_bandas", None),
            "ciclos_compresion": getattr(p, "ciclos_compresion", None),
            "gsd_cm": raster.gsd_cm if raster else None, "area_ha": p.limite.area_ha,
            "palabras_clave": getattr(p, "palabras_clave", None), "categorias": getattr(p, "categorias", None),
            "proposito": getattr(p, "proposito", None), "advertencias": p.advertencias}


def _respuesta(r) -> dict:
    return {"ruta_xml": str(r.ruta_xml), "ruta_miniatura": str(r.ruta_miniatura) if r.ruta_miniatura else None,
            "ruta_pdf": str(r.ruta_pdf) if r.ruta_pdf else None,
            "xml": r.xml.decode("utf-8"), "reporte": r.reporte.como_dict(), "advertencias": r.advertencias,
            "calculado": _calculado(r.propuesta)}


@app.post("/api/proponer")
def api_proponer(s: Solicitud):
    return _calculado(_traducir_errores(lambda: proponer(s)))


@app.post("/api/generar")
def api_generar(s: Solicitud):
    return _respuesta(_traducir_errores(lambda: generar(s)))


@app.post("/api/mdt/proponer")
def api_mdt_proponer(s: prod_mdt.Solicitud):
    return _calculado(_traducir_errores(lambda: prod_mdt.proponer(s)))


@app.post("/api/mdt/generar")
def api_mdt_generar(s: prod_mdt.Solicitud):
    return _respuesta(_traducir_errores(lambda: prod_mdt.generar(s)))


@app.post("/api/gdb/proponer")
def api_gdb_proponer(s: prod_gdb.Solicitud):
    return _calculado(_traducir_errores(lambda: prod_gdb.proponer(s)))


@app.post("/api/gdb/generar")
def api_gdb_generar(s: prod_gdb.Solicitud):
    return _respuesta(_traducir_errores(lambda: prod_gdb.generar(s)))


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


class PeticionDocumento(BaseModel):
    contenido: str


@app.post("/api/xml/documento")
def api_xml_documento(p: PeticionDocumento):
    """El metadato con las secciones y rótulos del PDF, para editarlo campo a campo."""
    from .documento import ErrorDocumento, documento
    try:
        return documento(p.contenido.encode("utf-8"))
    except ErrorDocumento as e:
        raise ErrorApi(str(e)) from e


class Cambio(BaseModel):
    ruta: str
    valor: str


class PeticionAplicar(BaseModel):
    contenido: str
    cambios: list[Cambio]


@app.post("/api/xml/aplicar")
def api_xml_aplicar(p: PeticionAplicar):
    """Escribe en el XML los valores editados en la vista de documento (no guarda el archivo)."""
    from .documento import ErrorDocumento, aplicar
    try:
        xml = aplicar(p.contenido.encode("utf-8"), [c.model_dump() for c in p.cambios])
    except ErrorDocumento as e:
        raise ErrorApi(str(e)) from e
    return {"xml": xml.decode("utf-8")}


class PeticionPdf(BaseModel):
    ruta: str
    raster: str = ""  # insumo del metadato: la ortoimagen o el MDT, o la GDB si el metadato es vectorial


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
    vectorial = bool(raiz.xpath(".//gmd:spatialRepresentationType/gmd:MD_SpatialRepresentationTypeCode"
                                "[@codeListValue='vector']", namespaces=NS))
    insumo = None
    if p.raster.strip():
        leer = prod_gdb.leer_gdb if vectorial else leer_raster
        insumo = _traducir_errores(lambda: leer(p.raster.strip()))
    elif vectorial:
        advertencias.append("No se indicó la GDB: el PDF no incluye su extensión en el sistema de coordenadas.")
    else:
        advertencias.append("No se indicó el ráster: el PDF no incluye sus propiedades "
                            "ni la extensión en su sistema de coordenadas.")
    nombres = raiz.xpath("string(.//gmd:graphicOverview/gmd:MD_BrowseGraphic/gmd:fileName/gco:CharacterString)",
                         namespaces=NS).strip()
    candidatas = [archivo.parent / Path(nombres).name] if nombres else []
    candidatas.append(archivo.with_name(f"{archivo.stem}_miniatura.png"))
    miniatura = next((c for c in candidatas if c.is_file() and c.suffix.lower() in {".png", ".jpg", ".jpeg"}), None)
    try:
        if vectorial:
            from .pdf_gdb import generar_pdf as generar_pdf_gdb
            ruta_pdf = generar_pdf_gdb(contenido, archivo.with_suffix(".pdf"), insumo, miniatura)
        else:
            ruta_pdf = generar_pdf(contenido, archivo.with_suffix(".pdf"), insumo, miniatura)
    except PermissionError as e:
        raise ErrorApi("No se pudo escribir el PDF: ciérrelo si está abierto en otro programa.") from e
    return {"ruta_pdf": str(ruta_pdf), "advertencias": advertencias, "con_miniatura": miniatura is not None}


@app.get("/")
def inicio():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")

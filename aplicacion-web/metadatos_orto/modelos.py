"""Modelos de entrada (lo que llega del formulario) y catálogos de opciones."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, field_validator

# Etiquetas en español de las listas de códigos que se ofrecen en la interfaz.
ROLES = {
    "originator": "Creador (originator)",
    "author": "Autor (author)",
    "owner": "Propietario (owner)",
    "custodian": "Custodio (custodian)",
    "pointOfContact": "Punto de contacto (pointOfContact)",
    "resourceProvider": "Proveedor del recurso (resourceProvider)",
    "distributor": "Distribuidor (distributor)",
    "processor": "Procesador (processor)",
    "publisher": "Editor (publisher)",
    "principalInvestigator": "Investigador principal (principalInvestigator)",
    "user": "Usuario (user)",
}
CATEGORIAS_ICDE = ["imageryBaseMapsEarthCover", "environment", "geoscientificInformation", "intelligenceMilitary", "location", "planningCadastre", "transportation"]
CATEGORIAS = {
    "imageryBaseMapsEarthCover": "Imágenes, mapas base y cobertura terrestre",
    "location": "Localización",
    "planningCadastre": "Planeación y catastro",
    "environment": "Medio ambiente",
    "geoscientificInformation": "Información geocientífica",
    "transportation": "Transporte",
    "boundaries": "Límites",
    "elevation": "Elevación",
    "farming": "Agricultura",
    "biota": "Biota",
    "structure": "Construcciones y estructuras",
    "utilitiesCommunication": "Servicios públicos y comunicaciones",
    "inlandWaters": "Aguas continentales",
    "oceans": "Océanos",
    "society": "Sociedad",
    "economy": "Economía",
    "health": "Salud",
    "climatologyMeteorologyAtmosphere": "Climatología, meteorología y atmósfera",
    "intelligenceMilitary": "Inteligencia y defensa",
}
RESTRICCIONES = {
    "": "(ninguna)",
    "copyright": "Derechos de autor (copyright)",
    "license": "Licencia (license)",
    "intellectualPropertyRights": "Propiedad intelectual (intellectualPropertyRights)",
    "restricted": "Restringido (restricted)",
    "patent": "Patente (patent)",
    "patentPending": "Patente en trámite (patentPending)",
    "trademark": "Marca registrada (trademark)",
    "otherRestrictions": "Otras restricciones (otherRestrictions)",
}
CLASIFICACIONES = {
    "": "(no declarar)",
    "unclassified": "Sin clasificar (unclassified)",
    "restricted": "Restringido (restricted)",
    "confidential": "Confidencial (confidential)",
    "secret": "Secreto (secret)",
    "topSecret": "Alto secreto (topSecret)",
}
ESTADOS = {
    "completed": "Completado",
    "onGoing": "En curso",
    "underDevelopment": "En desarrollo",
    "planned": "Planeado",
    "required": "Requerido",
    "historicalArchive": "Archivo histórico",
    "obsolete": "Obsoleto",
}
FRECUENCIAS = {
    "asNeeded": "Según se necesite",
    "notPlanned": "No planeado",
    "irregular": "Irregular",
    "annually": "Anual",
    "biannually": "Semestral",
    "quarterly": "Trimestral",
    "monthly": "Mensual",
    "unknown": "Desconocida",
}
TIPOS_INFORME = {
    "DQ_AbsoluteExternalPositionalAccuracy": "Exactitud posicional absoluta",
    "DQ_CompletenessOmission": "Totalidad: omisión",
    "DQ_CompletenessCommission": "Totalidad: comisión",
    "DQ_ConceptualConsistency": "Consistencia lógica: conceptual",
    "DQ_DomainConsistency": "Consistencia lógica: dominio",
    "DQ_FormatConsistency": "Consistencia lógica: formato",
    "DQ_TopologicalConsistency": "Consistencia lógica: topológica",
    "DQ_TemporalConsistency": "Exactitud temporal: consistencia",
    "DQ_TemporalValidity": "Exactitud temporal: validez",
    "DQ_GriddedDataPositionalAccuracy": "Exactitud posicional de datos en malla",
    "DQ_RelativeInternalPositionalAccuracy": "Exactitud posicional relativa",
    "DQ_ThematicClassificationCorrectness": "Exactitud temática: clasificación",
}
METODOS_EVALUACION = {
    "": "(no declarar)",
    "directInternal": "Directo interno",
    "directExternal": "Directo externo",
    "indirect": "Indirecto",
}
REMUESTREOS = ["Vecino más cercano", "Bilineal", "Convolución cúbica", "Lanczos", "Promedio", "Otro"]

LICENCIAS = {
    "reservados": {
        "etiqueta": "Todos los derechos reservados",
        "texto": "Todos los derechos reservados. Este producto es propiedad de {organizacion} y su uso, reproducción, "
                 "distribución o transformación, total o parcial, requiere autorización previa y por escrito del titular, "
                 "de acuerdo con las Leyes 23 de 1982 y 44 de 1993 y demás normas que las modifiquen, adicionen o aclaren.",
        "acceso": "restricted", "uso": "copyright",
    },
    "contrato": {
        "etiqueta": "Uso exclusivo del contratante",
        "texto": "Producto elaborado por {organizacion} para uso exclusivo de la entidad contratante, en los términos del "
                 "contrato suscrito entre las partes. No se permite su entrega a terceros ni su uso para fines distintos "
                 "sin autorización escrita.",
        "acceso": "restricted", "uso": "license",
    },
    "cc-by": {
        "etiqueta": "Creative Commons BY 4.0",
        "texto": "Este producto se distribuye bajo la licencia Creative Commons Atribución 4.0 Internacional (CC BY 4.0): "
                 "se permite copiar, redistribuir y adaptar el material, incluso con fines comerciales, citando a "
                 "{organizacion} como fuente. https://creativecommons.org/licenses/by/4.0/deed.es",
        "acceso": "", "uso": "license",
    },
    "cc-by-sa": {
        "etiqueta": "Creative Commons BY-SA 4.0 (texto usado por el IGAC)",
        "texto": "Este producto adopta la licencia pública internacional de Reconocimiento-CompartirIgual 4.0 de Creative "
                 "Commons, Creative Commons attribution – ShareAlike 4.0 Internacional. Por tal razón, nuevos productos y "
                 "servicios derivados de su reutilización deben ser también licenciados bajo las mismas condiciones de uso y "
                 "disponibilidad que habilitó la licencia antes mencionada. En todo caso el uso de la información será "
                 "realizado por las partes de acuerdo con lo establecido en el artículo 61 de la Constitución Política, las "
                 "Leyes 23 de 1982, 44 de 1993 y 565 de 2000 y, demás normas que las modifiquen, adicionen o aclaren.",
        "acceso": "", "uso": "license",
    },
}

PROPOSITO_TOOLBOX = (
    "Servir como insumo básico para la realización de estudios suburbanos y rurales como levantamientos catastrales, "
    "planificación de ordenación y manejo ambiental, ordenamiento territorial, deslindes, análisis espacial, ruteo, entre otros."
)


class Contacto(BaseModel):
    organizacion: str = ""
    persona: str = ""
    dependencia: str = ""
    telefono: str = ""
    direccion: str = ""
    ciudad: str = ""
    departamento: str = ""
    codigo_postal: str = ""
    pais: str = "CO"
    email: str = ""
    sitio_web: str = ""
    horario: str = ""
    instrucciones: str = ""

    def vacio(self) -> bool:
        return not (self.organizacion.strip() or self.persona.strip() or self.dependencia.strip())


class PasoProceso(BaseModel):
    descripcion: str
    fecha: date | None = None


class InformeCalidad(BaseModel):
    tipo: str = "DQ_AbsoluteExternalPositionalAccuracy"
    medida: str = ""
    descripcion_medida: str = ""
    metodo_tipo: str = ""
    metodo_descripcion: str = ""
    fecha: date | None = None
    # Resultado cuantitativo (p. ej. RMSE en metros)
    valor: float | None = None
    unidad: str = "m"
    # Resultado de conformidad contra una especificación
    especificacion: str = ""
    fecha_especificacion: date | None = None
    explicacion: str = ""
    conforme: bool | None = None

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        if v not in TIPOS_INFORME:
            raise ValueError(f"Tipo de informe de calidad no admitido: {v}")
        return v


class Solicitud(BaseModel):
    """Todo lo necesario para generar el metadato de una ortoimagen."""

    # --- Archivos (rutas locales) ---
    raster: str
    limite: str
    capa_limite: str = ""
    carpeta_salida: str

    # --- Producto ---
    departamento: str = Field(description="Código DIVIPOLA de 2 dígitos")
    municipio: str = ""
    centro_poblado: str = ""
    proyecto: str = ""  # sitio o nombre del proyecto: si se indica, la ubicación es un proyecto y no una división municipal
    tipo_proyecto: str = ""  # p. ej. "Proyecto de ingeniería"
    fecha_vuelo: date
    fecha_vuelo_fin: date | None = None
    sensor: str
    nubes: float | None = Field(default=None, ge=0, le=100)
    escala: int | None = Field(default=None, ge=1, description="Denominador; vacío = según el GSD")
    nombre_producto: str = ""  # vacío = Orto{GSD}_{DIVIPOLA}_{AAAAMMDD}
    titulo: str = ""  # vacío = se redacta automáticamente
    resumen: str = ""
    proposito: str = ""
    credito: str = ""
    palabras_clave: list[str] = Field(default_factory=lambda: ["Ortoimagen", "Ortofotomosaico", "Ortofoto", "Mosaico"])
    # las de los registros de ortoimagen del catálogo ICDE
    categorias: list[str] = Field(default_factory=lambda: list(CATEGORIAS_ICDE))
    estado: str = "completed"
    frecuencia_mantenimiento: str = "asNeeded"
    nombres_bandas: list[str] = Field(default_factory=list)

    # --- Fechas ---
    fecha_creacion: date | None = None  # vacío = fecha del vuelo (como el toolbox)
    fecha_publicacion: date | None = None
    fecha_revision: date | None = None
    fecha_metadato: date | None = None  # vacío = hoy

    # --- Identificador ---
    identificador_uuid: bool = False

    # --- Contactos ---
    organizacion: Contacto
    rol_organizacion: str = "originator"
    propietario: Contacto = Field(default_factory=Contacto)
    rol_propietario: str = "owner"
    distribuidor: Contacto = Field(default_factory=Contacto)  # vacío = la organización

    # --- Restricciones ---
    limitacion_escala: bool = True
    licencia: str = ""
    restriccion_acceso: str = ""
    restriccion_uso: str = ""
    otras_restricciones: str = ""
    clasificacion_seguridad: str = ""

    # --- Procesamiento ---
    remuestreo: str = ""
    ciclos_compresion: int | None = Field(default=None, ge=0)
    triangulacion: bool = True
    calibracion_radiometrica: bool = False
    calibracion_camara: bool = False
    distorsion_pelicula: bool = False
    distorsion_lente: bool = False
    parametros_transformacion: bool = True
    puntos_control: bool = False
    descripcion_puntos_control: str = ""
    nivel_procesamiento: str = ""
    software: str = ""

    # --- Distribución ---
    formato_nombre: str = "GeoTIFF"
    formato_version: str = "1.0"
    enlace_descarga: str = ""

    # --- Calidad y linaje ---
    declaracion_calidad: str = ""
    pasos_proceso: list[PasoProceso] = Field(default_factory=list)
    informes: list[InformeCalidad] = Field(default_factory=list)

    # --- Miniatura ---
    miniatura: bool = False
    forzar_miniatura: bool = False
    pdf: bool = False

    @field_validator("categorias")
    @classmethod
    def _categorias(cls, v):
        malas = [c for c in v if c not in CATEGORIAS]
        if malas:
            raise ValueError(f"Categorías temáticas no válidas: {', '.join(malas)}")
        if not v:
            raise ValueError("Seleccione al menos una categoría temática (obligatoria en ISO 19115).")
        return v

    @field_validator("rol_organizacion", "rol_propietario")
    @classmethod
    def _rol(cls, v):
        if v not in ROLES:
            raise ValueError(f"Rol no válido: {v}")
        return v

    @field_validator("sensor", "raster", "limite", "carpeta_salida", "departamento")
    @classmethod
    def _obligatorio(cls, v, info):
        if not str(v).strip():
            raise ValueError("Este campo es obligatorio.")
        return v.strip()


def opciones() -> dict:
    """Catálogos para poblar los desplegables de la interfaz."""
    return {
        "roles": ROLES,
        "categorias": CATEGORIAS,
        "restricciones": RESTRICCIONES,
        "clasificaciones": CLASIFICACIONES,
        "estados": ESTADOS,
        "frecuencias": FRECUENCIAS,
        "tipos_informe": TIPOS_INFORME,
        "metodos_evaluacion": METODOS_EVALUACION,
        "remuestreos": REMUESTREOS,
        "licencias": LICENCIAS,
        "proposito_toolbox": PROPOSITO_TOOLBOX,
    }

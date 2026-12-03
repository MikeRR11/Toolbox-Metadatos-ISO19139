# Comparación con los metadatos de referencia del ICDE

## Cómo se obtuvieron

Catálogo GeoNetwork de la ICDE: <https://metadatos.icde.gov.co/geonetwork>. Solo consultas de lectura.

- Búsqueda (comprobada, responde 200): `POST /geonetwork/srv/api/search/records/_search` con una consulta
  Elasticsearch (`ortoimagen OR ortofotomosaico OR ortofoto`): 3 323 resultados.
- Descarga en ISO 19139 (comprobada): `GET /geonetwork/srv/api/records/{uuid}/formatters/xml`.

`scripts/descargar_referencias.py` repite ambas cosas. Los 8 registros están en `referencia/`:

| Archivo `icde_…` | Título | Tipo | XSD ISO 19139 |
|------------------|--------|------|---------------|
| `f1a61808…` | Sogamoso, CP Alcaparral, GSD 10 cm, 2025 | conjunto de datos | **válido** |
| `7e971438…` | Supatá, cabecera municipal, GSD 10 cm (contratista privado) | conjunto de datos | **válido** |
| `23c5af29…` | Guatavita, GSD 25 cm, 2022 | conjunto de datos | 6 errores (GML 3.1) |
| `a39429d5…` | El Tambo, CP Los Anayes, GSD 10 cm, 2023 | conjunto de datos | 6 errores (GML 3.1) |
| `aec48d8f…` | Santa Rosa del Sur, GSD 100 cm, 2022 | conjunto de datos | 6 errores (GML 3.1) |
| `4046c581…` | Montecristo, CP Betania, GSD 20 cm, 2023 | conjunto de datos | 6 errores (GML 3.1) |
| `21504396…` | Marsella, 5 cm, 2020 | **servicio** (`srv:SV_ServiceIdentification`) | fuera de alcance (ISO 19119) |
| `6ba5e7e4…` | Córdoba (Bolívar), 50 cm, 2017 | **servicio** | fuera de alcance (ISO 19119) |

Para repetir la validación: `python scripts/validar.py "referencia/*.xml"` o la pestaña «Validar un XML».

Los 4 registros con errores usan el espacio de nombres de GML 3.1 (`http://www.opengis.net/gml`) en
`gml:Point` y `gml:UnitDefinition`: corresponden a la exportación `ISO19139` de ArcGIS en lugar de
`ISO19139_GML32`. Los XSD de ISO 19139:2007 exigen GML 3.2.

## Qué son estos registros

Son la salida del mismo flujo del toolbox (XML a mano → `importMetadata` → `exportMetadata` de ArcGIS →
carga en GeoNetwork): mismos textos de resumen, propósito y linaje, mismas palabras clave y categorías,
mismo contacto. Por eso sirven para ver **qué añade y qué pierde ArcGIS** respecto al XML del toolbox.

## Elementos del ICDE que el XML del toolbox no emite (los añade ArcGIS)

| Elemento | En el ICDE | En la aplicación nueva |
|----------|------------|------------------------|
| Orden de elementos conforme al XSD | sí | sí |
| `MD_Georectified/pointInPixel` | `center` | calculado del GeoTIFF: `upperLeft` (PixelIsArea) o `center` (PixelIsPoint) |
| `cellGeometry` como `MD_CellGeometryCode` | `area` | igual |
| `MD_DataIdentification/spatialRepresentationType` | `grid` | igual |
| `EX_GeographicBoundingBox/extentTypeCode` | `true` | igual |
| `MD_Band/maxValue`, `minValue`, `bitsPerValue` | 255 / 0 / 8 | del tipo de dato, o de las estadísticas guardadas en el TIFF si existen |
| `graphicOverview/MD_BrowseGraphic` | URL del adjunto en GeoNetwork | nombre del PNG generado junto al XML (opcional) |
| `environmentDescription` | «Version 6.2 (Build 9200) ; Esri ArcGIS 10.9.1» | entrada opcional «Software / entorno de procesamiento» |
| `citation/date` de revisión y `editionDate` | en el registro de 2025 | fecha de revisión como entrada opcional |
| `resourceMaintenance/dateOfNextUpdate` | en algunos | no se emite (no aplica con frecuencia `asNeeded`) |
| Lista de códigos `http://standards.iso.org/iso/19139/resources/gmxCodelists.xml#…` | sí | igual (el toolbox usa la URL antigua `www.isotc211.org/2005/resources/Codelist/`) |
| `fileIdentifier` = UUID | sí (lo asigna GeoNetwork) | opción «Usar un UUID»; por defecto el nombre del archivo |
| `gco:Date` en las fechas | en los recientes | igual (sin horas inventadas) |

## Lo que el flujo con ArcGIS pierde (y la aplicación nueva conserva)

| Elemento | Qué pasa en el ICDE | En la aplicación nueva |
|----------|---------------------|------------------------|
| Bandas | **todos** los registros tienen 1 sola `MD_Band` (Rojo): las demás se pierden por ir en un solo `dimension` | una `MD_Band` por `dimension`, todas las bandas |
| Extensión temporal (fecha del vuelo) | **ningún** registro tiene `EX_TemporalExtent` | `gml:TimeInstant` o `gml:TimePeriod` válidos |
| `status` | **ningún** registro lo conserva | se emite (`completed` por defecto) |
| `locale` (`PT_Locale`) | **ningún** registro lo conserva | no se emite (el metadato es monolingüe) |
| `compressionGenerationQuantity` | no aparece | calculado del TIFF (0 sin pérdida, 1 con JPEG) o indicado por el usuario |

## Licencia y restricciones en el ICDE

De los 6 registros de conjunto de datos:

- 4 llevan el texto de la licencia Creative Commons BY-SA: 3 en `resourceConstraints/MD_Constraints/useLimitation`
  (`23c5af29…`, `4046c581…`, `aec48d8f…`) y 1 en `metadataConstraints` (`a39429d5…`, que además no tiene
  ningún `resourceConstraints`).
- 2 solo tienen la limitación por escala, sin licencia: `f1a61808…` (2025) y `7e971438…` (contratista privado).
- Ninguno usa `MD_LegalConstraints` ni códigos de restricción (`MD_RestrictionCode`): la licencia es solo texto
  libre en `useLimitation`.

La aplicación nueva emite la limitación por escala igual que el ICDE y pone la licencia en
`MD_LegalConstraints` (texto en `useLimitation`, más `accessConstraints` y `useConstraints` con código), que es
donde ISO 19115 sitúa las restricciones legales.

## Elementos que solo aparecen en algunos registros

| Elemento | Dónde | Decisión |
|----------|-------|----------|
| `dataQualityInfo/report` (`DQ_CompletenessOmission`, `DQ_TopologicalConsistency` con `DQ_ConformanceResult`) | `7e971438…` (contratista privado para una agencia catastral) | **incluido**: informes de calidad opcionales (12 tipos de elemento de calidad, resultado cuantitativo y/o de conformidad) |
| Dos partes responsables (`individualName` del contratista + entidad) | `7e971438…` | **incluido**: «Entidad contratante o propietaria» opcional con su rol |
| `CI_Contact/onlineResource` (sitio web) | `23c5af29…` | **incluido**: «Sitio web» del contacto |
| `transferOptions/onLine` | registros de servicio | **incluido**: tamaño del archivo y enlace de descarga opcional |
| `metadataConstraints` | `7e971438…`, `a39429d5…` | no incluido: las restricciones del producto van en `resourceConstraints` |
| `DQ_Scope/levelDescription` | 2 registros, con un texto ajeno al alcance | no incluido |
| `CI_Telephone/facsimile` | 1 registro | no incluido |
| `transformationDimensionDescription` «Transformación Bilineal» | 4 registros | **incluido** como «Método de remuestreo» |

## Listas de códigos usadas en los registros

`CI_RoleCode` (originator, resourceProvider, distributor, pointOfContact) · `CI_DateTypeCode` (creation,
publication, revision) · `CI_PresentationFormCode` (imageDigital) · `MD_ScopeCode` (dataset) ·
`MD_CharacterSetCode` (utf8) · `MD_DimensionNameTypeCode` (row, column) · `MD_CellGeometryCode` (area) ·
`MD_SpatialRepresentationTypeCode` (grid) · `MD_KeywordTypeCode` (place, theme) ·
`MD_MaintenanceFrequencyCode` (asNeeded) · `MD_CoverageContentTypeCode` (image) ·
`DQ_EvaluationMethodTypeCode` (directInternal, directExternal) · `MD_TopicCategoryCode` (enumeración).

La aplicación usa las mismas listas y comprueba cada `codeListValue` contra el catálogo oficial
`gmxCodelists.xml` incluido en `metadatos_orto/esquemas/codelistas/`.

## Elementos que la aplicación añade y no están en el ICDE

- `citation/identifier` con el nombre del producto.
- `EX_GeographicDescription` con el código DIVIPOLA (`codeSpace = DIVIPOLA-DANE`).
- `spatialResolution/equivalentScale` (denominador de la escala aplicable).
- `MD_SecurityConstraints/classification` (opcional).
- `LI_Lineage/source` (sensor y fecha de captura) y `processStep` (pasos del proceso).
- `MD_Format/fileDecompressionTechnique` (compresión real del TIFF y calidad JPEG si consta).
- `RS_Identifier/version` con la versión real de la base EPSG instalada (PROJ), no una cadena fija.

## Diferencias deliberadas respecto al ICDE

- **No se emite la palabra clave «Downloadable Data»** con `thesaurusName uuidref`: es un artefacto del
  tipo de contenido de ArcGIS, no información del producto.
- **Palabras clave separadas**: un `keyword` por término, no una cadena con comas.
- **La declaración de linaje por defecto es descriptiva**: no afirma «APROBADO» ni cita especificaciones
  del IGAC; quien haya evaluado la calidad la escribe o añade informes de calidad.
- **`contact` del metadato con rol `pointOfContact`** (el ICDE usa `originator`); el rol de la organización
  en la cita del producto sí es configurable.
- **`gml:Point`** lleva `srsName="EPSG:9377"` y coordenadas Este Norte, como en el ICDE.

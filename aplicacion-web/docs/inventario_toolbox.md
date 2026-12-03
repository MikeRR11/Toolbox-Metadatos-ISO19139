# Inventario del toolbox `Generacion Metadatos.pyt` (parte de ortoimágenes)

Fuente leída: <https://github.com/MikeRR11/Toolbox-Metadatos-ISO19139> (solo lectura; no se modificó).
Funciones revisadas: comunes (líneas 27073–27460), `ORTO_*` y `Metadato_Orto` (28806–30125) y la parte MDT
(27466–28435) para confirmar que no hay elementos compartidos que se pierdan.

**MDT frente a Orto:** las funciones `MDT_*` emiten exactamente los mismos elementos que las `ORTO_*`, salvo
`cloudCoverPercentage` y `compressionGenerationQuantity` (solo Orto). Cambian únicamente los textos, las
palabras clave (`MDT_KEYWORDS`) y los indicadores de calibración/triangulación (todos `false` en MDT).

## Cómo trabaja el toolbox

1. Arma el XML a mano con `xml.etree.ElementTree` (`create_element`).
2. Lo guarda con `minidom.toprettyxml`.
3. Lo importa al ráster con `arcpy.metadata.Metadata.importMetadata`, sincroniza, borra el historial de
   geoprocesamiento y lo vuelve a exportar con `exportMetadata(..., 'ISO19139_GML32')`.

El paso 3 es el que deja el XML conforme: ArcGIS reordena, completa y **descarta** lo que no entiende.
Sin ArcGIS, el XML del paso 2 no pasa los XSD de ISO 19139.

## Entradas de la herramienta Orto (21)

| # | Parámetro | Tipo | Uso |
|---|-----------|------|-----|
| 0 | Ruta del ráster | obligatorio | GSD, filas/columnas, bandas, EPSG, esquinas |
| 1 | Ruta de salida | obligatorio | carpeta del XML |
| 2–4 | Departamento, Municipio (opc.), Centro poblado (opc.) | DIVIPOLA (`dane_dict`) | título, resumen, palabras clave de lugar, nombre |
| 5 | Fecha | obligatorio | **fecha del vuelo**; se usa como fecha de creación y extensión temporal |
| 6 | Límite del proyecto | obligatorio | área (ha) y rectángulo WGS 84 |
| 7 | Sensor | obligatorio | resumen |
| 8 | Porcentaje de nubes | opcional | `cloudCoverPercentage` |
| 9 | Usar layout existente | opcional | miniatura con `arcpy.mp` |
| 10–20 | Organización: nombre, dependencia, teléfono, dirección, ciudad, departamento, código postal, país, email, horario, instrucciones | obligatorios | los cuatro bloques `CI_ResponsibleParty` |

Calculados: GSD (`meanCellWidth × 100`), filas/columnas, número de bandas, EPSG, esquinas y centro, área en ha,
rectángulo WGS 84, nombre `Orto{GSD}_{DIVIPOLA}_{AAAAMMDD}`.

## Elementos ISO que emite y de dónde sale cada valor

Origen: **E** = entrada del usuario, **C** = calculado, **F** = fijo en el código.

### `MD_Metadata` (raíz)

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `fileIdentifier` | C | `Orto10_Metadato_{DIVIPOLA}_{fecha}` | correcto |
| `language` | F | `spa` | correcto |
| `characterSet` | F | `utf8` | correcto |
| `hierarchyLevel` / `hierarchyLevelName` | F | `dataset` | correcto |
| `dateStamp` | F | **hoy + 15 días** | ✗ va **antes** de `contact` (orden inválido); además `dateStamp` es la fecha del metadato, no una fecha futura |
| `metadataStandardName` / `Version` | F | ISO 19139 … / 2007 | correcto |
| `locale` (`PT_Locale`) | F | spa / CO / utf8 | válido, pero solo hace falta en metadatos multilingües; ArcGIS lo descarta (ningún registro del ICDE lo tiene) |
| `contact` | E | organización, rol `originator` | ✗ emitido después de `dateStamp` |
| `identificationInfo` | — | ver abajo | ✗ emitido **antes** de `spatialRepresentationInfo` y `referenceSystemInfo` |
| `spatialRepresentationInfo`, `referenceSystemInfo`, `contentInfo`, `distributionInfo`, `dataQualityInfo`, `metadataMaintenance` | — | ver abajo | — |

### `MD_DataIdentification`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `citation/title` | C | «Ortoimagen. Departamento … GSD … cm. Año …» | correcto |
| `citation/alternateTitle` | C | `Orto10_{DIVIPOLA}_{fecha}` | correcto |
| `citation/date` (creation) | E+F | fecha del vuelo con **hora aleatoria** 08–17 h | ✗ inventa una hora |
| `citation/date` (publication) | F | **hoy + 15 días** | ✗ no es una entrada |
| `citation/presentationForm` | F | `imageDigital` | ✗ emitido **antes** de `citedResponsibleParty` (orden inválido) |
| `citation/citedResponsibleParty` | E | organización, rol `originator` | — |
| `abstract` | C+F | plantilla con ubicación, área, GSD, escala, sensor y fecha | ✗ mes en inglés (`strftime('%B')`), área con formato inglés (`1,234.56`), escala mal calculada (ver «Defectos») |
| `purpose` | F | «Servir como insumo básico para … levantamientos catastrales …» | ✗ fijo |
| `status` | F | `completed` | correcto, pero ArcGIS lo descarta al reexportar (ningún registro del ICDE lo conserva) |
| `pointOfContact` | E | organización, rol `resourceProvider` | — |
| `language` | F | `spa` | ✗ fuera de posición (va después de `spatialResolution`) |
| `resourceMaintenance` | F | `asNeeded` | ✗ fuera de posición por el `language` anterior |
| `descriptiveKeywords` (place) | C | «República de Colombia, Departamento …, Municipio …» | todas en **un solo** `keyword` separadas por comas |
| `descriptiveKeywords` «Downloadable Data» | F | `thesaurusName uuidref=723f6998-…` | artefacto de ArcGIS (tipo de contenido de Esri) |
| `descriptiveKeywords` (theme) | F | «Ortoimagen, Ortofotomosaico, Ortofoto, Mosaico» | ✗ fijo; en un solo `keyword` |
| `resourceConstraints/MD_Constraints/useLimitation` | C | «Producto generado para escalas iguales o menores a escala …» | depende de la tabla de escalas |
| `resourceConstraints/MD_Constraints/useLimitation` | F | **licencia Creative Commons BY-SA 4.0** (línea 29366) | ✗ fijo; no aplica a una empresa privada |
| `spatialResolution/distance` | C | GSD en metros | correcto |
| `characterSet` | F | `utf8` | correcto |
| `extent/geographicElement/EX_GeographicBoundingBox` | C | rectángulo WGS 84 del límite | sin `extentTypeCode` |
| `extent/temporalElement` | E | fecha del vuelo | ✗ `TimeInstant` y `timePosition` en el espacio de nombres **gmd** (deben ser `gml:`) y con un `gco:DateTime` dentro de `timePosition` |
| `topicCategory` ×7 | F | incluye `intelligenceMilitary`, `transportation`, `geoscientificInformation`… | ✗ fijo y emitido **después** de `extent` (orden inválido) |
| *(no emite)* | — | `spatialRepresentationType`, `graphicOverview`, identificador del recurso, `MD_LegalConstraints` | faltan |

### `MD_Georectified`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `numberOfDimensions` | F | 2 | correcto |
| `axisDimensionProperties` ×2 | C | filas, columnas, resolución | correcto |
| `cellGeometry` | F | `gco:CharacterString` «area» | ✗ debe ser `MD_CellGeometryCode` |
| `transformationParameterAvailability` | F | `true` | ✗ fijo |
| `transformationDimensionDescription` | F | «Transformación Bilineal» | ✗ fijo y fuera de posición (va al final) |
| `checkPointAvailability` / `checkPointDescription` | F | `true` / «Pixel» | ✗ fijo; «Pixel» no describe puntos de control |
| `cornerPoints` ×4, `centerPoint` | C | esquinas de la extensión | `gml:id` se asigna con el nombre literal `'gml:id'` (ver defecto 11) |
| `pointInPixel` | — | — | ✗ **falta y es obligatorio** |

### `MD_ReferenceSystem`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `RS_Identifier/code`, `codeSpace` | C/F | código EPSG / `EPSG` | correcto; advierte si no es 9377 |
| `RS_Identifier/version` | F | `9.8.12(12.8.0)` | ✗ fija (versión de la base EPSG de un ArcGIS concreto) |

### `MD_ImageDescription`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `attributeDescription` | F | «Niveles Digitales» | correcto |
| `contentType` | F | `image` | correcto |
| `dimension` | C | **un solo** `dimension` con todas las `MD_Band` dentro | ✗ inválido: una banda por `dimension`. ArcGIS conserva solo la primera (todos los registros del ICDE tienen 1 banda) |
| `MD_Band/sequenceIdentifier`, `descriptor`, `units` | C/F | n.º de banda, nombre por posición (Rojo, Verde, Azul, Infrarrojo), unidad `bit_s` | sin `bitsPerValue` ni rango |
| `cloudCoverPercentage` | E | % de nubes | correcto |
| `compressionGenerationQuantity` | F | **85** | ✗ el elemento es el *número de ciclos de compresión con pérdida*, no la calidad JPEG |
| `triangulationIndicator`, `radiometricCalibrationDataAvailability`, `cameraCalibrationInformationAvailability` | F | `true` | ✗ fijos |
| `filmDistortionInformationAvailability`, `lensDistortionInformationAvailability` | F | `false` | ✗ fijos |

### `MD_Distribution`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `distributionFormat` | F | TIFF 1.0 | fijo |
| `distributor/…/deliveryPoint` | F | **«Carrera 30 # 48 - 51 – Sede Central»** (línea 29628) | ✗ dirección del IGAC fija aunque el resto del contacto sea del usuario |
| resto de `distributorContact` | E | organización, rol `distributor` | país fijo `CO` |
| *(no emite)* | — | `transferOptions` (tamaño, enlace) | falta |

### `DQ_DataQuality` y `metadataMaintenance`

| Elemento | Origen | Valor | Observación |
|----------|--------|-------|-------------|
| `scope/level` | F | `dataset` | correcto |
| `lineage/statement` | C+F | «El aseguramiento de la calidad se realiza al 100% … Especificación Técnica 471-2020/529-2020/197-2022 … concepto de **APROBADO**» (línea 29724) | ✗ afirma una aprobación y cita especificaciones del IGAC sin que nadie las haya evaluado |
| *(no emite)* | — | `report` (informes de calidad), `processStep`, `source` | faltan |
| `metadataMaintenance` | F | `asNeeded` | correcto |

## Defectos verificados

Los señalados en la lectura previa, todos confirmados en el código:

1. **Orden de elementos**: `dateStamp` antes de `contact`; `identificationInfo` antes de
   `spatialRepresentationInfo`/`referenceSystemInfo`; `presentationForm` antes de `citedResponsibleParty`;
   `language` antes de `resourceMaintenance`; `topicCategory` después de `extent`;
   `transformationDimensionDescription` antes de `checkPointAvailability`.
2. Falta `pointInPixel` (obligatorio) en `MD_Georectified`.
3. `cellGeometry` como texto en vez de `MD_CellGeometryCode`.
4. `TimeInstant`/`timePosition` en el espacio de nombres gmd en vez de gml.
5. Todas las `MD_Band` dentro de un solo `dimension`.
6. Mes en inglés en el resumen (`strftime('%B')` depende del locale del sistema).

Encontrados además en esta revisión:

7. **Tabla GSD → escala desplazada**: `GSD_TO_ESCALA` está en unidades de MDT (metros) y se reutiliza para
   ortoimágenes en centímetros. Con GSD 10 cm el código público produce «1:10.000», mientras que los registros
   del ICDE dicen 1:1.000 (10 cm → 1:1.000, 20 → 1:2.000, 25 → 1:5.000, 100 → 1:10.000).
8. **Área con formato inglés** (`f"{area_ha:,.2f}"` → `1,234.56`); los registros del ICDE usan coma decimal.
9. **Límite con varios polígonos**: `get_spatial_info` recorre el cursor y se queda con el **último** polígono
   (área y rectángulo), no con la suma.
10. `compressionGenerationQuantity = 85` (confunde calidad JPEG con ciclos de compresión).
11. `gml:id` se asigna con `element.set('gml:id', …)`, es decir, con el nombre literal y no con el espacio
    de nombres de GML. Al serializar queda escrito `gml:id="…"` y funciona solo porque el prefijo `gml` ya
    está declarado en el documento; es frágil, no una asignación correcta del atributo.
12. Hora de creación aleatoria y fecha de publicación = hoy + 15 días.
13. El GSD del nombre se trunca (`int(7.9)` → 7) mientras que el del texto se redondea.

## Valores fijos que la aplicación nueva convierte en entradas

Dirección del distribuidor · licencia y restricciones · propósito · palabras clave de tema · categorías
temáticas · declaración de calidad/linaje · ciclos de compresión · método de remuestreo · indicadores de
triangulación, calibración y distorsión · disponibilidad y descripción de puntos de control · fecha de
creación, publicación, revisión y del metadato · formato y versión · estado y frecuencia de mantenimiento ·
nombres de las bandas · escala aplicable.

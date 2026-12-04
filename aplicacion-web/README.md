# Metadatos ISO 19139 de ortoimagen, MDT y GDB vectorial — aplicación web local

Genera el metadato **ISO 19139 / ISO 19115** y su PDF para tres productos —ortoimagen, modelo digital de
terreno (MDT) y base de datos vectorial (GDB o GeoPackage)— sin ArcGIS ni `arcpy`, y lo valida contra los
esquemas XSD oficiales. La interfaz es web, pero todo corre en su equipo: el servidor solo escucha en
`127.0.0.1` y lee la ortoimagen y el polígono límite por su ruta local. Nada se sube a internet.

Parte del toolbox de ArcGIS Pro [Toolbox-Metadatos-ISO19139](https://github.com/MikeRR11/Toolbox-Metadatos-ISO19139)
(que no se modifica) y usa como referencia de «metadato completo» los registros de ortoimágenes del
[catálogo de la ICDE](https://metadatos.icde.gov.co/geonetwork).

## Requisitos

- Windows 10 u 11.
- Python 3.10 o superior (probado con 3.14). Durante la instalación de Python marque «Add python.exe to PATH».
- Conexión a internet **solo la primera vez**, para instalar las dependencias. Después funciona sin conexión.

## Instalación y arranque

Doble clic en **`iniciar.bat`**, o desde una terminal en la carpeta del proyecto:

```powershell
.\iniciar.bat
```

La primera vez crea el entorno (`.venv`) e instala las dependencias; luego arranca el servidor y abre
<http://127.0.0.1:8765/> en el navegador. Para detenerlo, cierre la ventana o pulse `Ctrl+C`.

Instalación manual equivalente:

```powershell
py -3 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python -m metadatos_orto
```

Opciones: `--puerto 9000` para cambiar el puerto, `--sin-navegador` para no abrir el navegador.

## Uso

El formulario es un asistente de 8 pasos. La columna izquierda muestra cada paso con su estado (completo,
datos obligatorios por completar u opcional) y una barra de progreso; puede saltar a cualquier paso sin perder
lo escrito, o avanzar con **Anterior** y **Siguiente**. El paso 8, **Revisar y generar**, resume los datos
principales, lista lo obligatorio que falta con un enlace al paso correspondiente y genera el metadato. Si el
servidor rechaza algún campo, el asistente abre el paso que lo contiene y lo marca en rojo.

1. **Archivos.** Indique la ortoimagen (GeoTIFF), el polígono límite del proyecto (shp, gpkg, geojson, kml o
   una capa de una `.gdb`) y la carpeta de salida. Puede pegar la ruta o usar **Examinar…**, que abre el selector del Explorador
   de Windows (para elegir una `.gdb` como límite, entre en ella y abra cualquier archivo). **Analizar archivos** muestra lo calculado: GSD, dimensiones, bandas, sistema de
   referencia, esquinas, compresión, vistas reducidas, área en hectáreas y rectángulo en WGS 84.
2. **Producto.** La ubicación se puede tomar del polígono límite (**Ubicar desde el límite**) con la copia local de la
   división político-administrativa del [WFS del IGAC](https://mapas2.igac.gov.co/server4/services/limites/divisionpoliticoadministrativa/MapServer/WFSServer?request=GetCapabilities&service=WFS);
   la copia se descarga al arrancar si falta o tiene más de 30 días (única conexión que hace la aplicación; no envía
   datos). Las categorías temáticas vienen marcadas como en los registros ICDE de cada producto. Departamento, municipio y centro poblado (DIVIPOLA), fecha del vuelo, sensor y porcentaje de
   nubes. **Proponer nombre, título y textos** redacta el nombre `Orto{GSD}_{DIVIPOLA}_{AAAAMMDD}`, el título,
   el resumen y la declaración de linaje; puede editarlos. Si los deja vacíos se redactan al generar.
3. **Organización.** Datos de contacto de la empresa; opcionalmente la entidad contratante o propietaria y un
   distribuidor distinto.
4. **Licencia y restricciones.** Texto de la licencia (hay plantillas), restricciones de acceso y de uso,
   clasificación de seguridad y limitación por escala.
5. **Procesamiento.** Remuestreo, ciclos de compresión, triangulación, calibración, puntos de control,
   software.
6. **Calidad y linaje.** Declaración, pasos del proceso e informes de calidad (exactitud posicional,
   totalidad, consistencia…) con resultado cuantitativo o de conformidad.
7. **Fechas, distribución e identificador.** Fechas de creación, publicación, revisión y del metadato;
   formato; enlace de descarga; UUID como identificador; miniatura; metadato en PDF.

**Generar y validar metadato** escribe `Orto{GSD}_Metadato_{DIVIPOLA}_{fecha}.xml` en la carpeta de salida y
muestra el resultado de la validación, las advertencias y el XML.

La carpeta de salida se crea si no existe (escriba la ruta completa). Lo escrito en el formulario se conserva
en el navegador aunque recargue la página; **Limpiar formulario** lo borra. El insumo, las fechas, el sensor y los
textos se guardan por producto: al cambiar entre ortoimagen, MDT y GDB no se arrastran de uno a otro.

**Guardar perfil de la organización** guarda todo lo que no cambia de un producto a otro (contactos,
licencia, propósito, palabras clave, categorías, procesamiento, sensor) en
`%USERPROFILE%\.metadatos-orto\perfil.json`; se carga solo al abrir la aplicación. Los datos del producto
(rutas, ubicación, fechas, título, resumen) no se guardan.

### Los tres productos

Arriba del formulario se elige el producto; el formulario muestra solo los campos que le corresponden y
cambia los valores por defecto (propósito, palabras clave, categoría ISO, formato).

| Producto | Insumo | Nombre del archivo | Campos propios |
|---|---|---|---|
| Ortoimagen | GeoTIFF | `Orto{GSD cm}_Metadato_{DIVIPOLA}_{fecha}` | % de nubes, nombres de bandas |
| MDT | GeoTIFF de elevación | `MDT{malla m}_Metadato_{DIVIPOLA}_{fecha}` (0,5 m → `MDT0p5`) | generado con puntos LIDAR o con imágenes; cálculo de elevación mínima y máxima |
| GDB vectorial | `.gdb` o `.gpkg` | `Carto{escala}_Metadato_{DIVIPOLA}_{fecha}` | imágenes fuente, modo de captura, año de captura, compilación toponímica, curvas de nivel, limitación de uso |

En la GDB la escala se toma del nombre (`Carto2000_…`); si el nombre no la trae, hay que indicarla. Los
nombres geográficos de la capa `NGeogr` pasan a palabras clave de lugar. Su miniatura es un dibujo de las
capas con colores por tema (no usa la simbología `.stylx` de ArcGIS) y su PDF sigue el diseño del PDF de GDB
(con «Data Quality» en lugar de las secciones de ráster). Leer una GDB con muchas capas tarda unos segundos.

### Ubicación de tipo proyecto

Cuando el producto no cubre un municipio o un centro poblado sino un sitio puntual (un portal de túnel, un
tramo de vía, una mina), en «Tipo de ubicación» se elige **Proyecto** y se escribe el sitio o nombre del
proyecto y su tipo (por defecto «Proyecto de ingeniería»). Departamento y municipio se mantienen como
contexto. Vale para los tres productos y cambia lo siguiente:

- **Textos propuestos.** Título, resumen, propósito, linaje y palabras clave de lugar se redactan para el
  proyecto, sin escribirlos a mano. Ejemplo de título: «Ortoimagen. Proyecto de ingeniería. Portal de salida
  del túnel Guatiquía, Chingaza. Departamento de Cundinamarca. Municipio de Fómeque. GSD 2,81 cm. Año 2026».
  El sitio se escribe como debe leerse después de «proyecto de ingeniería en …», con su artículo («el portal
  de salida del túnel…»); un nombre propio se escribe sin artículo («Hidroituango»).
- **Nombre del producto.** Se conserva el nombre del archivo de entrada en lugar del nombre por código
  DIVIPOLA: `OFM_Chingaza_PTL_TIFF.tif` da `OFM_Metadato_Chingaza_PTL_TIFF.xml` y `.pdf`. Se puede cambiar en
  «Nombre del producto». En la GDB, si el nombre no trae la escala, hay que indicarla.
- **Sistema de referencia local.** Si el producto está en un sistema propio del proyecto, sin código EPSG,
  no se trata como defecto: se describe por sus parámetros en el resumen y el linaje («proyección Transversa
  de Mercator sobre SIRGAS 2000 (latitud de origen …, meridiano central …, factor de escala …, falso este …,
  falso norte …)») y en el PDF figura como sistema «Custom» con su WKT. No se le asigna un código EPSG
  «parecido»: solo se acepta uno si los parámetros de la proyección coinciden exactamente.
- **Área.** Se da en el sistema del proyecto (la que mide quien trabaja en él), no reproyectada a
  Origen-Nacional. La tarjeta de análisis muestra las dos.

Con ubicación municipal nada cambia respecto a lo descrito arriba.

### Miniatura

Es opcional. Si el TIFF tiene vistas reducidas (overviews) se usan y es inmediata. Si no las tiene y la
imagen supera 150 megapíxeles, la aplicación avisa de que debe leer toda la imagen y pide confirmación antes
de hacerlo (también puede generar el metadato sin miniatura).

### Metadato en PDF

Es opcional (casilla **Generar también el metadato en PDF**, en el paso 7). Se escribe junto al XML con el
mismo nombre y extensión `.pdf`, y el resultado ofrece el botón **Ver PDF**. El documento conserva el diseño
de los metadatos PDF que se generan con ArcGIS Pro para ortoimágenes, GDB y MDT (página A4, mismas secciones,
rótulos y orden), pero se arma con ReportLab a partir del XML ISO 19139 y de la cabecera del ráster, sin
ArcGIS. Incluye la miniatura cuando existe. Diferencias con el PDF de ArcGIS: no aparecen los parámetros
internos de la geodatabase (XOrigin, XYScale, tolerancias…) ni «Source Type», porque solo existen en el
formato de metadatos de ArcGIS; y cada sección de contacto muestra el contacto que le corresponde en el XML.

Si ya tenía instalada la aplicación, vuelva a ejecutar `.\iniciar.bat` para instalar `reportlab`.

### Flujo completo: generar, modificar y volver a sacar el PDF

1. **Generar** el metadato (con o sin PDF) desde el formulario.
2. **Modificar**: el metadato generado se abre en la vista **Documento (como el PDF)**: las mismas secciones,
   rótulos y orden del PDF, en una hoja A4, con cada valor editable en su sitio (textos, fechas, listas de
   códigos como estado o rol, Sí/No). Los valores cambiados se resaltan y un contador indica cuántos faltan por
   guardar; «Ir a» salta a una sección. Lo que el PDF calcula del ráster o del sistema de referencia aparece como
   «solo lectura», y lo que el XML no trae, como «no está en el XML». Para agregar o quitar elementos está la
   vista **XML** (el texto completo); las dos vistas muestran el mismo metadato. **Validar** lo comprueba sin
   guardar, **Guardar cambios** sobrescribe el archivo (solo si está bien formado) y **Descartar cambios** vuelve
   a lo guardado. Editar en el documento solo cambia el texto de los nodos tocados: el resto del XML queda igual.
3. **Generar solo el PDF** a partir del XML tal como está guardado, sin regenerar el metadato.

Lo mismo sirve para un metadato hecho otro día o editado en otro programa: la pestaña **Abrir un XML** lo
carga en el mismo editor. Ahí la ortoimagen es opcional; si se indica, el PDF incluye las propiedades del
ráster y la extensión en su sistema de coordenadas.

### Validar un XML existente

La pestaña **Abrir un XML** comprueba cualquier archivo ISO 19139, por ejemplo los descargados del ICDE.
Desde la terminal:

```powershell
.venv\Scripts\python scripts\validar.py "referencia\*.xml"
```

La validación tiene tres capas:

| Capa | Qué comprueba |
|------|---------------|
| XSD | Esquemas oficiales de ISO 19139 (gmd, gco, gmx, gsr, gss, gts) y GML 3.2.1, incluidos en `metadatos_orto/esquemas/` |
| Listas de códigos | Cada `codeListValue` contra el catálogo oficial `gmxCodelists.xml` (el XSD no lo revisa) |
| ISO 19115 | Reglas condicionales de la norma que el XSD no expresa: categoría temática y extensión geográfica obligatorias en conjuntos de datos, `checkPointDescription`, `otherConstraints`, linaje, unidades de banda, etc. |

No se validan metadatos de servicio (`srv:SV_ServiceIdentification`, ISO 19119): la aplicación es solo para
conjuntos de datos.

## Probar con datos de ejemplo

```powershell
.venv\Scripts\python scripts\crear_ejemplo.py
```

Crea en `ejemplo/` un GeoTIFF sintético de 400 × 300 px en EPSG:9377 y un polígono límite, para recorrer la
interfaz sin una ortoimagen real.

## Pruebas automáticas

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python -m pytest
```

Las pruebas generan un GeoTIFF sintético en EPSG:9377 y un polígono, y comprueban que el XML pasa los XSD,
que cada defecto del toolbox queda corregido, que el validador detecta errores reales (orden, espacio de
nombres, tipos, códigos, reglas ISO) y que la API responde como la usa la interfaz.

## Qué cambia respecto al toolbox de ArcGIS

- El XML es válido por sí mismo: orden de elementos, espacios de nombres (`gml:TimeInstant`), `pointInPixel`,
  `MD_CellGeometryCode`, una `MD_Band` por `dimension` con rango y bits.
- Fechas y números en español sin depender del sistema («25 de febrero de 2025», «1.234,56 hectáreas»).
- Lo que estaba fijo en el código ahora es una entrada: dirección del distribuidor, licencia, propósito,
  declaración de calidad, palabras clave, categorías, compresión, calibración, triangulación, fechas.
- La declaración de linaje por defecto describe el producto y **no afirma aprobaciones**.
- La escala aplicable sigue la relación de los registros del ICDE (GSD 10 cm → 1:1.000) y es editable.
- El límite puede tener varios polígonos (se usa la unión).

El detalle está en [docs/inventario_toolbox.md](docs/inventario_toolbox.md) y
[docs/comparacion_icde.md](docs/comparacion_icde.md).

## Límites conocidos

- El rango de cada banda (`minValue`/`maxValue`) sale del tipo de dato (0–255 en 8 bits) o de las estadísticas
  guardadas en el TIFF si existen; no se calcula leyendo los píxeles.
- El área se mide en MAGNA-SIRGAS / Origen-Nacional (EPSG:9377); si el límite está en otro sistema se
  reproyecta y se avisa. En una ubicación de tipo proyecto se da en el sistema del proyecto.
- Si el ráster no está en EPSG:9377 se avisa (salvo en una ubicación de tipo proyecto), pero el metadato se
  genera con el sistema que tenga.
- En una ubicación de tipo proyecto la escala propuesta sale del GSD como en el resto (2,81 cm → 1:1.000); si
  el proyecto se entrega a otra escala, se escribe en «Escala».
- No escribe el metadato dentro del ráster (eso lo hacía ArcGIS).
- Validar contra XSD y reglas ISO no garantiza que un catálogo concreto acepte el registro: no se ha probado
  la carga en GeoNetwork ni en el ICDE.

## Estructura del proyecto

```
iniciar.bat               arranque en Windows
metadatos_orto/
  servidor.py             API local (FastAPI, solo 127.0.0.1)
  generador.py            orquesta: leer, redactar, construir, guardar, validar
  constructor.py          XML ISO 19139 con lxml
  validador.py            XSD + listas de códigos + reglas ISO 19115
  raster.py  limite.py    lectura de cabeceras (rasterio, pyogrio, pyproj, shapely)
  miniatura.py            PNG a partir de las vistas reducidas
  pdf.py                  Metadato en PDF (ReportLab) de ortoimagen y MDT
  pdf_gdb.py              Metadato en PDF de la base vectorial
  productos/mdt.py        Metadato del MDT
  productos/gdb.py        Metadato de la GDB vectorial (lectura con pyogrio)
  textos.py  divipola.py  redacción en español y DIVIPOLA
  modelos.py  perfil.py   entradas del formulario y perfil de la organización
  datos/divipola.json     33 departamentos, 1 123 municipios, 7 834 centros poblados
  esquemas/               XSD oficiales y gmxCodelists.xml (uso sin conexión)
  web/                    interfaz (HTML, CSS y JavaScript sin dependencias)
scripts/                  extraer_dane, descargar_referencias, descargar_esquemas, validar, crear_ejemplo
referencia/               8 registros ISO 19139 descargados del ICDE
docs/                     inventario del toolbox y comparación con el ICDE
tests/                    pruebas automáticas
```

`scripts/extraer_dane.py` regenera `divipola.json` a partir de `dane_dict` del toolbox (lo lee con `ast`, sin
ejecutarlo); `scripts/descargar_esquemas.py` y `scripts/descargar_referencias.py` vuelven a bajar los XSD y
los registros del ICDE.

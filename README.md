# Generación de PDF de Metadatos — PDF_Orto.py

Resumen
-------
PDF_Orto.py automatiza la generación de metadatos para ortoimágenes (raster) y produce:
- Metadato en formato XML (ISO 19139 / ESRI).
- Miniatura (thumbnail) en PNG.
- Documento PDF profesional con el metadato formateado.

El script está diseñado para integrarse con ArcGIS (ArcPy / ArcGIS Pro) y usa ReportLab para la exportación a PDF.


Requisitos
---------
- Python 3.x (entorno de ArcGIS Pro).
- ArcGIS Pro con soporte ArcPy.
- Paquete reportlab (instalable mediante pip dentro del entorno de ArcGIS Pro si es necesario).
- Permisos para leer/escribir en las rutas de entrada/salida.

Instalación rápida
------------------
1. Abrir Python de ArcGIS Pro (Python Command Prompt o administración del entorno).
2. Instalar reportlab:
   pip install reportlab
3. Colocar PDF_Orto.py en el proyecto de ArcGIS o en la carpeta de herramientas.

Descripción de funciones principales
------------------------------------
- generate_metadata(): Punto de entrada que obtiene parámetros desde ArcGIS (raster, carpeta salida, flag layout) y orquesta todo el flujo.
- generar_thumbnail(input_layer, output_folder, usar_layout_existente): Crea un thumbnail PNG con ArcGIS Pro, puede usar un layout existente o crear uno temporal.
- importar_y_exportar_metadatos(ruta_raster, ruta_xml_salida, ruta_thumbnail): Sincroniza metadatos del ráster, establece thumbnail y exporta XML en formato ISO19139_GML32.
- convert_esri_metadata_to_pdf(xml_path, xml_path2, output_pdf_path, thumbnail_path): Parsea XML (ISO y Esri), extrae información y genera un PDF con diseño profesional usando ReportLab.
- Utilidades: parse_filename, format_proper_name, get_spatial_info, validate_inputs, normalizar, setup_namespaces.

Uso (modo toolbox / línea de comandos)
-------------------------------------
Desde ArcGIS Tool (o ejecutable dentro de ArcGIS Pro):
- Parámetros esperados:
  0. raster_path  — Ruta del ráster de entrada (Raster Layer)
  1. output_folder — Carpeta destino para XML, PNG y PDF
  2. usar_layout_existente — "true" / "false" (usar primer layout del proyecto si existe)

Ejemplo (desde ArcGIS Pro script tool):
- raster_path: C:\Datos\Orto\Orto10_66045000_20200621.tif
- output_folder: C:\Salida\Metadatos
- usar_layout_existente: true

Salida
------
- {raster_name}.xml  → metadatos exportados (ISO19139_GML32)
- {raster_name}_thumbnail.png → miniatura generada
- {raster_name}.pdf → documento PDF final con metadatos

Consejos de configuración y personalización
-------------------------------------------
- Ajustar ORGANIZATION_INFO y KEYWORDS dentro de PDF_Orto.py para alinear con la organización.
- GSD → escalas definidas en GSD_TO_ESCALA pueden ampliarse.
- Para tamaños o estilos diferentes del PDF, modificar estilos ReportLab en convert_esri_metadata_to_pdf.

Comprobación y resolución de problemas
--------------------------------------
- Verificar que ArcGIS Pro esté abierto y el proyecto actual contenga los elementos necesarios cuando se usa "CURRENT".
- Si reportlab no está presente, instalarlo en el entorno de ArcGIS Pro.
- Revisar mensajes y advertencias en la consola de ArcGIS (arcpy.AddMessage / AddWarning / AddError).
- Validar rutas y permisos (lectura/escritura) en carpeta de salida.

Buenas prácticas
---------------
- Ejecutar pruebas con datasets pequeños antes de procesar lotes grandes.
- Mantener copias de seguridad del XML y thumbnails si se requiere auditoría.
- Registrar (log) ejecuciones periódicas para trazabilidad.

Elaboró / Modificó
---------------------
- Michael Andres Rojas Rivera

Contraseña
---------------------
- PDF_ORTO_DGIG2026

Registro de cambios (summary)
-----------------------------
- v1.0 — Documento README inicial que describe uso, dependencias y flujo del script PDF_Orto.py.


# -*- coding: utf-8 -*-
# -----------------------------------------------------------------------------
# Script: PDF_Orto.py
# Elaboró / Modificó: MICHAEL ANDRES ROJAS RIVERA
# -----------------------------------------------------------------------------
'''
Descripción:
Este script automatiza la generación del PDF metadatos para ortoimágenes utilizando
la librería ArcPy y estándares internacionales de metadatos geográficos (ISO 19115).
Incluye configuraciones específicas de la organización y palabras clave
relacionadas con temas geoespaciales, exportación en formato XML, creación de thumbnail
y la generación de PDF del metadato.

# Uso:
- Asegúrese de tener ArcGIS instalado y configurado correctamente.
- Ejecute el script en un entorno compatible con Python y ArcPy, con la libreria 
- reportlab para la generacion de PDF.
#
# Dependencias:
- Python 3.x
- ArcPy
- Generación de PDF usa la libreria reportlab

# Notas:
- Este script utiliza namespaces definidos por ISO 19115 para la manipulación
  de metadatos en formato XML.
- Personalice las constantes de la organización y palabras clave según sea necesario.

# Fecha creación: 07/12/2025
# Última Modificación: 07/12/2025
# -----------------------------------------------------------------------------
'''
#Importacion de librerias 
import arcpy
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import os
import platform
from arcpy import metadata as md
import traceback
from typing import List, Dict, Set
import unicodedata

#pdf
import xml.etree.ElementTree as ET
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.platypus.flowables import HRFlowable
import shutil
from datetime import datetime


# =============================================
# CONSTANTES Y CONFIGURACIONES
# =============================================

# Definición global de namespaces
NSMAP = {
    None: 'http://www.isotc211.org/2005/gmd',
    'gco': 'http://www.isotc211.org/2005/gco',
    'gts': 'http://www.isotc211.org/2005/gts',
    'srv': 'http://www.isotc211.org/2005/srv',
    'gml': 'http://www.opengis.net/gml/3.2',
    'gmx': 'http://www.isotc211.org/2005/gmx',
    'xlink': 'http://www.w3.org/1999/xlink',
    'xsi': 'http://www.w3.org/2001/XMLSchema-instance'
}


# Constantes de la organización (Se usa para Organizacion, Citation y Metadata contacts)
ORGANIZATION_INFO = {
    'name': 'Instituto Geográfico Agustín Codazzi',
    'position': 'Subdirección Cartográfica y Geodésica',
    'phone': '+57 (601) 6531888',
    'address': 'Carrera 30 # 48 - 51 – Sede Central',
    'addressType':'Physycal',
    'city': 'Bogotá D.C.',
    'state': 'Cundinamarca',
    'postal': '111321',
    'country': 'CO',
    'email': 'contactenos@igac.gov.co',
    'hours': 'Lunes a viernes de 9:00 a.m. a 4:00 p.m',
    'instructions': 'Abierto al público de lunes a viernes de 9:00 a.m. a 4:00 p.m.'
}

# Keywords predefinidas (modificadas para ser dinámicas)
KEYWORDS = {
    'temas': ['Ortoimagen', 'Ortofotomosaico', 'Ortofoto', 'Mosaico'],
    'categorias': [
        'geoscientificInformation',
        'environment',
        'transportation',
        'imageryBaseMapsEarthCover',
        'intelligenceMilitary',
        'location',
        'planningCadastre'
    ]
}

def setup_namespaces():
    """Registra los namespaces globalmente para ET"""
    for prefix, uri in NSMAP.items():
        if prefix:
            ET.register_namespace(prefix, uri)
        else:
            ET.register_namespace('', uri)

def create_element(parent, tag, text=None, attributes=None):
    """Crea un elemento XML con namespace"""
    try:
        if ':' in tag:
            namespace, tag_name = tag.split(':')
            ns_uri = NSMAP[namespace] if namespace else NSMAP[None]
            element = ET.SubElement(parent, f'{{{ns_uri}}}{tag_name}')
        else:
            ns_uri = NSMAP[None]
            element = ET.SubElement(parent, f'{{{ns_uri}}}{tag}')
        
        if text is not None:
            element.text = str(text)
        if attributes:
            for key, value in attributes.items():
                element.set(key, value)
        
        return element
    except Exception as e:
        arcpy.AddWarning(f"Error creating XML element {tag}: {str(e)}")
        raise

def validate_inputs(raster_path, boundary_fc, output_folder):
    """Valida los parámetros de entrada"""
    errors = []
    
    if not raster_path.lower().endswith('.tif'):
        errors.append("El archivo de entrada debe ser un TIF")
    
    if not arcpy.Exists(raster_path):
        errors.append(f"El raster {raster_path} no existe")
    
    if not arcpy.Exists(boundary_fc):
        errors.append(f"La capa de límites {boundary_fc} no existe")
    
    if not os.path.exists(output_folder):
        errors.append(f"La carpeta de salida {output_folder} no existe")
    
    if errors:
        for error in errors:
            arcpy.AddError(error)
            arcpy.AddWarning(error)
        return False
    
    return True

def format_proper_name(text):
    """
    Formatea correctamente nombres propios:
    - Si el nombre está en dane_dict_departamentos, aplica formato de departamento (artículo en minúscula).
    - Si no, aplica formato de nombre estándar (como centros poblados o municipios).
    
    Nota: Usa la variable global dane_dict
    """
    
    # Lista de palabras a mantener en minúsculas (excepto si son la primera palabra)
    lowercase_words = ['de', 'del', 'la', 'las', 'los', 'y', 'e', 'o', 'u']
    
    # Usar la variable global dane_dict
    global dane_dict
    
    # Crear set de nombres de departamentos (solo elementos que tengan la clave "Departamento")
    nombres_departamentos = set()
    if 'dane_dict' in globals():
        nombres_departamentos = {
            v["Departamento"].strip().upper() 
            for v in dane_dict.values() 
            if "Departamento" in v
        }
    
    # Limpiar y convertir a mayúsculas para comparación
    clean_text = text.strip().upper()
    
    if clean_text in nombres_departamentos:
        # Es un nombre de departamento con DE/DEL → aplicar lógica especial
        words = clean_text.lower().split()
        formatted = [
            word if word in lowercase_words else word.capitalize()
            for word in words
        ]
        return ' '.join(formatted)
    else:
        # Es un nombre común (municipio, centro poblado, etc.) → aplicar lógica estándar
        result = text.title().strip()
        words = result.split()
        for i in range(1, len(words)):
            if words[i].lower() in lowercase_words:
                words[i] = words[i].lower()
        return ' '.join(words)

def parse_filename(filename, dane_dict):
    """Extrae GSD, códigos y nombres desde el nombre del archivo usando dane_dict
        determina tipo de producto y centro poblado si e cabecera o no
    """
    try:
        # Ejemplo: Orto10_66045000_20200621.tif
        filename = filename.replace('.tif', '')  # quitar extensión si está
        parts = filename.split('_')
        
        if len(parts) < 3:
            raise ValueError("Formato de nombre de archivo incorrecto")
        
        gsd = parts[0].replace('Orto', '')  # 10
        code = parts[1]  # 66045000
        date_str = parts[2]  # 20200621

        # Desglosar el código
        dept_code = code[:2]       # Ej: 66
        mpio_code = code[:5]       # Ej: 66045
        cpob_code = code           # Ej: 66045000

        # Buscar nombres en dane_dict
        departamento = dane_dict.get(dept_code, {}).get("Departamento", "Desconocido")
        municipio = dane_dict.get(mpio_code, {}).get("Municipio", "Desconocido")
        centro_poblado = dane_dict.get(cpob_code, {}).get("Centro Poblado", "Desconocido")

        # Normalizar nombres
        departamento = format_proper_name(departamento.title())
        municipio = format_proper_name(municipio.title())
        centro_poblado = format_proper_name(centro_poblado.title())

        # Determinar el tipo de centro poblado
        if cpob_code.endswith("000"):
            tipo_centro = "Cabecera Municipal"
        else:
            if  centro_poblado == "Desconocido":
                tipo_centro = "Desconocido"
            else:
                tipo_centro = "Centro Poblado"

        return {
            'gsd': gsd,
            'departamento': departamento,
            'municipio': municipio,
            'centro_poblado': centro_poblado,
            'tipo_centro': tipo_centro,
            'fecha': datetime.strptime(date_str, '%Y%m%d')
        }

    except Exception as e:
        arcpy.AddWarning(f"Error parsing filename {filename}: {str(e)}")
        raise

def get_spatial_info(boundary_fc, raster_path):
    """Obtiene información espacial de la capa de límites"""
    try:
        # Definir SR WGS84
        sr_wgs84 = arcpy.SpatialReference(4326)  # WGS84
        sr_9377 = arcpy.SpatialReference(9377)  # Origen Nacional
        with arcpy.da.SearchCursor(boundary_fc, ["SHAPE@AREA", "SHAPE@"]) as cursor:
            for row in cursor:
                area_ha = row[0] / 10000.0  # Convertir de m² a hectáreas
                #obtener el extent del primer feature en coordenadas geográficas
                # Reproyectar a WGS84
                geom_wgs84 = row[1].projectAs(sr_wgs84)
                extent = geom_wgs84.extent
        extent2 = arcpy.Describe(raster_path).extent
        extent2 = extent2.projectAs(sr_9377)  # Reproyectar a Origen Nacional 
        return area_ha, extent, extent2
    except Exception as e:
        arcpy.AddWarning(f"Error obteniendo información espacial: {str(e)}")
        raise

GSD_TO_ESCALA = {
    10: "1:1.000",
    20: "1:2.000",
    #50: "1:5.000",
    100: "1:10.000",
    250: "1:25.000",
    500: "1:50.000",
    1000: "1:100.000"
}

def get_escala_por_gsd(gsd_cm, usar_escala_manual):
    # Si el parámetro está diligenciado, lo usamos directamente
    if usar_escala_manual:
        return usar_escala_manual
    
    # Si está vacío, calculamos según el GSD
    gsd_cm = float(gsd_cm)
    for umbral in sorted(GSD_TO_ESCALA):
        if gsd_cm <= umbral:
            return GSD_TO_ESCALA[umbral]
    
    return "desconocida"  # Si no entra en ningún umbral

def normalizar(texto):
    """Normaliza texto eliminando tildes, espacios extras y pasando a minúsculas."""
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return texto.strip().lower()


def importar_y_exportar_metadatos(ruta_raster, ruta_xml_salida, ruta_thumbnail):
    """
    Importa metadatos en formato estándar (ISO19139, FGDC, etc.) a un ráster y luego los exporta nuevamente.

    Parámetros:
        ruta_raster (str): Ruta del ráster al que se le asignarán los metadatos.
        ruta_xml_entrada (str): Ruta al archivo XML de entrada (formato estándar).
        ruta_xml_salida (str): Ruta al archivo XML donde se exportarán los metadatos.
        formato_entrada (str): Formato del XML de entrada. Ej: 'ISO19139', 'FGDC_CSDGM'
    """
    try:
        # Obtener objeto de metadatos del ráster
        md_raster = md.Metadata(ruta_raster)

        if md_raster.isReadOnly:
            arcpy.AddWarning("❌ El objeto de metadatos es de solo lectura. No se puede modificar.")
            return

        #Importar Metadato
        md_raster.synchronize('ACCESSED')

        #Borrar el historial de geoprocesamiento del metadato
        md_raster.deleteContent('GPHISTORY')
        #arcpy.AddMessage("✅ Historial de geoprocesamiento eliminado.")

        # Asignar thumbnail
        md_raster.thumbnailUri = ruta_thumbnail
        arcpy.AddMessage("✅ Thumbnail cargado exitosamente.")


        # Guardar todos los cambios
        md_raster.save()
        #arcpy.AddMessage("✅ Metadatos exportados correctamente.")

        #Exportar el metadato
        md_raster.exportMetadata(ruta_xml_salida, 'ISO19139_GML32')
        arcpy.AddMessage("✅ Metadatos exportados correctamente.")


    except Exception as e:
        arcpy.AddError(f"Error en el proceso: {e}")

def generar_thumbnail(input_layer_path, output_folder, usar_layout_existente="false"):
    """
    Genera un thumbnail (PNG) de una capa de entrada (shapefile o raster) en ArcGIS Pro.
    Puede crear un mapa temporal o usar el primer layout existente del proyecto.

    Parámetros:
    0 - Capa de entrada (feature class o raster dataset)
    1 - Carpeta de salida del PNG
    2 - Usar layout existente ("true" o "false"). Si es "true", usa el primer layout del proyecto
    """
    try:
        if not arcpy.Exists(input_layer_path):
            arcpy.AddError(f"La capa de entrada no existe: {input_layer_path}")
            raise arcpy.ExecuteError

        if not os.path.exists(output_folder):
            arcpy.AddError(f"La carpeta de salida no existe: {output_folder}")
            raise arcpy.ExecuteError

        nombre_base = os.path.splitext(os.path.basename(input_layer_path))[0]
        output_png_path = os.path.join(output_folder, f"{nombre_base}_thumbnail.png")

        aprx = arcpy.mp.ArcGISProject("CURRENT")
        
        # Si usar_layout_existente es "true", usar el primer layout del proyecto
        if usar_layout_existente.lower() == "true":
            layouts = aprx.listLayouts()
            if not layouts:
                arcpy.AddError("No se encontraron layouts en el proyecto actual")
                raise arcpy.ExecuteError
            
            layout = layouts[0]  # Tomar el primer layout
            arcpy.AddMessage(f"Usando layout existente: {layout.name}")
            
            # Exportar directamente el layout existente
            layout.exportToPNG(output_png_path, 200)
            
            # Crear copia
            copia = os.path.join(output_folder, f"{nombre_base}_thumbnailPDF.png")
            shutil.copy(output_png_path, copia)
            
            return output_png_path, copia
        
        # Comportamiento original: crear mapa y layout temporal
        else:
            temp_map_name = f"Mapa_Temporal_{nombre_base}"
            new_map = aprx.createMap(temp_map_name)

            # Eliminar basemaps si existen
            basemap_layers = [lyr for lyr in new_map.listLayers() if lyr.isBasemapLayer]
            for basemap_layer in basemap_layers:
                new_map.removeLayer(basemap_layer)

            # Agregar capa al mapa
            layer = new_map.addDataFromPath(input_layer_path)

            layout_name = f"ThumbnailLayout_{nombre_base}"
            layout = aprx.createLayout(10, 6, 'INCH', layout_name)

            mf = layout.createMapFrame(arcpy.Point(-0.1, -0.1), new_map, 'Punto')
            mf.elementWidth = 10.2
            mf.elementHeight = 6.2

            # Ajustar extensión a la capa
            try:
                mf.camera.setExtent(mf.getLayerExtent(layer))
                mf.camera.scale *= 1.1
            except Exception as e:
                arcpy.AddWarning(f"No se pudo ajustar la extensión: {str(e)}")

            layout.exportToPNG(output_png_path, 200)

            copia = os.path.join(output_folder, f"{nombre_base}_thumbnailPDF.png")
            shutil.copy(output_png_path, copia)

            aprx.deleteItem(layout)
            aprx.deleteItem(new_map)
            aprx.save()

            return output_png_path, copia

    except Exception as e:
        arcpy.AddError(f"Error al generar thumbnail: {str(e)}")
        raise

#----------------------------------------------
#FUNCION PARA CREACION DEL PDF
#----------------------------------------------

namespaces = {
    'gmd': 'http://www.isotc211.org/2005/gmd',
    'gco': 'http://www.isotc211.org/2005/gco',
    'gml': 'http://www.opengis.net/gml'
}

#Funciones para el xml en ISO 19139
def get_element_text(root, xpath, default="", ns=None):
    """Obtiene el texto de un elemento usando XPath con namespaces"""
    try:
        element = root.find(xpath, ns)
        if element is not None and element.text:
            return element.text.strip()
        return default
    except Exception:
        return default

def get_all_element_texts(root, xpath, ns=None):
    """Obtiene todos los textos de elementos que coinciden con el XPath con namespaces"""
    texts = []
    try:
        elements = root.findall(xpath, ns)
        for element in elements:
            if element is not None and element.text:
                texts.append(element.text.strip())
    except Exception:
        pass
    return texts

#Funciones para metadaro Esri
def get_element_text_esri(root, xpath, default=""):
    """Obtiene el texto de un elemento usando XPath sin namespaces"""
    try:
        element = root.find(xpath)
        if element is not None and element.text:
            return element.text.strip()
        return default
    except Exception as e:
        print(f"Error en get_element_text_esri para xpath '{xpath}': {str(e)}")
        return default

def get_all_element_texts_esri(root, xpath):
    """Obtiene todos los textos de elementos que coinciden con el XPath sin namespaces"""
    texts = []
    try:
        elements = root.findall(xpath)
        for element in elements:
            if element is not None and element.text:
                texts.append(element.text.strip())
    except Exception as e:
        print(f"Error en get_all_element_texts_esri para xpath '{xpath}': {str(e)}")
    return texts

def convert_esri_metadata_to_pdf(xml_path, xml_path2, output_pdf_path, thumbnail_path):
    """
    Convierte un archivo XML de metadatos de ESRI directamente a PDF usando ReportLab

    Args:
        xml_path (str): Ruta al archivo XML de metadatos
        output_pdf_path (str): Ruta donde se guardará el archivo PDF
        thumbnail_path (str, opcional): Ruta a la imagen miniatura

    Returns:
        tuple: (success, message)
    """
    try:
        # Parsear los XML (Generado)
        tree = ET.parse(xml_path)
        root = tree.getroot()
        #(Esri)
        tree2 = ET.parse(xml_path2)
        root2 = tree2.getroot()

        # Crear documento PDF
        doc = SimpleDocTemplate(
            output_pdf_path,
            pagesize=A4,
            rightMargin=2*cm,
            leftMargin=2*cm,
            topMargin=2*cm,
            bottomMargin=2*cm
        )

        # Estilos
        styles = getSampleStyleSheet()

        # Modificar o agregar estilos personalizados
        def add_or_update_style(name, style):
            if name in styles:
                for attr, value in style.__dict__.items():
                    if not attr.startswith('_'):
                        setattr(styles[name], attr, value)
            else:
                styles.add(style)

        # Estilo 'Title'
        add_or_update_style('Title', ParagraphStyle(
            name='Title',
            parent=styles['Heading1'],
            fontSize=19.5,
            textColor=colors.HexColor("#0079C1"),
            spaceAfter=12
        ))

        # Estilo 'Heading3'
        add_or_update_style('Heading3', ParagraphStyle(
            name='Heading3',
            parent=styles['Heading3'],
            fontSize=11,
            textColor=colors.HexColor("#0079C1"),
            spaceAfter=6,
            spaceBefore=12
        ))

        # Estilo 'ContentHeader'
        add_or_update_style('ContentHeader', ParagraphStyle(
            name='ContentHeader',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            textColor=colors.HexColor("#666666")
        ))

        # Estilo 'NoContent'
        add_or_update_style('NoContent', ParagraphStyle(
            name='NoContent',
            parent=styles['Normal'],
            textColor=colors.HexColor("#999999"),
            fontName='Helvetica-Oblique'
        ))

        # Estilo 'SectionHeader'
        add_or_update_style('SectionHeader', ParagraphStyle(
            name='SectionHeader',
            parent=styles['Heading2'],
            fontSize=12,
            textColor=colors.HexColor("#0079C1"),
            spaceAfter=8,
            spaceBefore=15
        ))

        # Estilo para categorías principales
        add_or_update_style('CategoryHeader', ParagraphStyle(
            name='CategoryHeader',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=10,
            textColor=colors.HexColor("#444444"),
            spaceBefore=10,
            spaceAfter=6
        ))

        # Estilo para el primer nivel de indentación
        add_or_update_style('Level1Item', ParagraphStyle(
            name='Level1Item',
            parent=styles['Normal'],
            leftIndent=20,
            fontSize=10,
            spaceAfter=2
        ))

        # Estilo para el segundo nivel de indentación
        add_or_update_style('Level2Item', ParagraphStyle(
            name='Level2Item',
            parent=styles['Normal'],
            leftIndent=40,
            fontSize=10,
            spaceAfter=2
        ))

        # Estilo adicional para enlaces o emails
        add_or_update_style('EmailLink', ParagraphStyle(
            name='EmailLink',
            parent=styles['Level2Item'],
            textColor=colors.HexColor("#0079C1")
        ))

        # Estilo adicional para enlaces o emails
        add_or_update_style('Normal', ParagraphStyle(
            name='Normal',
            parent=styles['Normal'],
            alignment=TA_JUSTIFY  # Justificación completa
        ))


        # Lista para contener los elementos del PDF
        elements = []

        # Obtener el título y otros metadatos básicos -----------------------------------------------------------------------------------------------------
        # Título
        title = get_element_text(root,'.//gmd:identificationInfo//gmd:MD_DataIdentification//gmd:citation//gmd:CI_Citation//gmd:title//gco:CharacterString',
                                 "Sin título", namespaces)

        elements.append(Paragraph(title, styles['Title']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        #Tipo de archivo-----------------------------------------------------------------------------------------------------
        item_type = "Raster Dataset"
        elements.append(Paragraph(f"<b>Type</b> {item_type}", styles['Normal']))
        elements.append(Spacer(2, 0.3*cm))


        # Insertar miniatura si existe -----------------------------------------------------------------------------------------------------
        if thumbnail_path and os.path.exists(thumbnail_path):
            # Añadir imagen con tamaño máximo
            img = Image(thumbnail_path)
            # Ajustar tamaño máximo
            max_width = 16*cm
            max_height = 6.5*cm
            img_width, img_height = img.imageWidth, img.imageHeight
            ratio = min(max_width/img_width, max_height/img_height)
            img.drawWidth = img_width * ratio
            img.drawHeight = img_height * ratio
            img.hAlign = 'CENTER'
            elements.append(img)
            elements.append(Spacer(2, 0.4*cm))


        #Etiquetas/tags-----------------------------------------------------------------------------------------------------
        tags_elements = root.findall('.//gmd:identificationInfo//gmd:MD_DataIdentification//gmd:descriptiveKeywords//gmd:MD_Keywords//gmd:keyword//gco:CharacterString',
                                    namespaces)

        if tags_elements:
            tags = ', '.join([tag.text.strip() for tag in tags_elements if tag.text])
            elements.append(Paragraph(f"<b>Tags</b> {tags}", styles['Normal']))
            elements.append(Spacer(1, 0.4*cm))


        #Resumen-----------------------------------------------------------------------------------------------------
        summary = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:purpose//gco:CharacterString',
                                   "",namespaces)

        elements.append(Paragraph("Summary", styles['Heading3']))
        if summary:
            elements.append(Paragraph(summary, styles['Normal']))
        else:
            elements.append(Paragraph("There are no summary for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))

        #Descripción-----------------------------------------------------------------------------------------------------
        description = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:abstract//gco:CharacterString',
                                    "", namespaces)

        elements.append(Paragraph("Description", styles['Heading3']))
        if description:
            elements.append(Paragraph(description, styles['Normal']))
        else:
            elements.append(Paragraph("There are no description for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))

        # Créditos----------------------------------------------------------
        elements.append(Paragraph("Credits", styles['Heading3']))
        credits = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:credit//gco:CharacterString',
                                "", namespaces)
        if credits:
            elements.append(Paragraph(credits, styles['Normal']))
        else:
            elements.append(Paragraph("There are no credits for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))


        #Limitaciones de uso-----------------------------------------------------------------------------------------------------
        use_limitations = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:resourceConstraints//gmd:MD_Constraints//gmd:useLimitation//gco:CharacterString',
                                        "", namespaces)
        
        escala = use_limitations.replace("Producto generado para escalas iguales o menores a escala ","")
        escala = escala.replace(".","")

        elements.append(Paragraph("Use limitations", styles['Heading3']))
        if use_limitations:
            elements.append(Paragraph(use_limitations, styles['Normal']))
        else:
            elements.append(Paragraph("There are no use limitations for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))

        # Extensión geográfica por defecto-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Extent", styles['Heading3']))
        elements.append(Paragraph("Geographic extent (Project Boundary)", styles['CategoryHeader']))
        try:
            #Coordenada oeste
            west = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:extent//gmd:EX_Extent//gmd:geographicElement//gmd:EX_GeographicBoundingBox//gmd:westBoundLongitude//gco:Decimal',
                                    "", namespaces)
            #Coordenada este
            east = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:extent//gmd:EX_Extent//gmd:geographicElement//gmd:EX_GeographicBoundingBox//gmd:eastBoundLongitude//gco:Decimal',
                                    "", namespaces)
            #Coordenada norte
            north = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:extent//gmd:EX_Extent//gmd:geographicElement//gmd:EX_GeographicBoundingBox//gmd:northBoundLatitude//gco:Decimal',
                                    "", namespaces)
            #Coordenada sur
            south = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:extent//gmd:EX_Extent//gmd:geographicElement//gmd:EX_GeographicBoundingBox//gmd:southBoundLatitude//gco:Decimal',
                                    "", namespaces)
            if west and east and north and south:
                extent_data = [
                    ["West", west, "East", east],
                    ["North", north, "South", south]
                ]
                table = Table(extent_data)
                table.setStyle(TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                ]))
                elements.append(table)
            else:
                elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))
        except:
            elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))

        #Scale Range --------------------------------------------------------------------------------------------------------------------------------
        
        # Obtener información de Scale Range directamente
        min_scale = get_element_text_esri(root2, './/minScaleDenominator/MD_RepresentativeFraction/denominator/Integer', 
                                        get_element_text_esri(root2, './/minScale', "Not specified") )
        
        elements.append(Paragraph("Scale Range", styles['Heading3']))

        # if min_scale:
        #     elements.append(Paragraph(f"<b>Maximum (zoomed in):</b> 1:5.000.000", styles['Normal']))
        #     elements.append(Spacer(1, 0.3*cm))
        #     elements.append(Paragraph(f"<b>Minimum (zoomed out):</b> {escala}", styles['Normal']))
        #else:
        elements.append(Paragraph("There is no scale range for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))


        # Sección Topics and Keywords-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Topics and Keywords", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))
        elements.append(Spacer(1, 0.3*cm))


        # Temas o categorías
        themes = "Geoscientific, Environment, Transportation, Imagery & Base Maps, Military & Intelligence, Location, Planning & Cadastral"
        themes_text = f"<b>Themes or categories of the resource</b> {themes}" if themes else "<b>Themes or categories of the resource</b> <i>No themes specified</i>"
        elements.append(Paragraph(themes_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        #Downoable data
        dt_text = "<b>Content Type</b> Downloadable Data"
        elements.append(Paragraph(dt_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))  

        # Theme keywords
        #Palabras clave temáticas
        theme_keywords = get_all_element_texts(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:descriptiveKeywords//gmd:MD_Keywords//gmd:keyword//gco:CharacterString',
                                            namespaces)
        #print(theme_keywords[1])
        if theme_keywords:
            theme_keywords_text = f"<b>Theme keywords</b> {theme_keywords[1]}"
        else:
            theme_keywords_text = "<b>Theme keywords</b> <i>No theme keywords specified</i>"
        elements.append(Paragraph(theme_keywords_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Place keywords
        place_keywords =  get_all_element_texts(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:descriptiveKeywords//gmd:MD_Keywords//gmd:keyword//gco:CharacterString',
                                       namespaces)
        if place_keywords:
            place_keywords_text = f"<b>Place keywords</b> {place_keywords[0]}"
        else:
            place_keywords_text = "<b>Place keywords</b> <i>No place keywords specified</i>"
        elements.append(Paragraph(place_keywords_text, styles['Normal']))

        # Sección Citation-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Citation", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))
        elements.append(Spacer(1, 0.3*cm))


        # Título completo
        full_title = get_element_text(root,'.//gmd:identificationInfo//gmd:MD_DataIdentification//gmd:citation//gmd:CI_Citation//gmd:title//gco:CharacterString',
                                 "Sin título", namespaces)
        if full_title:
            title_text = f"<b>Title</b> {full_title}"
        else:
            title_text = "<b>Title</b> <i>No title specified</i>"
        elements.append(Paragraph(title_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        #Títulos alternativos
        alt_title = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:citation//gmd:CI_Citation//gmd:alternateTitle//gco:CharacterString',
                                    "", namespaces)

        if alt_title:
            alt_title_text = f"<b>Alternate titles</b> {alt_title}"
        else:
            alt_title_text = "<b>Alternate titles</b> <i>No alternate titles</i>"
        elements.append(Paragraph(alt_title_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        #Fecha de creación
        create_date = get_element_text(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:citation//gmd:CI_Citation//gmd:date//gmd:CI_Date//gmd:date//gco:DateTime',
                  "", namespaces)
        if create_date:
            create_date = datetime.strptime(create_date, "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
            create_date_text = f"<b>Creation date</b> {create_date}"
        else:
            create_date_text = "<b>Creation date</b> <i>No creation date specified</i>"
        elements.append(Paragraph(create_date_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        #Fecha de publicación
        pub_date = get_all_element_texts(root, './/gmd:identificationInfo//gmd:MD_DataIdentification//gmd:citation//gmd:CI_Citation//gmd:date//gmd:CI_Date//gmd:date//gco:DateTime',
        namespaces)
        
        if pub_date:
            pub_date = datetime.strptime(pub_date[1], "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
            pub_date_text = f"<b>Publication date</b> {pub_date}"
        else:
            pub_date_text = "<b>Publication date</b> <i>No publication date specified</i>"
        elements.append(Paragraph(pub_date_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))


        # Formato de presentación
        pres_format = "Digital image"
        if pres_format:
            pres_format_text = f"<b>Presentation formats</b> {pres_format}"
        else:
            pres_format_text = "<b>Presentation formats</b> <i>No presentation formats specified</i>"
        elements.append(Paragraph(pres_format_text, styles['Normal']))

        # Sección Citation Contacts-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Citation Contacts", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Nombre
        #individual_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:individualName//gco:CharacterString', "", namespaces)
        # Nombre de la organización
        organisation_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:organisationName//gco:CharacterString', "", namespaces)
        # Cargo/posición
        position_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:positionName//gco:CharacterString', "", namespaces)
        # Teléfono (voz)
        voice_phone = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:contactInfo//gmd:CI_Contact//gmd:phone//gmd:CI_Telephone//gmd:voice//gco:CharacterString', "", namespaces)
        # Dirección
        delivery_point = get_element_text(root, './/gmd:CI_Address//gmd:deliveryPoint//gco:CharacterString', "", namespaces)
        addressType = ORGANIZATION_INFO["addressType"]
        city = get_element_text(root, './/gmd:CI_Address//gmd:city//gco:CharacterString', "", namespaces)
        admin_area = get_element_text(root, './/gmd:CI_Address//gmd:administrativeArea//gco:CharacterString', "", namespaces)
        postal_code = get_element_text(root, './/gmd:CI_Address//gmd:postalCode//gco:CharacterString', "", namespaces)
        email = get_element_text(root, './/gmd:CI_Address//gmd:electronicMailAddress//gco:CharacterString', "", namespaces)
        # Horario de atención
        hours_of_service = get_element_text(root, './/gmd:CI_Contact//gmd:hoursOfService//gco:CharacterString', "", namespaces)
        # Instrucciones de contacto
        contact_instructions = get_element_text(root, './/gmd:CI_Contact//gmd:contactInstructions//gco:CharacterString', "", namespaces)

        #Construir seccion
        # Categoría - Responsible party
        elements.append(Paragraph("Responsible party - Originator", styles['CategoryHeader']))
        #elements.append(Paragraph(f"Individual's name &nbsp;&nbsp; <b>{individual_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Organization's name &nbsp;&nbsp; <b>{organisation_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Contact's position &nbsp;&nbsp; <b>{position_name}</b>", styles['Level1Item']))

        # Categoría - Contact information
        elements.append(Paragraph("Contact information", styles['CategoryHeader']))

        # Phone section
        elements.append(Paragraph("Phone", styles['Level1Item']))
        elements.append(Paragraph(f"Voice &nbsp;&nbsp; <b>{voice_phone}</b>", styles['Level2Item']))

        # Address section
        elements.append(Paragraph("Address", styles['Level1Item']))
        #elements.append(Paragraph(f"Address type &nbsp;&nbsp; <b>{addressType}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Delivery point &nbsp;&nbsp; <b>{delivery_point}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"City &nbsp;&nbsp; <b>{city}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Administrative area &nbsp;&nbsp; <b>{admin_area}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Postal code &nbsp;&nbsp; <b>{postal_code}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Country &nbsp;&nbsp; <b>CO</b>", styles['Level2Item']))
        elements.append(Paragraph(f"e-mail address &nbsp;&nbsp; <b><font color='#0079C1'>{email}</font></b>", styles['Level2Item']))

        # Hours section
        elements.append(Paragraph("Hours of service", styles['Level1Item']))
        elements.append(Paragraph(f"{hours_of_service}", styles['Level2Item']))

        # Instructions section
        elements.append(Paragraph("Contact instructions", styles['Level1Item']))
        elements.append(Paragraph(f"{contact_instructions}", styles['Level2Item']))

        # Sección Locales-----------------------------------------------------------------------------------------------------
        # Sección Locale
        elements.append(Paragraph("Locales", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))
        # Dataset languages
        lang_name = f"Spanish; Castilian (COLOMBIA)"
        dataset_lang_text = f"<b>Locale</b> {lang_name}"
        elements.append(Paragraph(dataset_lang_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Sección Resource Details-----------------------------------------------------------------------------------------------------
        # Sección Resource Details
        elements.append(Paragraph("Resource Details", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Mapear código de idioma a nombre de idioma (puedes expandir esto según sea necesario)
        lang_name = "Spanish; Castilian"
        dataset_lang_text = f"<b>Dataset languages</b> {lang_name}"

        elements.append(Paragraph(dataset_lang_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Dataset character set
        charset = "utf8 - 8 bit UCS Transfer Format"
        charset_text = f"<b>Dataset character set</b> {charset}"
        elements.append(Paragraph(charset_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Status
        status = "Completed"
        status_text = f"<b>Status</b> {status}"
        elements.append(Paragraph(status_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Spatial representation type
        spatial_rep_elem = root2.find('.//spatRpType/SpatRepTypCd')
        spatial_rep_code = spatial_rep_elem.get('value', '') if spatial_rep_elem is not None else ""

        # Mapeo de códigos conocidos (basados en estándar ISO 19115)
        spatial_rep_map = {
            '001': 'vector',
            '002': 'grid',
            '003': 'text table',
            '004': 'TIN',
            '005': 'stereo model',
            '006': 'video'
        }

        # Obtener la representación del mapeo o usar el código tal cual
        spatial_rep = spatial_rep_map.get(spatial_rep_code, f"código {spatial_rep_code}")

        if spatial_rep:
            spatial_rep_text = f"<b>Spatial representation type</b> {spatial_rep}"
        else:
            spatial_rep_text = "<b>Spatial representation type</b> <i>No spatial representation type specified</i>"
        elements.append(Paragraph(spatial_rep_text, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Spatial resolution
        scale_value_elem = root2.find('.//dataScale/scaleDist/value')
        scale_value = ""
        scale_unit = ""

        if scale_value_elem is not None:
            scale_value = scale_value_elem.text if scale_value_elem.text else ""
            scale_unit = scale_value_elem.get('uom', '') if scale_value_elem is not None else ""

        if scale_value:
            # Mapear unidades si es necesario
            unit_map = {'m': 'm (meter)'}
            unit_display = unit_map.get(scale_unit, scale_unit)

            precision_text = f"<b>Spatial resolution</b> {scale_value} {unit_display}"
            elements.append(Paragraph(precision_text, styles['Normal']))
            elements.append(Spacer(1, 0.3*cm))

        # Processing environment
        proc_env = f"{platform.system()} {platform.release()} Version {platform.version()} ; Esri ArcGIS {arcpy.GetInstallInfo()['Version']}"
        if proc_env:
            proc_env_text = f"<b>Processing environment</b> {proc_env}"
        else:
            proc_env_text = "<b>Processing environment</b> <i>No processing environment specified</i>"
        elements.append(Paragraph(proc_env_text, styles['Normal']))

        
        # Seccion de  Extensiones-----------------------------------------------------------------------------------------------------

        elements.append(Paragraph("Extents", styles['Heading3']))

        #Extend en sistema de referencia geografico, Limite del raster
        elements.append(Paragraph("Geographic extent (Extent used for searching)", styles['CategoryHeader']))
        extend_text = f"Extend contains the resource - Yes"
        elements.append(Paragraph(extend_text, styles['Normal']))
        elements.append(Spacer(1, 0.2*cm))
        try:
            # Obtener los valores de la bounding box tipo "search"
            search_bbox_element = root2.find('.//GeoBndBox[@esriExtentType="search"]')

            if search_bbox_element is not None:
                # Extraer los valores de los límites
                west = get_element_text_esri(search_bbox_element, './westBL', "")
                east = get_element_text_esri(search_bbox_element, './eastBL', "")
                north = get_element_text_esri(search_bbox_element, './northBL', "")
                south = get_element_text_esri(search_bbox_element, './southBL', "")

            if west and east and north and south:
                extent_data = [
                    ["West", west, "East", east],
                    ["North", north, "South", south]
                ]
                table = Table(extent_data)
                table.setStyle(TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                ]))
                elements.append(table)
            else:
                elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))
        except Exception as e:
            print(f"Error al procesar extent: {str(e)}")
            elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))
        elements.append(Spacer(1, 0.3*cm))


        #Extend en sistema de referencia del elemento
        elements.append(Paragraph("Extent in the item's coordinate system ", styles['CategoryHeader']))
        try:
            west = get_element_text_esri(root2, './/westBL', "")
            east = get_element_text_esri(root2, './/eastBL', "")
            north = get_element_text_esri(root2, './/northBL', "")
            south = get_element_text_esri(root2, './/southBL', "")

            if west and east and north and south:
                extent_data = [
                    ["West", west, "East", east],
                    ["North", north, "South", south]
                ]
                table = Table(extent_data)
                table.setStyle(TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                ]))
                elements.append(table)
            else:
                elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))
        except Exception as e:
            print(f"Error al procesar extent: {str(e)}")
            elements.append(Paragraph("There is no extent for this item.", styles['NoContent']))

        elements.append(Spacer(1, 0.3*cm))


        # Seccion Resource Points of Contact-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Resource Points of Contacts", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Nombre
        #individual_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:individualName//gco:CharacterString', "", namespaces)
        # Nombre de la organización
        organisation_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:organisationName//gco:CharacterString', "", namespaces)
        # Cargo/posición
        position_name = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:positionName//gco:CharacterString', "", namespaces)
        # Teléfono (voz)
        voice_phone = get_element_text(root, './/gmd:CI_ResponsibleParty//gmd:contactInfo//gmd:CI_Contact//gmd:phone//gmd:CI_Telephone//gmd:voice//gco:CharacterString', "", namespaces)
        # Dirección
        delivery_point = get_element_text(root, './/gmd:CI_Address//gmd:deliveryPoint//gco:CharacterString', "", namespaces)
        city = get_element_text(root, './/gmd:CI_Address//gmd:city//gco:CharacterString', "", namespaces)
        admin_area = get_element_text(root, './/gmd:CI_Address//gmd:administrativeArea//gco:CharacterString', "", namespaces)
        postal_code = get_element_text(root, './/gmd:CI_Address//gmd:postalCode//gco:CharacterString', "", namespaces)
        email = get_element_text(root, './/gmd:CI_Address//gmd:electronicMailAddress//gco:CharacterString', "", namespaces)
        # Horario de atención
        hours_of_service = get_element_text(root, './/gmd:CI_Contact//gmd:hoursOfService//gco:CharacterString', "", namespaces)
        # Instrucciones de contacto
        contact_instructions = get_element_text(root, './/gmd:CI_Contact//gmd:contactInstructions//gco:CharacterString', "", namespaces)

        #Construir seccion
        # Categoría - Responsible party
        elements.append(Paragraph("Point of contact - Resource Provider", styles['CategoryHeader']))
        #elements.append(Paragraph(f"Individual's name &nbsp;&nbsp; <b>{individual_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Organization's name &nbsp;&nbsp; <b>{organisation_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Contact's position &nbsp;&nbsp; <b>{position_name}</b>", styles['Level1Item']))

        # Categoría - Contact information
        elements.append(Paragraph("Contact information", styles['CategoryHeader']))

        # Phone section
        elements.append(Paragraph("Phone", styles['Level1Item']))
        elements.append(Paragraph(f"Voice &nbsp;&nbsp; <b>{voice_phone}</b>", styles['Level2Item']))

        # Address section
        elements.append(Paragraph("Address", styles['Level1Item']))
        #elements.append(Paragraph(f"Address type &nbsp;&nbsp; <b>{addressType}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Delivery point &nbsp;&nbsp; <b>{delivery_point}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"City &nbsp;&nbsp; <b>{city}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Administrative area &nbsp;&nbsp; <b>{admin_area}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Postal code &nbsp;&nbsp; <b>{postal_code}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Country &nbsp;&nbsp; <b>CO</b>", styles['Level2Item']))
        elements.append(Paragraph(f"e-mail address &nbsp;&nbsp; <b><font color='#0079C1'>{email}</font></b>", styles['Level2Item']))

        # Hours section
        elements.append(Paragraph("Hours of service", styles['Level1Item']))
        elements.append(Paragraph(f"{hours_of_service}", styles['Level2Item']))

        # Instructions section
        elements.append(Paragraph("Contact instructions", styles['Level1Item']))
        elements.append(Paragraph(f"{contact_instructions}", styles['Level2Item']))

        #Seccion Restricciones -----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Resource Constraints", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Frecuencia de mantenimiento/actualización
        maintenance_frequency = "As Needed"
        elements.append(Paragraph("<b>Resource maintenance</b>", styles['Normal']))
        elements.append(Paragraph(f"{maintenance_frequency}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        
        # Constraints
        use_limitations_text = f"<b>Limitations of use</b>"
        elements.append(Paragraph(use_limitations_text, styles['Normal']))
        elements.append(Paragraph(use_limitations, styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Licencia
        # Restricción de uso larga (segunda ocurrencia)
        use_limitations = root.findall('.//gmd:identificationInfo//gmd:MD_DataIdentification//gmd:resourceConstraints//gmd:MD_Constraints//gmd:useLimitation//gco:CharacterString',
                                    namespaces)

        long_use_limitation = use_limitations[1].text.strip() if len(use_limitations) > 1 else ""

        elements.append(Paragraph("<b>Licence</b>", styles['Normal']))
        elements.append(Paragraph(f"{long_use_limitation}", styles['Normal']))

        #Seccion de sistema de referencia -----------------------------------------------------------------------------------------------------

        elements.append(Paragraph("Spatial Reference", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

##############################

        # Obtener información del sistema de referencia espacial
        coord_type = get_element_text_esri(root2, './/DataProperties/coordRef/type', "Unknown")
        geogcsn = get_element_text_esri(root2, './/DataProperties/coordRef/geogcsn', "Unknown")
        geogcsn = geogcsn.replace("_"," ")
        projcsn = get_element_text_esri(root2, './/DataProperties/coordRef/projcsn', "Unknown")
        projcsn = projcsn.replace("_"," ")
        csUnits = get_element_text_esri(root2, './/DataProperties/coordRef/csUnits', "Unknown")
        version = get_element_text_esri(root2,'.//refSysInfo/RefSystem/refSysID/idVersion',"")

        # Obtener detalles del sistema de referencia de coordenadas desde el XML
        pe_xml = root2.find('.//DataProperties/coordRef/peXml')
        if pe_xml is not None:
            proj_sys = pe_xml.find('.//ProjectedCoordinateSystem')
            if proj_sys is not None:
                #Intentar obtener datos usando las funciones
                wkid = get_element_text_esri(proj_sys, './WKID', "Unknown")
                latest_wkid = get_element_text_esri(proj_sys, './LatestWKID', "Unknown")
                wkt = get_element_text_esri(proj_sys, './WKT', "Unknown")
                xorigin = get_element_text_esri(proj_sys, './XOrigin', "Unknown")
                yorigin = get_element_text_esri(proj_sys, './YOrigin', "Unknown")
                xyscale = get_element_text_esri(proj_sys, './XYScale', "Unknown")
                zorigin = get_element_text_esri(proj_sys, './ZOrigin', "Unknown")
                zscale = get_element_text_esri(proj_sys, './ZScale', "Unknown")
                morigin = get_element_text_esri(proj_sys, './MOrigin', "Unknown")
                mscale = get_element_text_esri(proj_sys, './MScale', "Unknown")
                xytolerance = get_element_text_esri(proj_sys, './XYTolerance', "Unknown")
                ztolerance = get_element_text_esri(proj_sys, './ZTolerance', "Unknown")
                mtolerance = get_element_text_esri(proj_sys, './MTolerance', "Unknown")
                high_precision = get_element_text_esri(proj_sys, './HighPrecision', "Unknown")
            else:
                # Intentar extraer directamente del texto XML
                import re
                pe_xml_text = get_element_text_esri(root2, './/DataProperties/coordRef/peXml', "")
                wkid = re.search(r'<WKID>(\d+)</WKID>', pe_xml_text).group(1) if re.search(r'<WKID>(\d+)</WKID>', pe_xml_text) else "Unknown"
                latest_wkid = re.search(r'<LatestWKID>(\d+)</LatestWKID>', pe_xml_text).group(1) if re.search(r'<LatestWKID>(\d+)</LatestWKID>', pe_xml_text) else "Unknown"
                xorigin = re.search(r'<XOrigin>([\-\d\.]+)</XOrigin>', pe_xml_text).group(1) if re.search(r'<XOrigin>([\-\d\.]+)</XOrigin>', pe_xml_text) else "Unknown"
                yorigin = re.search(r'<YOrigin>([\-\d\.]+)</YOrigin>', pe_xml_text).group(1) if re.search(r'<YOrigin>([\-\d\.]+)</YOrigin>', pe_xml_text) else "Unknown"
                xyscale = re.search(r'<XYScale>([\-\d\.]+)</XYScale>', pe_xml_text).group(1) if re.search(r'<XYScale>([\-\d\.]+)</XYScale>', pe_xml_text) else "Unknown"
                zorigin = re.search(r'<ZOrigin>([\-\d\.]+)</ZOrigin>', pe_xml_text).group(1) if re.search(r'<ZOrigin>([\-\d\.]+)</ZOrigin>', pe_xml_text) else "Unknown"
                zscale = re.search(r'<ZScale>([\-\d\.]+)</ZScale>', pe_xml_text).group(1) if re.search(r'<ZScale>([\-\d\.]+)</ZScale>', pe_xml_text) else "Unknown"
                morigin = re.search(r'<MOrigin>([\-\d\.]+)</MOrigin>', pe_xml_text).group(1) if re.search(r'<MOrigin>([\-\d\.]+)</MOrigin>', pe_xml_text) else "Unknown"
                mscale = re.search(r'<MScale>([\-\d\.]+)</MScale>', pe_xml_text).group(1) if re.search(r'<MScale>([\-\d\.]+)</MScale>', pe_xml_text) else "Unknown"
                xytolerance = re.search(r'<XYTolerance>([\-\d\.]+)</XYTolerance>', pe_xml_text).group(1) if re.search(r'<XYTolerance>([\-\d\.]+)</XYTolerance>', pe_xml_text) else "Unknown"
                ztolerance = re.search(r'<ZTolerance>([\-\d\.]+)</ZTolerance>', pe_xml_text).group(1) if re.search(r'<ZTolerance>([\-\d\.]+)</ZTolerance>', pe_xml_text) else "Unknown"
                mtolerance = re.search(r'<MTolerance>([\-\d\.]+)</MTolerance>', pe_xml_text).group(1) if re.search(r'<MTolerance>([\-\d\.]+)</MTolerance>', pe_xml_text) else "Unknown"
                high_precision = re.search(r'<HighPrecision>(true|false)</HighPrecision>', pe_xml_text).group(1) if re.search(r'<HighPrecision>(true|false)</HighPrecision>', pe_xml_text) else "Unknown"
                wkt_match = re.search(r'<WKT>(.*?)</WKT>', pe_xml_text, re.DOTALL)
                wkt = wkt_match.group(1) if wkt_match else "Unknown"
        else:
            wkid = latest_wkid = wkt = xorigin = yorigin = xyscale = zorigin = zscale = "Unknown"
            morigin = mscale = xytolerance = ztolerance = mtolerance = high_precision = "Unknown"

        # Agregar la información al PDF
        elements.append(Paragraph("<b>Coordinate System</b>", styles['CategoryHeader']))
        elements.append(Paragraph(f"<b>Type:</b> {coord_type}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>Geographic coordinate reference:</b> {geogcsn}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>Projection:</b> {projcsn}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>Coordinate system units:</b> {csUnits}", styles['Level1Item']))

        elements.append(Paragraph("<b>Coordinate Reference Details</b>", styles['CategoryHeader']))
        elements.append(Paragraph(f"<b>WKID:</b> {wkid}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>Latest WKID:</b> {latest_wkid}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>XOrigin:</b> {xorigin}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>YOrigin:</b> {yorigin}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>XYScale:</b> {xyscale}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>ZOrigin:</b> {zorigin}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>ZScale:</b> {zscale}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>MOrigin:</b> {morigin}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>MScale:</b> {mscale}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>XYTolerance:</b> {xytolerance}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>ZTolerance:</b> {ztolerance}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>MTolerance:</b> {mtolerance}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>HighPrecision:</b> {high_precision}", styles['Level1Item']))

        # Agregar WKT (truncado si es muy largo)
        max_wkt_len = 190  # Máxima longitud para mostrar
        wkt_display = wkt if len(wkt) <= max_wkt_len else wkt[:max_wkt_len] + "..." 
        elements.append(Paragraph(f"<b>WKT:</b> {wkt_display}", styles['Level1Item']))

        elements.append(Paragraph("<b>Reference System Identifier</b>", styles['CategoryHeader']))
        elements.append(Paragraph(f"<b>WKID:</b> {wkid}", styles['Level1Item']))
        elements.append(Paragraph(f"<b>Version:</b> {version}", styles['Level1Item']))
        elements.append(Paragraph("<b>Codespace:</b> EPSG", styles['Level1Item']))
        elements.append(Spacer(1, 0.2*cm))

        #Seccion de propiedades de los datos espaciales -----------------------------------------------------------------------------------------------------

        elements.append(Paragraph("Spatial Data Properties", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Obtener propiedades del raster
        raster_properties = {
            'Pixel Depth': get_element_text_esri(root2, './/RasterProperties/General/PixelDepth', "No disponible"),
            'Has Colormap': get_element_text_esri(root2, './/RasterProperties/General/HasColormap', "No disponible"),
            'Compression Type': get_element_text_esri(root2, './/RasterProperties/General/CompressionType', "No disponible"),
            'Number of Bands': get_element_text_esri(root2, './/RasterProperties/General/NumBands', "No disponible"),
            'Format': get_element_text_esri(root2, './/RasterProperties/General/Format', "No disponible"),
            'Has Pyramids': get_element_text_esri(root2, './/RasterProperties/General/HasPyramids', "No disponible"),
            'Source Type': get_element_text_esri(root2, './/RasterProperties/General/SourceType', "No disponible"),
            'Pixel Type': get_element_text_esri(root2, './/RasterProperties/General/PixelType', "No disponible")
        }

        # Agregar información de propiedades del raster al documento PDF
        elements.append(Paragraph("Raster Properties", styles['CategoryHeader']))

        #Numero de dimensiones
        num_dimensions = get_element_text( root,'.//gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:numberOfDimensions//gco:Integer',"", namespaces)

        elements.append(Paragraph(f"<b>Number of Dimensions</b> {num_dimensions}", styles['Level1Item']))
        elements.append(Spacer(1, 0.3*cm))

        for property_name, property_value in raster_properties.items():
            elements.append(Paragraph(f"<b>{property_name}</b> {property_value}", styles['Level1Item']))
            elements.append(Spacer(1, 0.3*cm))

        # Tamaño de la dimensión Y
        col_dimension_size = get_element_text(
            root,
            './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:axisDimensionProperties'
            '[1]//gmd:dimensionSize//gco:Integer',
            "",
            namespaces
        )
        # Resolución espacial
        measure_elem = root.find(
            './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:axisDimensionProperties[1]//gmd:resolution//gco:Measure',
            namespaces
        )
        resolution_value = measure_elem.text if measure_elem is not None else ""
        resolution_uom = measure_elem.attrib.get("uom") if measure_elem is not None else ""

        elements.append(Paragraph(f"<b>Axis dimensions properties - Y-axis</b>", styles['Normal']))
        elements.append(Paragraph(f"Dimension Size &nbsp;&nbsp; <b> {col_dimension_size} </b>", styles['Level1Item']))
        elements.append(Paragraph(f"Resolution &nbsp;&nbsp; <b> {resolution_value} {resolution_uom} </b>", styles['Level1Item']))
        elements.append(Spacer(1, 0.3*cm))

        # Tamaño de la dimensión X
        col_dimension_size = get_element_text(
            root,
            './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:axisDimensionProperties'
            '[2]//gmd:dimensionSize//gco:Integer',
            "",
            namespaces
        )
        # Resolución espacial
        measure_elem = root.find(
            './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:axisDimensionProperties[1]//gmd:resolution//gco:Measure',
            namespaces
        )
        resolution_value = measure_elem.text if measure_elem is not None else ""
        resolution_uom = measure_elem.attrib.get("uom") if measure_elem is not None else ""

        elements.append(Paragraph(f"<b>Axis dimensions properties - X-axis</b>", styles['Normal']))
        elements.append(Paragraph(f"Dimension Size &nbsp;&nbsp; <b> {col_dimension_size} </b>", styles['Level1Item']))
        elements.append(Paragraph(f"Resolution &nbsp;&nbsp; <b> {resolution_value} {resolution_uom} </b>", styles['Level1Item']))
        elements.append(Spacer(1, 0.3*cm))

        # Cell geometry
        cell_geometry = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:cellGeometry//gmd:MD_CellGeometryCode', "", namespaces)
        elements.append(Paragraph(f"<b>Cell geometry </b>  {cell_geometry}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Point in pixel
        point_in_pixel = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:pointInPixel//gmd:MD_PixelOrientationCode', "", namespaces)
        elements.append(Paragraph(f"<b>Point in pixel </b>  {point_in_pixel}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Transformation parameters available
        transf_available = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:transformationParameterAvailability//gco:Boolean', "", namespaces)
        transf_available = "Yes" if transf_available.lower() == "true" else "No"
        elements.append(Paragraph(f"<b>Transformation parameters are available </b>  {transf_available}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Transformation description
        transf_desc = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:transformationDimensionDescription//gco:CharacterString', "", namespaces)
        elements.append(Paragraph(f"<b>Transformation dimension description </b> {transf_desc}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Check points available
        checkpoints = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:checkPointAvailability//gco:Boolean', "", namespaces)
        checkpoints = "Yes" if checkpoints.lower() == "true" else "No"
        elements.append(Paragraph(f"<b>Check points are available </b>  {checkpoints}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Check point description
        checkpoint_desc = get_element_text(root, './/gmd:spatialRepresentationInfo//gmd:MD_Georectified//gmd:checkPointDescription//gco:CharacterString', "", namespaces)
        elements.append(Paragraph(f"<b>Check point description </b> {checkpoint_desc}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

        # Obtener corner points y sus identificadores GML
        corner_points_info = []
        try:
            corner_pts_elements = root2.findall('.//cornerPts')

            for corner_element in corner_pts_elements:
                gml_id = corner_element.get('gmlID', '')
                pos_element = corner_element.find('./pos')

                if pos_element is not None and pos_element.text:
                    coordinates = pos_element.text.strip()
                    corner_points_info.append({
                        'coordinates': coordinates,
                        'gml_id': gml_id
                    })
        except Exception as e:
            print(f"Error al obtener corner points: {str(e)}")

        # Obtener center point y su identificador GML
        center_point_info = {}
        try:
            center_pt_element = root2.find('.//centerPt')

            if center_pt_element is not None:
                gml_id = center_pt_element.get('gmlID', '')
                pos_element = center_pt_element.find('./pos')

                if pos_element is not None and pos_element.text:
                    coordinates = pos_element.text.strip()
                    center_point_info = {
                        'coordinates': coordinates,
                        'gml_id': gml_id
                    }
        except Exception as e:
            print(f"Error al obtener center point: {str(e)}")

        for point_info in corner_points_info:
            elements.append(Paragraph(f"<b>Corner Point</b> &nbsp;&nbsp; {point_info['coordinates']}", styles['Normal']))
            elements.append(Paragraph("GML Properties", styles['Level1Item']))
            elements.append(Paragraph(f"Unique identifier {point_info['gml_id']}", styles['Level2Item']))
            elements.append(Spacer(1, 0.2*cm))

        # Agregar Center Point al documento PDF
        if center_point_info:
            elements.append(Paragraph(f"<b>Center point</b> &nbsp;&nbsp; {center_point_info['coordinates']}", styles['Normal']))
            elements.append(Paragraph("GML Properties", styles['Level1Item']))
            elements.append(Paragraph(f"Unique identifier {center_point_info['gml_id']}", styles['Level2Item']))

        #Sección de Data Content -------------------------------------------------------------------------------------------------------------

        # Obtener información de las bandas
        band_info_list = []
        try:
            # Tipo de información general
            info_type = get_element_text_esri(root2, './/contInfo/ImgDesc/attDesc', "No disponible")

            # Obtener información para cada banda
            band_elements = root2.findall('.//contInfo/ImgDesc/covDim/Band')

            for band_element in band_elements:
                band_data = {}

                # Extraer descripción y nombre de secuencia
                band_data['Description'] = get_element_text_esri(band_element, './dimDescrp', "")
                band_data['SequenceName'] = get_element_text_esri(band_element, './seqID/aName', "")
                band_data['Type'] = get_element_text_esri(band_element, './seqID/attributeType/aName', "")

                # Valores máximo y mínimo
                band_data['Max'] = get_element_text_esri(band_element, './maxVal', "")
                band_data['Min'] = get_element_text_esri(band_element, './minVal', "")

                # Unidades
                band_data['Symbol'] = get_element_text_esri(band_element, './valUnit/UOM/unitSymbol', "")

                # Usar find() directo para obtener los atributos
                unit_symbol_elem = band_element.find('./valUnit/UOM/unitSymbol')
                if unit_symbol_elem is not None and 'codeSpace' in unit_symbol_elem.attrib:
                    band_data['Codespace'] = unit_symbol_elem.attrib['codeSpace']
                else:
                    band_data['Codespace'] = ""

                # GML Properties - usando funciones directas para atributos
                uom_elem = band_element.find('./valUnit/UOM')
                if uom_elem is not None and 'gmlID' in uom_elem.attrib:
                    band_data['GML_ID'] = uom_elem.attrib['gmlID']
                else:
                    band_data['GML_ID'] = ""

                band_data['Identifier'] = get_element_text_esri(band_element, './valUnit/UOM/gmlIdent', "")

                gml_ident_elem = band_element.find('./valUnit/UOM/gmlIdent')
                if gml_ident_elem is not None and 'codeSpace' in gml_ident_elem.attrib:
                    band_data['GML_Codespace'] = gml_ident_elem.attrib['codeSpace']
                else:
                    band_data['GML_Codespace'] = ""

                # Bits por valor
                band_data['Bits'] = get_element_text_esri(band_element, './bitsPerVal', "")

                band_info_list.append(band_data)
        except Exception as e:
            print(f"Error al obtener información de bandas: {str(e)}")

        # Obtener información adicional
        lossy_compression = get_element_text_esri(root2, './/contInfo/ImgDesc/cmpGenQuan', "No disponible")
        triangulation = get_element_text_esri(root2, './/contInfo/ImgDesc/trianInd', "No disponible")
        radiometric_calibration = get_element_text_esri(root2, './/contInfo/ImgDesc/radCalDatAv', "No disponible")
        camera_calibration = get_element_text_esri(root2, './/contInfo/ImgDesc/camCalInAv', "No disponible")
        film_distortion = get_element_text_esri(root2, './/contInfo/ImgDesc/filmDistInAv', "No disponible")
        lens_distortion = get_element_text_esri(root2, './/contInfo/ImgDesc/lensDistInAv', "No disponible")


        # Agregar información al documento PDF
        elements.append(Paragraph("Spatial Data Content", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))
        elements.append(Paragraph("Image Description", styles['CategoryHeader']))

        # Tipo de información
        elements.append(Paragraph(f"<b>Type of information</b> Image", styles['Level1Item']))
        elements.append(Spacer(1, 0.2*cm))
        # Info descrita
        elements.append(Paragraph(f"<b>Attribute described by cell values </b> Niveles Digítales", styles['Level1Item']))
        elements.append(Spacer(1, 0.2*cm))

        # Información de cada banda
        for band in band_info_list:
            elements.append(Paragraph("Band information", styles['CategoryHeader']))
            elements.append(Paragraph(f"<b>Description</b> ⇔ {band['Description']}", styles['Level1Item']))
            elements.append(Paragraph("Sequence identifier", styles['Level1Item']))
            elements.append(Paragraph(f"<b>Name</b> {band['SequenceName']}", styles['Level2Item']))
            elements.append(Paragraph(f"<b>Type</b> {band['Type']}", styles['Level2Item']))
            elements.append(Paragraph(f"<b>Maximum value</b> ⇔ {band['Max']}", styles['Level1Item']))
            elements.append(Paragraph(f"<b>Minimum value</b> ⇔ {band['Min']}", styles['Level1Item']))
            elements.append(Paragraph("Units", styles['Level1Item']))
            elements.append(Paragraph(f"<b>Symbol</b> {band['Symbol']}", styles['Level2Item']))
            elements.append(Paragraph("GML Properties", styles['Level1Item']))
            elements.append(Paragraph(f"<b>Unique identifier</b> {band['GML_ID']}", styles['Level2Item']))
            elements.append(Paragraph(f"<b>Identifier</b> {band['Identifier']}", styles['Level2Item']))
            elements.append(Paragraph(f"<b>Codespac</b> {band['GML_Codespace']}", styles['Level2Item']))
            elements.append(Paragraph(f"<b>Number of bits per value</b> ⇔ {band['Bits']}", styles['Level1Item']))
            elements.append(Spacer(1, 0.2*cm))

        # Información adicional en una sola línea
        cloud_cover = get_element_text_esri(root2, './/contInfo/ImgDesc/cloudCovPer', "No aplica")
        if cloud_cover:
            elements.append(Paragraph(f"<b>Percent Cloud Cover</b> {cloud_cover}", styles['Normal']))
            elements.append(Spacer(1, 0.3*cm))
            
        elements.append(Paragraph(f"<b>Number of lossy compression cycles</b> {lossy_compression}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Triangulation has been performed</b> {triangulation}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Radiometric calibration is available</b> {radiometric_calibration}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Camera calibration is available</b> {camera_calibration}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Film distortion information is available</b> {film_distortion}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Lens distortion information is available</b> {lens_distortion}", styles['Normal']))


        #Sección Lineage -------------------------------------------------------------------------------------------------

        # Acceder al elemento statement dentro de lineage
        statement_elem = root.find('.//gmd:lineage/gmd:LI_Lineage/gmd:statement/gco:CharacterString', namespaces)

        if statement_elem is not None and statement_elem.text:
            statement_text = statement_elem.text.strip()
            elements.append(Paragraph("<b>Lineage</b>", styles['SectionHeader']))
            elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))
            elements.append(Spacer(1, 0.2*cm))
            elements.append(Paragraph(statement_text, styles['Normal']))
            elements.append(Spacer(1, 0.3*cm))

        else:
            print("No lineage statement found.")
            elements.append(Paragraph("No lineage statement found.", styles['Normal']))


        # Seccion Dstribution-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Distribution", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Nombre
        #individual_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:individualName//gco:CharacterString', "", namespaces)

        # Nombre de la organización
        organisation_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:organisationName//gco:CharacterString', "", namespaces)

        # Cargo/posición
        position_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:positionName//gco:CharacterString', "", namespaces)

        # Teléfono (voz)
        voice_phone = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:contactInfo//gmd:CI_Contact//gmd:phone//gmd:CI_Telephone//gmd:voice//gco:CharacterString', "", namespaces)

        # Dirección
        delivery_point = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:deliveryPoint//gco:CharacterString', "", namespaces)
        city = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:city//gco:CharacterString', "", namespaces)
        admin_area = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:administrativeArea//gco:CharacterString', "", namespaces)
        postal_code = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:postalCode//gco:CharacterString', "", namespaces)
        email = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:electronicMailAddress//gco:CharacterString', "", namespaces)

        # Horario de atención
        hours_of_service = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Contact//gmd:hoursOfService//gco:CharacterString', "", namespaces)

        # Instrucciones de contacto
        contact_instructions = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Contact//gmd:contactInstructions//gco:CharacterString', "", namespaces)

        #Formato de distribución
        distribution_format = get_element_text(root, './/gmd:distributionFormat//gmd:MD_Format//gmd:name//gco:CharacterString', "", namespaces)

        #Construir seccion
        # Categoría - Responsible party
        elements.append(Paragraph("Contact information - Resource Distributor", styles['CategoryHeader']))
        elements.append(Paragraph(f"Organization's name &nbsp;&nbsp; <b>{organisation_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Contact's position &nbsp;&nbsp; <b>{position_name}</b>", styles['Level1Item']))

        # Categoría - Contact information
        elements.append(Paragraph("Contact information", styles['CategoryHeader']))

        # Phone section
        elements.append(Paragraph("Phone", styles['Level1Item']))
        elements.append(Paragraph(f"Voice &nbsp;&nbsp; <b>{voice_phone}</b>", styles['Level2Item']))

        # Address section
        elements.append(Paragraph("Address", styles['Level1Item']))
        #elements.append(Paragraph(f"Address type &nbsp;&nbsp; <b>{addressType}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Delivery point &nbsp;&nbsp; <b>{delivery_point}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"City &nbsp;&nbsp; <b>{city}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Administrative area &nbsp;&nbsp; <b>{admin_area}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Postal code &nbsp;&nbsp; <b>{postal_code}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Country &nbsp;&nbsp; <b>CO</b>", styles['Level2Item']))
        elements.append(Paragraph(f"e-mail address &nbsp;&nbsp; <b><font color='#0079C1'>{email}</font></b>", styles['Level2Item']))

        # Hours section
        elements.append(Paragraph("Hours of service", styles['Level1Item']))
        elements.append(Paragraph(f"{hours_of_service}", styles['Level2Item']))

        # Instructions section
        elements.append(Paragraph("Contact instructions", styles['Level1Item']))
        elements.append(Paragraph(f"{contact_instructions}", styles['Level2Item']))

        #Formato
        elements.append(Paragraph("Distribution Format", styles['CategoryHeader']))
        elements.append(Paragraph(f"<b>Type</b>  {distribution_format}", styles['Level1Item']))

        # Info descrita
        elements.append(Paragraph(f"<b>Version</b> 1.0", styles['Level1Item']))
        elements.append(Spacer(1, 0.2*cm))

        # Seccion Metadata Details -----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("<b>Metadata Details</b>", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Obtener información de los metadatos
        metadata_lang = lang_name
        metadata_charset = charset
        metadata_id = get_element_text_esri(root2, './/mdFileID', 
                            get_element_text_esri(root2, './/fileIdentifier/CharacterString', "Unknown"))
        metadata_scope = "Dataset"
        metadata_scope_name = "Dataset"

        last_update = get_element_text_esri(root2, './/mdDateSt', 
                            get_element_text_esri(root2, './/dateStamp/Date', "Unknown"))
        
        last_update = datetime.strptime(last_update, "%Y%m%d").strftime("%Y-%m-%d")

        # Propiedades de metadatos de ArcGIS
        metadata_format = get_element_text_esri(root2, './/ArcGISFormat', 
                                get_element_text_esri(root2, './/metadataStandard/CharacterString', "Unknown"))
        created_date = get_element_text_esri(root2, './/CreaDate', 
                                get_element_text_esri(root2, './/createDate', "Unknown"))
        created_time = get_element_text_esri(root2, './/CreaTime', 
                                get_element_text_esri(root2, './/createTime', "Unknown"))
        modified_date = get_element_text_esri(root2, './/ModDate', 
                                get_element_text_esri(root2, './/revisionDate', "Unknown"))
        modified_time = get_element_text_esri(root2, './/ModTime', 
                                get_element_text_esri(root2, './/revisionTime', "Unknown"))

        # Formatear fechas y horas
        def format_metadata_date_time(date_str, time_str):
            # Formatear fecha
            if date_str != "Unknown" and len(date_str) == 8:  # Formato YYYYMMDD
                try:
                    year = date_str[0:4]
                    month = date_str[4:6]
                    day = date_str[6:8]
                    formatted_date = f"{year}-{month}-{day}"
                except:
                    formatted_date = date_str
            else:
                formatted_date = date_str
            
            # Formatear hora
            if time_str != "Unknown" and len(time_str) >= 6:  # Formato HHMMSS...
                try:
                    hour = time_str[0:2]
                    minute = time_str[2:4]
                    second = time_str[4:6]
                    formatted_time = f"{hour}:{minute}:{second}"
                except:
                    formatted_time = time_str
            else:
                formatted_time = time_str
            
            # Combinar fecha y hora
            if formatted_date != "Unknown" and formatted_time != "Unknown":
                return f"{formatted_date} {formatted_time}"
            elif formatted_date != "Unknown":
                return formatted_date
            else:
                return "Unknown"

        created_datetime = format_metadata_date_time(created_date, created_time)
        modified_datetime = format_metadata_date_time(modified_date, modified_time)

        # Agregar la información de metadatos al PDF
        elements.append(Paragraph(f"<b>Metadata language:</b> {metadata_lang}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Metadata character set:</b> {metadata_charset}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Metadata identifier:</b> {metadata_id}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Scope of the data described by the metadata:</b> {metadata_scope}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Scope name:</b> {metadata_scope_name}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Last update:</b> {last_update}", styles['Normal']))
        

        elements.append(Paragraph("<b>ArcGIS metadata properties</b>", styles['CategoryHeader']))
        elements.append(Paragraph(f"<b>Metadata format:</b> {metadata_format}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Created in ArcGIS for the item:</b> {created_datetime}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"<b>Last modified in ArcGIS for the item:</b> {modified_datetime}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))


        # Seccion Metadata Contacts-----------------------------------------------------------------------------------------------------
        elements.append(Paragraph("Metadata Contacts", styles['SectionHeader']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CCCCCC")))

        # Nombre
        #individual_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:individualName//gco:CharacterString', "", namespaces)

        # Nombre de la organización
        organisation_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:organisationName//gco:CharacterString', "", namespaces)

        # Cargo/posición
        position_name = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:positionName//gco:CharacterString', "", namespaces)

        # Teléfono (voz)
        voice_phone = get_element_text(root, './/gmd:MD_Distributor//gmd:distributorContact//gmd:CI_ResponsibleParty//gmd:contactInfo//gmd:CI_Contact//gmd:phone//gmd:CI_Telephone//gmd:voice//gco:CharacterString', "", namespaces)

        # Dirección
        delivery_point = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:deliveryPoint//gco:CharacterString', "", namespaces)
        city = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:city//gco:CharacterString', "", namespaces)
        admin_area = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:administrativeArea//gco:CharacterString', "", namespaces)
        postal_code = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:postalCode//gco:CharacterString', "", namespaces)
        email = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Address//gmd:electronicMailAddress//gco:CharacterString', "", namespaces)

        # Horario de atención
        hours_of_service = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Contact//gmd:hoursOfService//gco:CharacterString', "", namespaces)

        # Instrucciones de contacto
        contact_instructions = get_element_text(root, './/gmd:MD_Distributor//gmd:CI_Contact//gmd:contactInstructions//gco:CharacterString', "", namespaces)

        #Formato de distribución
        distribution_format = get_element_text(root, './/gmd:distributionFormat//gmd:MD_Format//gmd:name//gco:CharacterString', "", namespaces)

        #Construir seccion
        # Categoría - Responsible party
        elements.append(Paragraph("Metadata contact - Originator", styles['CategoryHeader']))
        elements.append(Paragraph(f"Organization's name &nbsp;&nbsp; <b>{organisation_name}</b>", styles['Level1Item']))
        elements.append(Paragraph(f"Contact's position &nbsp;&nbsp; <b>{position_name}</b>", styles['Level1Item']))

        # Categoría - Contact information
        elements.append(Paragraph("Contact information", styles['CategoryHeader']))

        # Phone section
        elements.append(Paragraph("Phone", styles['Level1Item']))
        elements.append(Paragraph(f"Voice &nbsp;&nbsp; <b>{voice_phone}</b>", styles['Level2Item']))

        # Address section
        elements.append(Paragraph("Address", styles['Level1Item']))
        #elements.append(Paragraph(f"Address type &nbsp;&nbsp; <b>{addressType}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Delivery point &nbsp;&nbsp; <b>{delivery_point}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"City &nbsp;&nbsp; <b>{city}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Administrative area &nbsp;&nbsp; <b>{admin_area}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Postal code &nbsp;&nbsp; <b>{postal_code}</b>", styles['Level2Item']))
        elements.append(Paragraph(f"Country &nbsp;&nbsp; <b>CO</b>", styles['Level2Item']))
        elements.append(Paragraph(f"e-mail address &nbsp;&nbsp; <b><font color='#0079C1'>{email}</font></b>", styles['Level2Item']))

        # Hours section
        elements.append(Paragraph("Hours of service", styles['Level1Item']))
        elements.append(Paragraph(f"{hours_of_service}", styles['Level2Item']))

        # Instructions section
        elements.append(Paragraph("Contact instructions", styles['Level1Item']))
        elements.append(Paragraph(f"{contact_instructions}", styles['Level2Item']))

        ####################################################################################################################################
        # Construir el PDF
        doc.build(elements)

        arcpy.AddMessage(f"✅ PDF creado exitosamente en {output_pdf_path}")

    except Exception as e:
        arcpy.AddError(f"Error al convertir XML a PDF: {str(e)}")
        arcpy.AddError(f"{traceback.print_exc()}")


# =============================================
# FUNCIÓN PRINCIPAL
# =============================================


def generate_metadata():
    """Función principal para generar metadatos"""
    try:
        # Obtener parámetros
        raster_path = arcpy.GetParameterAsText(0) #Ruta del raster de entrada (Raster Layer)
        output_folder = arcpy.GetParameterAsText(1) # Ruta de salida de los metadatos
        usar_layout_existente = arcpy.GetParameterAsText(2) #Usar layout existente
        

        arcpy.AddMessage(f"✅ Iniciando generación de metadatos para: {raster_path}")

        raster_name = os.path.splitext(os.path.basename(raster_path))[0]
        #Generar thumbnail
        ruta_thumbnail, thumbnail_path = generar_thumbnail(raster_path, output_folder, usar_layout_existente)
        # Importar thumbnail y metadato
        
        xml_salida = os.path.join(output_folder, f"{raster_name}.xml")

        importar_y_exportar_metadatos(raster_path, xml_salida, ruta_thumbnail)
        xml_path = xml_salida
        
        #Finalmente, PDF
        #Ruta XML de esri
        xml_path2 = f"{raster_path}.xml"
        output_pdf_path = os.path.join(output_folder,f"{raster_name}.pdf")
        #Generar el PDF
        convert_esri_metadata_to_pdf(xml_path, xml_path2, output_pdf_path, thumbnail_path)
        #==Detalles finales
        #Borrar thumbnail temporal
        os.remove(thumbnail_path)
        os.remove(xml_salida)

        #Agregar tipo de direccion
    except Exception as e:
        error_msg = f"Error en la generación de metadatos: {str(e)}"
        arcpy.AddError(error_msg)
        arcpy.AddWarning(error_msg)
        arcpy.AddWarning(traceback.format_exc())

if __name__ == "__main__":
    generate_metadata()
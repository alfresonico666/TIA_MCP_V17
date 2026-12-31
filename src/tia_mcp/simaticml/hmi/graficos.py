"""Imágenes del proyecto (gráficos): el XML con el que Openness importa una imagen nueva.

Openness importa un gráfico con un XML que nombra el gráfico y apunta, por ruta relativa, a un archivo de imagen.
La ayuda de Openness no da ese XML: `PLANTILLA` es el que exporta TIA V17 para un gráfico cualquiera, con el
nombre y la extensión del archivo como huecos. La imagen del usuario se copia junto al XML; nunca se modifica.
"""
from __future__ import annotations

from dataclasses import dataclass

from lxml import etree

EXTENSIONES = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico", ".svg", ".emf", ".wmf", ".tif", ".tiff")
_NOMBRE, _EXTENSION = "{NOMBRE}", "{EXT}"
PLANTILLA = ('<?xml version="1.0" encoding="utf-8"?><Document><Engineering version="V17"/>'
             '<Hmi.Globalization.MultiLingualGraphic ID="0"><AttributeList>'
             '<DefaultDithering>false</DefaultDithering>'
             f'<DefaultImageStream external="path">grafico files\\DefaultImageStream{_EXTENSION}</DefaultImageStream>'
             f'<DefaultSmoothness>false</DefaultSmoothness><Name>{_NOMBRE}</Name></AttributeList>'
             '</Hmi.Globalization.MultiLingualGraphic></Document>')


class FormatoDesconocido(ValueError):
    """La exportación no tiene la forma esperada: ni el nombre del gráfico ni un archivo de imagen."""


@dataclass(frozen=True)
class GraficoNuevo:
    xml: str
    archivos: tuple[str, ...]       # rutas relativas al XML donde debe quedar copiada la imagen


def generar(nombre: str, extension: str, plantilla: str | bytes = PLANTILLA) -> GraficoNuevo:
    """El XML para importar la imagen `nombre` y dónde hay que copiar su archivo."""
    if extension.lower() not in EXTENSIONES:
        raise FormatoDesconocido(f"'{extension}' no es un formato de imagen que TIA importe "
                                 f"({', '.join(EXTENSIONES)}).")
    documento = _parsear(plantilla)
    archivos = []
    for nodo in documento.iter():
        texto = nodo.text or ""
        # La ruta de la imagen no siempre lleva el nombre del gráfico (TIA la llama `DefaultImageStream`).
        if not isinstance(nodo.tag, str) or len(nodo) or not (_NOMBRE in texto or _EXTENSION in texto):
            continue
        nodo.text = texto.replace(_NOMBRE, nombre).replace(_EXTENSION, extension)
        if texto.endswith(_EXTENSION):
            archivos.append(nodo.text)
    if not archivos:
        raise FormatoDesconocido("La plantilla de gráfico no dice dónde va el archivo de la imagen.")
    for indice, nodo in enumerate(n for n in documento.iter() if n.get("ID") is not None):
        nodo.set("ID", format(indice, "X"))
    return GraficoNuevo(etree.tostring(documento, xml_declaration=True, encoding="utf-8").decode("utf-8"),
                        tuple(dict.fromkeys(archivos)))


def _parsear(xml: str | bytes) -> etree._Element:
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    return etree.fromstring(datos.lstrip(b"\xef\xbb\xbf"))

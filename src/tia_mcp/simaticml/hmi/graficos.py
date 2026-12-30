"""Imágenes del proyecto (gráficos): importar una imagen nueva copiando el formato de una que TIA exportó.

Openness importa un gráfico con un XML que nombra el gráfico y apunta, por ruta relativa, a un archivo de imagen
por idioma. La ayuda de Openness no da ese XML, así que no se inventa: se toma la exportación real de un gráfico
cualquiera del proyecto (`aprender`), se sustituyen el nombre y las rutas, y con eso se describe la imagen nueva
(`generar`). Mientras el proyecto no tenga ningún gráfico que exportar, no hay de dónde aprender.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath

from lxml import etree

EXTENSIONES = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico", ".svg", ".emf", ".wmf", ".tif", ".tiff")
_NOMBRE, _EXTENSION = "{NOMBRE}", "{EXT}"


class FormatoDesconocido(ValueError):
    """La exportación no tiene la forma esperada: ni el nombre del gráfico ni un archivo de imagen."""


@dataclass(frozen=True)
class GraficoNuevo:
    xml: str
    archivos: tuple[str, ...]       # rutas relativas al XML donde debe quedar copiada la imagen


def aprender(xml_exportado: str | bytes, nombre: str) -> str:
    """De la exportación del gráfico `nombre`, la plantilla neutra: su nombre y sus imágenes pasan a ser huecos."""
    documento = _parsear(xml_exportado)
    nombres = rutas = 0
    for nodo in documento.iter():
        texto = (nodo.text or "").strip()
        if not isinstance(nodo.tag, str) or len(nodo) or not texto:
            continue
        if texto == nombre:
            nodo.text = _NOMBRE
            nombres += 1
        elif texto.lower().endswith(EXTENSIONES):
            ruta = PureWindowsPath(texto)
            nodo.text = str(ruta.with_suffix("")).replace(nombre, _NOMBRE) + _EXTENSION
            rutas += 1
    if not nombres or not rutas:
        falta = "su nombre" if not nombres else "ningún archivo de imagen"
        raise FormatoDesconocido(f"La exportación del gráfico '{nombre}' no trae {falta} donde se esperaba: revisa "
                                 f"el XML con action='xml' y tipo='grafico'.")
    return etree.tostring(documento, xml_declaration=True, encoding="utf-8").decode("utf-8")


def generar(plantilla: str | bytes, nombre: str, extension: str) -> GraficoNuevo:
    """El XML para importar la imagen `nombre` y dónde hay que copiar su archivo (una vez por idioma)."""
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
        raise FormatoDesconocido("La plantilla de gráfico aprendida no dice dónde va el archivo de la imagen: bórrala "
                                 "del conocimiento (_prototipos_hmi) para que se aprenda otra vez de una imagen del "
                                 "proyecto.")
    for indice, nodo in enumerate(n for n in documento.iter() if n.get("ID") is not None):
        nodo.set("ID", format(indice, "X"))
    return GraficoNuevo(etree.tostring(documento, xml_declaration=True, encoding="utf-8").decode("utf-8"),
                        tuple(dict.fromkeys(archivos)))


def _parsear(xml: str | bytes):
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    return etree.fromstring(datos.lstrip(b"\xef\xbb\xbf"))

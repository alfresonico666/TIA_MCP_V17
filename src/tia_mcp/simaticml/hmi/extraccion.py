"""Prototipos neutros de objetos HMI: de dónde salen y cómo se cargan.

Un prototipo es un objeto real exportado por TIA V17 al que se le quita todo lo del proyecto de origen (nombre,
posición, textos, eventos, animaciones y enlaces a variables, imágenes o listas). Quedan los atributos que TIA
exige, con valores válidos. El generador lo clona y le aplica la especificación: así ningún formato se inventa.

Hay dos carpetas: la del repositorio (`prototipos/`) y la de los que aprende cada usuario de sus propias pantallas
(`tia_hmi` con `action="aprender_objetos"`), que el servidor añade a `CARPETAS`.
"""
from __future__ import annotations

import copy
from pathlib import Path

from lxml import etree

DIR_PROTOTIPOS = Path(__file__).parent / "prototipos"
CARPETAS: list[Path] = [DIR_PROTOTIPOS]
RAICES = ("Screen", "ScreenTemplate")
_PREFIJO = "Hmi.Screen."
_QUITAR = ("Hmi.Event.Event", "Hmi.Screen.Property")
_NEUTRO = "PROTOTIPO"
_cache: dict[tuple[str, int], bytes] = {}


class FaltaPrototipo(LookupError):
    """No hay prototipo de ese tipo de objeto: hay que aprenderlo de una pantalla hecha en TIA."""


# --------------------------------------------------------------------------- cargar
def cargar(nombre: str) -> etree._Element:
    """Copia nueva del prototipo `nombre` ('Button', 'Bar', 'Screen'...). Lanza FaltaPrototipo si no existe."""
    archivo = _archivo(nombre)
    if archivo is None:
        raise FaltaPrototipo(nombre)
    clave = (str(archivo), archivo.stat().st_mtime_ns)
    if clave not in _cache:
        _cache[clave] = archivo.read_bytes()
    return etree.fromstring(_cache[clave], etree.XMLParser(remove_blank_text=True))


def existe(nombre: str) -> bool:
    return _archivo(nombre) is not None


def disponibles() -> list[str]:
    """Tipos de objeto con prototipo (sin las raíces de pantalla ni las teclas), por orden alfabético."""
    nombres = {a.stem for carpeta in CARPETAS if carpeta.is_dir() for a in carpeta.glob("[!_]*.xml")}
    return sorted(nombres - {*RAICES, "SoftKey"})


def _archivo(nombre: str) -> Path | None:
    return next((c / f"{nombre}.xml" for c in CARPETAS if (c / f"{nombre}.xml").is_file()), None)


# --------------------------------------------------------------------------- extraer de una exportación
def de_pantalla(xml: str | bytes) -> dict[str, etree._Element]:
    """Prototipos neutros de lo que trae una pantalla o plantilla exportada: uno por tipo de objeto, la tecla de
    función si hay alguna y el esqueleto de la raíz. Los grupos de objetos no se aprenden."""
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    documento = etree.fromstring(datos.lstrip(b"\xef\xbb\xbf"), etree.XMLParser(remove_blank_text=True))
    hallados: dict[str, etree._Element] = {}
    for elemento in documento.iter():
        if not isinstance(elemento.tag, str) or not elemento.tag.startswith(_PREFIJO):
            continue
        tipo = elemento.tag.removeprefix(_PREFIJO)
        if tipo in hallados:
            continue
        if tipo in RAICES:
            hallados[tipo] = esqueleto(elemento)
        elif elemento.get("CompositionName") in ("ScreenItems", "SoftKeys") and not _tiene_objetos_dentro(elemento):
            hallados[tipo] = neutralizar(elemento)
    return hallados


def neutralizar(objeto: etree._Element) -> etree._Element:
    neutro = copy.deepcopy(objeto)
    neutro.tail = None
    atributos = neutro.find("AttributeList")
    _poner(atributos, "ObjectName", _NEUTRO)
    for nombre in ("Left", "Top"):
        _poner(atributos, nombre, "0")
    enlaces = neutro.find("LinkList")
    if enlaces is not None:
        neutro.remove(enlaces)
    lista = neutro.find("ObjectList")
    if lista is not None:
        for hijo in list(lista):
            if isinstance(hijo.tag, str) and (hijo.tag in _QUITAR or hijo.tag.startswith("Hmi.Dynamic.")):
                lista.remove(hijo)
        _vaciar_textos(lista)
        _un_item_por_texto(lista)
        if len(lista) == 0 and objeto.get("CompositionName") == "SoftKeys":
            neutro.remove(lista)
    return neutro


def esqueleto(raiz: etree._Element) -> etree._Element:
    """La pantalla o plantilla sin objetos, teclas ni eventos: solo sus atributos y una capa vacía."""
    base = copy.deepcopy(raiz)
    base.tail = None
    _poner(base.find("AttributeList"), "Name", _NEUTRO)
    enlaces = base.find("LinkList")
    if enlaces is not None:
        base.remove(enlaces)
    lista = base.find("ObjectList")
    if lista is None:
        raise ValueError("La pantalla no trae lista de objetos (ObjectList).")
    capas = 0
    for hijo in list(lista):
        if hijo.tag == "Hmi.Screen.ScreenLayer":
            capas += 1
            if capas > 1:
                lista.remove(hijo)
                continue
            objetos = hijo.find("ObjectList")
            if objetos is None:
                objetos = etree.SubElement(hijo, "ObjectList")
            for objeto in list(objetos):
                objetos.remove(objeto)
        elif hijo.tag in ("Hmi.Screen.SoftKey", "Hmi.Event.Event"):
            lista.remove(hijo)
    _vaciar_textos(base)
    _un_item_por_texto(lista)
    return base


def guardar(prototipos: dict[str, etree._Element], carpeta: Path, solo_nuevos: bool = True) -> list[str]:
    """Escribe en `carpeta` los prototipos; con `solo_nuevos`, solo los tipos que aún no tienen uno. Devuelve los
    que escribió."""
    carpeta.mkdir(parents=True, exist_ok=True)
    escritos = []
    for tipo, objeto in sorted(prototipos.items()):
        if solo_nuevos and existe(tipo):
            continue
        (carpeta / f"{tipo}.xml").write_bytes(etree.tostring(objeto, pretty_print=True, encoding="utf-8"))
        escritos.append(tipo)
    return escritos


# --------------------------------------------------------------------------- internos
def _tiene_objetos_dentro(elemento: etree._Element) -> bool:
    return any(isinstance(h.tag, str) and h.get("CompositionName") == "ScreenItems" for h in elemento.iterdescendants())


def _poner(atributos: etree._Element | None, nombre: str, valor: str) -> None:
    nodo = atributos.find(nombre) if atributos is not None else None
    if nodo is not None:
        nodo.text = valor


def _vaciar_textos(elemento: etree._Element) -> None:
    for texto in elemento.iter("Text"):
        for hijo in list(texto):
            texto.remove(hijo)
        texto.text = None


def _un_item_por_texto(lista: etree._Element) -> None:
    """Un solo idioma por texto y por fuente: el generador los repite para los idiomas del proyecto destino."""
    for contenedor in lista.iter("MultilingualText", "Hmi.Globalization.MultiLingualFont"):
        items = contenedor.find("ObjectList")
        if items is not None:
            for sobrante in list(items)[1:]:
                items.remove(sobrante)

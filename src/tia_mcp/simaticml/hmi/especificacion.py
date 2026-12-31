"""De una pantalla o plantilla exportada por TIA a la especificación JSON que la vuelve a generar.

Sirve para leer una pantalla que ya existe, cambiarle algo y volver a importarla sin perder lo demás, y para copiar
diseños de proyectos anteriores. Lo que el generador pone por sí solo no se repite: solo los atributos que difieren
van en `atributos`. Lo que el generador todavía no sabe escribir se lista en `sin_convertir`, para que nadie crea
que la pantalla regenerada es idéntica cuando no lo es.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from . import extraccion, funciones, generador
from .lector import aviso_sin_exportar, sin_exportar, texto_de

_PREFIJO = "Hmi.Screen."
_AMIGABLE = {clase: tipo for tipo, clase in generador.TIPOS.items()}
_GEOMETRIA = (("x", "Left"), ("y", "Top"), ("ancho", "Width"), ("alto", "Height"))
_LINEA = (("x1", "StartLeft"), ("y1", "StartTop"), ("x2", "EndLeft"), ("y2", "EndTop"))
_PROMOVIBLES = {"BackColor": "fondo", "ForeColor": "color", "BorderColor": "borde", "BorderWidth": "grosor_borde"}
_PROMOVIBLES_LINEA = {"Color": "color", "LineWidth": "grosor"}
_MODO_LEIDO = {modo: clave for clave, modo in generador.MODOS.items() if modo != "Output"}
_CON_MODO = ("IOField", "SymbolicIOField", "GraphicIOField")
_IMAGENES = {"PictureOn": "imagen_on", "PictureOff": "imagen_off"}      # del interruptor y del campo gráfico
_LISTAS = {"SymbolicIOField": "TextList", "GraphicIOField": "PictureList"}
_MOVIMIENTOS = {"Hmi.Dynamic.HorizontalMovementAnimation": ("mover_x", "XPosEnd"),
                "Hmi.Dynamic.VerticalMovementAnimation": ("mover_y", "YPosEnd")}


@dataclass
class Leida:
    especificacion: dict[str, Any]
    es_plantilla: bool
    culturas: tuple[str, ...]
    sin_convertir: list[str] = field(default_factory=list)


def de_xml(xml: str | bytes) -> Leida:
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    documento = etree.fromstring(datos.lstrip(b"\xef\xbb\xbf"), etree.XMLParser(remove_blank_text=True))
    raiz = next((e for e in documento.iter() if isinstance(e.tag, str)
                 and e.tag.removeprefix(_PREFIJO) in extraccion.RAICES), None)
    if raiz is None:
        raise ValueError("El XML no es una pantalla ni una plantilla HMI de SimaticML.")
    clase = str(raiz.tag).removeprefix(_PREFIJO)
    culturas = tuple(dict.fromkeys(c.text for c in raiz.iter("Culture") if c.text))
    leida = Leida({}, clase == "ScreenTemplate", culturas or generador.CULTURAS_POR_DEFECTO)
    leida.especificacion = _raiz(raiz, clase, leida.sin_convertir)
    if ocultos := sin_exportar(datos):
        leida.sin_convertir.append(f"{clase} '{leida.especificacion['nombre']}' {aviso_sin_exportar(ocultos)}")
    return leida


# --------------------------------------------------------------------------- raíz
def _raiz(raiz: etree._Element, clase: str, sin: list[str]) -> dict[str, Any]:
    atributos = _atributos(raiz)
    spec: dict[str, Any] = {"nombre": atributos.get("Name", "")}
    if clase == "Screen":
        spec["numero"] = int(atributos.get("Number") or 1)
    spec["fondo"] = atributos.get("BackColor", "0, 0, 0")
    spec["ancho"], spec["alto"] = int(atributos.get("Width") or 0), int(atributos.get("Height") or 0)
    enlaces = _enlaces(raiz)
    if "Template" in enlaces:
        spec["plantilla"] = enlaces.pop("Template")
    if enlaces:
        spec["enlaces"] = enlaces
    _diferencias(spec, atributos, generador.elemento_por_defecto(spec, clase), f"{clase} '{spec['nombre']}'", sin)
    lista = raiz.find("ObjectList")
    if lista is None:
        raise ValueError("La pantalla no trae lista de objetos (ObjectList).")
    if any(texto_de(t).strip() for t in lista.findall("MultilingualText//Text")):
        sin.append(f"{clase} '{spec['nombre']}': texto de ayuda de la pantalla")
    spec.update(_eventos(lista, clase))
    teclas = [_tecla(t) for t in lista.findall("Hmi.Screen.SoftKey")]
    if teclas:
        spec["teclas"] = teclas
    spec["objetos"] = []
    for capa in lista.findall("Hmi.Screen.ScreenLayer"):
        indice = int(capa.findtext("AttributeList/Index") or 0)
        objetos = capa.find("ObjectList")
        for nodo in objetos if objetos is not None else []:
            if isinstance(nodo.tag, str) and nodo.get("CompositionName") == "ScreenItems":
                objeto = _objeto(nodo, sin)
                if indice:
                    objeto["capa"] = indice
                spec["objetos"].append(objeto)
    return spec


def _tecla(nodo: etree._Element) -> dict[str, Any]:
    atributos = _atributos(nodo)
    spec: dict[str, Any] = {"tecla": atributos.get("ObjectName", "").removeprefix("Softkey_")}
    if atributos.get("GlobalAssignment") == "true":
        spec["global"] = True
    lista = nodo.find("ObjectList")
    if lista is not None:
        spec.update(_eventos(lista, "SoftKey"))
    enlaces = _enlaces(nodo)
    if enlaces:
        spec["enlaces"] = enlaces
    if atributos.get("LEDTagBitNumber", "0") != "0":
        spec["atributos"] = {"LEDTagBitNumber": atributos["LEDTagBitNumber"]}
    return spec


# --------------------------------------------------------------------------- objetos
def _objeto(nodo: etree._Element, sin: list[str]) -> dict[str, Any]:
    clase = str(nodo.tag).removeprefix(_PREFIJO)
    atributos = _atributos(nodo)
    nombre = atributos.get("ObjectName", "")
    que = f"{clase} '{nombre}'"
    spec: dict[str, Any] = {"tipo": _AMIGABLE.get(clase, clase), "nombre": nombre}
    for clave, atributo in (_LINEA if clase == "Line" else _GEOMETRIA):
        if atributo in atributos:
            spec[clave] = int(atributos[atributo])
    lista = nodo.find("ObjectList")
    hijos = list(lista) if lista is not None else []
    _textos(spec, hijos, clase)
    enlaces = _enlaces(nodo)
    _enlaces_con_clave(spec, clase, enlaces)
    if clase in _CON_MODO and atributos.get("Mode") in _MODO_LEIDO:
        spec["modo"] = _MODO_LEIDO[atributos["Mode"]]
    if enlaces:
        spec["enlaces"] = enlaces
    propiedades = _propiedades(hijos)
    if "ProcessValue" in propiedades:
        spec["tag"] = propiedades.pop("ProcessValue")
    if propiedades:
        spec["propiedades"] = propiedades
    if not extraccion.existe(clase) or any(h.get("CompositionName") == "ScreenItems" for h in nodo.iterdescendants()):
        sin.append(f"{que}: no hay prototipo de este objeto (apréndelo con action='aprender_objetos')")
        return spec
    _diferencias(spec, atributos, _por_defecto(spec, que, sin), que, sin, clase)
    if lista is not None:
        spec.update(_eventos(lista, clase))
    _animaciones(spec, hijos, que, sin)
    return spec


def _enlaces_con_clave(spec: dict[str, Any], clase: str, enlaces: dict[str, str]) -> None:
    """Pasa a su clave en español los enlaces que la tienen (lista, imágenes) y los quita de `enlaces`."""
    lista = _LISTAS.get(clase)
    if lista in enlaces:
        spec["lista"] = enlaces.pop(lista)
    if clase in ("Switch", "GraphicIOField"):
        for enlace, clave in _IMAGENES.items():
            if enlace in enlaces:
                spec[clave] = enlaces.pop(enlace)


def _por_defecto(spec: dict[str, Any], que: str, sin: list[str]) -> etree._Element | None:
    try:
        return generador.elemento_por_defecto(spec)
    except generador.EspecificacionHmiInvalida as e:     # p. ej. un campo E/S sin variable en la pantalla original
        sin.append(f"{que}: {e}")
        return None


def _diferencias(spec: dict[str, Any], reales: dict[str, str], generado: etree._Element | None, que: str,
                 sin: list[str], clase: str = "") -> None:
    """Deja en `spec` lo que hace falta para que el generador dé los mismos atributos que el objeto real."""
    if generado is None:
        return
    promovibles = _PROMOVIBLES_LINEA if clase == "Line" else (_PROMOVIBLES if clase else {})
    propios = _atributos(generado)
    for atributo, clave in promovibles.items():
        if atributo in reales and reales[atributo] != propios.get(atributo):
            spec[clave] = int(reales[atributo]) if reales[atributo].isdigit() else reales[atributo]
    if any(clave in spec for clave in promovibles.values()):
        propios = _atributos(generador.elemento_por_defecto(spec))
    distintos = {a: v for a, v in reales.items()
                 if a in propios and v != propios[a] and a not in ("ObjectName", "Name")}
    if distintos:
        spec["atributos"] = distintos
    ajenos = sorted(set(reales) - set(propios))
    if ajenos:
        sin.append(f"{que}: atributos que el prototipo no tiene ({', '.join(ajenos)})")


def _textos(spec: dict[str, Any], hijos: list[Any], clase: str) -> None:
    otros = {}
    for nodo in hijos:
        if nodo.tag == "MultilingualText":
            por_cultura = {item.findtext("AttributeList/Culture"): texto_de(item.find("AttributeList/Text"))
                           for item in nodo.iter("MultilingualTextItem")}
            valores = list(dict.fromkeys(por_cultura.values()))
            otros[nodo.get("CompositionName")] = valores[0] if len(valores) == 1 else por_cultura
    _fuentes(spec, hijos, clase)
    if clase == "Button":
        apagado, encendido = otros.pop("TextOff", ""), otros.pop("TextOn", "")
        if apagado:
            spec["texto"] = apagado
        if encendido != apagado:
            spec["texto_on"] = encendido
    elif clase == "Switch":      # sin la clave, el generador pone ON y OFF: un texto vacío se escribe vacío
        for clave, (composicion, por_defecto) in generador.TEXTOS_INTERRUPTOR.items():
            texto = otros.pop(composicion, "")
            if texto != por_defecto:
                spec[clave] = texto
    elif otros.get("Text"):
        spec["texto"] = otros.pop("Text")
    otros = {composicion: texto for composicion, texto in otros.items() if texto and composicion != "Text"}
    if otros:
        spec["textos"] = otros


def _fuentes(spec: dict[str, Any], hijos: list[Any], clase: str) -> None:
    """`fuente` = la del texto; `fuentes` = las demás, solo si no son las que el generador pone por sí solo."""
    fuentes = [nodo for nodo in hijos if nodo.tag == "Hmi.Globalization.MultiLingualFont"]
    principal = generador.fuente_principal(fuentes)
    for nodo in fuentes:
        fuente = _fuente(nodo)
        if nodo is principal and fuente:
            spec["fuente"] = fuente
        elif fuente and fuente != _fuente_por_defecto(clase, nodo.get("CompositionName")):
            spec.setdefault("fuentes", {})[nodo.get("CompositionName")] = fuente


def _fuente_por_defecto(clase: str, composicion: str) -> dict[str, Any]:
    """La fuente `composicion` tal como la pone el generador si la especificación no dice nada."""
    if not extraccion.existe(clase):
        return {}
    prototipo = extraccion.cargar(clase)
    nodo = next((f for f in prototipo.iter("Hmi.Globalization.MultiLingualFont")
                 if f.get("CompositionName") == composicion), None)
    return {**_fuente(nodo), "familia": generador.FUENTE_POR_DEFECTO} if nodo is not None else {}


def _fuente(nodo: etree._Element | None) -> dict[str, Any]:
    item = next(iter(nodo.iter("Hmi.Globalization.FontItem")), None) if nodo is not None else None
    if item is None:
        return {}
    atributos = _atributos(item)
    fuente: dict[str, Any] = {"familia": atributos.get("FontFamily", generador.FUENTE_POR_DEFECTO)}
    if atributos.get("FontSize"):
        fuente["tamano"] = int(float(atributos["FontSize"]))
    if "FontStyle" in atributos:
        fuente["estilo"] = atributos["FontStyle"]
    return fuente


def _propiedades(hijos: list[Any]) -> dict[str, Any]:
    return {nodo.findtext("AttributeList/Name"): nodo.findtext(".//LinkList/Tag/Name") or ""
            for nodo in hijos if nodo.tag == "Hmi.Screen.Property"}


def _eventos(lista: etree._Element, clase: str) -> dict[str, Any]:
    amigables = {evento: clave for clave, evento in generador.eventos_de(clase).items()}
    spec: dict[str, Any] = {}
    for nodo in lista.findall("Hmi.Event.Event"):
        nombre = nodo.findtext("AttributeList/Name") or ""
        acciones = [funciones.leer(entrada) for entrada in nodo.iter("Hmi.Event.FunctionListEntry")]
        if nombre in amigables:
            spec[amigables[nombre]] = acciones
        else:
            spec.setdefault("eventos", {})[nombre] = acciones
    return spec


def _animaciones(spec: dict[str, Any], hijos: list[Any], que: str, sin: list[str]) -> None:
    for nodo in hijos:
        if not nodo.tag.startswith("Hmi.Dynamic."):
            continue
        atributos = _atributos(nodo)
        variable = nodo.findtext(".//LinkList/Tag/Name") or ""
        if nodo.tag == "Hmi.Dynamic.RangeAppearanceAnimation" and "apariencia" not in spec:
            rangos = []
            for rango in nodo.iter("Hmi.Dynamic.Range"):
                r = _atributos(rango)
                desde, hasta = _numero(r.get("LowerLimit", "0")), _numero(r.get("UpperLimit", "0"))
                valor = desde if desde == hasta else [desde, hasta]
                rangos.append([valor, r.get("BackColor", ""), r.get("ForeColor", "")])
                if r.get("FlashingType", "No") != "No":
                    if "parpadeo_en" in spec or r["FlashingType"] != "Medium":
                        sin.append(f"{que}: parpadeo {r['FlashingType']} en el rango {valor}")
                    else:
                        spec["parpadeo_en"] = valor
            spec["apariencia"] = {"tag": variable, "rangos": rangos}
        elif nodo.tag == "Hmi.Dynamic.VisibilityAnimation" and "visible_si" not in spec:
            spec["visible_si"] = {"tag": variable, "desde": _numero(atributos.get("RangeStart", "1")),
                                  "hasta": _numero(atributos.get("RangeEnd", "1")),
                                  "visible": atributos.get("Visible", "true") == "true"}
        elif nodo.tag in _MOVIMIENTOS and "mover_x" not in spec and "mover_y" not in spec:
            clave, final = _MOVIMIENTOS[nodo.tag]
            spec[clave] = {"tag": variable, "desde": _numero(atributos.get("RangeStart", "0")),
                           "hasta": _numero(atributos.get("RangeEnd", "1")), "destino": int(atributos.get(final, 0))}
        else:
            sin.append(f"{que}: animación {nodo.tag.removeprefix('Hmi.Dynamic.')}")


# --------------------------------------------------------------------------- internos
def _atributos(nodo: etree._Element | None) -> dict[str, str]:
    lista = nodo.find("AttributeList") if nodo is not None else None
    return {str(a.tag): (a.text or "") for a in lista} if lista is not None else {}


def _enlaces(nodo: etree._Element) -> dict[str, str]:
    lista = nodo.find("LinkList")
    return {str(e.tag): e.findtext("Name") or "" for e in lista} if lista is not None else {}


def _numero(texto: str) -> int | float | str:
    try:
        return int(texto)
    except ValueError:
        try:
            return float(texto)
        except ValueError:
            return texto

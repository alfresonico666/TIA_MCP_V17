"""Lee pantallas, plantillas y tablas de tags HMI (WinCC Basic/Comfort, SimaticML V17) exportadas por TIA.

Convierte el XML (100+ KB por pantalla) en un resumen compacto que Claude puede leer: objetos con
posición, tamaño, colores, fuente, textos, eventos (funciones de sistema) y tags animados. Sirve para
"aprender" el diseño de HMI de proyectos anteriores y para revisar lo que el generador produce.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from lxml import etree

from ..xml_util import Elemento, hijo, hijos, local, texto
from . import funciones

_PREFIJO_OBJETO = "Hmi.Screen."
_RAICES_PANTALLA = ("Hmi.Screen.Screen", "Hmi.Screen.ScreenTemplate", "Hmi.Screen.ScreenPopup")
_ATRIBUTOS_RESUMEN = ("BackColor", "ForeColor", "BorderColor", "BorderWidth", "CornerRadius", "BackFillStyle",
                      "Mode", "Format", "FormatPattern", "Radius", "Flashing")
_ORDEN_DE_FOCO = re.compile(rb"<TabIndex>(\d+)</TabIndex>")


@dataclass
class Evento:
    nombre: str                       # Click, Press, Release, Loaded...
    funciones: list[str] = field(default_factory=list)   # "SetBit(Cmd_Marcha)", "ActivateScreen(HOME)"
    # (función, parámetro, objeto al que apunta); el destino vacío es un parámetro que quedó sin asignar
    destinos: list[tuple[str, str, str]] = field(default_factory=list)


@dataclass
class ObjetoHmi:
    tipo: str                         # Button, TextField, Circle, IOField...
    nombre: str
    x: int
    y: int
    ancho: int
    alto: int
    atributos: dict[str, str] = field(default_factory=dict)
    texto: str = ""
    fuente: str = ""
    eventos: list[Evento] = field(default_factory=list)
    animaciones: list[str] = field(default_factory=list)   # "Appearance(Motor_En_Marcha)"
    tags: list[str] = field(default_factory=list)          # tags de proceso / enlaces
    crudos: dict[str, str] = field(default_factory=dict)   # todos los atributos tal como los exporta TIA
    rangos: list[tuple[str, str, str]] = field(default_factory=list)  # (valor, fondo, texto) de RangeAppearance
    capa: int = 0
    enlaces: dict[str, str] = field(default_factory=dict)       # Picture, TextList, Authorization...
    propiedades: dict[str, str] = field(default_factory=dict)   # propiedad conectada -> variable
    variables: list[str] = field(default_factory=list)          # las de animaciones y propiedades
    visible_en: tuple[float, float, bool] | None = None         # visibilidad animada: (desde, hasta, visible)
    textos: dict[str, dict[str, str]] = field(default_factory=dict)   # composición -> idioma -> texto


@dataclass
class TeclaHmi:
    nombre: str                       # Softkey_F1
    codigo: str
    es_global: bool
    eventos: list[Evento] = field(default_factory=list)


@dataclass
class PantallaHmi:
    tipo: str                         # Screen | ScreenTemplate | ScreenPopup
    nombre: str
    numero: str
    ancho: int
    alto: int
    fondo: str
    plantilla: str = ""
    objetos: list[ObjetoHmi] = field(default_factory=list)
    eventos: list[Evento] = field(default_factory=list)
    teclas: list[TeclaHmi] = field(default_factory=list)
    sin_exportar: int = 0             # objetos que tiene en TIA y Openness no exportó (visores)


@dataclass
class TagHmi:
    nombre: str
    tipo: str
    conexion: str = ""                # vacío = tag interno
    tag_plc: str = ""
    acceso: str = ""                  # Symbolic | Absolute
    direccion: str = ""
    ciclo: str = ""
    adquisicion: str = ""             # Visible | Continuous


# --------------------------------------------------------------------------- pantallas
def sin_exportar(xml: str | bytes) -> int:
    """Cuántos objetos de la pantalla no salieron en la exportación (visor de avisos, de curvas, de recetas...).

    TIA numera de corrido, desde 1, los objetos que reciben el foco (`TabIndex`). Openness V17 se salta al exportar
    los que no admite en un panel Basic y deja el hueco. El que quedó el último del orden no deja huella. Solo
    cuenta en un XML exportado por TIA (`DocumentInfo`): el que genera el servidor aún no está numerado."""
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    if b"<DocumentInfo>" not in datos:
        return 0
    indices = {int(n) for n in _ORDEN_DE_FOCO.findall(datos)} - {0}
    return max(indices, default=0) - len(indices)


def aviso_sin_exportar(cuantos: int) -> str:
    return (f"tiene {cuantos} objeto(s) que Openness V17 no exporta (visor de avisos, de curvas, de recetas o "
            f"navegador): no aparecen aquí ni en su XML, y cualquier importación encima de la pantalla los borra. "
            f"Se cambian en TIA.")


def leer_pantalla(xml: str | bytes) -> PantallaHmi:
    raiz = _parsear(xml)
    nodo = next((e for e in raiz.iter() if isinstance(e.tag, str) and local(e) in _RAICES_PANTALLA), None)
    if nodo is None:
        raise ValueError("El XML no es una pantalla, plantilla o popup HMI de SimaticML.")
    attrs = hijo(nodo, "AttributeList")
    pantalla = PantallaHmi(
        tipo=local(nodo).removeprefix(_PREFIJO_OBJETO), nombre=texto(attrs, "Name"),
        numero=texto(attrs, "Number"), ancho=_entero(texto(attrs, "Width")), alto=_entero(texto(attrs, "Height")),
        fondo=texto(attrs, "BackColor"), plantilla=_enlace(nodo, "Template"), sin_exportar=sin_exportar(xml))
    for obj, capa in _objetos_de(nodo):
        objeto = _leer_objeto(obj)
        objeto.capa = capa
        pantalla.objetos.append(objeto)
    for directo in hijos_todos(hijo(nodo, "ObjectList")):
        if local(directo) == "Hmi.Event.Event":
            pantalla.eventos.append(_leer_evento(directo))
        elif local(directo) == "Hmi.Screen.SoftKey":
            atributos = hijo(directo, "AttributeList")
            pantalla.teclas.append(TeclaHmi(
                nombre=texto(atributos, "ObjectName"), codigo=texto(atributos, "KeyCode"),
                es_global=texto(atributos, "GlobalAssignment") == "true",
                eventos=[_leer_evento(e) for e in hijos_todos(hijo(directo, "ObjectList"))
                         if local(e) == "Hmi.Event.Event"]))
    return pantalla


def _objetos_de(nodo: Elemento) -> Iterator[tuple[Elemento, int]]:
    """(objeto, capa) de la pantalla: cuelgan de las capas (Hmi.Screen.ScreenLayer, CompositionName='Layers')."""
    for capa in hijos_todos(hijo(nodo, "ObjectList")):
        if local(capa) != "Hmi.Screen.ScreenLayer":
            if local(capa).startswith(_PREFIJO_OBJETO) and capa.get("CompositionName") == "ScreenItems":
                yield capa, 0
            continue
        indice = _entero(texto(hijo(capa, "AttributeList"), "Index"))
        for e in hijos_todos(hijo(capa, "ObjectList")):
            if local(e).startswith(_PREFIJO_OBJETO) and e.get("CompositionName") == "ScreenItems":
                yield e, indice


def hijos_todos(padre: Elemento | None) -> list[Elemento]:
    return [e for e in padre if isinstance(e.tag, str)] if padre is not None else []


def _leer_objeto(nodo: Elemento) -> ObjetoHmi:
    attrs = hijo(nodo, "AttributeList")
    valores = {local(a): (a.text or "").strip() for a in hijos_todos(attrs)}
    objeto = ObjetoHmi(
        tipo=local(nodo).removeprefix(_PREFIJO_OBJETO), nombre=valores.get("ObjectName", ""),
        x=_entero(valores.get("Left")), y=_entero(valores.get("Top")),
        ancho=_entero(valores.get("Width")), alto=_entero(valores.get("Height")),
        atributos={k: v for k, v in valores.items() if k in _ATRIBUTOS_RESUMEN and v},
        crudos=valores,
    )
    objetos = hijo(nodo, "ObjectList")
    objeto.texto = _texto_visible(objetos)
    objeto.fuente = _fuente(objetos)
    for multilingue in hijos(objetos, "MultilingualText"):
        objeto.textos[multilingue.get("CompositionName") or ""] = {
            texto(hijo(item, "AttributeList"), "Culture"): texto_de(hijo(hijo(item, "AttributeList"), "Text")).strip()
            for item in multilingue.iter("{*}MultilingualTextItem", "MultilingualTextItem")}
    for enlace in hijos_todos(hijo(nodo, "LinkList")):
        nombre = texto(enlace, "Name")
        if nombre:
            objeto.tags.append(f"{local(enlace)}={nombre}")
            objeto.enlaces[local(enlace)] = nombre
    for hijo_obj in hijos_todos(objetos):
        etiqueta = local(hijo_obj)
        if etiqueta == "Hmi.Event.Event":
            objeto.eventos.append(_leer_evento(hijo_obj))
        elif etiqueta == "Hmi.Screen.Property":
            variable = next((texto(t, "Name") for t in hijo_obj.iter("{*}Tag", "Tag") if texto(t, "Name")), "")
            objeto.propiedades[texto(hijo(hijo_obj, "AttributeList"), "Name")] = variable
            if variable:
                objeto.tags.append(f"{texto(hijo(hijo_obj, 'AttributeList'), 'Name')}={variable}")
                objeto.variables.append(variable)
        elif etiqueta.startswith("Hmi.Dynamic."):
            objeto.animaciones.append(_leer_animacion(hijo_obj))
            if etiqueta == "Hmi.Dynamic.VisibilityAnimation":
                a = hijo(hijo_obj, "AttributeList")
                objeto.visible_en = (_decimal(texto(a, "RangeStart"), 1), _decimal(texto(a, "RangeEnd"), 1),
                                     texto(a, "Visible") != "false")
            objeto.variables += [texto(t, "Name") for t in hijo_obj.iter("{*}Tag", "Tag") if texto(t, "Name")]
            for rango in hijo_obj.iter("{*}Hmi.Dynamic.Range", "Hmi.Dynamic.Range"):
                limites = {local(x): (x.text or "") for x in hijos_todos(hijo(rango, "AttributeList"))}
                objeto.rangos.append((limites.get("LowerLimit", ""), limites.get("BackColor", ""),
                                      limites.get("ForeColor", "")))
    return objeto


def _decimal(valor: str, por_defecto: float) -> float:
    try:
        return float(valor)
    except ValueError:
        return por_defecto


def _leer_evento(nodo: Elemento) -> Evento:
    evento = Evento(texto(hijo(nodo, "AttributeList"), "Name"))
    for entrada in nodo.iter("{*}Hmi.Event.FunctionListEntry", "Hmi.Event.FunctionListEntry"):
        nombre = texto(hijo(entrada, "AttributeList"), "Name")
        parametros = []
        for p in entrada.iter("{*}Hmi.Event.FunctionListEntryParameter", "Hmi.Event.FunctionListEntryParameter"):
            destino = _enlace(p, "Value") or funciones.referido(p)
            valor = destino or texto(hijo(p, "AttributeList"), "Value")
            if valor:
                parametros.append(valor)
            if hijo(p, "LinkList") is not None:
                evento.destinos.append((nombre, texto(hijo(p, "AttributeList"), "Name"), destino))
        evento.funciones.append(f"{nombre}({', '.join(parametros)})")
    return evento


def _leer_animacion(nodo: Elemento) -> str:
    tipo = local(nodo).removeprefix("Hmi.Dynamic.").removesuffix("Animation")
    tags = [texto(t, "Name") for t in nodo.iter("{*}Tag", "Tag") if texto(t, "Name")]
    rangos = []
    for rango in nodo.iter("{*}Hmi.Dynamic.AppearanceRange", "Hmi.Dynamic.AppearanceRange"):
        a = {local(x): (x.text or "") for x in hijos_todos(hijo(rango, "AttributeList"))}
        rangos.append(f"{a.get('Range', '?')}:{a.get('BackColor', '')}")
    detalle = f" {' '.join(rangos)}" if rangos else ""
    return f"{tipo}({', '.join(tags)}){detalle}"


def _texto_visible(objetos: Elemento | None) -> str:
    """Texto del objeto (Text, TextOff/TextOn de botones) sin las etiquetas <body><p>."""
    partes = []
    for mt in hijos(objetos, "MultilingualText"):
        if mt.get("CompositionName") not in ("Text", "TextOff", "TextOn", "Text Off", "Text On"):
            continue
        for item in mt.iter("{*}Text", "Text"):
            contenido = texto_de(item).strip()
            if contenido and contenido != "Text":
                partes.append(contenido)
                break
    return " / ".join(dict.fromkeys(partes))


def texto_de(nodo: Elemento | None) -> str:
    """El texto de un <Text> de TIA: los <br/> son saltos de línea."""
    if nodo is None:
        return ""
    partes = [nodo.text or ""]
    for hijo_texto in nodo:
        if isinstance(hijo_texto.tag, str):
            partes.append("\n" if local(hijo_texto) == "br" else texto_de(hijo_texto))
        partes.append(hijo_texto.tail or "")
    return "".join(partes)


def _fuente(objetos: Elemento | None) -> str:
    """La fuente del texto del objeto (`Font`); si no tiene una con ese nombre, la primera."""
    fuentes = hijos(objetos, "Hmi.Globalization.MultiLingualFont") if objetos is not None else []
    del_texto = [f for f in fuentes if f.get("CompositionName") == "Font"] or fuentes
    for item in (del_texto[0].iter("{*}Hmi.Globalization.FontItem", "Hmi.Globalization.FontItem")
                 if del_texto else []):
        a = hijo(item, "AttributeList")
        return f"{texto(a, 'FontFamily')} {texto(a, 'FontSize')} {texto(a, 'FontStyle')}".strip()
    return ""


def _enlace(nodo: Elemento, nombre_enlace: str) -> str:
    enlaces = hijo(nodo, "LinkList")
    destino = hijo(enlaces, nombre_enlace)
    return texto(destino, "Name") if destino is not None else ""



def pantalla_como_texto(p: PantallaHmi) -> str:
    lineas = [f"{p.tipo} '{p.nombre}' n.º {p.numero}  {p.ancho}x{p.alto}  fondo={p.fondo}"
              + (f"  plantilla={p.plantilla}" if p.plantilla else "")]
    if p.sin_exportar:
        lineas.append(f"  ATENCIÓN: {aviso_sin_exportar(p.sin_exportar)}")
    lineas += [f"  evento de pantalla {e.nombre}: {'; '.join(e.funciones)}" for e in p.eventos]
    for tecla in p.teclas:
        uso = "; ".join(f"{e.nombre}: {'; '.join(e.funciones)}" for e in tecla.eventos)
        lineas.append(f"  tecla {tecla.nombre.removeprefix('Softkey_')}: "
                      + (uso or ("asignación global" if tecla.es_global else "sin función en esta pantalla")))
    for o in sorted(p.objetos, key=lambda o: (o.capa, o.y, o.x)):
        extra = ", ".join(f"{k}={v}" for k, v in o.atributos.items())
        linea = f"  {o.tipo:<16} {o.nombre:<22} ({o.x},{o.y}) {o.ancho}x{o.alto}"
        if o.capa:
            linea += f"  capa {o.capa}"
        if o.texto:
            linea += f'  "{o.texto}"'
        if o.fuente:
            linea += f"  [{o.fuente}]"
        if extra:
            linea += f"  {extra}"
        lineas.append(linea)
        lineas += [f"      evento {e.nombre}: {'; '.join(e.funciones)}" for e in o.eventos]
        lineas += [f"      anim {a}" for a in o.animaciones]
        if o.tags:
            lineas.append(f"      enlaces {', '.join(o.tags)}")
    return "\n".join(lineas)


# --------------------------------------------------------------------------- tags
def leer_tabla_tags(xml: str | bytes) -> tuple[str, list[TagHmi]]:
    raiz = _parsear(xml)
    tabla = next((e for e in raiz.iter() if isinstance(e.tag, str) and local(e) == "Hmi.Tag.TagTable"), None)
    if tabla is None:
        raise ValueError("El XML no es una tabla de tags HMI.")
    nombre_tabla = texto(hijo(tabla, "AttributeList"), "Name")
    resultado = []
    for tag in tabla.iter("{*}Hmi.Tag.Tag", "Hmi.Tag.Tag"):
        a = hijo(tag, "AttributeList")
        resultado.append(TagHmi(
            nombre=texto(a, "Name"), tipo=_enlace(tag, "DataType"), conexion=_enlace(tag, "Connection"),
            tag_plc=_enlace(tag, "ControllerTag"), acceso=texto(a, "AddressAccessMode"),
            direccion=texto(a, "LogicalAddress"), ciclo=_enlace(tag, "AcquisitionCycle"),
            adquisicion=texto(a, "AcquisitionTriggerMode")))
    return nombre_tabla, resultado


def tabla_tags_como_texto(nombre: str, tags: list[TagHmi]) -> str:
    lineas = [f"Tabla de tags HMI '{nombre}' ({len(tags)})"]
    for t in tags:
        origen = f"{t.conexion} -> {t.tag_plc or t.direccion}" if t.conexion else "interno"
        lineas.append(f"  {t.nombre:<28} {t.tipo:<10} {origen}  [{t.ciclo}]")
    return "\n".join(lineas)


def leer_lista_textos(xml: str | bytes) -> tuple[str, list[tuple[str, str, str]]]:
    """(nombre, [(desde, hasta, texto)]) de una lista de textos HMI exportada."""
    raiz = _parsear(xml)
    lista = next((e for e in raiz.iter() if isinstance(e.tag, str) and local(e) == "Hmi.TextGraphicList.TextList"),
                 None)
    if lista is None:
        raise ValueError("El XML no es una lista de textos HMI.")
    entradas = []
    for entrada in lista.iter("{*}Hmi.TextGraphicList.TextListEntry", "Hmi.TextGraphicList.TextListEntry"):
        a = hijo(entrada, "AttributeList")
        entradas.append((texto(a, "From"), texto(a, "To"), _texto_visible(hijo(entrada, "ObjectList"))))
    return texto(hijo(lista, "AttributeList"), "Name"), entradas


def leer_lista_graficos(xml: str | bytes) -> tuple[str, list[tuple[str, str, str]]]:
    """(nombre, [(desde, hasta, imagen)]) de una lista de gráficos HMI exportada."""
    raiz = _parsear(xml)
    lista = next((e for e in raiz.iter() if isinstance(e.tag, str)
                  and local(e) == "Hmi.TextGraphicList.GraphicList"), None)
    if lista is None:
        raise ValueError("El XML no es una lista de gráficos HMI.")
    entradas = []
    for entrada in lista.iter("{*}Hmi.TextGraphicList.GraphicListEntry", "Hmi.TextGraphicList.GraphicListEntry"):
        a = hijo(entrada, "AttributeList")
        entradas.append((texto(a, "From"), texto(a, "To"), _enlace(entrada, "Picture")))
    return texto(hijo(lista, "AttributeList"), "Name"), entradas


def lista_textos_como_texto(nombre: str, entradas: list[tuple[str, str, str]], de: str = "textos") -> str:
    lineas = [f"Lista de {de} HMI '{nombre}' ({len(entradas)})"]
    for desde, hasta, contenido in entradas:
        rango = desde if desde == hasta or not hasta else f"{desde}..{hasta}"
        lineas.append(f"  {rango:>8} = {contenido}")
    return "\n".join(lineas)


# --------------------------------------------------------------------------- internos
def nombres_de_documento(xml: str | bytes) -> list[str]:
    """Nombres de los objetos que trae un documento de exportación (pantallas, tablas, listas...)."""
    nombres = []
    for nodo in _parsear(xml):
        if isinstance(nodo.tag, str) and hijo(nodo, "AttributeList") is not None:
            nombre = texto(hijo(nodo, "AttributeList"), "Name")
            if nombre:
                nombres.append(nombre)
    return nombres


def _parsear(xml: str | bytes) -> Elemento:
    datos = xml.encode("utf-8") if isinstance(xml, str) else xml
    return etree.fromstring(datos.lstrip(b"\xef\xbb\xbf"))


def _entero(valor: str | None) -> int:
    try:
        return int(float(valor or 0))
    except ValueError:
        return 0

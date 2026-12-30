"""Generador de SimaticML HMI (WinCC Basic V17): pantallas, plantillas, tablas de variables y listas de textos.

Las pantallas se describen con un dict/JSON y se construyen clonando PROTOTIPOS neutros sacados de exportaciones
reales de V17 (`extraccion.py`): ningún formato se inventa. Ejemplo:

    {"nombre": "Principal", "numero": 1, "fondo": "0, 0, 0", "ancho": 800, "alto": 480,
     "al_abrir": [["SetBit", "Pantalla_Abierta"]],
     "teclas": [{"tecla": "F1", "al_pulsar": [["ActivateScreen", "Inicio"]]}],
     "objetos": [
       {"tipo": "rectangulo", "x": 127, "y": 0, "ancho": 353, "alto": 271, "fondo": "247, 243, 247"},
       {"tipo": "texto", "x": 133, "y": 0, "ancho": 343, "alto": 48, "texto": "ARRANQUE Y PARO",
        "fuente": {"tamano": 36, "estilo": "Bold, Italic"}, "color": "49, 52, 74"},
       {"tipo": "boton", "nombre": "Btn_Marcha", "x": 140, "y": 180, "ancho": 100, "alto": 40,
        "texto": "MARCHA", "fondo": "0, 160, 0",
        "al_pulsar": [["SetBit", "Cmd_Marcha"]], "al_soltar": [["ResetBit", "Cmd_Marcha"]]},
       {"tipo": "circulo", "x": 300, "y": 100, "ancho": 33, "alto": 33,
        "apariencia": {"tag": "Motor_En_Marcha", "rangos": [[0, "51, 51, 51"], [1, "0, 255, 0"]]}},
       {"tipo": "campo_es", "tag": "Estado", "x": 300, "y": 150, "ancho": 60, "alto": 30, "formato": "999"},
       {"tipo": "barra", "tag": "Nivel", "minimo": 0, "maximo": 100, "x": 20, "y": 60, "ancho": 60, "alto": 200},
       {"tipo": "visor_grafico", "imagen": "Logo", "x": 0, "y": 0, "ancho": 120, "alto": 48},
       {"tipo": "linea", "x1": 147, "y1": 44, "x2": 434, "y2": 44, "color": "255, 203, 0", "grosor": 3}]}

Lo que vale para cualquier objeto:
  - `atributos`: {"NombreEnTIA": valor} cambia cualquier atributo que exista en el prototipo del objeto.
  - `enlaces`: {"Picture": "Imagen"} enlaza por nombre con otro objeto del panel (imagen, lista, autorización).
  - `propiedades`: {"ProcessValue": "Variable"} conecta una propiedad a una variable.
  - eventos `al_click`, `al_pulsar`, `al_soltar`, `al_cambiar` (o `eventos`: {"NombreEnTIA": [...]}) con una lista
    de [función de sistema, argumentos...] (`funciones.py`).
  - animaciones `apariencia`, `visible_si`, `mover_x`, `mover_y`.
  - `capa` (0 a 31) y `textos`: {"HelpText": "..."}; un texto puede ser {"es-MX": "...", "en-US": "..."}.

Lo que no se haya visto todavía en una exportación real se genera igual, con la misma regla, y queda anotado en
los avisos del resultado (`Generado.avisos`) para que se compruebe en TIA.
"""
from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from lxml import etree

from . import extraccion, funciones

CULTURAS_POR_DEFECTO = ("es-MX", "en-US")
FUENTE_POR_DEFECTO = "Tahoma"

TIPOS = {  # tipo en la especificación -> nombre del objeto en TIA (y de su prototipo)
    "rectangulo": "Rectangle", "texto": "TextField", "boton": "Button", "circulo": "Circle",
    "campo_es": "IOField", "campo_simbolico": "SymbolicIOField", "fecha_hora": "DateTimeField", "linea": "Line",
    "barra": "Bar", "visor_grafico": "GraphicView",
}
_NO_SON_OBJETOS = (*extraccion.RAICES, "SoftKey")
EVENTOS = {"al_click": "Click", "al_pulsar": "Press", "al_soltar": "Release", "al_cambiar": "Change"}
EVENTOS_PROPIOS = {"SoftKey": {"al_pulsar": "KeyDown", "al_soltar": "KeyUp"},
                    "Screen": {"al_abrir": "GenerateScreen", "al_cerrar": "ClearScreen"}, "ScreenTemplate": {}}
# Lo visto en exportaciones reales de TIA V17, por clase de objeto. Lo demás se genera con aviso.
EVENTOS_VISTOS = {"Button": ("Click", "Press", "Release"), "SymbolicIOField": ("Change",),
                  "Screen": ("GenerateScreen", "ClearScreen"), "SoftKey": ("KeyDown",)}
SIN_EVENTOS = ("IOField",)      # TIA V17 rechaza la importación: su composición de eventos es de solo lectura
ENLACES_VISTOS = {"Button": ("Authorization", "PictureOff", "PictureOn"), "GraphicView": ("Picture",),
                  "SymbolicIOField": ("TextList",)}
PROPIEDADES_VISTAS = {clase: ("ProcessValue",) for clase in ("Bar", "IOField", "SymbolicIOField", "DateTimeField")}
TECLAS_VISTAS = (1, 2, 3, 4)
_CODIGO_F1 = 220
_CAPAS = range(32)
# Valores neutros por clase (los prototipos conservan colores de la exportación de origen); la especificación manda.
_POR_DEFECTO = {
    "Button": {"BackFillStyle": "Solid", "BackColor": "233, 232, 232", "ForeColor": "0, 0, 0"},
    "IOField": {"BackColor": "255, 255, 255", "ForeColor": "0, 0, 0", "BorderWidth": "1"},
    "SymbolicIOField": {"BackColor": "255, 255, 255", "ForeColor": "0, 0, 0", "BorderWidth": "1"},
    # DisplaySystemTime=true: muestra la hora del panel (sin tag de proceso; si no, TIA avisa "process tag missing").
    "DateTimeField": {"BackColor": "255, 255, 255", "ForeColor": "0, 0, 0", "BorderWidth": "0", "Mode": "Output",
                      "BackFillStyle": "Transparent", "DisplaySystemTime": "true"},
    "Circle": {"BackColor": "128, 128, 128"},
    "TextField": {"BackFillStyle": "Transparent", "ForeColor": "0, 0, 0"},
    "Bar": {"BackColor": "255, 255, 255", "BarBackColor": "224, 224, 224", "ForeColor": "0, 112, 192",
            "BorderBackColor": "255, 255, 255", "BorderColor": "128, 128, 128", "BorderWidth": "1",
            "CornerRadius": "0", "ScaleColor": "0, 0, 0", "BarOrientation": "Up", "ScalePosition": "LeftUp",
            "SegmentColoring": "Entire"},
}
_CON_TEXTO = ("Button", "TextField", "IOField", "SymbolicIOField", "DateTimeField")
_CON_VALOR = ("IOField", "SymbolicIOField", "Bar")      # no sirven sin una variable de proceso
_MODOS = {"salida": "Output", "entrada": "Input", "entrada_salida": "InOutput"}
_MOVIMIENTOS = {"mover_x": ("HorizontalMovementAnimation", "X", "Left"),
                "mover_y": ("VerticalMovementAnimation", "Y", "Top")}
_TEXTOS_CON_FORMATO = ("Text", "TextOff", "TextOn")      # llevan <body><p>, también vacíos; los demás, texto llano
_ALINEACIONES = {"izquierda": "Left", "centro": "Center", "derecha": "Right"}
_IDENTIFICADOR = re.compile(r"^[A-Za-z][A-Za-z0-9_.]*$")
_NO_LIBRES = ("ObjectName", "Name")
# Variables HMI. tipo del PLC -> (tipo en el panel, longitud). Cada uno importado y compilado en TIA V17 (panel
# Basic): un panel Basic no tiene Time, Char ni String, así que un tiempo va como DInt (ms) y un texto como WString.
# Con un tipo de panel que no existe TIA rechaza la tabla y SE CIERRA ("The HMI data type Time was not found").
_TIPOS_TAG = {
    "Bool": ("Bool", 1), "Byte": ("USInt", 1), "Word": ("UInt", 2), "Int": ("Int", 2), "UInt": ("UInt", 2),
    "DInt": ("DInt", 4), "DTL": ("DateTime", 12), "DateTime": ("DateTime", 8), "WString": ("WString", 254),
    "SInt": ("SInt", 1), "USInt": ("USInt", 1), "Char": ("WString", 1), "UDInt": ("UDInt", 4), "DWord": ("UDInt", 4),
    "Real": ("Real", 4), "LReal": ("LReal", 8), "Time": ("DInt", 4), "String": ("WString", 254),
}
# Los números reales llevan su propia codificación: con "Binary" TIA rechaza la variable ("Coding is not possible
# for used data type") y se cierra. "IEEE754Float" es lo que exporta TIA.
_CODIFICACION = {"Real": "IEEE754Float", "LReal": "IEEE754Float"}
_ADQUISICION = {"visible": "Visible", "continua": "Continuous"}


class EspecificacionHmiInvalida(ValueError):
    """La especificación JSON de una pantalla/tabla HMI no es válida (mensaje en español)."""


@dataclass(frozen=True)
class Generado:
    """Un documento SimaticML y lo que lleva sin evidencia de una exportación real (para comprobarlo en TIA)."""
    xml: str
    avisos: tuple[str, ...] = ()
    nombre: str = ""

    def nota(self) -> str:
        if not self.avisos:
            return ""
        return ("\nSin exportación real que lo confirme todavía (si TIA lo rechaza, el mensaje dirá qué): "
                + "; ".join(self.avisos) + ".")


@dataclass
class _Contexto:
    culturas: tuple[str, ...]
    catalogo: Mapping[str, tuple[str, ...]] | None = None
    avisos: list[str] = field(default_factory=list)

    def avisar(self, texto: str) -> None:
        if texto not in self.avisos:
            self.avisos.append(texto)

    def generado(self, raiz) -> Generado:
        nombre = raiz.findtext("AttributeList/Name") or ""
        return Generado(_documento(raiz), tuple(dict.fromkeys(self.avisos)), nombre)


# --------------------------------------------------------------------------- pantallas y plantillas
def generar_pantalla(especificacion: dict, culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO,
                     catalogo: Mapping[str, tuple[str, ...]] | None = None) -> Generado:
    """`catalogo`: {función de sistema: nombres de sus parámetros} leído de la ayuda de WinCC instalada; sin él
    solo se aceptan las funciones de `funciones.VISTAS`."""
    ctx = _Contexto(tuple(culturas), catalogo)
    return ctx.generado(_raiz(especificacion, "Screen", ctx))


def generar_plantilla(especificacion: dict, culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO,
                      catalogo: Mapping[str, tuple[str, ...]] | None = None) -> Generado:
    """Una plantilla: lo que se repite en las pantallas que la usan (cabecera, navegación, teclas)."""
    ctx = _Contexto(tuple(culturas), catalogo)
    return ctx.generado(_raiz(especificacion, "ScreenTemplate", ctx))


def pantalla_xml(especificacion: dict, culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO,
                 catalogo: Mapping[str, tuple[str, ...]] | None = None) -> str:
    return generar_pantalla(especificacion, culturas, catalogo).xml


def elemento_por_defecto(spec: dict, clase: str | None = None) -> etree._Element:
    """El objeto que sale de `spec` (o la raíz, con `clase` = "Screen" o "ScreenTemplate"). El lector lo usa para
    saber qué atributos de una pantalla real difieren de lo que el generador pone por sí solo."""
    ctx = _Contexto(CULTURAS_POR_DEFECTO)
    if clase in extraccion.RAICES:
        return _raiz(spec, clase, ctx)
    return _objeto(spec, 1, set(), ctx)


def tipos_disponibles() -> list[str]:
    """Tipos de objeto que se pueden pedir: los que tienen nombre en español y los aprendidos (nombre de TIA)."""
    con_prototipo = set(extraccion.disponibles())
    propios = [tipo for tipo, clase in TIPOS.items() if clase in con_prototipo]
    return propios + sorted(con_prototipo - set(TIPOS.values()))


def _raiz(especificacion: dict, clase: str, ctx: _Contexto) -> etree._Element:
    que = "pantalla" if clase == "Screen" else "plantilla"
    nombre = _requerido(especificacion, "nombre", que)
    que = f"{que} '{nombre}'"
    raiz = _prototipo(clase)
    attrs = raiz.find("AttributeList")
    _poner(attrs, "Name", str(nombre))
    if clase == "Screen":
        _poner(attrs, "Number", str(int(especificacion.get("numero", 1))))
        _poner(attrs, "BackColor", _color(especificacion.get("fondo", "0, 0, 0")))
    elif "fondo" in especificacion:
        _poner(attrs, "BackColor", _color(especificacion["fondo"]))
    # Tamaño del panel: KTP400 = 480x272 (prototipo), KTP700 y KTP900 = 800x480, KTP1200 = 1280x800.
    for clave, atributo in (("ancho", "Width"), ("alto", "Height")):
        if clave in especificacion:
            _poner(attrs, atributo, str(int(especificacion[clave])))
    _atributos_libres(attrs, especificacion.get("atributos"), que)
    enlaces = dict(especificacion.get("enlaces") or {})
    if especificacion.get("plantilla"):
        enlaces["Template"] = especificacion["plantilla"]
    _enlaces(raiz, enlaces, clase, que, ctx)
    _ajustar_textos_culturas(raiz, ctx.culturas)
    lista = raiz.find("ObjectList")
    _repartir_en_capas(lista, especificacion.get("objetos", []), ctx)
    lista.extend(_eventos(especificacion, clase, que, ctx))
    lista.extend(_teclas(especificacion.get("teclas", []), clase, que, ctx))
    _ordenar(lista)
    return raiz


def _repartir_en_capas(lista, objetos: list[dict], ctx: _Contexto) -> None:
    base = lista.find("Hmi.Screen.ScreenLayer")
    vacia = copy.deepcopy(base)
    usados: set[str] = set()
    por_capa: dict[int, list] = {0: []}
    for indice, spec in enumerate(objetos, start=1):
        capa = spec.get("capa", 0)
        if isinstance(capa, bool) or not isinstance(capa, int) or capa not in _CAPAS:
            raise EspecificacionHmiInvalida(f"Objeto {indice}: `capa` debe ser un número de 0 a 31.")
        por_capa.setdefault(capa, []).append(_objeto(spec, indice, usados, ctx))
    for capa in sorted(por_capa):
        nodo = base
        if capa != 0:
            nodo = copy.deepcopy(vacia)
            _poner(nodo.find("AttributeList"), "Index", str(capa))
            lista.append(nodo)
            ctx.avisar(f"capa {capa}: solo se ha visto la capa 0 en exportaciones reales")
        nodo.find("ObjectList").extend(por_capa[capa])


def _objeto(spec: dict, indice: int, usados: set[str], ctx: _Contexto) -> etree._Element:
    clase = _clase(spec, indice)
    obj = _prototipo(clase)
    attrs = obj.find("AttributeList")
    nombre = spec.get("nombre") or f"{clase}_{indice}"
    if nombre in usados:
        raise EspecificacionHmiInvalida(f"Nombre de objeto repetido en la pantalla: '{nombre}'.")
    usados.add(nombre)
    que = f"objeto '{nombre}'"
    _poner(attrs, "ObjectName", nombre)
    for atributo, valor in _POR_DEFECTO.get(clase, {}).items():
        _poner(attrs, atributo, valor, solo_si_existe=True)
    _geometria(attrs, spec, clase)
    _colores_y_bordes(attrs, spec, clase)
    lista = obj.find("ObjectList")
    if lista is None:
        lista = etree.SubElement(obj, "ObjectList")
    _ajustar_textos_culturas(obj, ctx.culturas)
    _ajustar_fuente(lista, spec.get("fuente"), ctx.culturas)
    _textos(lista, spec, clase, que, ctx)
    _propios(attrs, spec, clase)
    _atributos_libres(attrs, spec.get("atributos"), f"{que} ({clase})")
    _enlaces(obj, _enlaces_de(spec, clase, que), clase, que, ctx)
    lista.extend(_animaciones(spec, clase, attrs))
    lista.extend(_eventos(spec, clase, que, ctx))
    for propiedad, tag in _propiedades_de(spec, clase, que).items():
        if propiedad not in PROPIEDADES_VISTAS.get(clase, ()):
            ctx.avisar(f"{que}: propiedad '{propiedad}' de {clase} conectada a una variable")
        lista.append(_propiedad(propiedad, str(tag)))
    _ordenar(lista)
    if len(lista) == 0:
        obj.remove(lista)
    return obj


def _clase(spec: dict, indice: int) -> str:
    tipo = spec.get("tipo")
    clase = TIPOS.get(tipo, tipo) if isinstance(tipo, str) else None
    if clase is None or clase in _NO_SON_OBJETOS or not extraccion.existe(clase):
        raise EspecificacionHmiInvalida(
            f"Objeto {indice}: tipo '{tipo}' no soportado. Tipos: {', '.join(tipos_disponibles())}. Para otro "
            f"objeto de TIA (interruptor, elipse, polilínea, campo E/S gráfico...), dibújalo una vez en una "
            f"pantalla y apréndelo con tia_hmi action='aprender_objetos'; después se pide con su nombre de TIA.")
    return clase


def _propios(attrs, spec: dict, clase: str) -> None:
    """Claves en español propias de cada clase de objeto."""
    if clase in ("IOField", "SymbolicIOField"):
        _poner(attrs, "Mode", _MODOS.get(spec.get("modo", "salida"), spec.get("modo", "Output")))
    if clase == "IOField" and "formato" in spec:
        _poner(attrs, "FormatPattern", str(spec["formato"]))
        _poner(attrs, "FieldLength", str(len(str(spec["formato"]))))
    if clase == "DateTimeField":
        _poner(attrs, "ShowDate", _bool(spec.get("fecha", True)))
        _poner(attrs, "ShowTime", _bool(spec.get("hora", True)))
        if spec.get("tag"):
            _poner(attrs, "DisplaySystemTime", "false")
    if clase == "Button":
        if spec.get("modo") == "invisible":
            _poner(attrs, "Mode", "Invisible")
        elif "texto" in spec:
            _poner(attrs, "Mode", "Text")
        elif spec.get("imagen"):
            _poner(attrs, "Mode", "Graphic")
    if clase == "Bar":
        for clave, atributo in (("minimo", "MinimumValue"), ("maximo", "MaximumValue")):
            if clave in spec:
                _poner(attrs, atributo, _numero(spec[clave]))


def _enlaces_de(spec: dict, clase: str, que: str) -> dict:
    enlaces = {}
    if clase == "SymbolicIOField":
        enlaces["TextList"] = _requerido(spec, "lista", que)
    if spec.get("imagen"):
        enlaces["PictureOff" if clase == "Button" else "Picture"] = spec["imagen"]
    if spec.get("imagen_on"):
        enlaces["PictureOn"] = spec["imagen_on"]
    if spec.get("autorizacion"):
        enlaces["Authorization"] = spec["autorizacion"]
    enlaces.update(spec.get("enlaces") or {})
    return enlaces


def _propiedades_de(spec: dict, clase: str, que: str) -> dict:
    propiedades = {}
    if clase in _CON_VALOR:
        propiedades["ProcessValue"] = _requerido(spec, "tag", que)
    elif spec.get("tag"):
        propiedades["ProcessValue"] = spec["tag"]
    propiedades.update(spec.get("propiedades") or {})
    return propiedades


def _geometria(attrs, spec: dict, clase: str) -> None:
    if clase == "Line":
        _geometria_linea(attrs, spec)
        return
    for clave, atributo in (("x", "Left"), ("y", "Top"), ("ancho", "Width"), ("alto", "Height")):
        if clave in spec:
            _poner(attrs, atributo, str(int(spec[clave])))
    if clase == "Circle":
        _poner(attrs, "Radius", str(int(spec.get("radio", min(spec.get("ancho", 33), spec.get("alto", 33)) // 2))))


def _geometria_linea(attrs, spec: dict) -> None:
    try:
        x1, y1, x2, y2 = (int(spec[k]) for k in ("x1", "y1", "x2", "y2"))
    except KeyError as e:
        raise EspecificacionHmiInvalida(f"Una línea necesita x1, y1, x2, y2 (falta {e}).") from e
    for nombre, valor in (("StartLeft", x1), ("StartTop", y1), ("EndLeft", x2), ("EndTop", y2),
                          ("Left", min(x1, x2)), ("Top", min(y1, y2)),
                          ("Width", abs(x2 - x1)), ("Height", abs(y2 - y1))):
        _poner(attrs, nombre, str(valor))
    if "color" in spec:
        _poner(attrs, "Color", _color(spec["color"]))
    if "grosor" in spec:
        _poner(attrs, "LineWidth", str(int(spec["grosor"])))


def _colores_y_bordes(attrs, spec: dict, clase: str) -> None:
    if "fondo" in spec:
        _poner(attrs, "BackColor", _color(spec["fondo"]), solo_si_existe=True)
        _poner(attrs, "BackFillStyle", "Solid", solo_si_existe=True)
    if spec.get("transparente"):
        _poner(attrs, "BackFillStyle", "Transparent", solo_si_existe=True)
    if "color" in spec and clase != "Line":
        _poner(attrs, "ForeColor", _color(spec["color"]), solo_si_existe=True)
    if "borde" in spec:
        _poner(attrs, "BorderColor", _color(spec["borde"]), solo_si_existe=True)
    if "grosor_borde" in spec:
        _poner(attrs, "BorderWidth", str(int(spec["grosor_borde"])), solo_si_existe=True)
    if "radio_esquina" in spec:
        _poner(attrs, "CornerRadius", str(int(spec["radio_esquina"])), solo_si_existe=True)
    if clase == "Rectangle":
        # El rectángulo usa RoundCornerWidth/Height (el prototipo trae 10x15 del export de origen): 0 = recto.
        radio = str(int(spec.get("radio_esquina", 0)))
        _poner(attrs, "RoundCornerWidth", radio, solo_si_existe=True)
        _poner(attrs, "RoundCornerHeight", radio, solo_si_existe=True)
    if "alineacion" in spec:
        _poner(attrs, "HorizontalAlignment", _ALINEACIONES.get(spec["alineacion"], spec["alineacion"]),
               solo_si_existe=True)
    if clase == "Button":
        # Sin degradado: color plano (diseño moderno).
        for nombre in ("UseFirstGradient", "UseSecondGradient"):
            _poner(attrs, nombre, "false", solo_si_existe=True)


def _atributos_libres(attrs, libres: dict | None, que: str) -> None:
    """`atributos`: cualquier atributo que el prototipo ya traiga. Uno que no exista se rechaza: no se inventa."""
    for nombre, valor in (libres or {}).items():
        if nombre in _NO_LIBRES:
            raise EspecificacionHmiInvalida(f"{que}: el nombre se da con la clave `nombre`, no en `atributos`.")
        if attrs.find(nombre) is None:
            raise EspecificacionHmiInvalida(
                f"{que} no tiene el atributo '{nombre}'. Tiene: {', '.join(sorted(a.tag for a in attrs))}.")
        if isinstance(valor, bool):
            texto = _bool(valor)
        elif isinstance(valor, (list, tuple)):
            texto = _color(valor)
        else:
            texto = str(valor)
        _poner(attrs, nombre, texto)


def _enlaces(objeto, enlaces: dict, clase: str, que: str, ctx: _Contexto) -> None:
    pedidos = {nombre: destino for nombre, destino in enlaces.items() if destino}
    if not pedidos:
        return
    lista = objeto.find("LinkList")
    if lista is None:
        lista = etree.Element("LinkList")
        objeto.insert(1, lista)  # después de AttributeList
    for nombre in sorted(pedidos):
        if not _IDENTIFICADOR.match(str(nombre)):
            raise EspecificacionHmiInvalida(f"{que}: '{nombre}' no es un nombre de enlace de TIA.")
        _enlace_simple(lista, nombre, str(pedidos[nombre]))
        if nombre not in ENLACES_VISTOS.get(clase, ()):
            ctx.avisar(f"{que}: enlace '{nombre}' en {clase}")


def _ordenar(lista) -> None:
    """TIA exporta lo que cuelga de un objeto por orden alfabético de composición (Animations, Events, Font...)."""
    hijos = sorted(lista, key=lambda e: e.get("CompositionName") or "")
    for hijo in list(lista):
        lista.remove(hijo)
    lista.extend(hijos)


# --------------------------------------------------------------------------- textos y fuentes
def _ajustar_fuente(lista, fuente: dict | None, culturas) -> None:
    contenedor = next((h for h in lista if h.tag == "Hmi.Globalization.MultiLingualFont"), None)
    if contenedor is None:
        return
    items = contenedor.find("ObjectList")
    base = items[0]
    for h in list(items):
        items.remove(h)
    for cultura in culturas:
        item = copy.deepcopy(base)
        a = item.find("AttributeList")
        _poner(a, "Culture", cultura)
        _poner(a, "FontFamily", (fuente or {}).get("familia", FUENTE_POR_DEFECTO))
        if fuente and "tamano" in fuente:
            _poner(a, "FontSize", str(int(fuente["tamano"])))
        if fuente and "estilo" in fuente:
            _poner(a, "FontStyle", fuente["estilo"])
        items.append(item)


def _textos(lista, spec: dict, clase: str, que: str, ctx: _Contexto) -> None:
    exigidos = dict(spec.get("textos") or {})
    pedidos = dict(exigidos)
    if "texto" in spec:
        for composicion in (("TextOff", "TextOn") if clase == "Button" else ("Text",)):
            pedidos.setdefault(composicion, spec["texto"])
    if "texto_on" in spec:
        pedidos["TextOn"] = spec["texto_on"]
    presentes = {mt.get("CompositionName"): mt for mt in lista.findall("MultilingualText")}
    for composicion in exigidos:
        if composicion not in presentes:
            raise EspecificacionHmiInvalida(
                f"{que} no tiene el texto '{composicion}'. Tiene: {', '.join(sorted(presentes)) or 'ninguno'}.")
    for composicion, multilingue in presentes.items():      # `texto` en un objeto que no lo lleva se ignora
        con_formato = composicion in _TEXTOS_CON_FORMATO
        if composicion in pedidos and not con_formato:
            ctx.avisar(f"{que}: texto '{composicion}'")
        for item in multilingue.iter("MultilingualTextItem"):
            atributos = item.find("AttributeList")
            nodo = atributos.find("Text")
            if composicion in pedidos:
                texto = _en_cultura(pedidos[composicion], atributos.findtext("Culture"))
                if con_formato:
                    _texto_formateado(nodo, texto)
                else:
                    nodo.text = texto or None
            elif con_formato and len(nodo) == 0:
                _texto_formateado(nodo, "")


def _en_cultura(texto, cultura: str | None) -> str:
    """Un texto igual para todos los idiomas, o {"es-MX": "...", "en-US": "..."} (el primero vale para el resto)."""
    if isinstance(texto, dict):
        if not texto:
            return ""
        return str(texto.get(cultura, next(iter(texto.values()))))
    return str(texto)


def _texto_formateado(nodo, texto: str) -> None:
    for h in list(nodo):
        nodo.remove(h)
    nodo.text = None
    body = etree.SubElement(nodo, "body")
    p = etree.SubElement(body, "p")
    primera, *resto = texto.split("\n")
    p.text = primera or None
    for linea in resto:          # un salto de línea es <br/> dentro del párrafo, como lo exporta TIA
        etree.SubElement(p, "br").tail = linea


def _ajustar_textos_culturas(elemento, culturas) -> None:
    """Cada MultilingualText del objeto (no de sus hijos objetos) tendrá un item por cultura."""
    for mt in elemento.iter("MultilingualText"):
        items = mt.find("ObjectList")
        if items is None or len(items) == 0:
            continue
        base = items[0]
        for h in list(items):
            items.remove(h)
        for cultura in culturas:
            item = copy.deepcopy(base)
            _poner(item.find("AttributeList"), "Culture", cultura)
            items.append(item)


# --------------------------------------------------------------------------- eventos, teclas y animaciones
def _eventos(spec: dict, clase: str, que: str, ctx: _Contexto) -> list:
    pedidos: dict[str, list] = {}
    for clave, evento in EVENTOS_PROPIOS.get(clase, EVENTOS).items():
        if spec.get(clave):
            pedidos[evento] = spec[clave]
    for evento, acciones in (spec.get("eventos") or {}).items():
        if acciones:
            pedidos[str(evento)] = acciones
    if pedidos and clase in SIN_EVENTOS:
        raise EspecificacionHmiInvalida(
            f"{que}: un {clase} no admite eventos al importarlo (TIA V17 responde \"'Events' is a read-only "
            f"attribute\"). Pon la función en un botón, o en el evento de cambio de valor de la variable HMI, que se "
            f"configura a mano en TIA.")
    resultado = []
    for evento, acciones in sorted(pedidos.items()):      # TIA los exporta por orden alfabético
        if evento not in EVENTOS_VISTOS.get(clase, ()):
            ctx.avisar(f"{que}: evento '{evento}' en {clase}")
        nodo = etree.Element("Hmi.Event.Event", ID="0", CompositionName="Events")
        _attrs(nodo, Name=evento)
        manejador = etree.SubElement(etree.SubElement(nodo, "ObjectList"), "Hmi.Event.FunctionListEventHandler",
                                     ID="0", CompositionName="EventHandler")
        entradas = etree.SubElement(manejador, "ObjectList")
        if isinstance(acciones, (str, bytes, dict)):
            raise EspecificacionHmiInvalida(f"{que}, evento {evento}: se espera una lista de [función, argumentos].")
        for accion in acciones:
            try:
                entradas.append(funciones.entrada(accion, ctx.catalogo, ctx.avisos))
            except funciones.FuncionInvalida as e:
                raise EspecificacionHmiInvalida(f"{que}, evento {evento}: {e}") from e
            if clase == "Button" and accion[0] in funciones.NO_EN_BOTON:
                ctx.avisar(f"{que}: TIA no compila {accion[0]} en un botón (\"not allowed at this usage location\")")
            if accion[0] in funciones.NO_EN_KTP:
                ctx.avisar(f"{que}: un KTP700 Basic no tiene {accion[0]} (compila con la advertencia \"Invalid "
                           f"function\")")
        resultado.append(nodo)
    return resultado


def _teclas(teclas: list[dict], clase: str, que: str, ctx: _Contexto) -> list:
    """Teclas de función del panel (F1, F2...). Con eventos, la tecla es local de esta pantalla; con
    `"global": true` usa la asignación global y no lleva eventos."""
    resultado, usadas = [], set()
    for spec in teclas:
        numero = _numero_de_tecla(spec.get("tecla"))
        if numero in usadas:
            raise EspecificacionHmiInvalida(f"{que}: la tecla F{numero} está repetida.")
        usadas.add(numero)
        tecla = _prototipo("SoftKey")
        attrs = tecla.find("AttributeList")
        _poner(attrs, "ObjectName", f"Softkey_F{numero}")
        _poner(attrs, "KeyCode", str(_CODIGO_F1 + numero - 1))
        _poner(attrs, "GlobalAssignment", _bool(spec.get("global", False)))
        _atributos_libres(attrs, spec.get("atributos"), f"tecla F{numero}")
        _enlaces(tecla, dict(spec.get("enlaces") or {}), "SoftKey", f"tecla F{numero}", ctx)
        eventos = _eventos(spec, "SoftKey", f"tecla F{numero}", ctx)
        if eventos and spec.get("global"):
            raise EspecificacionHmiInvalida(f"{que}: la tecla F{numero} es global; no puede llevar eventos aquí.")
        if eventos:
            etree.SubElement(tecla, "ObjectList").extend(eventos)
        if numero not in TECLAS_VISTAS:
            ctx.avisar(f"tecla F{numero}: su código ({_CODIGO_F1 + numero - 1}) se deduce de F1 a F4")
        if clase != "Screen":
            ctx.avisar("teclas de función en una plantilla")
        resultado.append(tecla)
    return resultado


def _numero_de_tecla(tecla) -> int:
    coincide = re.fullmatch(r"[Ff](\d{1,2})", str(tecla or "").strip())
    if not coincide or not 1 <= int(coincide.group(1)) <= 12:
        raise EspecificacionHmiInvalida(f"Tecla no válida: {tecla!r}. Usa \"F1\", \"F2\"... según el panel.")
    return int(coincide.group(1))


def _animaciones(spec: dict, clase: str, attrs) -> list:
    """Las animaciones van en el orden en que aparecen en la especificación (TIA conserva el de creación)."""
    if "mover_x" in spec and "mover_y" in spec:
        raise EspecificacionHmiInvalida("Un objeto lleva un solo movimiento: `mover_x` o `mover_y`.")
    resultado = []
    for clave, valor in spec.items():
        if clave == "apariencia":
            resultado.append(_apariencia(spec, clase))
        elif clave in _MOVIMIENTOS:
            nombre, eje, origen = _MOVIMIENTOS[clave]
            resultado.append(_movimiento(valor, clave, nombre, eje, int(attrs.findtext(origen) or 0)))
        elif clave == "visible_si":
            resultado.append(_visibilidad(valor))
    return resultado


def _visibilidad(vis: dict) -> etree._Element:
    anim = etree.Element("Hmi.Dynamic.VisibilityAnimation", ID="0", CompositionName="Animations")
    _attrs(anim, Name="VisibilityAnimation", RangeEnd=str(vis.get("hasta", 1)),
           RangeStart=str(vis.get("desde", 1)), Visible=_bool(vis.get("visible", True)))
    etree.SubElement(anim, "ObjectList").append(_disparador("VisibilityTag", _requerido(vis, "tag", "visible_si")))
    return anim


def _apariencia(spec: dict, clase: str) -> etree._Element:
    ap = spec["apariencia"]
    anim = etree.Element("Hmi.Dynamic.RangeAppearanceAnimation", ID="0", CompositionName="Animations")
    _attrs(anim, Name="RangeAppearanceAnimation")
    lista = etree.SubElement(anim, "ObjectList")
    lista.append(_disparador("RangeTag", _requerido(ap, "tag", "apariencia")))
    # Sin color de texto en el rango: un objeto con texto conserva el suyo (si tomara el del fondo, el texto
    # desaparecería al cambiar de estado); una figura usa el del fondo.
    propio = spec.get("color") or _POR_DEFECTO.get(clase, {}).get("ForeColor")
    for rango in ap.get("rangos", []):
        valor, fondo, *resto = rango
        desde, hasta = valor if isinstance(valor, (list, tuple)) else (valor, valor)
        r = etree.SubElement(lista, "Hmi.Dynamic.Range", ID="0", CompositionName="RangeValues")
        texto = resto[0] if resto else (propio if clase in _CON_TEXTO and propio else fondo)
        _attrs(r, BackColor=_color(fondo), FlashingType="Medium" if spec.get("parpadeo_en") == valor else "No",
               ForeColor=_color(texto), LowerLimit=str(desde), UpperLimit=str(hasta))
    return anim


def _movimiento(mov: dict, clave: str, nombre: str, eje: str, origen: int) -> etree._Element:
    """El objeto se desplaza de su posición a `destino` (píxeles) mientras la variable va de `desde` a `hasta`."""
    destino = int(_requerido(mov, "destino", clave))
    desplazamiento = {"X": "0", "Y": "0", eje: str(destino - origen)}
    anim = etree.Element(f"Hmi.Dynamic.{nombre}", ID="0", CompositionName="Animations")
    valores = {"Name": nombre, "RangeEnd": str(mov.get("hasta", 1)), "RangeStart": str(mov.get("desde", 0)),
               "XDelta": desplazamiento["X"], "YDelta": desplazamiento["Y"], f"{eje}PosEnd": str(destino)}
    _attrs(anim, **{k: valores[k] for k in sorted(valores)})
    etree.SubElement(anim, "ObjectList").append(_disparador("MovementTag", _requerido(mov, "tag", clave)))
    return anim


def _disparador(composicion: str, tag: str) -> etree._Element:
    d = etree.Element("Hmi.Dynamic.TagElementTrigger", ID="0", CompositionName=composicion)
    enlace = etree.SubElement(etree.SubElement(d, "LinkList"), "Tag", TargetID="@OpenLink")
    etree.SubElement(enlace, "Name").text = tag
    return d


def _propiedad(nombre: str, tag: str) -> etree._Element:
    prop = etree.Element("Hmi.Screen.Property", ID="0", CompositionName="Properties")
    _attrs(prop, Name=nombre)
    dinamico = etree.SubElement(etree.SubElement(prop, "ObjectList"), "Hmi.Dynamic.TagConnectionDynamic",
                                ID="0", CompositionName="Dynamic")
    _attrs(dinamico, Indirect="false")
    enlace = etree.SubElement(etree.SubElement(dinamico, "LinkList"), "Tag", TargetID="@OpenLink")
    etree.SubElement(enlace, "Name").text = tag
    return prop


# --------------------------------------------------------------------------- variables HMI
def generar_tags(nombre: str, tags: list[dict], culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO) -> Generado:
    """tags: [{"nombre", "tipo"="Bool", "conexion", "tag_plc" | "direccion", "ciclo"="100 ms", "comentario",
    "adquisicion"="visible"|"continua", "escala": {"plc": [0, 27648], "hmi": [0, 100]}, "valor_inicial",
    "longitud" (cadenas), "atributos": {...}}].

    Con `conexion` + `tag_plc` la variable es externa con acceso simbólico; con `conexion` + `direccion`
    ("%DB1.DBW0"), externa con dirección absoluta; sin conexión es interna. La conexión debe existir en el panel.
    """
    ctx = _Contexto(tuple(culturas))
    tabla = etree.Element("Hmi.Tag.TagTable", ID="0")
    _attrs(tabla, Name=nombre)
    lista = etree.SubElement(tabla, "ObjectList")
    vistos = set()
    for t in tags:
        nombre_tag = _requerido(t, "nombre", "tag HMI")
        if nombre_tag in vistos:
            raise EspecificacionHmiInvalida(f"Tag HMI repetido: {nombre_tag}")
        vistos.add(nombre_tag)
        lista.append(_tag(t, ctx))
    return ctx.generado(tabla)


def tabla_tags_xml(nombre: str, tags: list[dict], culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO) -> str:
    return generar_tags(nombre, tags, culturas).xml


def _tag(t: dict, ctx: _Contexto) -> etree._Element:
    tipo = t.get("tipo", "Bool")
    if tipo not in _TIPOS_TAG:
        raise EspecificacionHmiInvalida(f"Tipo de tag HMI no soportado: {tipo}. Usa: {', '.join(_TIPOS_TAG)}.")
    que = f"tag {t['nombre']}"
    tipo_hmi, longitud = _TIPOS_TAG[tipo]
    externa, absoluta = bool(t.get("conexion")), bool(t.get("direccion"))
    if not externa:     # una interna no tiene tipo de PLC: lleva el del panel ("Word" haría que TIA se cerrara)
        tipo, longitud = tipo_hmi, 8 if tipo_hmi == "DateTime" else longitud
    if absoluta and not externa:
        raise EspecificacionHmiInvalida(f"Falta `conexion` en {que}: la dirección absoluta es de una variable "
                                        f"externa.")
    if absoluta and t.get("tag_plc"):
        raise EspecificacionHmiInvalida(f"{que}: usa `tag_plc` (acceso simbólico) o `direccion` (absoluto), no "
                                        f"ambos.")
    escala = t.get("escala") or {}
    if escala and not externa:
        raise EspecificacionHmiInvalida(f"{que}: la escala lineal solo existe en variables externas.")
    plc, hmi = _par(escala.get("plc", (0, 10)), que), _par(escala.get("hmi", (0, 100)), que)
    adquisicion = t.get("adquisicion", "visible")
    tag = etree.Element("Hmi.Tag.Tag", ID="0", CompositionName="Tags")
    atributos = _attrs(
        tag, AcquisitionTriggerMode=_ADQUISICION.get(adquisicion, str(adquisicion)),
        AddressAccessMode="Absolute" if absoluta else "Symbolic", Coding=_CODIFICACION.get(tipo_hmi, "Binary"),
        ConfirmationType="None",
        GmpRelevant="false", JobNumber="0", Length=str(int(t.get("longitud", longitud))),
        LinearScaling=_bool(escala), LogicalAddress=str(t.get("direccion") or ""), MandatoryCommenting="false",
        Name=t["nombre"], Persistency="false", QualityCode="false", ScalingHmiHigh=hmi[1], ScalingHmiLow=hmi[0],
        ScalingPlcHigh=plc[1], ScalingPlcLow=plc[0], StartValue=_numero(t.get("valor_inicial", "")),
        SubstituteValue="", SubstituteValueUsage="None", Synchronization="false", UpdateMode="ProjectWide",
        UseMultiplexing="false")
    _atributos_libres(atributos, t.get("atributos"), que)
    enlaces = etree.SubElement(tag, "LinkList")
    _enlace_simple(enlaces, "AcquisitionCycle", t.get("ciclo", "100 ms"))
    if externa:
        _enlace_simple(enlaces, "Connection", t["conexion"])
        if not absoluta:
            _enlace_simple(enlaces, "ControllerTag", _requerido(t, "tag_plc", que))
    _enlace_simple(enlaces, "DataType", tipo)
    _enlace_simple(enlaces, "HmiDataType", tipo_hmi)
    objetos = etree.SubElement(tag, "ObjectList")
    for composicion, texto in (("Comment", t.get("comentario", "")), ("DisplayName", ""), ("TagValue", "")):
        objetos.append(_multilingue(composicion, texto, ctx.culturas, formateado=False))
    return tag


def _par(valores, que: str) -> tuple[str, str]:
    if not isinstance(valores, (list, tuple)) or len(valores) != 2:
        raise EspecificacionHmiInvalida(f"{que}: la escala es {{\"plc\": [mínimo, máximo], "
                                        f"\"hmi\": [mínimo, máximo]}}.")
    return _numero(valores[0]), _numero(valores[1])


# --------------------------------------------------------------------------- listas de textos
def generar_lista_textos(nombre: str, entradas: dict | list, culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO,
                         comentario: str = "", por_defecto=None) -> Generado:
    """entradas: {valor: texto} o lista de [valor, texto] y de [desde, hasta, texto] (un rango de valores).
    `por_defecto`: el valor cuya entrada se muestra cuando la variable no coincide con ninguna."""
    ctx = _Contexto(tuple(culturas))
    filas = list(entradas.items()) if isinstance(entradas, dict) else [tuple(e) for e in entradas]
    lista = etree.Element("Hmi.TextGraphicList.TextList", ID="0")
    _attrs(lista, ListRange="Decimal", Name=nombre)
    objetos = etree.SubElement(lista, "ObjectList")
    objetos.append(_multilingue("Comment", comentario, culturas, formateado=False))
    hay_defecto = False
    for fila in filas:
        if len(fila) not in (2, 3):
            raise EspecificacionHmiInvalida(f"Entrada no válida en la lista '{nombre}': {list(fila)!r}. Usa "
                                            f"[valor, texto] o [desde, hasta, texto].")
        desde, hasta, texto = (fila[0], fila[0], fila[1]) if len(fila) == 2 else fila
        desde, hasta = int(desde), int(hasta)
        if hasta != desde:
            ctx.avisar("entradas de rango en una lista de textos")
        es_defecto = por_defecto is not None and desde <= int(por_defecto) <= hasta
        hay_defecto = hay_defecto or es_defecto
        entrada = etree.SubElement(objetos, "Hmi.TextGraphicList.TextListEntry", ID="0", CompositionName="Entries")
        _attrs(entrada, DefaultEntry=_bool(es_defecto), EntryType="SingleValue" if hasta == desde else "Range",
               From=str(desde), To=str(hasta))
        etree.SubElement(entrada, "ObjectList").append(_multilingue("Text", texto, culturas, formateado=True))
    if por_defecto is not None and not hay_defecto:
        raise EspecificacionHmiInvalida(f"`por_defecto`={por_defecto} no es ninguna entrada de la lista '{nombre}'.")
    return ctx.generado(lista)


def lista_textos_xml(nombre: str, entradas: dict | list, culturas: tuple[str, ...] = CULTURAS_POR_DEFECTO,
                     comentario: str = "") -> str:
    return generar_lista_textos(nombre, entradas, culturas, comentario).xml


# --------------------------------------------------------------------------- utilidades
def _prototipo(nombre: str) -> etree._Element:
    try:
        return extraccion.cargar(nombre)
    except extraccion.FaltaPrototipo as e:
        raise EspecificacionHmiInvalida(
            f"Falta el prototipo {nombre}.xml: se aprende de una pantalla hecha en TIA (tia_hmi "
            f"action='aprender_objetos').") from e


def _multilingue(composicion: str, texto, culturas, formateado: bool) -> etree._Element:
    mt = etree.Element("MultilingualText", ID="0", CompositionName=composicion)
    items = etree.SubElement(mt, "ObjectList")
    for cultura in culturas:
        item = etree.SubElement(items, "MultilingualTextItem", ID="0", CompositionName="Items")
        a = _attrs(item, Culture=cultura)
        nodo = etree.SubElement(a, "Text")
        propio = _en_cultura(texto, cultura)
        if formateado:
            _texto_formateado(nodo, propio)
        elif propio:
            nodo.text = propio
    return mt


def _documento(raiz: etree._Element) -> str:
    doc = etree.Element("Document")
    etree.SubElement(doc, "Engineering", version="V17")
    doc.append(raiz)
    for i, e in enumerate(e for e in doc.iter() if e.get("ID") is not None):
        e.set("ID", format(i, "X"))  # TIA usa IDs hexadecimales únicos por documento
    # Sin pretty_print: indentaría el interior de <Text><body><p> y el panel mostraría saltos y espacios.
    return etree.tostring(doc, xml_declaration=True, encoding="utf-8").decode("utf-8")


def _attrs(elemento, **valores) -> etree._Element:
    a = elemento.find("AttributeList")
    if a is None:
        a = etree.Element("AttributeList")
        elemento.insert(0, a)
    for nombre, valor in valores.items():
        etree.SubElement(a, nombre).text = valor if valor != "" else None
    return a


def _poner(attrs, nombre: str, valor: str, solo_si_existe: bool = False) -> None:
    nodo = attrs.find(nombre)
    if nodo is None:
        if solo_si_existe:
            return
        nodo = etree.SubElement(attrs, nombre)
        # TIA exporta los atributos en orden alfabético; se mantiene para que el import sea predecible.
        hermanos = sorted(attrs, key=lambda e: e.tag)
        for h in list(attrs):
            attrs.remove(h)
        attrs.extend(hermanos)
    nodo.text = valor


def _enlace_simple(padre, nombre: str, destino: str) -> None:
    e = etree.SubElement(padre, nombre, TargetID="@OpenLink")
    etree.SubElement(e, "Name").text = destino


def _color(valor) -> str:
    try:
        if isinstance(valor, (list, tuple)):
            partes = [int(v) for v in valor]
        else:
            partes = [int(p) for p in str(valor).replace(";", ",").split(",")]
    except (TypeError, ValueError):
        partes = []
    if len(partes) != 3 or any(not 0 <= p <= 255 for p in partes):
        raise EspecificacionHmiInvalida(f"Color no válido: {valor!r}. Usa 'R, G, B' (0-255).")
    return ", ".join(str(p) for p in partes)


def _bool(valor) -> str:
    return "true" if valor else "false"


def _numero(valor) -> str:
    """Un número como lo escribe TIA: los enteros sin decimales."""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _requerido(d: dict, clave: str, que: str):
    if not d.get(clave) and d.get(clave) != 0:
        raise EspecificacionHmiInvalida(f"Falta `{clave}` en {que}.")
    return d[clave]

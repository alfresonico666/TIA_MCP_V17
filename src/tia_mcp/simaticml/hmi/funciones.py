"""Funciones de sistema en los eventos de un panel: cómo se escribe cada una en el XML.

Una función de una lista de funciones es un `Hmi.Event.FunctionListEntry` con un `FunctionListEntryParameter` por
parámetro. El parámetro que apunta a un objeto del panel (variable, pantalla, lista de textos...) es un enlace por
nombre; un número va como valor con su tipo .NET.

`VISTAS` son las funciones vistas en exportaciones reales de TIA V17, con la forma de cada parámetro. Las demás
funciones de un panel Basic se escriben con la misma regla, tomando los nombres de parámetro de la ayuda instalada
(`catalogo/funciones_hmi.py`). `COMPROBADAS` son las que TIA V17 importó así en un KTP700 Basic
(`scripts/banco_hmi.py --sondear-funciones`); de las demás se avisa de que falta comprobarlas.
"""
from __future__ import annotations

import difflib
from collections.abc import Mapping, Sequence
from typing import Any

from lxml import etree

ENLACE, ENTERO, DECIMAL = "enlace", "System.Int32", "System.Double"
VISTAS: dict[str, tuple[tuple[str, str], ...]] = {
    "ActivateScreen": (("Screen name", ENLACE), ("Object number", ENTERO)),
    "ActivateScreenByNumber": (("Screen number", ENLACE), ("Object number", ENTERO)),
    "ClearAlarmBuffer": (("Alarm class number", ENTERO),),
    "InvertBit": (("Tag", ENLACE),),
    "Logoff": (),
    "ResetBit": (("Tag", ENLACE),),
    "SetBit": (("Tag", ENLACE),),
    "SetLanguage": (("Language", ENTERO),),
    "SetTag": (("Tag", ENLACE), ("Value", DECIMAL)),
    "ShowAlarmWindow": (("Object name", ENLACE), ("Display mode", ENTERO)),
    "ShowLogonDialog": (),
    "StopRuntime": (("Mode", ENTERO),),
}
_E, _N, _S, _D = ENLACE, ENTERO, "System.String", DECIMAL
# Forma de cada parámetro, en el orden de la ayuda, con la que TIA V17 importó la función en un KTP700 Basic.
COMPROBADAS: dict[str, tuple[str, ...]] = {
    "ActivateCleanScreen": (_N,), "ActivatePreviousScreen": (), "AdjustContrast": (_N,), "CalibrateTouchScreen": (),
    "ClearDataRecord": (_N, _N, _N, _N, _E), "DecreaseFocusedValue": (_D,), "DecreaseTag": (_E, _N),
    "ExportDataRecords": (_N, _N, _S, _N, _N, _E), "GetDataRecordFromPLC": (_N, _N, _N, _N, _E),
    "GetDataRecordTagsFromPLC": (_N, _E), "GetGroupNumber": (_E,), "GetUserName": (_E,), "GoToEnd": (),
    "GoToHome": (), "ImportDataRecords": (_S, _N, _N, _N, _E), "IncreaseFocusedValue": (_D,),
    "IncreaseTag": (_E, _N), "InvertBitInTag": (_E, _N), "LinearScaling": (_E, _N, _E, _N),
    "LoadDataRecord": (_N, _N, _E), "LogTag": (_E,), "Logon": (_E, _E),
    "PageDown": (), "PageUp": (), "ResetBitInTag": (_E, _N),
    "SafelyRemoveHardware": (_S, _E), "SaveDataRecord": (_N, _N, _N, _N, _E), "SetBacklightColor": (_N,),
    "SetBitInTag": (_E, _N), "SetBitWhileKeyPressed": (_E, _N), "SetDataRecordTagsToPLC": (_N, _E),
    "SetDataRecordToPLC": (_N, _N, _N, _E), "SetDeviceMode": (_N,), "SetRecipeTags": (_N, _N, _N, _E),
    "ShiftAndMask": (_E, _E, _N, _N), "ShowOperatorNotes": (_N,), "SimulateTag": (_E, _N, _N, _N, _N),
    "TraceUserChange": (),
    "UpdateTag": (_N,),
    # Con un objeto de la misma pantalla ({"objeto": "Nombre"}) o el nombre de la conexión; compilan en un KTP700.
    "PressButton": (_E,), "ReleaseButton": (_E,), "ScreenObjectCursorDown": (_E,), "ScreenObjectCursorUp": (_E,),
    "ScreenObjectPageDown": (_E,), "ScreenObjectPageUp": (_E,), "SetConnectionMode": (_N, _E),
}
# TIA V17 responde "is an invalid name for a system function" en un panel Basic y el proyecto queda inservible
# en la sesión: se rechazan antes de importar.
NO_EN_BASIC = ("GetPLCMode", "InvertLinearScaling", "ReadPassword", "SetPLCDateTime", "SetPLCMode")
# Se importan, pero en un botón no compilan ("not allowed at this usage location"). Dónde sí compilan (KTP700):
SOLO_EN_TECLA = ("DecreaseFocusedValue", "GoToEnd", "GoToHome", "IncreaseFocusedValue", "PageDown", "PageUp",
                 "PressButton", "ReleaseButton", "SetBitWhileKeyPressed")       # en una tecla de función
SOLO_AL_ABRIR = ("SimulateTag",)                # en el evento `al_abrir` de la pantalla (no en `al_cerrar`)
SIN_SITIO = ("TraceUserChange",)                # la ayuda: solo vale en el planificador, que Openness no ofrece
NO_EN_BOTON = (*SOLO_EN_TECLA, *SOLO_AL_ABRIR, *SIN_SITIO)
# Parámetros que piden un objeto de la misma pantalla: un nombre suelto se entiende como {"objeto": nombre}.
_DE_OBJETO_PANTALLA = ("Screen object",)
# Se importan, pero un KTP700 Basic no las tiene: el panel compila con la advertencia "Invalid ... function".
NO_EN_KTP = ("AdjustContrast", "SetBacklightColor")
# Actúan sobre un visor de curvas, de recetas o un navegador. Openness V17 no exporta ni importa esos visores en un
# panel Basic (ayuda de Openness, "Object list"): la pantalla importada no puede tener el objeto al que apuntan.
_DE_VISOR = ("TrendView", "RecipeView", "HTMLBrowser")
# TIA V17 rechazó su parámetro y la ayuda no documenta otra forma: un rechazo deja el proyecto inservible.
_SIN_FORMA = {"ScreenObjectCursorLeft": "TIA no la admite con un visor de usuarios (\"This type of graphic object "
                                        "is not allowed for this parameter\"): es de los visores con columnas",
              "SimulateSystemKey": "TIA rechaza la tecla escrita como número (\"the type System.Int32 is not "
                                   "supported for this parameter\") y la ayuda no dice cómo se escribe"}
_OPCIONALES = {"ActivateScreen": {"Object number": 0}}
_ESTA_PANTALLA, _DE_PANTALLA = "#0", ("Screen name",)
# Marca de un parámetro que apunta a un objeto de la misma pantalla: el generador la cambia por `#<ID>` del objeto
# cuando el documento ya tiene sus identificadores (así lo exporta TIA).
DE_OBJETO = "#objeto:"
_TIPOS_DE_VALOR = (ENTERO, DECIMAL, "System.String", "System.Boolean")


class FuncionInvalida(ValueError):
    """La llamada a una función de sistema no se puede escribir (mensaje en español)."""


def donde_vale(nombre: str) -> str:
    """Dónde compila una función que no vale en un botón (comprobado en un KTP700 Basic)."""
    if nombre in SOLO_EN_TECLA:
        return "va en una tecla de función (`teclas`, al_pulsar o al_soltar)"
    if nombre in SOLO_AL_ABRIR:
        return "va en el evento `al_abrir` de la pantalla"
    return ("según la ayuda de WinCC solo vale en el planificador de tareas del panel, que Openness V17 no ofrece: se "
            "pone en TIA")


def solo_en_tia(nombre: str) -> str:
    """Por qué una función no se puede escribir desde aquí y hay que configurarla en TIA; vacío si se puede."""
    if nombre.startswith(_DE_VISOR):
        return ("actúa sobre un visor de curvas, de recetas o un navegador, y Openness V17 no exporta ni importa esos "
                "visores en un panel Basic: la pantalla que se importa no puede tenerlo")
    return _SIN_FORMA.get(nombre, "")


def entrada(accion: Sequence[Any], catalogo: Mapping[str, tuple[str, ...]] | None,
            avisos: list[str]) -> etree._Element:
    """`accion` = [función, argumento...] → su entrada en la lista de funciones de un evento.

    Cada argumento: un texto es el nombre de un objeto del panel (enlace); un entero o un decimal, un valor.
    Para forzar la forma: {"enlace": "Nombre"} o {"valor": 5, "tipo": "System.Double"}. `None` enlaza la propia
    pantalla (`TargetID="#0"`): así exporta TIA un botón que abre la pantalla en la que está. {"objeto": "Nombre"}
    apunta a un objeto de la misma pantalla (el botón de PressButton, el visor de ScreenObjectCursorDown).
    """
    if isinstance(accion, (str, bytes)) or not accion:
        raise FuncionInvalida(f"Acción no válida: {accion!r}. Usa [\"SetBit\", \"Tag\"].")
    nombre, *argumentos = accion
    parametros = _parametros(str(nombre), catalogo)
    por_defecto = _OPCIONALES.get(nombre, {})
    while len(argumentos) < len(parametros) and parametros[len(argumentos)][0] in por_defecto:
        argumentos.append(por_defecto[parametros[len(argumentos)][0]])
    if len(argumentos) != len(parametros):
        firma = ", ".join(p for p, _ in parametros) or "sin parámetros"
        raise FuncionInvalida(f"A la función {nombre} le faltan o le sobran argumentos: lleva ({firma}).")
    nodo = etree.Element("Hmi.Event.FunctionListEntry", ID="0", CompositionName="FunctionListEntries")
    atributos = etree.SubElement(nodo, "AttributeList")
    etree.SubElement(atributos, "Name").text = str(nombre)
    etree.SubElement(atributos, "Type").text = "SystemFunction"
    if nombre not in VISTAS and nombre not in COMPROBADAS:
        avisos.append(f"función {nombre}: aún sin comprobar en TIA")
    if parametros:
        lista = etree.SubElement(nodo, "ObjectList")
        for (parametro, vista), valor in zip(parametros, argumentos, strict=True):
            lista.append(_parametro(str(nombre), parametro, vista, valor, avisos))
    return nodo


def conocidas(catalogo: Mapping[str, tuple[str, ...]] | None) -> list[str]:
    return sorted({*VISTAS, *(catalogo or {})})


def leer(entrada_xml: etree._Element) -> list[Any]:
    """Lo contrario de `entrada`: [función, argumento...] de un `FunctionListEntry` exportado."""
    nombre = entrada_xml.findtext("AttributeList/Name") or "?"
    vistas = dict(VISTAS.get(nombre, ()))
    accion: list[Any] = [nombre]
    for parametro in entrada_xml.findall("ObjectList/Hmi.Event.FunctionListEntryParameter"):
        enlace = parametro.find("LinkList/Value/Name")
        valor = parametro.find("AttributeList/Value")
        if enlace is not None:
            accion.append(enlace.text or {"enlace": ""})
        elif parametro.find("LinkList") is not None:
            destino = parametro.find("LinkList/Value")
            propia = destino is not None and destino.get("TargetID") == _ESTA_PANTALLA
            accion.append(None if propia else {"objeto": referido(parametro)})
        elif valor is not None:
            accion.append(_leido(valor.text or "", valor.get("Type") or "",
                                 vistas.get(parametro.findtext("AttributeList/Name") or "")))
        else:
            accion.append("")
    return accion


def referido(parametro: etree._Element) -> str:
    """Nombre del objeto del mismo documento al que apunta un parámetro enlazado por identificador (`#N`).

    `#0` es la raíz del documento: la propia pantalla. Sin enlace por identificador, texto vacío."""
    destino = parametro.find("LinkList/Value")
    referencia = (destino.get("TargetID") or "") if destino is not None else ""
    if not referencia.startswith("#"):
        return ""
    for nodo in parametro.getroottree().iter():
        if isinstance(nodo.tag, str) and nodo.get("ID") == referencia[1:]:
            return nodo.findtext("AttributeList/ObjectName") or nodo.findtext("AttributeList/Name") or ""
    return ""


# --------------------------------------------------------------------------- internos
def _parametros(nombre: str, catalogo: Mapping[str, tuple[str, ...]] | None) -> tuple[tuple[str, str | None], ...]:
    if nombre in VISTAS:
        return VISTAS[nombre]
    if nombre in NO_EN_BASIC:
        raise FuncionInvalida(f"La función de sistema '{nombre}' no existe en un panel Basic: TIA V17 rechaza la "
                              f"pantalla (\"invalid name for a system function\") y deja el proyecto inservible en "
                              f"la sesión.")
    if motivo := solo_en_tia(nombre):
        raise FuncionInvalida(f"La función de sistema '{nombre}' no se puede escribir desde aquí: {motivo}. Se "
                              f"configura en TIA, en la pantalla que la usa.")
    if catalogo and nombre in catalogo:
        formas: tuple[str | None, ...] = COMPROBADAS.get(nombre, ())
        if len(formas) != len(catalogo[nombre]):
            formas = (None,) * len(catalogo[nombre])
        return tuple(zip(catalogo[nombre], formas, strict=True))
    parecidas = difflib.get_close_matches(nombre, conocidas(catalogo), n=4, cutoff=0.5)
    pista = f" ¿Quisiste decir {', '.join(parecidas)}?" if parecidas else ""
    origen = ("" if catalogo else " No se pudo leer la ayuda de WinCC de esta instalación: solo se conocen "
              f"{', '.join(sorted(VISTAS))}.")
    raise FuncionInvalida(f"Función de sistema '{nombre}' no soportada: no existe en un panel Basic.{pista}{origen} "
                          f"Consulta tia_hmi con action='funciones'.")


def _parametro(funcion: str, nombre: str, vista: str | None, valor: Any, avisos: list[str]) -> etree._Element:
    nodo = etree.Element("Hmi.Event.FunctionListEntryParameter", ID="0", CompositionName="Parameters")
    atributos = etree.SubElement(nodo, "AttributeList")
    etree.SubElement(atributos, "Name").text = nombre
    if valor is None:
        if nombre not in _DE_PANTALLA:
            raise FuncionInvalida(f"{funcion}, parámetro '{nombre}': `null` enlaza la propia pantalla y solo vale en "
                                  f"{', '.join(_DE_PANTALLA)}. TIA rechaza la pantalla donde se pide otra cosa y deja "
                                  f"el proyecto inservible en la sesión.")
        etree.SubElement(etree.SubElement(nodo, "LinkList"), "Value", TargetID=_ESTA_PANTALLA)
        return nodo
    if nombre in _DE_OBJETO_PANTALLA and isinstance(valor, str) and valor:
        valor = {"objeto": valor}
    if isinstance(valor, dict) and valor.get("objeto"):
        etree.SubElement(etree.SubElement(nodo, "LinkList"), "Value", TargetID=f"{DE_OBJETO}{valor['objeto']}")
        return nodo
    forma, texto = _forma(funcion, nombre, vista, valor)
    if forma == ENLACE:
        enlace = etree.SubElement(etree.SubElement(nodo, "LinkList"), "Value", TargetID="@OpenLink")
        etree.SubElement(enlace, "Name").text = texto
    else:
        etree.SubElement(atributos, "Value", Type=forma).text = texto
    if vista is not None and forma != vista:
        avisos.append(f"{funcion}, parámetro '{nombre}': se escribe como {forma}; en exportaciones reales solo se "
                      f"ha visto como {vista}")
    return nodo


def _forma(funcion: str, nombre: str, vista: str | None, valor: Any) -> tuple[str, str]:
    if isinstance(valor, dict):
        if "enlace" in valor:
            return ENLACE, str(valor["enlace"])
        tipo = valor.get("tipo", DECIMAL)
        if "valor" not in valor or tipo not in _TIPOS_DE_VALOR:
            raise FuncionInvalida(f"{funcion}, parámetro '{nombre}': usa {{\"enlace\": \"Nombre\"}} o "
                                  f"{{\"valor\": 5, \"tipo\": \"{ENTERO}\"}} (tipos: {', '.join(_TIPOS_DE_VALOR)}).")
        return tipo, _texto(valor["valor"])
    if isinstance(valor, bool):
        raise FuncionInvalida(f"{funcion}, parámetro '{nombre}': escribe 0 o 1 en lugar de true/false.")
    if isinstance(valor, int):
        return (DECIMAL if vista == DECIMAL else ENTERO), str(valor)
    if isinstance(valor, float):
        return DECIMAL, _texto(valor)
    if isinstance(valor, str) and valor:
        return ENLACE, valor
    raise FuncionInvalida(f"{funcion}, parámetro '{nombre}': valor no válido ({valor!r}).")


def _texto(valor: Any) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _leido(texto: str, tipo: str, vista: str | None) -> int | float | dict[str, str]:
    """El argumento que, al generarlo otra vez, da el mismo valor con el mismo tipo."""
    try:
        if tipo == ENTERO:
            return int(texto)
        if tipo == DECIMAL:
            numero = float(texto)
            return int(numero) if vista == DECIMAL and numero.is_integer() else numero
    except ValueError:
        pass
    return {"valor": texto, "tipo": tipo}

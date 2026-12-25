"""Funciones de sistema en los eventos de un panel: cómo se escribe cada una en el XML.

Una función de una lista de funciones es un `Hmi.Event.FunctionListEntry` con un `FunctionListEntryParameter` por
parámetro. El parámetro que apunta a un objeto del panel (variable, pantalla, lista de textos...) es un enlace por
nombre; un número va como valor con su tipo .NET.

`VISTAS` son las funciones vistas en exportaciones reales de TIA V17, con la forma de cada parámetro. Las demás
funciones de un panel Basic se escriben con la misma regla, tomando los nombres de parámetro de la ayuda instalada
(`catalogo/funciones_hmi.py`), y se avisa de que aún no hay una exportación real que lo confirme.
"""
from __future__ import annotations

import difflib
from collections.abc import Mapping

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
_OPCIONALES = {"ActivateScreen": {"Object number": 0}}
_TIPOS_DE_VALOR = (ENTERO, DECIMAL, "System.String", "System.Boolean")


class FuncionInvalida(ValueError):
    """La llamada a una función de sistema no se puede escribir (mensaje en español)."""


def entrada(accion, catalogo: Mapping[str, tuple[str, ...]] | None, avisos: list[str]) -> etree._Element:
    """`accion` = [función, argumento...] → su entrada en la lista de funciones de un evento.

    Cada argumento: un texto es el nombre de un objeto del panel (enlace); un entero o un decimal, un valor.
    Para forzar la forma: {"enlace": "Nombre"} o {"valor": 5, "tipo": "System.Double"}. `None` deja el parámetro
    sin asignar, como lo exporta TIA cuando el objeto al que apuntaba se borró.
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
    if nombre not in VISTAS:
        avisos.append(f"función {nombre}: aún no vista en una exportación real de TIA")
    if parametros:
        lista = etree.SubElement(nodo, "ObjectList")
        for (parametro, vista), valor in zip(parametros, argumentos, strict=True):
            lista.append(_parametro(str(nombre), parametro, vista, valor, avisos))
    return nodo


def conocidas(catalogo: Mapping[str, tuple[str, ...]] | None) -> list[str]:
    return sorted({*VISTAS, *(catalogo or {})})


def leer(entrada_xml) -> list:
    """Lo contrario de `entrada`: [función, argumento...] de un `FunctionListEntry` exportado."""
    nombre = entrada_xml.findtext("AttributeList/Name") or "?"
    vistas = dict(VISTAS.get(nombre, ()))
    accion: list = [nombre]
    for parametro in entrada_xml.findall("ObjectList/Hmi.Event.FunctionListEntryParameter"):
        enlace = parametro.find("LinkList/Value/Name")
        valor = parametro.find("AttributeList/Value")
        if enlace is not None:
            accion.append(enlace.text or None)
        elif parametro.find("LinkList") is not None:
            accion.append(None)
        elif valor is not None:
            accion.append(_leido(valor.text or "", valor.get("Type") or "",
                                 vistas.get(parametro.findtext("AttributeList/Name") or "")))
        else:
            accion.append("")
    return accion


# --------------------------------------------------------------------------- internos
def _parametros(nombre: str, catalogo) -> tuple[tuple[str, str | None], ...]:
    if nombre in VISTAS:
        return VISTAS[nombre]
    if catalogo and nombre in catalogo:
        return tuple((parametro, None) for parametro in catalogo[nombre])
    parecidas = difflib.get_close_matches(nombre, conocidas(catalogo), n=4, cutoff=0.5)
    pista = f" ¿Quisiste decir {', '.join(parecidas)}?" if parecidas else ""
    origen = ("" if catalogo else " No se pudo leer la ayuda de WinCC de esta instalación: solo se conocen "
              f"{', '.join(sorted(VISTAS))}.")
    raise FuncionInvalida(f"Función de sistema '{nombre}' no soportada: no existe en un panel Basic.{pista}{origen} "
                          f"Consulta tia_hmi con action='funciones'.")


def _parametro(funcion: str, nombre: str, vista: str | None, valor, avisos: list[str]) -> etree._Element:
    nodo = etree.Element("Hmi.Event.FunctionListEntryParameter", ID="0", CompositionName="Parameters")
    atributos = etree.SubElement(nodo, "AttributeList")
    etree.SubElement(atributos, "Name").text = nombre
    if valor is None:
        etree.SubElement(etree.SubElement(nodo, "LinkList"), "Value", TargetID="#0")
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


def _forma(funcion: str, nombre: str, vista: str | None, valor) -> tuple[str, str]:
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


def _texto(valor) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _leido(texto: str, tipo: str, vista: str | None):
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

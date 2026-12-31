"""Cómo se llama una instrucción de librería, a partir de sus parámetros (`catalogo.ayuda`).

Genera el esqueleto de la llamada en SCL y la caja equivalente para `crear_kop` (`caja_libre`), y traduce el
tipo de dato que escribe la ayuda al que se declara en SCL. El banco `scripts/banco_scl_instrucciones.py` usa
estas mismas funciones para compilar una llamada de cada instrucción en TIA real.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from .ayuda import Parametro

_OCULTOS = {"EN", "ENO"}                               # no se escriben en SCL
_ELEMENTALES = {
    "BOOL": "Bool", "BYTE": "Byte", "WORD": "Word", "DWORD": "DWord", "SINT": "SInt", "INT": "Int", "DINT": "DInt",
    "USINT": "USInt", "UINT": "UInt", "UDINT": "UDInt", "REAL": "Real", "LREAL": "LReal", "TIME": "Time",
    "DATE": "Date", "TOD": "Time_Of_Day", "TIME_OF_DAY": "Time_Of_Day", "DTL": "DTL", "CHAR": "Char",
    "WCHAR": "WChar", "STRING": "String", "WSTRING": "WString",
}
_GENERICOS = (                                         # la ayuda describe una familia de tipos: se elige uno
    ("VARIANT", "Array[0..31] of Byte"), ("ANY", "Array[0..31] of Byte"), ("ARRAY", "Array[0..31] of Byte"),
    ("FLOATING", "Real"), ("INTEGER", "Int"), ("BIT STRING", "Word"), ("TIMER", "Time"), ("DATE AND TIME", "DTL"),
)
_IDENTIFICADOR = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INSTANCIAS_IEC = {"TP": "TP_TIME", "TON": "TON_TIME", "TOF": "TOF_TIME", "TONR": "TONR_TIME",
                   "CTU": "CTU_INT", "CTD": "CTD_INT", "CTUD": "CTUD_INT"}


def visibles(parametros: tuple[Parametro, ...] | list[Parametro]) -> list[Parametro]:
    return [p for p in parametros if p.nombre.upper() not in _OCULTOS]


def de_llamada(parametros: tuple[Parametro, ...] | list[Parametro]) -> list[Parametro]:
    """Los que se escriben al llamar: sin EN/ENO ni los datos estáticos de la instancia (se ajustan en su DB)."""
    return [p for p in visibles(parametros) if p.declaracion != "Static"]


def tipo_scl(tipo_ayuda: str) -> str:
    """Tipo de dato para declarar la variable que se conecta al parámetro.

    "HW_ANY (UINT)" → HW_ANY; "INT, DINT, REAL" → Int; "VARIANT" → un arreglo de bytes;
    un tipo de sistema (TCON_Param, HW_IO, TO_PositioningAxis...) se deja como lo escribe la ayuda.
    """
    limpio = re.sub(r"\([^)]*\)?", " ", tipo_ayuda).replace("*", " ").strip()
    primero = re.split(r"[,/;]| or ", limpio, maxsplit=1)[0].strip()
    cadena = re.fullmatch(r"(W?STRING)\s*\[\s*(\d+)\s*\]", primero, re.IGNORECASE)
    if cadena:                                         # "STRING[2]": la longitud forma parte del tipo
        return f"{_ELEMENTALES[cadena.group(1).upper()]}[{cadena.group(2)}]"
    palabra = primero.split(" ", 1)[0].upper() if primero else ""
    if palabra in _ELEMENTALES:                        # "STRING WSTRING" → String
        return _ELEMENTALES[palabra]
    clave = primero.upper()
    for marca, tipo in _GENERICOS:                     # palabra suelta: "ANY" sí, "HW_ANY" no
        if re.search(rf"(?<![A-Z_]){marca}", clave):
            return tipo
    if clave.startswith("HW "):                        # "HW IO" (ayuda de los bloques SINAMICS) → HW_IO
        return clave.replace(" ", "_")
    return primero if _IDENTIFICADOR.fullmatch(primero) else "Int"


def es_bloque_con_instancia(clase_paleta: str) -> bool:
    """La paleta de TIA marca cada instrucción de librería como FB/SFB (con instancia) o FC/SFC."""
    return clase_paleta.upper().startswith(("FB", "SFB"))


def tipo_de_instancia(nombre: str) -> str:
    """Tipo con que se declara la instancia: el nombre de la instrucción, salvo temporizadores y contadores IEC."""
    return _INSTANCIAS_IEC.get(nombre.upper(), nombre)


def _retorno(parametros: list[Parametro], con_instancia: bool) -> Parametro | None:
    """Valor de función: el parámetro declarado Return o, en una función, el que se llama RET_VAL."""
    if con_instancia:
        return None
    return next((p for p in parametros if p.declaracion == "Return" or p.nombre.upper() == "RET_VAL"), None)


def llamada_scl(nombre: str, parametros: list[Parametro], con_instancia: bool, instancia: str = "",
                valor: Callable[[Parametro], str] | None = None) -> str:
    """Llamada en SCL con todos los parámetros; `valor` da lo que se conecta a cada uno."""
    valor = valor or (lambda p: f"<{p.tipo or 'valor'}>")
    utiles = de_llamada(parametros)
    retorno = _retorno(utiles, con_instancia)
    asignaciones = [f"{p.nombre} {'=>' if p.declaracion == 'Output' else ':='} {valor(p)}"
                    for p in utiles if p is not retorno]
    objetivo = (instancia or f"#Inst_{nombre}") if con_instancia else nombre
    cabecera = f"{valor(retorno)} := {objetivo}(" if retorno else f"{objetivo}("
    sangria = ",\n" + " " * len(cabecera)
    return cabecera + sangria.join(asignaciones) + ");"


def caja_libre_kop(nombre: str, version: str, parametros: list[Parametro], con_instancia: bool) -> str:
    """Nodo JSON de `crear_kop` para una instrucción de librería que no está en el catálogo de cajas."""
    entradas = {p.nombre: f"<{p.tipo}>" for p in visibles(parametros) if p.declaracion in ("Input", "InOut")}
    salidas = {p.nombre: f"<{p.tipo}>" for p in visibles(parametros) if p.declaracion in ("Output", "Return")}
    nodo: dict[str, Any] = {"caja_libre": {"parte": nombre, "version": version.lstrip("Vv"), "flujo": ["en", "eno"]}}
    if con_instancia:
        nodo["instancia"] = f"#Inst_{nombre}"
    nodo["entradas"], nodo["salidas"] = entradas, salidas
    return json.dumps(nodo, ensure_ascii=False)


def bloque_de_prueba(nombre_bloque: str, instruccion: str, parametros: list[Parametro] | tuple[Parametro, ...],
                     con_instancia: bool, como_parametro: frozenset[str] = frozenset()) -> str:
    """FB en SCL que llama la instrucción con cada parámetro conectado a una variable de su tipo.

    Es lo que compila el banco: si TIA lo acepta, la llamada que muestra la ficha es correcta.
    Las variables van en Static, salvo las de tipos que solo se admiten como parámetro del bloque: los objetos
    tecnológicos (TO_...) y los de `como_parametro` (en mayúsculas), que van en VAR_INPUT o VAR_IN_OUT.
    """
    utiles = de_llamada(parametros)
    secciones: dict[str, list[str]] = {"VAR_INPUT": [], "VAR_IN_OUT": [], "VAR": []}
    if con_instancia:
        secciones["VAR"].append(f"      Inst : {tipo_de_instancia(instruccion)};")
    for p in utiles:
        tipo = tipo_scl(p.tipo)
        solo_parametro = tipo.upper().startswith("TO_") or tipo.upper() in como_parametro
        seccion = "VAR" if not solo_parametro else ("VAR_INPUT" if p.declaracion == "Input" else "VAR_IN_OUT")
        secciones[seccion].append(f"      v_{p.nombre} : {tipo};")
    llamada = llamada_scl(instruccion, utiles, con_instancia, "#Inst", lambda p: f"#v_{p.nombre}")
    lineas = [f'FUNCTION_BLOCK "{nombre_bloque}"', "{ S7_Optimized_Access := 'TRUE' }", "VERSION : 0.1"]
    for titulo, variables in secciones.items():
        if variables:
            lineas += [f"   {titulo}", *variables, "   END_VAR"]
    lineas += ["", "BEGIN", *("   " + linea for linea in llamada.splitlines()), "END_FUNCTION_BLOCK", ""]
    return "\n".join(lineas)

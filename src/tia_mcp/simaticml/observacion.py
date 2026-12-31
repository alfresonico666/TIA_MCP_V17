"""Tabla de observación (watch table) como SimaticML. Python puro.

Solo sirve para OBSERVAR: ninguna entrada lleva valor de modificación ni intención de modificar, y las tablas de
forzado no existen en este servidor. La usa el usuario cuando está online para ver las señales de una prueba.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape

from ..errores import EntradaInvalida

# Formato de visualización según el tipo de datos de la variable (nombres del enumerado de Openness V17).
FORMATO_POR_TIPO = {
    "bool": "Bool",
    "byte": "Hex", "word": "Hex", "dword": "Hex",
    "sint": "DEC_signed", "int": "DEC_signed", "dint": "DEC_signed",
    "usint": "DEC_unsigned", "uint": "DEC_unsigned", "udint": "DEC_unsigned",
    "real": "Float", "lreal": "Float",
    "time": "Time", "date": "Date", "time_of_day": "TIME_OF_DAY", "tod": "TIME_OF_DAY",
    "char": "Character", "string": "String",
}
FORMATOS = frozenset({"Bool", "Bin", "Hex", "Octal", "BCD", "DEC_signed", "DEC_unsigned", "Float", "Time", "Date",
                      "TIME_OF_DAY", "Character", "String", "SIMATIC_Time", "Counter"})
_SIEMPRE = "Permanent"


@dataclass(frozen=True)
class Entrada:
    nombre: str = ""        # como se ve en TIA: "Motor", "DB_Bomba".Velocidad
    direccion: str = ""     # %M0.0 (opcional si hay nombre)
    formato: str = ""       # vacío = el que TIA ponga por defecto

    def __post_init__(self) -> None:
        if not self.nombre and not self.direccion:
            raise EntradaInvalida("Cada entrada de la tabla de observación necesita 'nombre' o 'direccion'.")
        if self.formato and self.formato not in FORMATOS:
            raise EntradaInvalida(f"Formato '{self.formato}' no válido. Usa uno de: {', '.join(sorted(FORMATOS))}.")


def entrada_desde_json(datos: dict[str, Any], tipos: dict[str, tuple[str, str]] | None = None) -> Entrada:
    """`datos`: {"nombre", "direccion", "formato"}. `tipos`: nombre de variable → (tipo, dirección), de las tablas.

    Sin formato, se elige por el tipo de la variable. Claves que piden modificar un valor se rechazan.
    """
    prohibidas = sorted(set(datos) - {"nombre", "direccion", "formato", "comentario"})
    if prohibidas:
        raise EntradaInvalida(f"Campos no admitidos en una tabla de observación: {', '.join(prohibidas)}. Este "
                              f"servidor solo observa: no escribe ni fuerza valores en un PLC.")
    nombre = como_operando(str(datos.get("nombre", "")).strip())
    tipo, direccion_tag = (tipos or {}).get(nombre.strip('"'), ("", ""))
    formato = str(datos.get("formato", "")).strip() or FORMATO_POR_TIPO.get(tipo.lower(), "")
    return Entrada(nombre=nombre, direccion=str(datos.get("direccion", "")).strip() or direccion_tag, formato=formato)


def como_operando(nombre: str) -> str:
    """`Motor` → `"Motor"`; `DB_X.campo` → `"DB_X".campo`; lo que ya trae comillas o es dirección no cambia."""
    if not nombre or nombre.startswith(('"', "%")):
        return nombre
    base, punto, resto = nombre.partition(".")
    return f'"{base}"{punto}{resto}'


def documento(nombre_tabla: str, entradas: list[Entrada]) -> str:
    if not nombre_tabla.strip():
        raise EntradaInvalida("La tabla de observación necesita nombre.")
    if not entradas:
        raise EntradaInvalida("La tabla de observación necesita al menos una entrada.")
    filas = "".join(_fila(indice, entrada) for indice, entrada in enumerate(entradas, start=1))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Document>\n  <Engineering version="V17" />\n'
            '  <SW.WatchAndForceTables.PlcWatchTable ID="0">\n'
            f"    <AttributeList><Name>{escape(nombre_tabla.strip())}</Name></AttributeList>\n"
            f"    <ObjectList>{filas}\n    </ObjectList>\n"
            "  </SW.WatchAndForceTables.PlcWatchTable>\n</Document>\n")


def _fila(indice: int, e: Entrada) -> str:
    """Como la exporta TIA V17: con nombre no lleva dirección, y nada que hable de modificar (`ModifyIntention` es de
    solo lectura: con ese atributo TIA rechaza la tabla entera)."""
    atributos = [("Address", "" if e.nombre else e.direccion), ("DisplayFormat", e.formato),
                 ("MonitorTrigger", _SIEMPRE), ("Name", e.nombre)]
    cuerpo = "".join(f"<{clave}>{escape(valor)}</{clave}>" for clave, valor in atributos if valor)
    return (f'\n      <SW.WatchAndForceTables.PlcWatchTableEntry ID="{indice}" CompositionName="Entries">'
            f"<AttributeList>{cuerpo}</AttributeList></SW.WatchAndForceTables.PlcWatchTableEntry>")

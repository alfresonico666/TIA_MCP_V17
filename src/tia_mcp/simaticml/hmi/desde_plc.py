"""Variables HMI a partir de un bloque de datos del PLC: una por cada dato elemental.

Evita escribir a mano la tabla de variables del panel: se toma el DB que hace de interfaz con el HMI (o el DB de
instancia de un equipo), se recorren sus estructuras y UDT, y sale la lista que entiende `generador.generar_tags`,
con acceso simbólico. Los arreglos no se expanden: una variable por elemento llenaría el panel; se informan aparte.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..modelo import Miembro

# tipo del PLC (en minúsculas) -> tipo que entiende el generador de variables HMI
_TIPOS = {"bool": "Bool", "byte": "Byte", "word": "Word", "dword": "DWord", "sint": "SInt", "usint": "USInt",
          "int": "Int", "uint": "UInt", "dint": "DInt", "udint": "UDInt", "real": "Real", "lreal": "LReal",
          "time": "Time", "char": "Char", "dtl": "DTL", "string": "String", "wstring": "WString",
          "date": "Date", "time_of_day": "Time_Of_Day", "tod": "Time_Of_Day", "wchar": "WChar"}
_CADENA = re.compile(r"^(w?string)\s*\[\s*(\d+)\s*\]$", re.I)
SECCIONES = ("Input", "Output", "InOut", "Static")      # las que un panel puede leer de un DB o de un DB de instancia


def tags_de_db(db: str, miembros: list[Miembro], conexion: str,
               udts: Mapping[str, list[Miembro]] | None = None, filtro: list[str] | None = None,
               ciclo: str = "100 ms", prefijo: str | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """(variables HMI, lo que se dejó fuera con su motivo).

    `filtro`: rutas dentro del DB que interesan ("Motor1", "Motor1.Cmd"); sin él, todo el DB.
    `prefijo`: comienzo del nombre de cada variable HMI (por defecto, el nombre del DB): los nombres de variables
    HMI son únicos en todo el panel, así que conviene que digan de dónde vienen.
    """
    tags: list[dict[str, Any]] = []
    omitidos: list[str] = []
    inicio = db if prefijo is None else prefijo

    def recorrer(lista: list[Miembro], ruta: tuple[str, ...], en_curso: tuple[str, ...]) -> None:
        for miembro in lista:
            actual = (*ruta, miembro.nombre)
            punteada = ".".join(actual)
            tipo = miembro.tipo.strip()
            if tipo.lower().startswith("array"):
                if _interesa(punteada, filtro):
                    omitidos.append(f"{punteada}: arreglo ({tipo}); crea solo los elementos que el panel necesite "
                                    f"(crear_tags con \"tag_plc\": \"{db}.{punteada}[n]\")")
                continue
            hijos = list(miembro.hijos)
            udt = tipo.strip('"') if tipo.startswith('"') else None
            if not hijos and udt:
                if udt in en_curso:
                    continue
                if udts is None or udt not in udts:
                    if _interesa(punteada, filtro):
                        omitidos.append(f"{punteada}: no se pudo leer el UDT \"{udt}\"")
                    continue
                recorrer(list(udts[udt]), actual, (*en_curso, udt))
                continue
            if hijos or tipo.lower() == "struct":
                recorrer(hijos, actual, en_curso)
                continue
            if not _interesa(punteada, filtro):
                continue
            conocido = _tipo_hmi(tipo)
            if conocido is None:
                omitidos.append(f"{punteada}: tipo {tipo} sin equivalente en un panel Basic")
                continue
            tag: dict[str, Any] = {"nombre": "_".join(p for p in (inicio, *actual) if p), "tipo": conocido[0],
                                   "conexion": conexion, "tag_plc": f"{db}.{punteada}", "ciclo": ciclo}
            if conocido[1]:
                tag["longitud"] = conocido[1]
            if miembro.comentario:
                tag["comentario"] = miembro.comentario
            tags.append(tag)

    recorrer(miembros, (), ())
    return tags, omitidos


def _tipo_hmi(tipo: str) -> tuple[str, int | None] | None:
    cadena = _CADENA.match(tipo)
    if cadena:
        return _TIPOS[cadena.group(1).lower()], int(cadena.group(2))
    conocido = _TIPOS.get(tipo.lower())
    return (conocido, None) if conocido else None


def _interesa(ruta: str, filtro: list[str] | None) -> bool:
    """La ruta está dentro de alguna de las pedidas (o no hay filtro)."""
    if not filtro:
        return True
    return any(ruta == f or ruta.startswith(f + ".") for f in (x.strip().strip(".") for x in filtro) if f)

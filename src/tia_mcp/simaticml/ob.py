"""Clases de OB de un S7-1200 en TIA Portal V17 y el OB vacío en SCL que fija la clase.

Cada clase de la tabla se creó en TIA real (firmware V4.5). Python puro.

Una fuente SCL no dice de qué clase es su `ORGANIZATION_BLOCK`: TIA la importa siempre como ciclo de programa.
Pero si ya existe un OB con ese nombre, la fuente lo rellena y conserva su clase, su número y su tiempo de ciclo.
Por eso un OB en SCL se hace en dos pasos: primero el OB vacío de la clase (`ob_vacio_scl`), luego la fuente.
"""
from __future__ import annotations

import difflib
from collections.abc import Collection
from dataclasses import dataclass
from xml.sax.saxutils import escape

from ..errores import EntradaInvalida

PRIMER_NUMERO_LIBRE = 123
_NS_TEXTO = "http://www.siemens.com/automation/Openness/SW/NetworkSource/StructuredText/v3"


@dataclass(frozen=True)
class ClaseOb:
    clase: str        # como la escribe TIA (SecondaryType)
    numero: int       # el número habitual
    varios: bool      # admite más de un OB: el habitual o uno libre desde 123
    uso: str


CLASES_OB: dict[str, ClaseOb] = {c.clase: c for c in (
    ClaseOb("ProgramCycle", 1, True, "ciclo de programa (Main)"),
    ClaseOb("Startup", 100, True, "arranque: una vez al pasar a RUN"),
    ClaseOb("CyclicInterrupt", 30, True, "alarma cíclica: cada tiempo fijo (PID, muestreo, filtros)"),
    ClaseOb("TimeDelayInterrupt", 20, True, "alarma de retardo (la dispara SRT_DINT)"),
    ClaseOb("HardwareInterrupt", 40, True, "alarma de proceso (flanco de una entrada, contador rápido)"),
    ClaseOb("TimeOfDay", 10, True, "alarma horaria"),
    ClaseOb("TimeErrorInterrupt", 80, False, "error de tiempo (ciclo máximo excedido)"),
    ClaseOb("DiagnosticErrorInterrupt", 82, False, "alarma de diagnóstico de un módulo"),
    ClaseOb("PullOrPlugOfModules", 83, False, "extracción o inserción de un módulo"),
    ClaseOb("RackOrStationFailure", 86, False, "fallo de bastidor o de una estación PROFINET"),
    ClaseOb("Status", 55, False, "alarma de estado de un dispositivo PROFINET"),
    ClaseOb("Update", 56, False, "alarma de actualización de un dispositivo PROFINET"),
    ClaseOb("Profile", 57, False, "alarma de perfil de un dispositivo PROFINET"),
    ClaseOb("MC-PreServo", 67, False, "antes del regulador de ejes (solo si existe MC-Servo)"),
    ClaseOb("MC-PostServo", 95, False, "después del regulador de ejes (solo si existe MC-Servo)"),
)}
CICLICA = "CyclicInterrupt"


def clase_ob(nombre: str) -> ClaseOb:
    """La clase tal como la escribe TIA; acepta mayúsculas y minúsculas distintas."""
    por_minusculas = {c.lower(): c for c in CLASES_OB}
    clave = por_minusculas.get(str(nombre).strip().lower())
    if clave is None:
        parecidas = difflib.get_close_matches(str(nombre), list(CLASES_OB), n=3, cutoff=0.5)
        pista = f" ¿Quisiste decir {', '.join(parecidas)}?" if parecidas else ""
        raise EntradaInvalida(f"'{nombre}' no es una clase de OB de un S7-1200.{pista} Clases: {', '.join(CLASES_OB)}. "
                              f"MC-Servo y MC-Interpolator los crea TIA al añadir un eje.")
    return CLASES_OB[clave]


def numero_para(clase: str, usados: Collection[int]) -> int:
    """Número para un OB nuevo: el habitual de su clase si está libre; si no, el primero libre desde 123."""
    c = clase_ob(clase)
    if c.numero not in usados:
        return c.numero
    if not c.varios:
        raise EntradaInvalida(f"Solo puede haber un OB de clase {c.clase} (OB{c.numero}) y ya existe.")
    numero = PRIMER_NUMERO_LIBRE
    while numero in usados:
        numero += 1
    return numero


def ayuda_clases() -> list[str]:
    return [f"{c.clase}: OB{c.numero}{' (o libre desde 123)' if c.varios else ' (único)'}, {c.uso}"
            for c in CLASES_OB.values()]


def ob_vacio_scl(nombre: str, numero: int, clase: str, ns_interfaz: str) -> str:
    """SimaticML de un OB en SCL sin código. TIA le añade las entradas informativas de su clase."""
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Document>\n  <Engineering version="V17" />\n'
            '  <SW.Blocks.OB ID="0">\n    <AttributeList>'
            f'<Interface><Sections xmlns="{ns_interfaz}"><Section Name="Input" /><Section Name="Temp" />'
            '<Section Name="Constant" /></Sections></Interface><MemoryLayout>Optimized</MemoryLayout>'
            f"<Name>{escape(nombre)}</Name><Number>{int(numero)}</Number>"
            f"<ProgrammingLanguage>SCL</ProgrammingLanguage><SecondaryType>{escape(clase_ob(clase).clase)}"
            "</SecondaryType></AttributeList>\n    <ObjectList>"
            '<SW.Blocks.CompileUnit ID="1" CompositionName="CompileUnits"><AttributeList><NetworkSource>'
            f'<StructuredText xmlns="{_NS_TEXTO}" /></NetworkSource><ProgrammingLanguage>SCL</ProgrammingLanguage>'
            "</AttributeList></SW.Blocks.CompileUnit></ObjectList>\n  </SW.Blocks.OB>\n</Document>\n")

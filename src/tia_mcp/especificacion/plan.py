"""De la especificación al plan: los pasos que crean el proyecto, en orden y por etapas. No toca TIA."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .modelo import Bloque, Equipo, Especificacion

ETAPAS = ("hardware", "variables", "programa", "hmi")
_AL_TERMINAR = {"hardware": "compila el hardware del PLC", "variables": "compila el software del PLC",
                "programa": "compila el software del PLC", "hmi": "compila el panel"}
_QUE_ES = {"scl": "fuente SCL", "kop": "bloque KOP", "fup": "bloque FUP", "maquina_estados": "máquina de estados",
           "db_instancia": "DB de instancia", "reutilizar": "bloque de un proyecto aprendido"}


@dataclass(frozen=True)
class Paso:
    etapa: str
    accion: str         # plc, modulo, interfaz, panel, tags, constantes, observacion, bloque, tabla_hmi o pantalla
    texto: str          # lo que hace, en una línea
    datos: Any = None


def planear(e: Especificacion) -> list[Paso]:
    return [*_hardware(e), *_variables(e), *_programa(e), *_hmi(e)]


def como_texto(pasos: list[Paso], etapa: str | None = None) -> str:
    lineas = []
    for nombre in ETAPAS if etapa is None else (etapa,):
        de_la_etapa = [p for p in pasos if p.etapa == nombre]
        if not de_la_etapa:
            lineas.append(f"Etapa {nombre}: nada que hacer.")
            continue
        lineas.append(f"Etapa {nombre} ({len(de_la_etapa)} pasos; al terminar {_AL_TERMINAR[nombre]}):")
        lineas += [f"  {numero}. {paso.texto}" for numero, paso in enumerate(de_la_etapa, start=1)]
    return "\n".join(lineas)


def _hardware(e: Especificacion) -> list[Paso]:
    pasos = []
    if e.plc.referencia:
        pasos.append(Paso("hardware", "plc", f"CPU {e.plc.referencia} como '{e.plc.nombre}'", e.plc))
    pasos += [Paso("hardware", "modulo", f"módulo '{m.nombre}' ({m.identificador}) en la posición {m.posicion} de "
                                         f"'{e.plc.nombre}'", m) for m in e.plc.modulos]
    pasos += _interfaz(e.plc)
    if e.panel is not None:
        if e.panel.referencia:
            pasos.append(Paso("hardware", "panel", f"panel {e.panel.referencia} como '{e.panel.nombre}', en la "
                                                   f"subred de '{e.plc.nombre}'", e.panel))
        pasos += _interfaz(e.panel)
    return pasos


def _interfaz(equipo: Equipo) -> list[Paso]:
    ajustes = [f"{nombre} {valor}" for nombre, valor in (("IP", equipo.ip), ("máscara", equipo.mascara),
                                                        ("nombre PROFINET", equipo.nombre_profinet)) if valor]
    if not ajustes:
        return []
    return [Paso("hardware", "interfaz", f"interfaz de '{equipo.nombre}': {', '.join(ajustes)}", equipo)]


def _variables(e: Especificacion) -> list[Paso]:
    pasos = []
    for tabla in dict.fromkeys(s.tabla for s in e.senales):
        senales = [s for s in e.senales if s.tabla == tabla]
        pasos.append(Paso("variables", "tags", f"tabla de variables '{tabla}': {len(senales)} señales "
                                               f"({senales[0].direccion} … {senales[-1].direccion})", (tabla, senales)))
    for tabla in dict.fromkeys(c.tabla for c in e.constantes):
        constantes = [c for c in e.constantes if c.tabla == tabla]
        pasos.append(Paso("variables", "constantes", f"constantes de usuario en '{tabla}': "
                                                     f"{', '.join(c.nombre for c in constantes)}", (tabla, constantes)))
    pasos += [Paso("variables", "observacion", f"tabla de observación '{o.tabla}': {', '.join(o.senales)}", o)
              for o in e.observacion]
    return pasos


def _programa(e: Especificacion) -> list[Paso]:
    return [Paso("programa", "bloque", _texto_del_bloque(b), b) for b in e.bloques]


def _texto_del_bloque(b: Bloque) -> str:
    nombres = ", ".join(b.nombres) or "sin nombre"
    carpeta = f" en la carpeta '{b.carpeta}'" if b.carpeta else ""
    if b.clase == "db_instancia":
        return f"DB de instancia '{nombres}' de '{b.datos['fb']}'"
    if b.clase == "reutilizar":
        return f"'{b.datos['bloque']}' traído de '{b.datos['origen']}' como '{nombres}'{carpeta}"
    return f"{_QUE_ES[b.clase]}: {nombres}{carpeta}"


def _hmi(e: Especificacion) -> list[Paso]:
    pasos = [Paso("hmi", "tabla_hmi", f"tabla de variables HMI '{t.tabla}' con los datos de '{t.db}' por la conexión "
                                      f"'{e.hmi.conexion}'", t) for t in e.hmi.tablas]
    pasos += [Paso("hmi", "pantalla", f"pantalla '{p['nombre']}'" + (f" (n.º {p['numero']})" if "numero" in p else ""),
                   p) for p in e.hmi.pantallas]
    return pasos

"""Verificación previa de código SCL antes de importarlo a TIA.

TIA informa muy mal los errores de importación de fuentes externas; aquí se detectan antes, con su línea, los
fallos más comunes: bloques, secciones (VAR, STRUCT) y estructuras de control sin cerrar o mal anidados,
paréntesis sin pareja y caracteres no ASCII en identificadores. Lo definitivo es la compilación en TIA.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_BLOQUES = ("FUNCTION_BLOCK", "FUNCTION", "ORGANIZATION_BLOCK", "DATA_BLOCK", "TYPE")
_SECCIONES = ("VAR", "VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT", "VAR_TEMP")
_CIERRE = {clave: f"END_{clave}" for clave in (*_BLOQUES, "IF", "CASE", "FOR", "WHILE", "REPEAT", "REGION", "STRUCT")}
_CIERRE |= dict.fromkeys(_SECCIONES, "END_VAR")
_CIERRE |= {"(": ")", "[": "]"}
_ABREN: dict[str, set[str]] = {}                    # cierre -> lo que puede cerrar
for _abre, _cierra in _CIERRE.items():
    _ABREN.setdefault(_cierra, set()).add(_abre)
# Textos, nombres entre comillas y comentarios en una sola pasada: así 'http://x' no abre un comentario.
_LEXEMAS = re.compile(r"'(?:[^'$\n]|\$.)*'|\"[^\"\n]*\"|//[^\n]*|\(\*.*?\*\)|/\*.*?\*/", re.DOTALL)
_NOMBRES = re.compile(r'"[^"\n]*"')
# El nombre de una REGION (también tras END_REGION) y el texto de TITLE son libres: pueden contener IF, CASE,
# FOR... sin abrir nada.
_TEXTO_LIBRE = re.compile(r"^([ \t]*(?:REGION|END_REGION|TITLE)\b)(?![ \t]*:)[^\n]*", re.MULTILINE | re.IGNORECASE)
# Palabras y signos de agrupación. No cuentan los nombres de variable: #Tipo, "DB".Tipo ni la declaración Tipo : Int.
_SIGNOS = re.compile(r"(?<![#.\w])[A-Za-z_]\w*\b(?!\s*:)|[()\[\]]")


@dataclass
class ResultadoVerificacion:
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    bloques: list[str] = field(default_factory=list)

    @property
    def correcto(self) -> bool:
        return not self.errores

    def resumen(self) -> str:
        lineas = [f"Bloques detectados: {', '.join(self.bloques) or 'ninguno'}"]
        lineas += [f"  ERROR: {e}" for e in self.errores]
        lineas += [f"  AVISO: {a}" for a in self.advertencias]
        return "\n".join(lineas)


def verificar(codigo: str) -> ResultadoVerificacion:
    resultado = ResultadoVerificacion()
    limpio = _TEXTO_LIBRE.sub(r"\1", _LEXEMAS.sub(_sin_contenido, codigo))
    esqueleto = _NOMBRES.sub('""', limpio)
    resultado.bloques = _nombres_de_bloques(limpio)
    if not resultado.bloques:
        resultado.errores.append("No hay ninguna declaración de bloque (FUNCTION_BLOCK, FUNCTION, DATA_BLOCK...).")
    resultado.errores += _sin_pareja(esqueleto)
    palabras = {signo.upper() for signo in _SIGNOS.findall(esqueleto)}
    if palabras & {"FUNCTION_BLOCK", "FUNCTION", "ORGANIZATION_BLOCK"} and "BEGIN" not in palabras:
        resultado.errores.append("Falta BEGIN antes del código del bloque.")
    for numero, linea in enumerate(limpio.splitlines(), start=1):
        if any(ord(c) > 127 for c in linea):
            resultado.advertencias.append(f"Línea {numero}: caracteres no ASCII fuera de comentarios/textos "
                                          f"(acentos, ñ); TIA suele rechazarlos en identificadores.")
    return resultado


def _sin_pareja(esqueleto: str) -> list[str]:
    """Aperturas sin su cierre y cierres sin su apertura, con la línea de cada uno."""
    errores: list[str] = []
    pila: list[tuple[str, int]] = []                # (lo que se abrió, línea)
    for numero, linea in enumerate(esqueleto.splitlines(), start=1):
        for signo in (s.upper() for s in _SIGNOS.findall(linea)):
            if signo in _CIERRE:
                pila.append((signo, numero))
            elif signo in _ABREN:
                abierto = next((i for i in range(len(pila) - 1, -1, -1) if pila[i][0] in _ABREN[signo]), None)
                if abierto is None:
                    errores.append(f"Línea {numero}: {signo} sin {' / '.join(sorted(_ABREN[signo]))} que lo abra.")
                else:                                # lo que quedó abierto por encima no se cerró
                    errores += [_abierto(*pendiente) for pendiente in pila[abierto + 1:]]
                    del pila[abierto:]
    return errores + [_abierto(*pendiente) for pendiente in pila]


def _abierto(signo: str, linea: int) -> str:
    nota = " (o un comentario (* sin terminar)" if signo == "(" else ""
    return f"Línea {linea}: {signo} sin su {_CIERRE[signo]}{nota}."


def _nombres_de_bloques(codigo: str) -> list[str]:
    patron = re.compile(r'^\s*(FUNCTION_BLOCK|FUNCTION|ORGANIZATION_BLOCK|DATA_BLOCK|TYPE)\s+("[^"]+"|\w+)',
                        re.IGNORECASE | re.MULTILINE)
    return [f"{m.group(1).upper()} {m.group(2)}" for m in patron.finditer(codigo)]


def _sin_contenido(m: re.Match[str]) -> str:
    """Un texto queda como ''; un nombre entre comillas se conserva; un comentario, solo sus saltos de línea."""
    lexema = m.group(0)
    if lexema[0] == "'":
        return "''"
    return lexema if lexema[0] == '"' else "\n" * lexema.count("\n")

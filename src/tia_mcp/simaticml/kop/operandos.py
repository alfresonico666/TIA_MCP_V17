"""Operandos KOP escritos como en TIA → nodos <Access> de SimaticML.

    #Marcha                 variable local (interfaz del bloque)
    #T1.Q                   miembro de una multiinstancia
    #Lista[3]  #Lista[#i]   elemento de arreglo (índice constante o variable; varias dimensiones: [1,2])
    #Palabra.%X3            bit 3 de una palabra (también %B1, %W0)
    "Motor"  / Motor        variable global (tabla de variables)
    "DB_Datos".Nivel        miembro de un DB global
    #MAXIMO  "LIMITE"       constante local (sección Constant) o constante de usuario global
    T#5s  DINT#5            constante con tipo (TypedConstant)
    10  2.5  TRUE  16#FF    constante literal (Int / Real / Bool / Byte-Word-DWord); también 'texto'
    %I0.0  %MW10  %IW64:P   dirección absoluta (mejor usar la tabla de variables)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from ...errores import EntradaInvalida

_ENTERO = re.compile(r"^[+-]?\d+$")
_REAL = re.compile(r"^[+-]?\d+\.\d+([eE][+-]?\d+)?$")
_IDENTIFICADOR = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\[\]]+\])?(\.(%?[A-Za-z_][A-Za-z0-9_]*)(\[[^\[\]]+\])?)*$")
_ABSOLUTA = re.compile(r"^%(?P<area>I|Q|M)(?P<ancho>[BWD]?)(?P<byte>\d+)(\.(?P<bit>[0-7]))?(?P<periferia>:P)?$",
                       re.IGNORECASE)
_INDICE = re.compile(r"^(?P<nombre>[^\[\]]+)\[(?P<indices>[^\[\]]+)\]$")
_BASE = re.compile(r"^(?P<base>2|8|16)#(?P<digitos>[0-9A-Fa-f_]+)$")
_BITS_POR_DIGITO = {"2": 1, "8": 3, "16": 4}
_REBANADA = re.compile(r"^%(?P<ancho>[XBWD])(?P<n>\d+)$", re.IGNORECASE)
_AREAS = {"I": "Input", "Q": "Output", "M": "Memory"}
_AREAS_PERIFERIA = {"I": "PeripheryInput", "Q": "PeripheryOutput"}
_ANCHOS = {"": "Bool", "B": "Byte", "W": "Word", "D": "DWord"}
_REALES = ("Real", "LReal")
_INT_MAXIMO = 32767


@dataclass(frozen=True)
class Contexto:
    """Nombres que cambian el alcance de un operando: constantes locales y de usuario."""
    constantes_locales: frozenset[str] = frozenset()
    constantes_globales: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Componente:
    nombre: str
    indices: tuple[Operando, ...] = ()
    rebanada: str | None = None            # SliceAccessModifier: x3, b1, w0

    def xml(self) -> str:
        atributos = f"Name={quoteattr(self.nombre)}"
        if self.rebanada:
            atributos += f' SliceAccessModifier="{self.rebanada}"'
        if not self.indices:
            return f"<Component {atributos} />"
        return f'<Component {atributos} AccessModifier="Array">' + "".join(i.xml(None) for i in self.indices) \
               + "</Component>"


@dataclass(frozen=True)
class Operando:
    alcance: str      # GlobalVariable | LocalVariable | GlobalConstant | LocalConstant | LiteralConstant |
    #                   TypedConstant | Address
    componentes: tuple[Componente, ...] = field(default=())
    valor: str = ""
    tipo: str = ""

    @property
    def es_constante(self) -> bool:
        return self.alcance in ("LiteralConstant", "TypedConstant", "GlobalConstant", "LocalConstant")

    def xml(self, uid: int | None) -> str:
        """Nodo <Access>; `uid=None` para accesos anidados (índices de arreglo), que no llevan UId."""
        atributo_uid = f' UId="{uid}"' if uid is not None else ""
        cabecera = f'<Access Scope="{self.alcance}"{atributo_uid}>'
        if self.alcance in ("GlobalConstant", "LocalConstant"):
            return f"{cabecera}<Constant Name={quoteattr(self.valor)} /></Access>"
        if self.es_constante:
            tipo = f"<ConstantType>{escape(self.tipo)}</ConstantType>" if self.tipo else ""
            return f"{cabecera}<Constant>{tipo}<ConstantValue>{escape(self.valor)}</ConstantValue></Constant></Access>"
        if self.alcance == "Address":
            return f"{cabecera}{self.valor}</Access>"
        return f"{cabecera}<Symbol>" + "".join(c.xml() for c in self.componentes) + "</Symbol></Access>"

    def xml_instancia(self, uid: int) -> str:
        """<Instance> lleva los <Component> directamente (sin <Symbol>)."""
        return (f'<Instance Scope="{self.alcance}" UId="{uid}">'
                + "".join(c.xml() for c in self.componentes) + "</Instance>")


_SIN_CONTEXTO = Contexto()


def operando(texto: str, tipo_sugerido: str | None = None,  # noqa: PLR0912 - un caso por forma de operando
             contexto: Contexto = _SIN_CONTEXTO) -> Operando:
    t = str(texto).strip()
    if not t:
        raise EntradaInvalida("Operando vacío.")
    if t.startswith("#"):
        if t[1:] in contexto.constantes_locales:
            return Operando("LocalConstant", valor=t[1:])
        return Operando("LocalVariable", _componentes(t[1:], contexto))
    if t.startswith('"'):
        if t.count('"') == 2 and t.endswith('"') and t[1:-1] in contexto.constantes_globales:
            return Operando("GlobalConstant", valor=t[1:-1])
        return Operando("GlobalVariable", _componentes(t, contexto))
    if t.startswith("%"):
        return _absoluta(t)
    if t.startswith("'"):
        return Operando("LiteralConstant", valor=t, tipo="String")
    if t.upper() in ("TRUE", "FALSE"):
        return Operando("LiteralConstant", valor=t.upper(), tipo="Bool")
    en_base = _BASE.match(t)
    if en_base:  # 16#FF, 2#1010: literal con tipo de bits (TIA no lo acepta como constante "con tipo")
        return Operando("LiteralConstant", valor=t, tipo=_tipo_de_bits(en_base, tipo_sugerido))
    if "#" in t:
        return Operando("TypedConstant", valor=t)
    if _ENTERO.match(t):
        if tipo_sugerido in _REALES:
            return Operando("LiteralConstant", valor=f"{t}.0", tipo=tipo_sugerido)
        tipo = tipo_sugerido or ("Int" if abs(int(t)) <= _INT_MAXIMO else "DInt")
        return Operando("LiteralConstant", valor=t, tipo=tipo)
    if _REAL.match(t):
        return Operando("LiteralConstant", valor=t, tipo=tipo_sugerido if tipo_sugerido in _REALES else "Real")
    if _IDENTIFICADOR.match(t):
        if t in contexto.constantes_globales:
            return Operando("GlobalConstant", valor=t)
        return Operando("GlobalVariable", _componentes(t, contexto))
    raise EntradaInvalida(f"No entiendo el operando '{t}'. Usa #local, \"Global\", \"DB\".campo, #Lista[3], "
                          f"T#5s, 10, 2.5 o TRUE.")


def _tipo_de_bits(coincidencia: re.Match[str], tipo_sugerido: str | None) -> str:
    if tipo_sugerido in ("Byte", "Word", "DWord", "LWord"):
        return tipo_sugerido
    bits = len(coincidencia.group("digitos").replace("_", "")) * _BITS_POR_DIGITO[coincidencia.group("base")]
    return "Byte" if bits <= 8 else "Word" if bits <= 16 else "DWord"


def instancia(texto: str) -> Operando:
    """Instancia de un temporizador/contador/FB: #Multiinstancia o "DB_Instancia"."""
    resultado = operando(texto)
    if resultado.alcance not in ("LocalVariable", "GlobalVariable"):
        raise EntradaInvalida(f"La instancia debe ser #Multiinstancia o \"DB\": '{texto}'.")
    return resultado


def _componentes(texto: str, contexto: Contexto) -> tuple[Componente, ...]:
    resultado: list[Componente] = []
    for parte in _partir(texto):
        rebanada = _REBANADA.match(parte)
        if rebanada:
            if not resultado or resultado[-1].rebanada:
                raise EntradaInvalida(f"Acceso a bit mal formado en '{texto}' (ej. #Palabra.%X3).")
            anterior = resultado[-1]
            resultado[-1] = Componente(anterior.nombre, anterior.indices,
                                       f"{rebanada.group('ancho').lower()}{rebanada.group('n')}")
            continue
        indice = _INDICE.match(parte)
        if indice:
            indices = tuple(operando(i, "DInt", contexto) for i in _partir(indice.group("indices"), ","))
            resultado.append(Componente(indice.group("nombre"), indices))
        elif "[" in parte or "]" in parte:
            raise EntradaInvalida(f"Índice de arreglo mal formado: '{parte}' (ej. Lista[3] o Lista[#i]).")
        else:
            resultado.append(Componente(parte))
    return tuple(resultado)


def _partir(texto: str, separador: str = ".") -> list[str]:
    """Divide por `separador` respetando comillas y corchetes."""
    partes, actual, entre_comillas, nivel = [], "", False, 0
    for c in texto:
        if c == '"':
            entre_comillas = not entre_comillas
            if separador == ".":
                continue
        elif c in "[]" and not entre_comillas:
            nivel += 1 if c == "[" else -1
        if c == separador and not entre_comillas and nivel == 0:
            partes.append(actual.strip())
            actual = ""
            continue
        actual += c
    partes.append(actual.strip())
    if any(not p for p in partes) or entre_comillas or nivel != 0:
        raise EntradaInvalida(f"Operando mal formado: '{texto}'.")
    return partes


def _absoluta(texto: str) -> Operando:
    m = _ABSOLUTA.match(texto)
    if not m:
        raise EntradaInvalida(f"Dirección absoluta no soportada: '{texto}' (ej. %I0.0, %MW10, %IW64:P).")
    ancho, area = m.group("ancho").upper(), m.group("area").upper()
    if (ancho == "") != (m.group("bit") is not None):
        raise EntradaInvalida(f"Dirección mal formada: '{texto}'.")
    if m.group("periferia") and area not in _AREAS_PERIFERIA:
        raise EntradaInvalida(f"El acceso directo a periferia (:P) solo existe para %I y %Q: '{texto}'.")
    desplazamiento = int(m.group("byte")) * 8 + int(m.group("bit") or 0)
    nombre_area = _AREAS_PERIFERIA[area] if m.group("periferia") else _AREAS[area]
    nodo = f'<Address Area="{nombre_area}" Type="{_ANCHOS[ancho]}" BitOffset="{desplazamiento}" />'
    return Operando("Address", valor=nodo)

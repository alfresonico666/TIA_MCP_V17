"""Elementos con los que se describe un escalón KOP.

    Serie(
        Paralelo(Contacto("#Marcha"), Contacto("#Motor")),     # retención
        Contacto("#Paro_NC"),
        Caja("TON", instancia="#T_Arranque", entradas={"PT": "T#5s"}),
        Bobina("#Motor"),
    )

Una bobina no cierra el escalón: pueden seguirle más bobinas en serie. Para varias salidas con
condiciones distintas se usa Derivacion(rama1, rama2). Los saltos (Salto, SaltoLista, SaltoSegun) y Retorno sí
cierran el escalón.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ...errores import EntradaInvalida

TIPOS_BOBINA = ("Coil", "SCoil", "RCoil", "PCoil", "NCoil", "ResetIECTimerCoil")
TIPOS_BOBINA_TEMPORIZADOR = ("TP", "TON", "TOF", "TONR", "PT")
_ETIQUETA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MINIMO_DE_SALIDAS = 2     # JMP_LIST y SWITCH nacen en TIA con dos salidas
OPERACIONES_SALTO = {"==": "EQ", "=": "EQ", "<>": "NE", "!=": "NE", ">": "GT", ">=": "GE", "<": "LT", "<=": "LE"}


@dataclass(frozen=True)
class Contacto:
    operando: str
    negado: bool = False


@dataclass(frozen=True)
class ContactoFlanco:
    """Detecta flanco P (subida) o N (bajada) de `operando`; `memoria` guarda el estado anterior."""
    operando: str
    memoria: str
    flanco: str = "P"

    def __post_init__(self) -> None:
        if self.flanco not in ("P", "N"):
            raise EntradaInvalida("El flanco debe ser 'P' o 'N'.")


@dataclass(frozen=True)
class Bobina:
    """tipo: 'Coil' (normal), 'SCoil' (set), 'RCoil' (reset), 'PCoil' / 'NCoil' (flanco, con `memoria`),
    'ResetIECTimerCoil' (RT: el operando es la instancia del temporizador). `negada` solo en 'Coil'."""
    operando: str
    tipo: str = "Coil"
    negada: bool = False
    memoria: str | None = None

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_BOBINA:
            raise EntradaInvalida(f"Tipo de bobina no soportado: {self.tipo}")
        if self.negada and self.tipo != "Coil":
            raise EntradaInvalida("Solo la bobina normal puede ser negada.")
        if (self.tipo in ("PCoil", "NCoil")) != bool(self.memoria):
            raise EntradaInvalida("Las bobinas de flanco (y solo ellas) llevan `memoria`.")


@dataclass(frozen=True)
class BobinaTemporizador:
    """Bobina que arranca un temporizador IEC (TP, TON, TOF, TONR) o le carga el tiempo (PT)."""
    tipo: str
    instancia: str
    tiempo: str

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_BOBINA_TEMPORIZADOR:
            raise EntradaInvalida(f"Bobina de temporizador '{self.tipo}' no válida. "
                                  f"Usa: {', '.join(TIPOS_BOBINA_TEMPORIZADOR)}.")


@dataclass(frozen=True)
class Salto:
    """JMP: salta a la red con esa etiqueta si hay flujo; con `si_no` (JMPN), si no lo hay."""
    etiqueta: str
    si_no: bool = False

    def __post_init__(self) -> None:
        _exigir_etiqueta(self.etiqueta)


@dataclass(frozen=True)
class SaltoLista:
    """JMP_LIST: salta a la etiqueta que ocupa el lugar `indice` (0, 1, 2...) en `destinos`; fuera de ella, sigue."""
    indice: str
    destinos: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.destinos) < _MINIMO_DE_SALIDAS:
            raise EntradaInvalida("saltar_lista necesita al menos 2 etiquetas en `destinos` (para una sola, `saltar`).")
        for etiqueta in self.destinos:
            _exigir_etiqueta(etiqueta)


@dataclass(frozen=True)
class CasoSalto:
    operador: str            # ==, <>, >, >=, <, <=
    valor: str
    etiqueta: str

    def __post_init__(self) -> None:
        if self.operador not in OPERACIONES_SALTO:
            raise EntradaInvalida(f"Comparador no válido '{self.operador}'. Usa: {', '.join(OPERACIONES_SALTO)}.")
        _exigir_etiqueta(self.etiqueta)


@dataclass(frozen=True)
class SaltoSegun:
    """SWITCH: compara `valor` con cada caso, en orden, y salta a la etiqueta del primero que se cumple; si no se
    cumple ninguno, a `si_no` (TIA exige esa salida conectada)."""
    valor: str
    casos: tuple[CasoSalto, ...]
    si_no: str
    tipo: str = "Int"

    def __post_init__(self) -> None:
        if len(self.casos) < _MINIMO_DE_SALIDAS:     # TIA: "At least two non-Boolean inputs are necessary"
            raise EntradaInvalida("saltar_segun necesita al menos 2 casos [comparador, valor, etiqueta]; para uno "
                                  "solo usa `comparar` y `saltar`.")
        _exigir_etiqueta(self.si_no)


@dataclass(frozen=True)
class Retorno:
    """RET: termina el bloque si hay flujo. `valor` (estado que devuelve en ENO): None, "TRUE", "FALSE" u operando."""
    valor: str | None = None


@dataclass(frozen=True)
class Negacion:
    """Invierte el flujo de corriente (--|NOT|--)."""


@dataclass(frozen=True)
class Comparacion:
    """Contacto de comparación: a <operador> b, con tipo de dato (Int, Real, DInt...)."""
    a: str
    operador: str
    b: str
    tipo: str = "Int"


@dataclass(frozen=True)
class Caja:
    """Instrucción de caja del catálogo (TON, CTU, MOVE, ADD, PID_COMPACT, ...) o definida con `libre`."""
    instruccion: str
    instancia: str | None = None
    entradas: dict[str, str] = field(default_factory=dict)
    salidas: dict[str, str] = field(default_factory=dict)
    plantillas: dict[str, str] = field(default_factory=dict)  # p. ej. {"SrcType": "Real"}
    version: str | None = None
    eno: bool = False                 # True: evaluar ENO (TIA inserta las operaciones básicas sin evaluarlo)
    ecuacion: str | None = None       # solo CALCULATE
    # definición propia: {"parte": ..., "version": ..., "flujo": ["en", "eno"]}
    libre: dict[str, Any] | None = None


@dataclass(frozen=True)
class Parametro:
    seccion: str     # Input | Output | InOut
    tipo: str        # tipo de dato del parámetro en el bloque llamado
    operando: str


@dataclass(frozen=True)
class LlamadaBloque:
    """Llamada a un FB (con instancia: "DB_X" o #Multiinstancia) o a un FC (sin instancia)."""
    bloque: str
    tipo_bloque: str = "FB"
    instancia: str | None = None
    parametros: dict[str, Parametro] = field(default_factory=dict)


@dataclass
class Serie:
    elementos: list[Any]

    def __init__(self, *elementos: Any) -> None:
        if not elementos:
            raise EntradaInvalida("Una Serie necesita al menos un elemento.")
        self.elementos = list(elementos)


@dataclass
class Paralelo:
    ramas: list[Any]

    def __init__(self, *ramas: Any) -> None:
        if len(ramas) < 2:
            raise EntradaInvalida("Un Paralelo necesita al menos 2 ramas.")
        self.ramas = list(ramas)


@dataclass
class Derivacion:
    """Varias ramas de salida que reciben el mismo flujo (cada una termina en su bobina o caja)."""
    ramas: list[Any]

    def __init__(self, *ramas: Any) -> None:
        if len(ramas) < 2:
            raise EntradaInvalida("Una derivación necesita al menos 2 ramas.")
        self.ramas = list(ramas)


@dataclass(frozen=True)
class Red:
    titulo: str
    logica: object
    comentario: str = ""
    etiqueta: str = ""           # destino de los saltos (JMP / JMPN) que la nombren

    def __post_init__(self) -> None:
        if self.etiqueta:
            _exigir_etiqueta(self.etiqueta)


def _exigir_etiqueta(nombre: str) -> None:
    if not _ETIQUETA.match(str(nombre)):
        raise EntradaInvalida(f"Etiqueta de salto no válida: {nombre!r} (letras, números y _; sin espacios).")


def etiquetas_de_salto(logica: object) -> list[str]:
    """Etiquetas a las que salta la lógica (JMP, JMPN, JMP_LIST y SWITCH)."""
    if isinstance(logica, Salto):
        return [logica.etiqueta]
    if isinstance(logica, SaltoLista):
        return list(logica.destinos)
    if isinstance(logica, SaltoSegun):
        return [*(c.etiqueta for c in logica.casos), logica.si_no]
    hijos = getattr(logica, "elementos", None) or getattr(logica, "ramas", None) or []
    return [e for hijo in hijos for e in etiquetas_de_salto(hijo)]


@dataclass(frozen=True)
class Variable:
    """Variable de la interfaz de un bloque."""
    nombre: str
    tipo: str = "Bool"
    comentario: str = ""
    valor_inicial: str = ""
    version: str | None = None   # para tipos de sistema (TON_TIME -> "1.0")


SECCIONES_FB = ("Input", "Output", "InOut", "Static", "Temp", "Constant")
SECCIONES_FC = ("Input", "Output", "InOut", "Temp", "Constant", "Return")
SECCIONES_OB = ("Input", "Temp", "Constant")


@dataclass
class DefinicionBloque:
    tipo: str                                   # FB | FC | OB
    nombre: str
    numero: int
    redes: list[Red]
    interfaz: dict[str, list[Variable]] = field(default_factory=dict)
    titulo: str = ""
    comentario: str = ""
    tipo_ob: str = "ProgramCycle"               # solo OB: ProgramCycle, CyclicInterrupt, Startup...

    def __post_init__(self) -> None:
        if self.tipo not in ("FB", "FC", "OB"):
            raise EntradaInvalida(f"Tipo de bloque KOP no soportado: {self.tipo} (FB, FC u OB).")
        permitidas = {"FB": SECCIONES_FB, "FC": SECCIONES_FC, "OB": SECCIONES_OB}[self.tipo]
        sobrantes = set(self.interfaz) - set(permitidas)
        if sobrantes:
            raise EntradaInvalida(f"Secciones no válidas para {self.tipo}: {', '.join(sorted(sobrantes))}. "
                                  f"Permitidas: {', '.join(permitidas)}.")
        if not self.redes:
            raise EntradaInvalida("El bloque necesita al menos una red (TIA no importa redes KOP vacías).")
        etiquetas = [r.etiqueta for r in self.redes if r.etiqueta]
        repetidas = sorted({e for e in etiquetas if etiquetas.count(e) > 1})
        if repetidas:
            raise EntradaInvalida(f"Etiquetas de salto repetidas: {', '.join(repetidas)}.")
        sin_destino = sorted({e for r in self.redes for e in etiquetas_de_salto(r.logica)} - set(etiquetas))
        if sin_destino:
            raise EntradaInvalida(f"Hay saltos a etiquetas que ninguna red declara: {', '.join(sin_destino)}. "
                                  'Marca la red destino con "etiqueta": "NOMBRE".')

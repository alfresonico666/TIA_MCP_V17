"""Genera redes FUP (FBD) para TIA Portal V17 con los mismos elementos que KOP.

En FUP no hay barra de alimentación ni contactos. Las condiciones son entradas de cajas AND (`A`) y OR (`O`)
y un operando puede ir directo a una asignación.

Aquí una "señal" es la tupla de términos que deben cumplirse a la vez; vacía significa "sin condición".
La caja AND solo se crea cuando la señal tiene más de un término y algo la consume.

Formato comprobado importando y compilando en TIA Portal V17 (scripts/banco_fup.py):
- La negación de un operando se marca en el pin que lo recibe; la de una salida de caja, en esa salida
  (en el pin de destino TIA responde "The negation is misplaced").
- Un EN sin condición lleva un conector abierto (<OpenCon>); sin cable TIA rechaza la red.
- Una entrada de flujo sin condición (IN de un temporizador, asignación directa) recibe la constante TRUE.
- El flanco de un operando es la misma pieza que en KOP (PContact / NContact), sin entrada de flujo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...errores import EntradaInvalida
from .elementos import (
    Caja,
    Comparacion,
    Contacto,
    ContactoFlanco,
    DefinicionBloque,
    Derivacion,
    Negacion,
    Paralelo,
    Serie,
)
from .generador import (
    _SIN_CONTEXTO,
    NS_FLGNET_V17,
    NS_INTERFAZ_V17,
    _ConstructorRed,
    _termina_en_salida,
    documento,
)
from .instrucciones import definicion
from .operandos import Contexto


@dataclass(frozen=True)
class _Termino:
    origen: tuple[Any, ...]            # ("op", texto) operando Bool | ("name", uid, pin) salida de una pieza
    negado: bool = False


class _ConstructorRedFup(_ConstructorRed):
    def __init__(self, contexto: Contexto = _SIN_CONTEXTO, etiqueta: str = "") -> None:
        super().__init__(contexto, etiqueta)
        self._salidas_usadas: dict[tuple[Any, ...], bool] = {}     # salida de caja -> ¿se usa negada?

    # ------------------------------------------------------------------ señales
    def _unir(self, termino: _Termino, uid: int, pin: str) -> None:
        if termino.origen[0] == "op":
            self._conectar(self._acceso(termino.origen[1], "Bool"), ("name", uid, pin))
            if termino.negado:
                self._piezas[uid].negados.append(pin)
            return
        if self._salidas_usadas.setdefault(termino.origen, termino.negado) != termino.negado:
            raise EntradaInvalida("En FUP una misma señal no puede usarse negada y sin negar en la misma red: "
                                  "usa una bobina negada o reparte la lógica en dos redes.")
        self._conectar(termino.origen, ("name", uid, pin))
        fuente = self._piezas[termino.origen[1]]
        if termino.negado and termino.origen[2] not in fuente.negados:
            fuente.negados.append(termino.origen[2])

    def _concretar(self, senal: tuple[Any, ...]) -> _Termino | None:
        """Un solo término para la señal: crea la caja AND si hay varios."""
        if senal is None:
            raise EntradaInvalida("Hay elementos después de una instrucción que cierra la red.")
        if len(senal) <= 1:
            return senal[0] if senal else None
        uid = self._nuevo_uid()
        self._pieza(uid, "A", f'<TemplateValue Name="Card" Type="Cardinality">{len(senal)}</TemplateValue>')
        for indice, termino in enumerate(senal, start=1):
            self._unir(termino, uid, f"in{indice}")
        return _Termino(("name", uid, "out"))

    def _fijar(self, senal: tuple[Any, ...]) -> tuple[Any, ...]:
        termino = self._concretar(senal)
        return (termino,) if termino else ()

    def _alimentar(self, senal: tuple[Any, ...], uid: int, pin: str) -> None:
        termino = self._concretar(senal)
        if termino is not None:
            self._unir(termino, uid, pin)
        elif pin == "en":                                   # sin condición: EN libre, la caja se ejecuta siempre
            self._conectar(("open", self._nuevo_uid()), ("name", uid, pin))
        else:
            self._unir(_Termino(("op", "TRUE")), uid, pin)

    # ------------------------------------------------------------------ flujo
    def _flujo(self, entrada: tuple[Any, ...], uid: int, pin_entrada: str | None,
               pin_salida: str | None) -> tuple[Any, ...] | None:
        salida = (_Termino(("name", uid, pin_salida)),) if pin_salida else None
        if pin_entrada == "pre":      # comparaciones y flancos no reciben flujo en FUP: se combinan con AND
            return (*entrada, *(salida or ()))
        if pin_entrada:
            self._alimentar(entrada, uid, pin_entrada)
        return salida

    def _flujo_bobina(self, entrada: tuple[Any, ...], uid: int) -> tuple[Any, ...]:
        fija = self._fijar(entrada)   # la misma señal alimenta a las asignaciones que sigan
        self._alimentar(fija, uid, "in")
        return fija

    # ------------------------------------------------------------------ elementos propios de FUP
    def _contacto(self, c: Contacto, entrada: tuple[Any, ...]) -> tuple[Any, ...]:
        return (*entrada, _Termino(("op", c.operando), c.negado))

    def _negacion(self, _: Negacion, entrada: tuple[Any, ...]) -> tuple[Any, ...]:
        termino = self._concretar(entrada)
        if termino is None:
            raise EntradaInvalida("`not` invierte la condición que lleva delante: no puede ir al inicio de la red.")
        return (_Termino(termino.origen, not termino.negado),)

    def _paralelo(self, paralelo: Paralelo, entrada: tuple[Any, ...]) -> tuple[Any, ...]:
        if any(_termina_en_salida(rama) for rama in paralelo.ramas):
            raise EntradaInvalida("Las ramas de un paralelo son condiciones: no pueden terminar en una asignación. "
                                  "Pon la asignación después, o usa `derivar` para varias salidas.")
        # Condiciones puras: entrada AND (rama1 OR rama2). Si una rama lleva una caja con memoria (temporizador,
        # llamada...), cada rama recibe la entrada, como en KOP, para que la caja vea la misma condición.
        puras = all(_es_condicion(rama) for rama in paralelo.ramas)
        base = () if puras else self._fijar(entrada)
        ramas = [self.emitir(rama, base) for rama in paralelo.ramas]
        uid = self._nuevo_uid()
        self._pieza(uid, "O", f'<TemplateValue Name="Card" Type="Cardinality">{len(ramas)}</TemplateValue>')
        for indice, rama in enumerate(ramas, start=1):
            termino = self._concretar(rama) if rama is not None else None
            if termino is None:
                raise EntradaInvalida("Una rama del paralelo no tiene ninguna condición.")
            self._unir(termino, uid, f"in{indice}")
        salida = _Termino(("name", uid, "out"))
        return (*entrada, salida) if puras else (salida,)

    def _derivacion(self, derivacion: Derivacion, entrada: tuple[Any, ...]) -> None:
        fija = self._fijar(entrada)
        for rama in derivacion.ramas:
            self.emitir(rama, fija)


def _es_condicion(elemento: object) -> bool:
    """¿Solo contactos y comparaciones? Entonces se puede evaluar sin la condición que lleva delante."""
    if isinstance(elemento, (Contacto, ContactoFlanco, Comparacion)):
        return True
    if isinstance(elemento, Caja):
        return not elemento.libre and definicion(elemento.instruccion).flujo_entrada == "pre"
    if isinstance(elemento, Serie):
        return all(_es_condicion(e) for e in elemento.elementos)
    if isinstance(elemento, Paralelo):
        return all(_es_condicion(r) for r in elemento.ramas)
    return False


def flgnet_fup(logica: object, ns_flgnet: str = NS_FLGNET_V17, contexto: Contexto = _SIN_CONTEXTO,
               etiqueta: str = "") -> str:
    """Solo el <FlgNet> de una red FUP."""
    constructor = _ConstructorRedFup(contexto, etiqueta)
    constructor.emitir(logica, ())
    return constructor.xml(ns_flgnet)


def documento_fup(bloque: DefinicionBloque, cultura: str = "es-ES", ns_interfaz: str = NS_INTERFAZ_V17,
                  ns_flgnet: str = NS_FLGNET_V17, constantes_globales: frozenset[str] = frozenset()) -> str:
    """Documento SimaticML completo de un FB, FC u OB en FUP."""
    return documento(bloque, cultura, ns_interfaz, ns_flgnet, constantes_globales, "FBD", flgnet_fup)

"""Objetos tecnológicos de S7-1200 (reguladores PID, ejes de posicionamiento, tablas de órdenes): listar, crear
y leer o cambiar sus parámetros.

Un S7-1200 no tiene objeto tecnológico para los contadores rápidos ni para las salidas de pulsos: se activan en
las propiedades de la CPU (que Openness V17 no expone) y se manejan con sus instrucciones.
"""
from __future__ import annotations

import difflib
from collections.abc import Iterator, Sequence

from ..errores import EntradaInvalida, ErrorTia, NoEncontrado, OperacionTiaFallida
from . import atributos
from .cargador import implementacion
from .proyecto import detalle_error
from .sesion import SesionTia

# tipo de objeto → (instrucción cuyas versiones son las del objeto, para qué sirve)
TIPOS_S7_1200: dict[str, tuple[str, str]] = {
    "PID_Compact": ("PID_Compact", "Regulador PID universal con autoajuste (salida continua o por ancho de pulso)"),
    "PID_3Step": ("PID_3Step", "Regulador para válvulas y actuadores motorizados (abrir / cerrar)"),
    "PID_Temp": ("PID_Temp", "Regulador de temperatura (calentar y enfriar)"),
    "TO_PositioningAxis": ("MC_Power", "Eje de posicionamiento: paso a paso o servo por pulsos (PTO), por salida "
                                       "analógica o por PROFIdrive"),
    "TO_CommandTable": ("MC_CommandTable", "Tabla de órdenes de movimiento para un eje"),
}
GENERADORES_DE_PULSOS = 4
_ACCIONAMIENTO_POR_PULSOS = 2            # Actor.Type: 0 = salida analógica, 1 = PROFIdrive, 2 = tren de pulsos
_EJE = "TO_PositioningAxis"
SIN_OBJETO = ("Contadores rápidos (HSC), salidas de pulsos (PWM / PTO): no tienen objeto tecnológico en S7-1200. El "
              "usuario los activa en TIA (Propiedades de la CPU → Contadores rápidos / Generadores de impulsos) y el "
              "programa usa CTRL_HSC_EXT, CTRL_PWM o CTRL_PTO: su ficha, con tia_instrucciones(action='ayuda').")


def recorrer(plc) -> Iterator[object]:
    yield from _recorrer_grupo(plc.TechnologicalObjectGroup)


def _recorrer_grupo(grupo) -> Iterator[object]:
    concreto = implementacion(grupo)  # el tipo declarado no expone las subcarpetas
    yield from concreto.TechnologicalObjects
    for subgrupo in getattr(concreto, "Groups", None) or []:
        yield from _recorrer_grupo(subgrupo)


def listar(plc) -> list[tuple[str, str, str, str]]:
    """[(nombre, tipo, versión, número de DB)]."""
    return [(str(to.Name),
             _propiedad(to, "OfSystemLibElement") or _atributo(to, "TypeIdentifier") or _atributo(to, "Type") or "?",
             _propiedad(to, "OfSystemLibVersion") or "?", _atributo(to, "Number") or "?") for to in recorrer(plc)]


def buscar(plc, nombre: str):
    for to in recorrer(plc):
        if str(to.Name) == nombre:
            return to
    raise NoEncontrado("el objeto tecnológico", nombre,
                       difflib.get_close_matches(nombre, [str(t.Name) for t in recorrer(plc)]))


def crear(sesion: SesionTia, plc, nombre: str, tipo: str, versiones: str | Sequence[str]) -> str:
    """Crea el objeto con la primera de `versiones` que acepte la CPU (una sola, o de la preferida a la menos)."""
    candidatas = [versiones] if isinstance(versiones, str) else list(versiones)
    if any(str(t.Name) == nombre for t in recorrer(plc)):
        raise EntradaInvalida(f"Ya existe el objeto tecnológico '{nombre}'.")
    if not candidatas:
        raise EntradaInvalida(f"No se conoce ninguna versión de {tipo} en esta instalación: indica `version`.")
    destino = implementacion(plc.TechnologicalObjectGroup).TechnologicalObjects
    rechazos = []
    for version in candidatas:
        try:
            destino.Create(nombre, tipo, sesion.sis.Version(version.lstrip("Vv")))
        except Exception as e:
            rechazos.append(f"V{version.lstrip('Vv')}: {detalle_error(e)}")
            continue
        probadas = ", ".join(rechazo.split(":")[0] for rechazo in rechazos)
        nota = f" Versiones que la CPU no aceptó antes: {probadas}." if rechazos else ""
        if tipo == _EJE:
            nota += " Un eje no compila hasta tener accionamiento: por pulsos, action='generador_pulsos'."
        return f"Objeto tecnológico {tipo} '{nombre}' creado (V{version.lstrip('Vv')}).{nota}"
    raise OperacionTiaFallida(
        f"TIA no pudo crear {tipo} con ninguna versión ({'; '.join(rechazos)}). La versión válida depende del "
        f"firmware de la CPU: en TIA está en Instrucciones → Tecnología, columna Versión.")


def conectar_pulsos(sesion: SesionTia, plc, nombre: str, generador: int) -> list[str]:
    """Deja el eje con accionamiento por tren de pulsos en `generador` (1 = Pulse_1 ... 4 = Pulse_4).

    Es lo que le falta a un eje recién creado para compilar. Los dos valores van como Int32 fijo: el parámetro
    del generador está vacío hasta que se elige uno, y sin valor no hay tipo que leer.
    """
    if generador not in range(1, GENERADORES_DE_PULSOS + 1):
        raise EntradaInvalida(f"`generador` va de 1 a {GENERADORES_DE_PULSOS} (Pulse_1 a "
                              f"Pulse_{GENERADORES_DE_PULSOS}): llegó {generador}.")
    to = buscar(plc, nombre)
    try:
        lineas = [_escribir(sesion, to, nombre, parametro, valor, "System.Int32")
                  for parametro, valor in (("Actor.Type", _ACCIONAMIENTO_POR_PULSOS),
                                           ("_Actor.Interface.PTO", generador - 1))]
    except NoEncontrado as e:
        raise EntradaInvalida(f"'{nombre}' no es un eje de posicionamiento (TO_PositioningAxis): {e}") from e
    return [*lineas, f"Eje '{nombre}' con accionamiento por pulsos en Pulse_{generador}. Compila: TIA dice si la "
                     f"CPU tiene libres las salidas rápidas de ese generador (una CPU de relés necesita Signal Board)."]


def parametros(plc, nombre: str, filtro: str | None = None) -> list[tuple[str, str]]:
    to = buscar(plc, nombre)
    resultado = []
    for p in to.Parameters:
        nombre_p = str(p.Name)
        if filtro and filtro.lower() not in nombre_p.lower():
            continue
        resultado.append((nombre_p, _valor(p)))
    return resultado


def escribir_parametros(sesion: SesionTia, plc, nombre: str, valores: dict[str, object]) -> list[str]:
    """Cambia varios parámetros; cada línea es 'parámetro: anterior -> nuevo' o el motivo por el que no se pudo."""
    if not valores:
        raise EntradaInvalida("No hay parámetros que cambiar: indica `parametro` y `valor`, o `valores`.")
    to = buscar(plc, nombre)
    lineas, fallos = [], 0
    for parametro, valor in valores.items():
        try:
            lineas.append(_escribir(sesion, to, nombre, parametro, valor))
        except ErrorTia as e:
            fallos += 1
            lineas.append(f"NO CAMBIADO {nombre}.{parametro}: {e}")
    if fallos:
        lineas.append(f"{fallos} de {len(valores)} parámetros no se cambiaron. Los nombres exactos salen de "
                      f"action='parametros' (con `filtro`).")
    return lineas


def _escribir(sesion: SesionTia, to, nombre: str, parametro: str, valor: object,
              tipo: str | None = None) -> str:
    p = to.Parameters.Find(parametro)
    if p is None:
        parecidos = difflib.get_close_matches(parametro, [str(x.Name) for x in to.Parameters], n=5)
        raise NoEncontrado(f"el parámetro de {nombre}", parametro, parecidos)
    anterior = _valor(p)
    try:
        # El valor va con el tipo .NET exacto del parámetro: un entero de Python sin convertir cierra TIA.
        p.Value = atributos.valor_net(sesion, tipo or _tipo_del_valor(sesion, p), valor)
    except ErrorTia:
        raise
    except Exception as e:
        raise OperacionTiaFallida(f"TIA rechazó el valor {valor!r}: {detalle_error(e)}") from e
    return f"{nombre}.{parametro}: {anterior} -> {_valor(p)}"


def _tipo_del_valor(sesion: SesionTia, parametro) -> str | None:
    try:
        return atributos.tipo_net(sesion, parametro, "Value")
    except Exception:
        actual = parametro.Value                 # pythonnet lo entrega ya convertido: se pierde el tamaño exacto
        if isinstance(actual, bool):
            return "System.Boolean"
        if isinstance(actual, int):
            return "System.Int32"
        if isinstance(actual, float):
            return "System.Double"
        return None


def _valor(parametro) -> str:
    try:
        return str(parametro.Value)
    except Exception as e:
        return f"<no legible: {type(e).__name__}>"


def _propiedad(objeto, nombre: str) -> str | None:
    try:
        valor = getattr(implementacion(objeto), nombre)
    except Exception:
        return None
    return str(valor) if valor is not None else None


def _atributo(objeto, nombre: str) -> str | None:
    try:
        return str(objeto.GetAttribute(nombre))
    except Exception:
        return None

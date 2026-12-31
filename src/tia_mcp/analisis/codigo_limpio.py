"""Reglas de código limpio: lo que hace un programa difícil de leer, de reutilizar o de mantener.

No buscan fallos de lógica (eso es `diagnostico`): señalan dónde simplificar. Python puro.
Cada regla es una función pequeña que recibe el `Programa` y devuelve hallazgos; para agregar una, se escribe y
se suma a `REGLAS`. Los umbrales son constantes con nombre: se ajustan aquí, no dentro de las reglas.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable

from ..simaticml.modelo import Acceso, BloqueLeido
from .diagnostico import Hallazgo, Programa
from .referencias import nombre_base

MAX_REDES = 25            # redes de un bloque KOP/FUP antes de pedir que se divida
MAX_OPERANDOS_RED = 15    # operandos de una red antes de pedir que se parta
MAX_LINEAS_SCL = 200      # líneas con código de un bloque SCL
MAX_ESCRITURAS_OB = 3     # señales que un OB puede escribir sin dejar de ser "solo llama"
MIN_PARAMETROS = 4        # desde cuántos parámetros se exige comentarlos
_CODIGO = ("FB", "FC", "OB")
_GRAFICOS = ("LAD", "FBD")
_POR_DEFECTO = re.compile(
    r"^(Tag|Block|Data_block|Function|Function_block|Bloque|Bloque_de_datos|Variable|Funcion|Bloque_de_funcion)"
    r"_\d+$", re.I)


def _lista(nombres: Iterable[str], tope: int = 6) -> str:
    elementos = list(nombres)
    return ", ".join(elementos[:tope]) + (f" y {len(elementos) - tope} más" if len(elementos) > tope else "")


def _de_codigo(p: Programa) -> list[BloqueLeido]:
    return [b for b in p.bloques if b.tipo in _CODIGO]


def fb_con_datos_globales(p: Programa) -> list[Hallazgo]:
    """Un FB que toca variables o DB globales no se puede reutilizar ni probar aislado."""
    hallazgos = []
    for b in p.bloques:
        if b.tipo != "FB":
            continue
        globales = sorted({nombre_base(u.operando) for u in b.usos
                           if u.operando.startswith('"') and u.acceso != Acceso.INSTANCIA})
        if globales:
            hallazgos.append(Hallazgo(
                "advertencia", "FB con datos globales",
                f"{b.nombre} usa directamente {_lista(globales)}: pásalos por su interfaz (Input, Output, InOut) "
                f"para poder reutilizar y probar el bloque."))
    return hallazgos


def direcciones_sin_nombre(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in _de_codigo(p):
        absolutas = sorted({u.operando for u in b.usos if u.operando.startswith("%")})
        if absolutas:
            hallazgos.append(Hallazgo(
                "advertencia", "dirección sin nombre",
                f"{b.nombre} usa {_lista(absolutas)} sin variable: crea la variable con su comentario y usa el "
                f"nombre."))
    return hallazgos


def instancia_global_en_fb(p: Programa) -> list[Hallazgo]:
    """Temporizadores, contadores o FB llamados dentro de un FB con un DB propio: cada copia del FB lo compartiría."""
    hallazgos = []
    for b in p.bloques:
        if b.tipo != "FB":
            continue
        instancias = sorted({u.operando for u in b.usos if u.acceso == Acceso.INSTANCIA and u.operando.startswith('"')})
        if instancias:
            hallazgos.append(Hallazgo(
                "advertencia", "instancia global dentro de un FB",
                f"{b.nombre} usa los DB de instancia {_lista(instancias)}: decláralos en Static (multiinstancia) "
                f"para que cada copia del FB tenga los suyos."))
    return hallazgos


def ob_con_logica(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in p.bloques:
        if b.tipo != "OB":
            continue
        escritas = sorted({u.operando for u in b.usos
                           if u.acceso == Acceso.ESCRITURA and not u.instruccion.startswith("Call ")})
        if len(escritas) > MAX_ESCRITURAS_OB:
            hallazgos.append(Hallazgo(
                "info", "OB con lógica",
                f"{b.nombre} escribe {len(escritas)} señales por su cuenta ({_lista(escritas, 4)}): un OB solo "
                f"llama; mueve la lógica a un FB o FC con nombre."))
    return hallazgos


def bloques_largos(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in _de_codigo(p):
        if b.lenguaje in _GRAFICOS and len(b.redes) > MAX_REDES:
            hallazgos.append(Hallazgo("info", "bloque largo",
                                      f"{b.nombre} tiene {len(b.redes)} redes (más de {MAX_REDES}): divídelo por "
                                      f"función, un bloque por equipo o por tarea."))
        lineas = sum(len(r.sentencias) for r in b.redes) if b.lenguaje == "SCL" else 0
        if lineas > MAX_LINEAS_SCL:
            hallazgos.append(Hallazgo("info", "bloque largo",
                                      f"{b.nombre} tiene {lineas} líneas de SCL (más de {MAX_LINEAS_SCL}): sepáralo "
                                      f"en funciones con un solo propósito."))
    return hallazgos


def redes_largas(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in _de_codigo(p):
        if b.lenguaje not in _GRAFICOS:
            continue
        por_red = Counter(u.red for u in b.usos)
        largas = sorted(red for red, n in por_red.items() if n > MAX_OPERANDOS_RED)
        if largas:
            hallazgos.append(Hallazgo(
                "info", "red larga",
                f"{b.nombre}: las redes {_lista(map(str, largas))} usan más de {MAX_OPERANDOS_RED} operandos; "
                f"pártelas con una marca intermedia con nombre o pasa ese cálculo a SCL."))
    return hallazgos


def redes_sin_titulo(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in _de_codigo(p):
        redes = [r for r in b.redes if r.lenguaje in _GRAFICOS and not r.vacia]
        sin_titulo = [r for r in redes if not r.titulo.strip()]
        if len(redes) > 1 and sin_titulo:
            hallazgos.append(Hallazgo("info", "redes sin título",
                                      f"{b.nombre}: {len(sin_titulo)} de {len(redes)} redes no dicen qué hacen."))
    return hallazgos


def bloques_sin_descripcion(p: Programa) -> list[Hallazgo]:
    mudos = [b.nombre for b in _de_codigo(p) if not b.titulo.strip() and not b.comentario.strip()]
    if not mudos:
        return []
    return [Hallazgo("info", "bloque sin descripción",
                     f"Sin título ni comentario de bloque: {_lista(mudos, 10)}. Una línea que diga para qué sirve.")]


def parametros_sin_comentario(p: Programa) -> list[Hallazgo]:
    hallazgos = []
    for b in p.bloques:
        if b.tipo not in ("FB", "FC"):
            continue
        parametros = [m for seccion in ("Input", "Output", "InOut") for m in b.interfaz.get(seccion, [])]
        sin_comentario = [m.nombre for m in parametros if not m.comentario.strip()]
        if len(parametros) >= MIN_PARAMETROS and len(sin_comentario) * 2 > len(parametros):
            hallazgos.append(Hallazgo(
                "info", "parámetros sin comentario",
                f"{b.nombre}: {len(sin_comentario)} de {len(parametros)} parámetros sin comentario "
                f"({_lista(sin_comentario, 4)}). Quien llama al bloque solo ve eso."))
    return hallazgos


def nombres_por_defecto(p: Programa) -> list[Hallazgo]:
    nombres = [b.nombre for b in p.bloques if _POR_DEFECTO.match(b.nombre)]
    nombres += [t.nombre for t in p.tags if _POR_DEFECTO.match(t.nombre)]
    if not nombres:
        return []
    return [Hallazgo("info", "nombres por defecto",
                     f"Conservan el nombre que pone TIA: {_lista(nombres, 10)}. Ponles uno que diga qué son.")]


REGLAS: list[Callable[[Programa], list[Hallazgo]]] = [
    fb_con_datos_globales, instancia_global_en_fb, direcciones_sin_nombre, ob_con_logica, bloques_largos,
    redes_largas, redes_sin_titulo, bloques_sin_descripcion, parametros_sin_comentario, nombres_por_defecto,
]
_ORDEN = {"error": 0, "advertencia": 1, "info": 2}


def revisar(programa: Programa) -> list[Hallazgo]:
    hallazgos = [h for regla in REGLAS for h in regla(programa)]
    return sorted(hallazgos, key=lambda h: _ORDEN[h.gravedad])

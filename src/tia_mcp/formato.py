"""Formato compacto de respuestas para el LLM: una línea por elemento, con tope y aviso."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

LIMITE_POR_DEFECTO = 200


def lineas(titulo: str, elementos: Sequence[str], limite: int = LIMITE_POR_DEFECTO) -> str:
    """Título + elementos, recortando a `limite` y avisando si se truncó."""
    mostrados = list(elementos[:limite]) if limite > 0 else list(elementos)
    cabecera = f"{titulo} ({len(elementos)})"
    cuerpo = "\n".join(f"  {e}" for e in mostrados) if mostrados else "  (ninguno)"
    aviso = (f"\nAVISO: se muestran {len(mostrados)} de {len(elementos)}; usa `limite` o un filtro."
             if len(mostrados) < len(elementos) else "")
    return f"{cabecera}\n{cuerpo}{aviso}"


def dentro_del_presupuesto(texto: str, presupuesto: int, completo: Path) -> str:
    """Una respuesta que pasa del presupuesto se corta en un salto de línea y dice dónde quedó entera
    (`completo`), para leerla por partes. Con presupuesto 0 no se corta nada."""
    if presupuesto <= 0 or len(texto) <= presupuesto:
        return texto
    corte = texto.rfind("\n", presupuesto // 2, presupuesto)
    corte = corte if corte > 0 else presupuesto
    completo.parent.mkdir(parents=True, exist_ok=True)
    completo.write_text(texto, encoding="utf-8")
    return (f"{texto[:corte]}\n\nAVISO: respuesta recortada a {corte} de {len(texto)} caracteres (presupuesto por "
            f"respuesta). Entera en {completo}: léela por partes, o repite con un filtro o un `limite` menor.")


def clave_valor(**pares: object) -> str:
    """`Nombre  [k=v, k=v]` omitiendo valores vacíos."""
    return ", ".join(f"{k}={v}" for k, v in pares.items() if v not in (None, "", [], ()))


def fila(nombre: str, **pares: object) -> str:
    detalle = clave_valor(**pares)
    return f"{nombre}  [{detalle}]" if detalle else nombre


def secciones(*bloques: str | None) -> str:
    return "\n\n".join(b for b in bloques if b)


def filtrar(elementos: Iterable[str], filtro: str | None) -> list[str]:
    if not filtro:
        return list(elementos)
    f = filtro.lower()
    return [e for e in elementos if f in e.lower()]


def rangos(numeros: Iterable[int]) -> str:
    """Enteros como rangos compactos: [2, 3, 4, 7, 101, 102] -> '2..4, 7, 101..102'."""
    ordenados = sorted(set(numeros))
    tramos: list[list[int]] = []
    for n in ordenados:
        if tramos and n == tramos[-1][1] + 1:
            tramos[-1][1] = n
        else:
            tramos.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}..{b}" for a, b in tramos)

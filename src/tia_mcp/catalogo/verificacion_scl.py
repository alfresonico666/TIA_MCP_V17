"""Resultado del banco `scripts/banco_scl_instrucciones.py`: qué llamadas SCL compilaron en TIA Portal V17.

El banco genera, para cada instrucción de librería, un FB con la llamada completa (todos sus parámetros
conectados a variables del tipo que indica la ayuda), lo importa y lo compila. Aquí solo se consulta el resultado.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

RUTA = Path(__file__).with_name("verificacion_scl_v17.json")
TEXTO = {"ok": "llamada verificada: compila en TIA V17", "falla": "la llamada generada NO compiló en el banco",
         "sin_probar": "sin verificar en el banco"}


@lru_cache(maxsize=1)
def _datos() -> dict[str, dict[str, str]]:
    if not RUTA.exists():
        return {}
    instrucciones: dict[str, dict[str, str]] = json.loads(RUTA.read_text(encoding="utf-8")).get("instrucciones", {})
    return instrucciones


def estado(nombre: str) -> str:
    """'ok', 'falla' o 'sin_probar'."""
    return _datos().get(nombre.strip().upper(), {}).get("estado", "sin_probar")


def detalle(nombre: str) -> str:
    return _datos().get(nombre.strip().upper(), {}).get("detalle", "")


def pagina(nombre: str) -> str:
    """Referencia de la página de ayuda cuya tabla de parámetros compiló (cuando la ayuda trae varias versiones)."""
    return _datos().get(nombre.strip().upper(), {}).get("pagina", "")


def con_instancia(nombre: str) -> bool:
    """La paleta no la marca como FB, pero TIA solo acepta la llamada con instancia (lo comprobó el banco)."""
    return bool(_datos().get(nombre.strip().upper(), {}).get("instancia"))


def omitidos(nombre: str) -> list[str]:
    """Parámetros que la ayuda lista y TIA rechaza en la versión de la CPU del banco: no van en la llamada."""
    return list(_datos().get(nombre.strip().upper(), {}).get("omitidos", []))

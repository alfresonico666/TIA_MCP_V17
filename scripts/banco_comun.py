"""Lo que comparten los bancos que prueban el servidor a través de sus herramientas contra TIA Portal real.

Un banco es un guion de pasos: cada paso llama a una herramienta y comprueba el texto que devuelve. El resultado
queda en `.pruebas/<nombre>.json` (carpeta local, nunca se sube).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PRUEBAS = RAIZ / ".pruebas"
CPU = "6ES7 214-1BG40-0XB0"
FIRMWARE = "V4.5"
SIN_TIA = "No hay conexión con TIA Portal"


class TiaCerrado(RuntimeError):
    """TIA Portal se cerró a mitad del banco (lo que se probaba lo tumbó): seguir solo daría fallos en cadena."""


def preparar_entorno() -> None:
    """Antes de importar `tia_mcp`: salida en UTF-8 y proyectos solo dentro de `.pruebas`."""
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8", errors="replace")
    os.environ["TIA_MCP_RUTAS_PERMITIDAS"] = str(PRUEBAS)
    os.environ.setdefault("TIA_MCP_DIR_CONOCIMIENTO", str(PRUEBAS / "conocimiento"))


class Banco:
    def __init__(self, servidor, ocultar: str = "") -> None:
        self._servidor, self._ocultar = servidor, ocultar
        self.resultados: dict[str, dict] = {}

    def paso(self, nombre: str, herramienta: str, espera: str, /, falla: bool = False, **argumentos) -> str:
        """Llama a la herramienta y comprueba que la respuesta contenga `espera` (expresión regular).

        `falla=True`: lo correcto es que la herramienta se niegue con un mensaje que contenga `espera`.
        Los tres primeros van solo por posición: `nombre=` es un parámetro de muchas herramientas.
        """
        try:
            respuesta = asyncio.run(self._servidor.call_tool(herramienta, argumentos))
            contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
            texto = "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)
        except Exception as e:
            texto = f"EXCEPCIÓN {type(e).__name__}: {e}"
        correcto = re.search(espera, texto, re.S) is not None and texto.startswith("EXCEPCIÓN") == falla
        self.anotar(nombre, correcto, texto, espera)
        if SIN_TIA in texto and not correcto:
            raise TiaCerrado(f"TIA se cerró antes del paso '{nombre}': el banco no puede seguir.")
        return texto

    def anotar(self, nombre: str, correcto: bool, texto: str, espera: str = "") -> str:
        visible = re.sub(re.escape(self._ocultar), "<GSDML>", texto, flags=re.I) if self._ocultar else texto
        self.resultados[nombre] = {"estado": "ok" if correcto else "fallo", "esperaba": espera,
                                   "respuesta": visible[:1500]}
        print(f"{'ok   ' if correcto else 'FALLO'} {nombre}: {visible[:300].replace(chr(10), ' | ')}", flush=True)
        return texto

    def omitir(self, nombre: str, motivo: str) -> None:
        self.resultados[nombre] = {"estado": "omitido", "respuesta": motivo}
        print(f"OMITIDO {nombre}: {motivo}", flush=True)

    def cerrar(self, archivo: str) -> int:
        """Guarda el resultado e imprime el resumen; devuelve el código de salida del guion."""
        PRUEBAS.mkdir(exist_ok=True)
        (PRUEBAS / archivo).write_text(json.dumps(self.resultados, ensure_ascii=False, indent=1), encoding="utf-8")
        fallos = [n for n, r in self.resultados.items() if r["estado"] == "fallo"]
        print(f"\n{len(self.resultados) - len(fallos)} de {len(self.resultados)} pasos correctos."
              + (f" FALLAN: {', '.join(fallos)}" if fallos else ""), flush=True)
        return 1 if fallos else 0


def proyecto_limpio(nombre: str) -> None:
    if (PRUEBAS / nombre).exists():
        shutil.rmtree(PRUEBAS / nombre)

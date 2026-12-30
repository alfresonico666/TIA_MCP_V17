"""Tanda de bancos: ejecuta varios bancos uno tras otro (cada uno abre y cierra su TIA) y deja un solo resumen.

    .venv\\Scripts\\python scripts\\tanda.py hardware diagnostico "tecnologia --libreria <archivo .al17>" robustez hmi

Cada banco escribe su registro completo en .pruebas/tanda_<banco>.log; aquí solo salen el total y los pasos que
fallan, que es lo único que hay que leer. Sin argumentos ejecuta todos. Para una función nueva: añade su paso al
banco de su tema y ejecuta solo ese banco.
"""
from __future__ import annotations

import shlex
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PRUEBAS = RAIZ / ".pruebas"
TODOS = ("hardware", "diagnostico", "tecnologia", "robustez", "hmi")
PROCESO_TIA = "Siemens.Automation.Portal.exe"


def _tia_abiertos() -> set[int]:
    """PID de los TIA Portal abiertos (los del usuario cuentan: no se tocan, solo se descuentan)."""
    salida = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {PROCESO_TIA}", "/FO", "CSV", "/NH"],
                            capture_output=True, text=True, check=False).stdout
    return {int(linea.split('","')[1]) for linea in salida.splitlines() if linea.startswith(f'"{PROCESO_TIA}')}


def _esperar_cierre(antes: set[int], segundos: int = 90) -> None:
    """Un banco a la vez: espera a que el TIA del banco anterior termine de cerrarse."""
    limite = time.monotonic() + segundos
    while _tia_abiertos() - antes and time.monotonic() < limite:
        time.sleep(3)


def _ejecutar(pedido: str, antes: set[int]) -> bool:
    nombre, *argumentos = [parte.strip('"') for parte in shlex.split(pedido, posix=False)]
    registro, inicio = PRUEBAS / f"tanda_{nombre}.log", time.monotonic()
    with registro.open("w", encoding="utf-8") as salida:
        codigo = subprocess.run([sys.executable, str(RAIZ / "scripts" / f"banco_{nombre}.py"), *argumentos],
                                stdout=salida, stderr=subprocess.STDOUT, cwd=RAIZ, check=False).returncode
    _esperar_cierre(antes)
    lineas = registro.read_text(encoding="utf-8", errors="replace").splitlines()
    total = next((linea for linea in reversed(lineas) if "pasos correctos" in linea), None)
    print(f"== {nombre} ({time.monotonic() - inicio:.0f} s, salida {codigo}): "
          f"{total or 'NO TERMINÓ; final del registro:'}", flush=True)
    fallos = [f for f in lineas if f.startswith("FALLO")]
    for linea in (fallos[:15] if total else [*fallos[:6], *lineas[-4:]]):
        print(f"   {linea[:600]}", flush=True)
    return codigo == 0


def main() -> int:
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8", errors="replace")
    PRUEBAS.mkdir(exist_ok=True)
    antes = _tia_abiertos()
    correctos = [_ejecutar(pedido, antes) for pedido in (sys.argv[1:] or TODOS)]
    return 0 if all(correctos) else 1


if __name__ == "__main__":
    sys.exit(main())

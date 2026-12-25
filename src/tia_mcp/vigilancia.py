"""Red de seguridad de una sesión, sin Openness: dónde van los respaldos y la bitácora de cada proyecto, qué había
en él antes de que el servidor lo tocara y qué ha leído el agente.

Junto a la carpeta de cada proyecto (`...\\<Proyecto>\\<Proyecto>.ap17`) el servidor usa `_mcp\\<Proyecto>\\`:
    respaldos\\<Proyecto>_AAAAMMDD_HHMMSS.zap17    el proyecto archivado antes del primer cambio
    bitacora.txt                                   una línea por cada cambio hecho con el servidor
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .errores import ErrorTia

log = logging.getLogger(__name__)

CARPETA = "_mcp"
EXTENSION_RESPALDO = ".zap17"
RESPALDOS_QUE_SE_CONSERVAN = 10
NUEVO = "no hace falta: el proyecto se creó en esta sesión"
_MARCA_DE_TIEMPO = re.compile(r"_(\d{8}_\d{6})$")
_LARGO_DE_LINEA = 300


class CambioAjeno(ErrorTia):
    """Lo que se iba a cambiar es trabajo de otra persona que el agente no ha visto, o que cambió después."""


# --------------------------------------------------------------------------- carpetas y respaldos
def carpeta_de(proyecto: Path) -> Path:
    """Carpeta del servidor para el proyecto, al lado de la carpeta del proyecto (no dentro: esa es de TIA)."""
    return proyecto.parent.parent / CARPETA / proyecto.stem


def carpeta_respaldos(proyecto: Path) -> Path:
    return carpeta_de(proyecto) / "respaldos"


def nombre_respaldo(proyecto: Path, ahora: datetime) -> str:
    """Nombre del respaldo, sin extensión y solo con los caracteres que TIA admite al archivar."""
    return f"{re.sub(r'[^A-Za-z0-9_-]', '_', proyecto.stem)}_{ahora:%Y%m%d_%H%M%S}"


def respaldos(proyecto: Path) -> list[Path]:
    """Respaldos automáticos del proyecto, del más antiguo al más nuevo. Otros archivos de la carpeta no cuentan."""
    carpeta = carpeta_respaldos(proyecto)
    if not carpeta.is_dir():
        return []
    con_marca = [(m.group(1), a) for a in carpeta.glob(f"*{EXTENSION_RESPALDO}")
                 if (m := _MARCA_DE_TIEMPO.search(a.stem))]
    return [archivo for _, archivo in sorted(con_marca)]


def sobrantes(proyecto: Path, conservar: int = RESPALDOS_QUE_SE_CONSERVAN) -> list[Path]:
    """Respaldos automáticos que pasan de los `conservar` más recientes."""
    todos = respaldos(proyecto)
    return todos[:-conservar] if conservar > 0 else []


# --------------------------------------------------------------------------- bitácora
def archivo_bitacora(proyecto: Path) -> Path:
    return carpeta_de(proyecto) / "bitacora.txt"


def anotar(proyecto: Path, texto: str, ahora: datetime | None = None) -> None:
    """Añade una línea a la bitácora del proyecto. Nunca interrumpe el trabajo: si no puede escribir, lo avisa."""
    linea = " ".join(texto.split())[:_LARGO_DE_LINEA]
    try:
        archivo = archivo_bitacora(proyecto)
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with archivo.open("a", encoding="utf-8") as salida:
            salida.write(f"{ahora or datetime.now():%Y-%m-%d %H:%M:%S} | {linea}\n")
    except OSError as e:
        log.warning("No se pudo escribir la bitácora de %s: %s", proyecto, e)


def bitacora(proyecto: Path, limite: int = 40) -> list[str]:
    """Las últimas `limite` líneas de la bitácora (todas si `limite` es 0)."""
    archivo = archivo_bitacora(proyecto)
    if not archivo.is_file():
        return []
    lineas = archivo.read_text(encoding="utf-8").splitlines()
    return lineas[-limite:] if limite > 0 else lineas


# --------------------------------------------------------------------------- lo que el servidor sabe del proyecto
@dataclass
class EstadoProyecto:
    origen: str = ""                        # si se creó o desarchivó en esta sesión: dónde está su estado anterior
    respaldo: str = ""                      # estado anterior al primer cambio; '' = todavía no se ha cambiado nada
    previos: frozenset[str] | None = None   # bloques y UDT que había antes del primer cambio; None = sin vigilar
    sellos: dict[str, str | None] = field(default_factory=dict)   # lo leído o escrito aquí → su fecha de cambio


class Vigilancia:
    """Estado de cada proyecto abierto en esta sesión, por la ruta de su `.ap17`."""

    def __init__(self) -> None:
        self._proyectos: dict[str, EstadoProyecto] = {}

    def de(self, proyecto: Path) -> EstadoProyecto:
        return self._proyectos.setdefault(str(proyecto).lower(), EstadoProyecto())

    def olvidar(self, proyecto: Path) -> None:
        """Al cerrar el proyecto: lo que se sabía de él deja de valer (pudo cerrarse sin guardar)."""
        self._proyectos.pop(str(proyecto).lower(), None)

    def visto(self, proyecto: Path, clave: str, sello: str | None) -> None:
        """El agente leyó o escribió `clave` ('PLC/nombre') cuando su fecha de cambio era `sello`."""
        self.de(proyecto).sellos[clave] = sello

    def exigir_sobrescribible(self, proyecto: Path, clave: str, sello_actual: str | None) -> None:
        """Niega escribir encima de algo ajeno que no se ha leído, o que cambió después de leerlo."""
        estado = self.de(proyecto)
        if estado.previos is None:          # nadie ha pasado por las herramientas (uso directo desde un guion)
            return
        nombre = clave.split("/", 1)[-1]
        if clave not in estado.sellos:
            if clave in estado.previos:
                raise CambioAjeno(
                    f"'{nombre}' ya estaba en el proyecto antes de esta sesión y no se ha leído: escribir encima "
                    f"o borrarlo destruiría el trabajo de otra persona. Léelo (tia_bloques o tia_udt, "
                    f"action='leer') y trabaja sobre lo que hay. Solo si el usuario pidió reemplazarlo o quitarlo "
                    f"sin más: tia_programar con sobrescribir=true.")
            return
        self._exigir_sin_cambios(estado, clave, sello_actual)

    def exigir_leido(self, proyecto: Path, clave: str, sello_actual: str | None, como_leer: str) -> None:
        """Para lo que no se anota al primer cambio (objetos de un panel) y ya existe: tiene que haberse leído o
        escrito en esta sesión. En un proyecto creado en esta sesión no hay nada ajeno que cuidar."""
        estado = self.de(proyecto)
        if estado.previos is None or estado.origen == NUEVO:
            return
        if clave not in estado.sellos:
            raise CambioAjeno(
                f"'{clave.split('/', 1)[-1]}' ya está en el proyecto y no se ha leído en esta sesión: escribir "
                f"encima destruiría el trabajo de otra persona. {como_leer}")
        self._exigir_sin_cambios(estado, clave, sello_actual)

    @staticmethod
    def _exigir_sin_cambios(estado: EstadoProyecto, clave: str, sello_actual: str | None) -> None:
        nombre = clave.split("/", 1)[-1]
        leido = estado.sellos[clave]
        if leido is not None and sello_actual is not None and leido != sello_actual:
            raise CambioAjeno(
                f"'{nombre}' cambió en TIA después de la última vez que se leyó (era del {leido}; ahora es del "
                f"{sello_actual}). Vuelve a leerlo antes de escribir encima o borrarlo, para no perder ese "
                f"cambio.")

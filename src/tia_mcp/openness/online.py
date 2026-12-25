"""Observación del TIA Portal del usuario cuando ÉL ya está en línea con el PLC. Solo lectura.

Reglas de este módulo (no negociables):
- El servidor nunca establece ni corta la conexión con un PLC, no carga, no fuerza, no escribe valores y no
  cambia el modo de operación. Aquí no hay código que lo haga.
- Se observa la instancia de TIA que el usuario tiene abierta, con su proyecto tal como está: no se guarda, no se
  cierra y no se modifica nada. El proyecto observado nunca pasa a ser el proyecto de trabajo de la sesión.
- La comparación con el PLC solo se pide si el PLC ya está en línea (lo puso en línea el usuario).
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..errores import EntradaInvalida, ErrorTia, NoEncontrado
from . import hardware, ventana
from .hardware import items_recursivos
from .sesion import SesionTia, ruta_proyecto

EN_LINEA = "Online"
_ESTADOS = {
    "Offline": "sin conexión (offline)",
    "Connecting": "conectando",
    "Online": "en línea",
    "Incompatible": "en línea, pero el equipo real no es compatible con el configurado",
    "NotReachable": "no alcanzable (cable, IP o interfaz de la programadora)",
    "Protected": "protegido: pide contraseña",
    "Disconnecting": "desconectando",
}
_IGUALES = ("ObjectsIdentical", "FolderContentsIdentical", "CompareIrrelevant")
_DIFERENCIAS = {
    "ObjectsDifferent": "distinto en el proyecto y en el PLC",
    "LeftMissing": "solo existe en uno de los dos lados (falta a la izquierda de la comparación de TIA)",
    "RightMissing": "solo existe en uno de los dos lados (falta a la derecha de la comparación de TIA)",
    "FolderContentEqualOwnStateDifferent": "la carpeta difiere en sus propios datos",
    "FolderContainsDifferencesOwnStateDifferent": "la carpeta y su contenido difieren",
}


@dataclass(frozen=True)
class Instancia:
    pid: int
    modo: str
    proyecto: str | None
    propia: bool        # la inició este servidor (no es la del usuario)


def instancias(sesion: SesionTia) -> list[Instancia]:
    return [Instancia(p.pid, p.modo, p.proyecto, p.pid == sesion.pid_propio) for p in sesion.procesos()]


def estado(sesion: SesionTia, pid: int | None = None) -> list[str]:
    """Estado de conexión de cada PLC del proyecto que el usuario tiene abierto."""
    with observar(sesion, pid) as (pid_usuario, proyecto):
        lineas = [f"TIA del usuario (PID {pid_usuario}), proyecto {ruta_proyecto(proyecto).stem}:"]
        for dispositivo, software in hardware.plcs(sesion):
            lineas.append(f"  {software.Name}: {_texto_estado(_estado(sesion, dispositivo))}")
        if len(lineas) == 1:
            lineas.append("  (el proyecto no tiene ningún PLC)")
        return lineas


def comparar(sesion: SesionTia, plc: str | None = None, pid: int | None = None) -> list[str]:
    """Diferencias entre el programa del proyecto y el que está en el PLC. Exige que el PLC ya esté en línea."""
    with observar(sesion, pid):
        software = hardware.plc(sesion, plc)
        actual = _estado(sesion, hardware.dispositivo_del_plc(sesion, plc))
        if actual != EN_LINEA:
            raise EntradaInvalida(
                f"{software.Name} está {_texto_estado(actual)}. La comparación solo se hace con el PLC en línea, y "
                f"en línea lo pone el usuario en TIA (Establecer conexión online). Este servidor no se conecta a "
                f"ningún PLC.")
        raiz = software.CompareToOnline().RootElement
        diferencias = list(_diferencias(raiz, []))
        if not diferencias:
            return [f"{software.Name}: el programa del proyecto y el del PLC son iguales."]
        return [f"{software.Name}: {len(diferencias)} diferencias entre el proyecto y el PLC. Si el cambio está en "
                f"el proyecto, falta cargarlo (lo hace el usuario).", *diferencias]


def captura(sesion: SesionTia, carpeta: Path, pid: int | None = None) -> str:
    """PNG de la ventana principal del TIA del usuario, para leer lo que Openness no da (valores, búfer...)."""
    proceso = _proceso_usuario(sesion, pid, exigir_proyecto=False)
    destino = ventana.capturar_proceso(int(proceso.Id), carpeta)
    return (f"Captura: {destino}\nLéela como imagen. Muestra solo la ventana principal de TIA Portal, tal como la "
            f"tiene el usuario en este momento.")


# --------------------------------------------------------------------------- internos
@contextmanager
def observar(sesion: SesionTia, pid: int | None = None) -> Iterator[tuple[int, object]]:
    """(PID, proyecto) del TIA del usuario. Mientras dura, las lecturas de `hardware` miran ese proyecto.

    Al salir, la sesión vuelve a su propio proyecto y el TIA del usuario queda como estaba.
    """
    proceso = _proceso_usuario(sesion, pid, exigir_proyecto=True)
    ya_conectado = sesion.conectado and sesion.pid_conectado == int(proceso.Id)
    tia = sesion.tia if ya_conectado else proceso.Attach()   # la 1.ª vez TIA pide permiso: lo concede el usuario
    try:
        proyectos = list(tia.Projects)
        if not proyectos:
            raise ErrorTia("El TIA del usuario no tiene ningún proyecto abierto.")
        with sesion.proyecto_temporal(proyectos[0]):
            yield int(proceso.Id), proyectos[0]
    finally:
        if not ya_conectado:
            tia.Dispose()       # solo suelta el enlace: una instancia a la que nos adjuntamos sigue abierta


def _proceso_usuario(sesion: SesionTia, pid: int | None, exigir_proyecto: bool):
    candidatos = [p for p in sesion.eng.TiaPortal.GetProcesses() if int(p.Id) != sesion.pid_propio]
    if pid is not None:
        candidatos = [p for p in candidatos if int(p.Id) == pid]
        if not candidatos:
            raise NoEncontrado("un TIA Portal del usuario con PID", str(pid), None)
    elif exigir_proyecto:
        candidatos = [p for p in candidatos if p.ProjectPath is not None]
    if not candidatos:
        raise ErrorTia("No hay un TIA Portal del usuario abierto" + (" con un proyecto" if exigir_proyecto else "")
                       + ". Esta herramienta solo observa lo que el usuario ya tiene abierto.")
    if len(candidatos) > 1:
        lista = ", ".join(f"{int(p.Id)} ({Path(str(p.ProjectPath.FullName)).stem if p.ProjectPath else 'sin proyecto'})"
                          for p in candidatos)
        raise EntradaInvalida(f"El usuario tiene varios TIA Portal abiertos; indica `pid`: {lista}.")
    return candidatos[0]


def _estado(sesion: SesionTia, dispositivo) -> str:
    for item in items_recursivos(dispositivo.DeviceItems):
        proveedor = item.GetService[sesion.eng.OnlineProvider]()
        if proveedor is not None:
            return str(proveedor.State)
    return "?"


def _texto_estado(valor: str) -> str:
    return _ESTADOS.get(valor, f"estado desconocido ({valor})")


def _diferencias(elemento, ruta: list[str]) -> Iterator[str]:
    """Hojas del árbol de comparación que no son iguales, con su ruta."""
    nombre = str(elemento.LeftName or elemento.RightName or "")
    aqui = [*ruta, nombre] if nombre else ruta
    hijos = list(elemento.Elements)
    estado_propio = str(elemento.ComparisonResult)
    if not hijos and estado_propio not in _IGUALES:
        detalle = str(elemento.DetailedInformation or "").strip()
        lados = f" [proyecto: {elemento.LeftName or '—'} | PLC: {elemento.RightName or '—'}]"
        yield (f"  {' › '.join(aqui)}: {_DIFERENCIAS.get(estado_propio, estado_propio)}{lados}"
               + (f" ({detalle})" if detalle else ""))
    for hijo in hijos:
        yield from _diferencias(hijo, aqui)

"""Sesión con TIA Portal: conexión (adjuntar o iniciar) y proyecto activo.

Todo lo de este módulo se ejecuta dentro del hilo de `EjecutorTia`.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..configuracion import Configuracion
from ..errores import ErrorTia, SinProyectoAbierto, TiaNoConectado
from ..seguridad import GuardiaRutas
from ..vigilancia import Vigilancia
from .cargador import ApiOpenness, api

log = logging.getLogger(__name__)
PROCESO_TIA = "Siemens.Automation.Portal"


@dataclass(frozen=True)
class ProcesoTia:
    pid: int
    modo: str
    proyecto: str | None


@dataclass(frozen=True)
class ConexionPerdida:
    """Lo que había cuando TIA se cerró sin que el servidor lo pidiera."""
    propia: bool                    # ese TIA lo había iniciado el servidor
    con_interfaz: bool
    pid: int | None
    proyecto: Path | None           # el proyecto de trabajo que estaba abierto
    solo_lectura: bool


class SesionTia:
    def __init__(self, config: Configuracion, guardia: GuardiaRutas) -> None:
        self.config = config
        self.guardia = guardia
        self.vigilancia = Vigilancia()
        self._tia = None
        self._iniciado_por_nosotros = False
        self._con_ventana = False
        self._pid: int | None = None
        self._proyecto = None
        self._ruta_proyecto: Path | None = None     # dónde está el proyecto de trabajo, por si hay que reabrirlo
        self._proyecto_solo_lectura = False
        self._se_perdio = False                     # TIA se cerró solo y nadie se ha hecho cargo todavía

    # ------------------------------------------------------------------ API .NET
    @property
    def api(self) -> ApiOpenness:
        return api(self.config)

    @property
    def eng(self):
        return self.api.engineering

    @property
    def sis(self):
        return self.api.sistema

    # ------------------------------------------------------------------ conexión
    def procesos(self) -> list[ProcesoTia]:
        return [ProcesoTia(int(p.Id), str(p.Mode), _ruta_o_none(p.ProjectPath))
                for p in self.eng.TiaPortal.GetProcesses()]

    def conectar(self, con_interfaz: bool = True, pid: int | None = None, nueva_instancia: bool = False) -> str:
        """Se adjunta a un TIA abierto (el indicado o el primero); si no hay, inicia uno.

        `nueva_instancia`: inicia SIEMPRE un TIA propio aunque el usuario tenga otro abierto, para no
        interferir con lo que él esté haciendo (p. ej. un proyecto original abierto).
        """
        if self.conectado:
            return "Ya estaba conectado a TIA Portal."
        self._se_perdio, self._ruta_proyecto = False, None
        procesos = [] if nueva_instancia else list(self.eng.TiaPortal.GetProcesses())
        elegido = next((p for p in procesos if pid is None or int(p.Id) == pid), None)
        if elegido is not None:
            # La primera vez TIA muestra un aviso de seguridad de Openness: "Sí a todo".
            self._tia = elegido.Attach()
            self._iniciado_por_nosotros = False
            self._pid = int(elegido.Id)
            self._adoptar_proyecto_abierto()
            return f"Conectado al TIA abierto (PID {elegido.Id})."
        if pid is not None and not nueva_instancia:
            raise ErrorTia(f"No hay un TIA Portal con PID {pid}.")
        modo = self.eng.TiaPortalMode.WithUserInterface if con_interfaz \
            else self.eng.TiaPortalMode.WithoutUserInterface
        self._tia = self.eng.TiaPortal(modo)
        self._iniciado_por_nosotros, self._con_ventana = True, con_interfaz
        self._pid = int(self._tia.GetCurrentProcess().Id)
        return f"TIA Portal V17 iniciado {'con' if con_interfaz else 'sin'} interfaz."

    def desconectar(self) -> str:
        if self.perdida() is not None:
            return "TIA ya se había cerrado: no quedaba nada que desconectar."
        if self._tia is None:
            return "No había conexión."
        propio, con_ventana = self._iniciado_por_nosotros, self._con_ventana
        self._tia.Dispose()  # cierra el TIA que iniciamos sin interfaz; el que tiene ventana sigue abierto
        self._tia, self._proyecto, self._pid, self._ruta_proyecto = None, None, None, None
        if propio and con_ventana:
            return ("Desconectado. La ventana de TIA que abrió el servidor sigue abierta para que el usuario la "
                    "revise: la cierra él.")
        return "TIA cerrado (lo había iniciado el servidor)." if propio \
            else "Desconectado; TIA sigue abierto para el usuario."

    @property
    def conectado(self) -> bool:
        if self._tia is None:
            return False
        try:
            _ = self._tia.Projects.Count  # falla si el usuario cerró TIA
            return True
        except Exception:
            log.warning("Se perdió la conexión con TIA; se reinicia la sesión.")
            self._tia, self._proyecto, self._se_perdio = None, None, True
            return False

    def perdida(self) -> ConexionPerdida | None:
        """Si TIA se cerró sin que el servidor lo pidiera, lo que había; None si no pasó. Lo dice una sola vez:
        quien lo recibe se hace cargo (reabrir, o dar por cerrado lo que se iba a cerrar)."""
        if self.conectado or not self._se_perdio:
            return None
        self._se_perdio = False
        ruta, self._ruta_proyecto = self._ruta_proyecto, None
        return ConexionPerdida(self._iniciado_por_nosotros, self._con_ventana, self._pid, ruta,
                               self._proyecto_solo_lectura)

    def proceso_de_tia(self, pid: int):
        """El proceso de TIA con ese PID, o None si ya no existe o el PID es ahora de otro programa."""
        try:
            proceso = self.sis.Process.GetProcessById(pid)
        except Exception:               # .NET lo dice lanzando: no hay ningún proceso con ese PID
            return None
        return proceso if str(proceso.ProcessName) == PROCESO_TIA else None

    @property
    def tia(self):
        if not self.conectado:
            raise TiaNoConectado()
        return self._tia

    @property
    def pid_conectado(self) -> int | None:
        """PID del TIA al que está conectada la sesión (propio o del usuario)."""
        return self._pid if self._tia is not None else None

    @property
    def pid_propio(self) -> int | None:
        """PID del TIA que inició este servidor; None si la sesión usa el TIA del usuario o no hay conexión."""
        return self.pid_conectado if self._iniciado_por_nosotros else None

    # ------------------------------------------------------------------ proyecto
    @property
    def proyecto(self):
        if self._proyecto is None:
            self._adoptar_proyecto_abierto()
        if self._proyecto is None:
            raise SinProyectoAbierto()
        return self._proyecto

    @property
    def hay_proyecto(self) -> bool:
        return self._proyecto is not None

    def usar_proyecto(self, proyecto, solo_lectura: bool = False) -> None:
        ruta = ruta_proyecto(proyecto)
        self.guardia.exigir_proyecto_propio(ruta)
        self._proyecto, self._ruta_proyecto, self._proyecto_solo_lectura = proyecto, ruta, solo_lectura

    def olvidar_proyecto(self, cerrado: bool = True) -> None:
        """`cerrado`=False: TIA lo invalidó sin cerrarlo, y se recuerda dónde estaba por si hay que reabrirlo."""
        self._proyecto = None
        if cerrado:
            self._ruta_proyecto = None

    @contextmanager
    def proyecto_temporal(self, proyecto) -> Iterator[None]:
        """Trabaja sobre otro proyecto (p. ej. uno abierto en solo lectura para aprender) y vuelve al anterior."""
        anterior = self._proyecto
        self._proyecto = proyecto
        try:
            yield
        finally:
            self._proyecto = anterior

    def _adoptar_proyecto_abierto(self) -> None:
        abiertos = list(self.tia.Projects)
        if abiertos:
            self.usar_proyecto(abiertos[0])  # lanza ProyectoAjenoAbierto si no es una copia


def ruta_proyecto(proyecto) -> Path:
    return Path(str(proyecto.Path.FullName))


def _ruta_o_none(info_archivo) -> str | None:
    return str(info_archivo.FullName) if info_archivo is not None else None

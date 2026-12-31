"""Contexto compartido por las herramientas MCP y utilidades de la capa de presentación."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .. import formato, vigilancia
from ..configuracion import Configuracion
from ..errores import EntradaInvalida, ErrorTia, TiaNoConectado
from ..openness import proyecto, vigilar
from ..openness.hilo_tia import EjecutorTia
from ..openness.indice import IndicePrograma
from ..openness.programacion import Programador
from ..openness.sesion import SesionTia, ruta_proyecto

log = logging.getLogger(__name__)

LECTURA = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
ESCRITURA = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


@dataclass
class Contexto:
    config: Configuracion
    sesion: SesionTia
    ejecutor: EjecutorTia
    indice: IndicePrograma
    programador: Programador
    solo_lectura: bool = False
    _cambio: bool = field(default=False, init=False, repr=False)        # la llamada en curso cambia algo
    _aviso: str | None = field(default=None, init=False, repr=False)    # nota para la próxima respuesta

    async def ejecutar(self, funcion: Callable[[], object], herramienta: str = "", accion: str = "") -> str:
        """Ejecuta `funcion` en el hilo de TIA y traduce cualquier fallo a un error legible para Claude.

        Si la llamada cambia algo (pasó por `exigir_escritura`), queda anotada en la bitácora del proyecto. Si
        falla porque TIA se cerró solo, el servidor inicia otro y reabre el proyecto antes de informar del fallo.
        """
        def vigilada() -> str:
            self._cambio = False
            try:
                texto = como_texto(funcion())
            except Exception as e:
                self._anotar(herramienta, accion, f"ERROR: {e}")
                reanudado = proyecto.reanudar(self.sesion)
                if reanudado:
                    raise ErrorTia(_fallo_con_tia_cerrado(e, reanudado)) from e
                raise
            finally:
                self.programador.sobrescribir_sin_leer = False      # el permiso vale para una sola llamada
            self._anotar(herramienta, accion, texto)
            entera = self.config.dir_trabajo / "respuestas" / f"{herramienta}_{accion}.txt"
            texto = formato.dentro_del_presupuesto(texto, self.config.presupuesto_respuesta, entera)
            aviso, self._aviso = self._aviso, None      # si la llamada falló, el aviso espera a la siguiente
            return f"{texto}\n\n{aviso}" if aviso else texto

        try:
            return await self.ejecutor.ejecutar(vigilada)
        except ErrorTia as e:
            raise ToolError(str(e)) from e
        except TimeoutError as e:
            raise ToolError(str(e)) from e
        except Exception as e:
            log.exception("Fallo inesperado")
            raise ToolError(f"Error de TIA/Openness ({type(e).__name__}): {e}") from e

    def exigir_escritura(self, cambia_proyecto: bool = True) -> None:
        """Antes de cualquier cambio. Con `cambia_proyecto`, el primero desde que se abrió el proyecto deja antes
        a salvo su estado anterior; sin él, lo que se escribe está en otra parte (un equipo, un proyecto nuevo).
        """
        if self.solo_lectura:
            raise EntradaInvalida("El servidor está en modo SOLO LECTURA (TIA_MCP_SOLO_LECTURA=1).")
        if cambia_proyecto:
            self._aviso = vigilar.antes_del_primer_cambio(self.sesion) or self._aviso
        self._cambio = True

    def _anotar(self, herramienta: str, accion: str, resultado: str) -> None:
        if not self._cambio:
            return
        try:
            ruta = ruta_proyecto(self.sesion.proyecto)
        except Exception:               # sin conexión o sin proyecto abierto: no hay bitácora donde anotar
            return
        vigilancia.anotar(ruta, f"{herramienta} {accion} | {resultado}")


def _fallo_con_tia_cerrado(error: Exception, reanudado: str) -> str:
    """El fallo de la llamada y lo que hizo el servidor al ver que TIA se había cerrado."""
    if isinstance(error, TiaNoConectado):       # TIA se cerró antes de esta llamada: no llegó a hacer nada
        return f"{reanudado} Repite la llamada."
    causa = str(error) if isinstance(error, ErrorTia) else proyecto.detalle_error(error)
    return f"{causa}\n\n{reanudado}"


def como_texto(resultado: object) -> str:
    if resultado is None:
        return "OK"
    if isinstance(resultado, str):
        return resultado
    if isinstance(resultado, Iterable):
        return "\n".join(str(r) for r in resultado)
    return str(resultado)


def requerido(valor, nombre: str, accion: str):
    if valor is None or valor == "":
        raise EntradaInvalida(f"action='{accion}' necesita el parámetro `{nombre}`.")
    return valor


def accion_desconocida(accion: str, validas: Iterable[str]) -> EntradaInvalida:
    return EntradaInvalida(f"action='{accion}' no existe. Válidas: {', '.join(validas)}.")

"""Herramienta `tia_online`: observar el TIA del usuario cuando él ya está en línea. Solo lectura."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..openness import online
from .contexto import LECTURA, Contexto, accion_desconocida

_ACCIONES = ["instancias", "estado", "comparar", "captura"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_online(action: Literal["instancias", "estado", "comparar", "captura"], pid: int | None = None,
                         plc: str | None = None, carpeta: str | None = None) -> str:
        """Observar el TIA Portal que el USUARIO tiene abierto, para diagnosticar cuando él ya está en línea.

        Solo lectura. Este servidor nunca se conecta a un PLC, no carga, no fuerza, no escribe valores y no cambia
        RUN/STOP: en línea lo pone el usuario en TIA. No guarda ni modifica su proyecto.
        - instancias: los TIA Portal abiertos (PID, proyecto, y cuál es el del servidor).
        - estado: estado de conexión de cada PLC del proyecto del usuario (en línea, offline, no alcanzable...).
        - comparar: con el PLC `plc` ya en línea, diferencias entre el proyecto y lo que hay en el PLC (bloque
          por bloque). Responde a "¿está cargado lo último?".
        - captura: PNG de la ventana de TIA del usuario en `carpeta`, para leer lo que Openness V17 no da: valores
          de una tabla de observación, una red con Observar activado, el búfer de diagnóstico. Pídele antes al
          usuario que deje a la vista lo que hay que mirar.
        `pid` solo hace falta si el usuario tiene más de un TIA abierto.
        """
        def ejecutar():
            s = ctx.sesion
            if action == "instancias":
                return formato.lineas("TIA Portal abiertos", [
                    formato.fila(f"PID {i.pid}", modo=i.modo, proyecto=Path(i.proyecto).stem if i.proyecto else None,
                                 de="este servidor" if i.propia else "el usuario") for i in online.instancias(s)])
            if action == "estado":
                return online.estado(s, pid)
            if action == "comparar":
                return online.comparar(s, plc, pid)
            if action == "captura":
                destino = Path(carpeta).expanduser() if carpeta else ctx.config.dir_trabajo / "capturas"
                return online.captura(s, destino, pid)
            raise accion_desconocida(action, _ACCIONES)
        return await ctx.ejecutar(ejecutar, "tia_online", action)

"""Herramientas `tia_sesion` y `tia_proyecto`."""
from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..openness import proyecto, vigilar
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_sesion(action: Literal["estado", "conectar", "desconectar"], con_interfaz: bool = True,
                         pid: int | None = None, nueva_instancia: bool = False) -> str:
        """Conexión con TIA Portal V17. EMPIEZA AQUÍ.

        - estado: procesos de TIA abiertos, conexión, proyecto activo y rutas permitidas.
        - conectar: se adjunta al TIA abierto (o al `pid` indicado); si no hay, inicia TIA
          (`con_interfaz`=false lo abre oculto, más rápido). `nueva_instancia`=true inicia un TIA propio
          aunque el usuario tenga otro abierto (recomendado si el usuario está trabajando en TIA).
          La 1.ª vez TIA pide autorizar Openness: el usuario debe responder "Sí a todo" en TIA.
        - desconectar: suelta TIA (si lo inició el servidor, lo cierra). Con cambios sin guardar se niega:
          primero tia_proyecto guardar, o cerrar para descartarlos.

        Si el TIA que inició el servidor se cierra solo (un rechazo de importación HMI lo cierra), la llamada
        que lo descubre falla diciéndolo, y el servidor ya inició otro y reabrió el proyecto como quedó en su
        último guardado: no hace falta conectar ni abrir de nuevo. `cerrar` y `desconectar` no fallan por eso.
        """
        def ejecutar():
            s = ctx.sesion
            if action == "conectar":
                return s.conectar(con_interfaz, pid, nueva_instancia)
            if action == "desconectar":
                proyecto.exigir_sin_cambios_pendientes(s)
                return s.desconectar()
            if action == "estado":
                procesos = [formato.fila(f"PID {p.pid}", modo=p.modo, proyecto=p.proyecto) for p in s.procesos()]
                activo = str(proyecto.informacion(s)["ruta"]) if s.conectado and s.hay_proyecto else None
                return formato.secciones(
                    formato.lineas("Procesos de TIA Portal", procesos),
                    f"Conectado: {'sí' if s.conectado else 'no'} | proyecto activo: {activo or '-'}",
                    vigilar.resumen(s) if activo else None,
                    formato.lineas("Rutas permitidas (solo copias)", list(s.guardia.patrones)),
                    f"Modo: {'SOLO LECTURA' if ctx.solo_lectura else 'lectura y escritura'} | "
                    f"descarga a PLC: NO DISPONIBLE (por diseño)")
            raise accion_desconocida(action, ["estado", "conectar", "desconectar"])
        return await ctx.ejecutar(ejecutar, "tia_sesion", action)

    @servidor.tool(annotations=ESCRITURA)
    async def tia_proyecto(action: Literal["info", "abrir", "crear", "desarchivar", "guardar", "cerrar",
                                           "archivar", "bitacora"],
                           ruta: str | None = None, carpeta: str | None = None, nombre: str | None = None,
                           solo_lectura: bool = False, guardar_cambios: bool = False, limite: int = 40) -> str:
        """Proyecto TIA (solo COPIAS dentro de las rutas permitidas).

        Antes del primer cambio que el servidor hace en un proyecto que ya existía, lo archiva solo (en la
        carpeta `_mcp`, junto a la del proyecto) y anota cada cambio en su bitácora.

        - info: nombre, ruta, idioma de edición, si tiene cambios sin guardar.
        - abrir: `ruta` al .ap17 (`solo_lectura`=true para solo consultar).
        - crear: `carpeta` + `nombre` (sin acentos ni espacios).
        - desarchivar: `ruta` al .zap17 (puede estar en cualquier lado) → copia en `carpeta` permitida.
        - guardar | cerrar (`guardar_cambios`) | archivar: `carpeta` + `nombre` → crea <nombre>.zap17.
        - bitacora: los últimos `limite` cambios hechos con el servidor en este proyecto (fecha, herramienta,
          resultado) y dónde están sus respaldos automáticos.
        """
        def ejecutar():
            s = ctx.sesion
            if action == "info":
                return "\n".join(f"{k}: {v}" for k, v in proyecto.informacion(s).items())
            if action == "abrir":
                return proyecto.abrir(s, requerido(ruta, "ruta", action), solo_lectura)
            if action == "bitacora":
                return vigilar.bitacora(s, limite)
            if action == "crear":
                ctx.exigir_escritura(cambia_proyecto=False)
                return proyecto.crear(s, requerido(carpeta, "carpeta", action), requerido(nombre, "nombre", action))
            if action == "desarchivar":
                return proyecto.desarchivar(s, requerido(ruta, "ruta", action), requerido(carpeta, "carpeta", action))
            if action == "guardar":
                ctx.exigir_escritura(cambia_proyecto=False)
                return proyecto.guardar(s)
            if action == "cerrar":
                return proyecto.cerrar(s, guardar_cambios and not ctx.solo_lectura)
            if action == "archivar":
                return proyecto.archivar(s, requerido(carpeta, "carpeta", action), requerido(nombre, "nombre", action))
            raise accion_desconocida(action, ["info", "abrir", "crear", "desarchivar", "guardar", "cerrar",
                                              "archivar", "bitacora"])
        return await ctx.ejecutar(ejecutar, "tia_proyecto", action)

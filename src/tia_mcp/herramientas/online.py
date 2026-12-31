"""Herramienta `tia_online`: observar el TIA del usuario cuando él ya está en línea y leer valores de un CPU real
por su servidor web. Solo lectura."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..configuracion import Configuracion
from ..openness import online
from ..vivo import cliente
from .contexto import LECTURA, Contexto, accion_desconocida, requerido

_ACCIONES = ["instancias", "estado", "comparar", "captura", "web_estado", "web_explorar", "web_leer"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_online(action: Literal["instancias", "estado", "comparar", "captura", "web_estado", "web_explorar",
                                         "web_leer"],
                         pid: int | None = None, plc: str | None = None, carpeta: str | None = None,
                         ip: str | None = None, huella: str | None = None, variable: str | None = None,
                         variables: list[str] | None = None) -> str:
        """Observar para diagnosticar: el TIA Portal que el USUARIO tiene abierto y los valores de un CPU real.

        Solo lectura. Este servidor no carga, no fuerza, no escribe valores y no cambia RUN/STOP; no guarda ni
        modifica el proyecto del usuario.
        Con el TIA del usuario, cuando él ya está en línea (`pid` solo si tiene más de un TIA abierto):
        - instancias: los TIA Portal abiertos (PID, proyecto, y cuál es el del servidor).
        - estado: estado de conexión de cada PLC del proyecto del usuario (en línea, offline, no alcanzable...).
        - comparar: con el PLC `plc` ya en línea, diferencias entre el proyecto y lo que hay en el PLC (bloque
          por bloque). Responde a "¿está cargado lo último?".
        - captura: PNG de la ventana de TIA del usuario en `carpeta`, para leer lo que Openness V17 no da: valores
          de una tabla de observación, una red con Observar activado, el búfer de diagnóstico. Pídele antes al
          usuario que deje a la vista lo que hay que mirar.
        Por el servidor web del CPU real de dirección `ip` (S7-1200 con firmware V4.5 o posterior; no hace falta
        TIA; PLCSIM no tiene servidor web):
        - web_estado: versión de la API web, modo de operación (RUN/STOP), permisos del usuario web y si se puede
          leer y explorar. Empieza por aquí.
        - web_explorar: bloques de datos y variables del CPU; con `variable` (un DB o una estructura), sus miembros.
        - web_leer: valor actual de cada una de `variables` (hasta 50), con su nombre como en TIA:
          "DB_HMI.Estacion.Marcha", "PB_Marcha". Solo por nombre, no por dirección. Time llega en ms y Date en días
          desde 1990-01-01.
        Sin `huella` solo se devuelve la huella del certificado del CPU, sin enviar usuario ni contraseña: el
        usuario la compara con la de su navegador y, si coincide, se repite la llamada con `huella`.
        El usuario web y su contraseña NO son parámetros: los pone el usuario en las variables de entorno
        TIA_MCP_WEB_USUARIO y TIA_MCP_WEB_CLAVE. Tiene que ser de solo lectura: uno que pueda escribir o cambiar el
        modo se rechaza. Antes, el usuario activa el servidor web del CPU, crea ese usuario y carga el hardware.
        """
        def ejecutar():
            if action.startswith("web_"):
                return _web(ctx.config, action, requerido(ip, "ip", action), huella, variable, variables)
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


def _web(config: Configuracion, action: str, ip: str, huella: str | None, variable: str | None,
         variables: list[str] | None) -> str:
    """Las consultas al servidor web de un CPU. Sin huella confirmada no se inicia sesión."""
    if action not in _ACCIONES:
        raise accion_desconocida(action, _ACCIONES)
    if not huella:
        return cliente.presentar_certificado(ip)
    with cliente.conexion(ip, huella) as enviar:
        if action == "web_estado":
            return cliente.estado(enviar, config.usuario_web, config.clave_web)
        if action == "web_explorar":
            return cliente.explorar(enviar, config.usuario_web, config.clave_web, variable)
        return cliente.leer(enviar, config.usuario_web, config.clave_web, variables or [])

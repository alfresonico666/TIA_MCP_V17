"""Herramientas `tia_trace` (mediciones de Trace exportadas) y `tia_dcp` (equipos PROFINET reales de la red)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .. import formato
from ..analisis import trace
from ..campo import dcp
from ..openness import red
from .contexto import LECTURA, Contexto, accion_desconocida, requerido

_ACCIONES_TRACE = ["cabecera", "resumen", "flancos", "entre", "escalon"]
_ACCIONES_DCP = ["adaptadores", "buscar", "comparar", "parpadear", "asignar_nombre", "asignar_ip"]
# Escribe en un equipo real de la red (su nombre de dispositivo o su IP): el cliente debe pedir permiso al usuario.
_EQUIPO_REAL = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    _registrar_trace(servidor, ctx)
    _registrar_dcp(servidor, ctx)


def _registrar_trace(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_trace(action: Literal["cabecera", "resumen", "flancos", "entre", "escalon"], archivo: str,
                        senal: str | None = None, tipo: Literal["subida", "bajada"] = "subida",
                        umbral: float | None = None, hasta: str | None = None,
                        tipo_hasta: Literal["subida", "bajada"] = "subida", umbral_hasta: float | None = None,
                        consigna: str | None = None, salida: str | None = None, banda: float = 2.0,
                        opciones: dict[str, Any] | None = None, limite: int = formato.LIMITE_POR_DEFECTO) -> str:
        """Analiza una medición de Trace que el usuario exportó de TIA a CSV (`archivo`). No necesita TIA abierto.

        Openness V17 no crea ni lee Traces: el usuario lo configura y registra en TIA (dale la receta: señales, OB,
        disparo) y exporta la medición a CSV. Empieza SIEMPRE por `cabecera`.
        - cabecera: primeras líneas del archivo y cómo se interpretó (separador, decimal, columna de tiempo, paso
          entre muestras, señales). Compruébalo; si algo no cuadra, corrige con `opciones`.
        - resumen: de cada señal, flancos y tiempos en 1 y en 0 (binarias) o mínimo, máximo, media y desviación.
        - flancos: instantes de los flancos de `senal` (`tipo` subida/bajada; `umbral` para analógicas).
        - entre: tiempo desde cada flanco de `senal` hasta el siguiente de `hasta` (`tipo`, `tipo_hasta`).
          Ejemplo: de la orden de avanzar al sensor de adelante.
        - escalon: respuesta de `senal` (la medida) a un escalón. Con `consigna` (lazo cerrado): sobreimpulso,
          tiempo de subida, establecimiento (±`banda` %), oscilación y error final. Con `salida` (regulador en
          manual): además ganancia, constante de tiempo y tiempo muerto del proceso.
        `opciones`: {"delimitador": ";" | "," | "TAB", "decimal": "," | ".", "fila_cabecera": n,
        "columna_tiempo": nombre o "ninguna", "unidad": "s" | "ms" | "us" | "ns",
        "periodo": segundos entre muestras si el archivo no trae tiempo}.
        Las señales se nombran como en la cabecera (sin comillas; vale una parte única del nombre).
        """
        def ejecutar():
            medicion = trace.cargar(Path(archivo).expanduser(), trace.Opciones.desde_json(opciones))
            if action == "cabecera":
                return trace.cabecera(medicion)
            if action == "resumen":
                return _recortar(trace.resumen(medicion), limite)
            if action == "flancos":
                return _recortar(trace.flancos(medicion, requerido(senal, "senal", action), tipo, umbral), limite)
            if action == "entre":
                return _recortar(trace.entre(medicion, requerido(senal, "senal", action),
                                             requerido(hasta, "hasta", action), tipo, tipo_hasta, umbral,
                                             umbral_hasta), limite)
            if action == "escalon":
                return trace.escalon(medicion, requerido(senal, "senal", action), consigna, salida, banda)
            raise accion_desconocida(action, _ACCIONES_TRACE)
        return await ctx.ejecutar(ejecutar, "tia_trace", action)


def _registrar_dcp(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=_EQUIPO_REAL)
    async def tia_dcp(action: Literal["adaptadores", "buscar", "comparar", "parpadear", "asignar_nombre",
                                      "asignar_ip"],
                      ip_local: str | None = None, mac: str | None = None, nombre: str | None = None,
                      ip: str | None = None, mascara: str | None = None, router: str | None = None,
                      confirmar_mac: str | None = None, espera: float = dcp.ESPERA_POR_DEFECTO) -> str:
        """Equipos PROFINET REALES de la red de la máquina (protocolo DCP), por una tarjeta de red de esta PC.

        No usa TIA. Úsala solo cuando el usuario lo pida y esté presente: envía tramas a la red de la planta.
        - adaptadores: tarjetas de red de esta PC. El usuario dice cuál va a la máquina: su IP es `ip_local`.
        - buscar: equipos que responden (nombre de dispositivo, MAC, IP, tipo). Solo lee.
        - comparar: equipos del proyecto abierto (nombre PROFINET e IP) frente a los de la red: cuáles están,
          cuáles faltan, cuáles no tienen nombre, nombres repetidos.
        - parpadear: hace parpadear el LED del equipo `mac` para que el usuario confirme cuál es.
        - asignar_nombre: da a `mac` el nombre de dispositivo `nombre` (el de tia_red(interfaces), letra por letra).
          Sin `confirmar_mac` es SIMULACIÓN: muestra qué haría. Solo se ejecuta repitiendo la MAC en `confirmar_mac`,
          y eso se hace únicamente después de que el usuario confirme el equipo (parpadear), con la máquina
          DETENIDA, y lo autorice expresamente.
        - asignar_ip: da a `mac` la dirección `ip` con su `mascara` (y `router` si hay pasarela), guardada en el
          equipo: lo que hace TIA en "Asignar dirección IP". Sirve para un panel o un equipo nuevo que aún no tiene
          IP y hay que alcanzar para cargarle el proyecto. Mismas condiciones que asignar_nombre: SIMULACIÓN sin
          `confirmar_mac`, usuario presente, equipo confirmado, máquina detenida y autorización expresa. Rechaza una
          IP que ya tenga otro equipo de la red o esta PC.
        Nunca cambia un CPU (ni nombre ni IP: los recibe del proyecto al cargar) ni restablece de fábrica.
        `espera`: segundos que se esperan las respuestas.
        """
        def ejecutar():
            if action == "adaptadores":
                return formato.lineas("Tarjetas de red de esta PC", [
                    formato.fila(a.ip, tarjeta=a.nombre, mac=a.mac, estado="activa" if a.activo else "sin enlace")
                    for a in dcp.adaptadores()])
            local = requerido(ip_local, "ip_local", action)
            if action in ("asignar_nombre", "asignar_ip"):
                ctx.exigir_escritura(cambia_proyecto=False)     # escribe en el equipo, no en el proyecto
            if action == "comparar":
                esperados = [dcp.Esperado(i.dispositivo, i.nombre_profinet, i.ip or "")
                             for i in red.interfaces(ctx.sesion) if i.nombre_profinet]
                with dcp.conexion(local, espera) as cliente:
                    return dcp.comparar(esperados, dcp.buscar(cliente))
            with dcp.conexion(local, espera) as cliente:
                if action == "buscar":
                    return formato.lineas("Equipos PROFINET en la red", [
                        formato.fila(e.nombre or "(sin nombre)", mac=e.mac, ip=e.ip, mascara=e.mascara,
                                     puerta=e.puerta, tipo=e.familia) for e in dcp.buscar(cliente)])
                if action == "parpadear":
                    return dcp.parpadear(cliente, requerido(mac, "mac", action))
                if action == "asignar_nombre":
                    return dcp.asignar_nombre(cliente, requerido(mac, "mac", action),
                                              requerido(nombre, "nombre", action), confirmar_mac)
                if action == "asignar_ip":
                    return dcp.asignar_ip(cliente, requerido(mac, "mac", action), requerido(ip, "ip", action),
                                          requerido(mascara, "mascara", action), router, confirmar_mac, local)
            raise accion_desconocida(action, _ACCIONES_DCP)
        return await ctx.ejecutar(ejecutar, "tia_dcp", action)


def _recortar(lineas: list[str], limite: int) -> list[str]:
    if limite <= 0 or len(lineas) <= limite:
        return lineas
    return [*lineas[:limite], f"… {len(lineas) - limite} líneas más (sube `limite` para verlas)"]

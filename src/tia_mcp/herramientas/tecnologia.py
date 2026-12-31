"""Herramientas `tia_tecnologia` (reguladores PID, ejes, tablas de órdenes) y `tia_libreria` (librerías de TIA)."""
from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..catalogo import paleta
from ..errores import EntradaInvalida
from ..openness import hardware, librerias, tecnologia
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido

_ACCIONES_TECNOLOGIA = ["tipos", "listar", "crear", "generador_pulsos", "parametros", "escribir_parametro"]
_ACCIONES_LIBRERIA = ["globales", "abrir", "contenido", "copiar", "guardar", "cerrar"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    _registrar_tecnologia(servidor, ctx)
    _registrar_libreria(servidor, ctx)


def _registrar_tecnologia(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_tecnologia(action: Literal["tipos", "listar", "crear", "generador_pulsos", "parametros",
                                             "escribir_parametro"],
                             plc: str | None = None, nombre: str | None = None, tipo: str | None = None,
                             version: str | None = None, filtro: str | None = None, parametro: str | None = None,
                             valor: str | float | bool | None = None, valores: dict[str, Any] | None = None,
                             generador: int | None = None, limite: int = formato.LIMITE_POR_DEFECTO) -> str:
        """Objetos tecnológicos de S7-1200: reguladores PID, ejes de posicionamiento y tablas de órdenes.

        - tipos: tipos que hay, para qué sirve cada uno y sus versiones en esta instalación (no necesita proyecto).
        - listar: los del PLC, con tipo, versión y número de DB.
        - crear: `nombre` + `tipo` ('PID_Compact', 'TO_PositioningAxis'...). Sin `version` prueba las de la
          instalación, de la más nueva a la más antigua, y se queda con la primera que acepta el firmware de la CPU.
        - generador_pulsos: `nombre` de un eje + `generador` (1 a 4 = Pulse_1 a Pulse_4) → accionamiento por
          tren de pulsos (PTO). Un eje recién creado no compila hasta tener accionamiento.
        - parametros: `nombre` [+ `filtro`] → parámetros y valores. Un eje tiene cientos: filtra por la parte que
          interesa ('Actor', 'Sensor', 'Units', 'Mechanics', 'DynamicLimits', 'DynamicDefaults', 'PositionLimits',
          'Homing'); un PID, por 'Config', 'Retain' o 'Sp'.
        - escribir_parametro: `nombre` + `parametro` + `valor`, o varios a la vez con `valores`
          {"parametro": valor, ...}. Muestra de cada uno el valor anterior → el nuevo. Los nombres se copian tal cual
          de `parametros`; no se inventan.
        PID: crear → OB de alarma cíclica (tia_programar crear_ob) que llame a PID_Compact → parámetros → compilar.
        Eje: crear → generador_pulsos → parámetros (unidades, mecánica, límites, referenciado) → compilar → programa con
        MC_Power, MC_Home, MC_MoveAbsolute... (ficha de cada una en tia_instrucciones). La puesta en servicio y el
        autoajuste son online: los hace el usuario. Contadores rápidos y salidas de pulsos: ver `tipos`.
        """
        def ejecutar():
            if action == "tipos":
                return [*(f"{t}: {descripcion}. Versiones: {', '.join(_versiones(ctx, t)) or 'no encontradas'}"
                          for t, (_, descripcion) in tecnologia.TIPOS_S7_1200.items()), tecnologia.SIN_OBJETO]
            sw = hardware.plc(ctx.sesion, plc)
            if action == "listar":
                return formato.lineas("Objetos tecnológicos", [formato.fila(n, tipo=t, version=v, db=db)
                                                               for n, t, v, db in tecnologia.listar(sw)])
            if action == "parametros":
                return formato.lineas(f"Parámetros de {nombre}", [
                    f"{p} = {v}" for p, v in tecnologia.parametros(sw, requerido(nombre, "nombre", action), filtro)],
                    limite)
            ctx.exigir_escritura()
            if action == "crear":
                clase = requerido(tipo, "tipo", action)
                candidatas = [version] if version else list(reversed(_versiones(ctx, clase)))
                return tecnologia.crear(ctx.sesion, sw, requerido(nombre, "nombre", action), clase, candidatas)
            if action == "generador_pulsos":
                return tecnologia.conectar_pulsos(ctx.sesion, sw, requerido(nombre, "nombre", action),
                                                  requerido(generador, "generador", action))
            if action == "escribir_parametro":
                cambios = dict(valores or {})
                if parametro is not None:
                    cambios[parametro] = requerido(valor, "valor", action)
                return tecnologia.escribir_parametros(ctx.sesion, sw, requerido(nombre, "nombre", action), cambios)
            raise accion_desconocida(action, _ACCIONES_TECNOLOGIA)
        return await ctx.ejecutar(ejecutar, "tia_tecnologia", action)


def _registrar_libreria(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_libreria(action: Literal["globales", "abrir", "contenido", "copiar", "guardar", "cerrar"],
                           libreria: str | None = None, ruta: str | None = None, elemento: str | None = None,
                           plc: str | None = None, carpeta: str | None = None, version: str | None = None,
                           nombre: str | None = None, filtro: str | None = None,
                           limite: int = formato.LIMITE_POR_DEFECTO) -> str:
        """Librerías de TIA: usar bloques ya hechos y probados en vez de escribirlos de nuevo.

        Las librerías globales (la LGF de Siemens, las del equipo) se abren SIEMPRE en solo lectura: no se modifican.
        - globales: las que TIA conoce (de Siemens, de la empresa, del usuario) y cuáles están abiertas.
        - abrir: `ruta` del archivo .al17 de la librería, o `libreria` = su nombre en `globales`.
        - contenido: `libreria` (nombre de una abierta, o 'proyecto' para la del proyecto) [+ `filtro`] → copias
          maestras (con lo que contienen) y tipos (con sus versiones).
        - copiar: `libreria` + `elemento` (nombre, o 'Carpeta/Nombre' si se repite) → al PLC. Una copia maestra entra
          como copia libre; un tipo entra como instancia de su versión por defecto (o `version`) y queda ligado a
          la librería. `carpeta` = carpeta de bloques destino. Después hay que compilar.
        - guardar: `nombre` de un bloque, UDT o tabla de variables del PLC → copia maestra en la librería del
          proyecto (`carpeta` opcional), para reutilizarlo.
        - cerrar: `libreria` (una global abierta desde un archivo).
        Antes de escribir una función general (conversiones, textos, fechas, matemáticas, FIFO, comunicaciones),
        mira si ya está en la librería: `contenido` con `filtro`.
        """
        def ejecutar():
            s = ctx.sesion
            if action == "globales":
                return formato.lineas("Librerías globales", [
                    formato.fila(i.nombre, clase=i.clase, abierta="sí" if i.abierta else "no", ruta=i.ruta or None)
                    for i in librerias.globales(s)])
            if action == "abrir":
                if not (ruta or libreria):
                    raise EntradaInvalida("action='abrir' necesita `ruta` (archivo .al17) o `libreria` (su nombre).")
                return librerias.abrir(s, ruta or libreria)
            if action == "contenido":
                lineas = librerias.contenido(s, requerido(libreria, "libreria", action), filtro)
                return formato.lineas(lineas[0], lineas[1:], limite)
            if action == "cerrar":
                return librerias.cerrar(s, requerido(libreria, "libreria", action))
            ctx.exigir_escritura()
            sw = hardware.plc(s, plc)
            if action == "copiar":
                return librerias.copiar(s, sw, requerido(libreria, "libreria", action),
                                        requerido(elemento, "elemento", action), carpeta, version)
            if action == "guardar":
                return librerias.guardar(s, sw, requerido(nombre, "nombre", action), carpeta)
            raise accion_desconocida(action, _ACCIONES_LIBRERIA)
        return await ctx.ejecutar(ejecutar, "tia_libreria", action)


def _versiones(ctx: Contexto, tipo: str) -> list[str]:
    """Versiones que esta instalación de TIA trae para el objeto, de la más antigua a la más nueva."""
    instruccion = tecnologia.TIPOS_S7_1200.get(tipo, (tipo, ""))[0]
    hallada = paleta.buscar(ctx.config.dir_tia, instruccion)
    return list(hallada[0].versiones) if hallada else []

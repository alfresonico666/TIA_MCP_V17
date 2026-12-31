"""Herramienta `tia_especificacion`: un proyecto descrito en un archivo YAML, del plan en seco a su generación."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer

from ..catalogo import funciones_hmi
from ..errores import EntradaInvalida
from ..especificacion import excel, modelo
from ..especificacion.plan import como_texto, planear
from ..openness import generacion
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido

_ACCIONES = ["ayuda", "leer_excel", "validar", "plan", "generar", "informe"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_especificacion(action: Literal["ayuda", "leer_excel", "validar", "plan", "generar", "informe"],
                                 archivo: str | None = None, hoja: str | None = None,
                                 etapa: Literal["hardware", "variables", "programa", "hmi"] | None = None,
                                 sobrescribir: bool = False, conexion_confirmada: bool = False) -> str:
        """Proyecto completo desde una especificación: un archivo YAML dice el PLC, el panel, las señales, los
        bloques y las pantallas; se valida entero, se ve el plan y se genera por etapas, compilando cada una.

        - ayuda: el formato del YAML, con un ejemplo.
        - leer_excel: `archivo` .xlsx [+ `hoja`] → las señales de la lista de E/S, listas para pegar en `senales`.
          El Excel solo se lee.
        - validar: `archivo` .yaml → resumen y avisos, o TODOS los errores (direcciones, SCL, máquinas de estados,
          pantallas) sin abrir TIA.
        - plan: `archivo` [+ `etapa`] → los pasos que se harían, en orden. No toca el proyecto.
        - generar: `archivo` + `etapa` → hace esa etapa en el proyecto abierto y la compila. Orden: hardware →
          variables → programa → hmi; no pases a la siguiente con errores. Si un paso falla, se detiene ahí: lo
          anterior queda hecho y la etapa se puede repetir tras corregir el YAML.
        - informe: `archivo` → qué de la especificación está ya en el proyecto y si compila (la evidencia).
        El proyecto se crea o se desarchiva antes con tia_proyecto, y se guarda después. Un bloque que ya estaba en
        el proyecto no se pisa sin `sobrescribir`=true (solo si el usuario lo pidió). Con `hmi.tablas`,
        `conexion_confirmada`=true SOLO si la conexión HMI ya existe en el panel: si no existe, TIA se cierra.
        """
        def ejecutar():
            if action == "ayuda":
                return modelo.__doc__ or ""
            ruta = Path(requerido(archivo, "archivo", action)).expanduser()
            if action == "leer_excel":
                return _senales_del_excel(ruta, hoja)
            e = _leer(ctx, ruta)
            avisos = [f"AVISO: {aviso}" for aviso in e.avisos]
            if action == "validar":
                return ["Especificación válida.", e.resumen(), *avisos]
            if action == "plan":
                return [e.resumen(), como_texto(planear(e), etapa), *avisos]
            if action == "informe":
                return generacion.comprobar(ctx.sesion, e)
            if action == "generar":
                pedida = requerido(etapa, "etapa", action)
                ctx.exigir_escritura()
                return generacion.generar(ctx.sesion, ctx.programador, e, pedida, _catalogo(ctx), sobrescribir,
                                          conexion_confirmada)
            raise accion_desconocida(action, _ACCIONES)
        return await ctx.ejecutar(ejecutar, "tia_especificacion", action)


def _catalogo(ctx: Contexto) -> dict[str, tuple[str, ...]] | None:
    """Funciones de sistema HMI de la ayuda de WinCC instalada: las pantallas se validan igual que al crearlas."""
    return funciones_hmi.firmas(ctx.config.dir_tia) or None


def _leer(ctx: Contexto, ruta: Path) -> modelo.Especificacion:
    if not ruta.is_file():
        raise EntradaInvalida(f"No existe el archivo de especificación '{ruta}'.")
    try:
        return modelo.leer(ruta.read_text(encoding="utf-8-sig"), ruta.parent, _catalogo(ctx))
    except modelo.EspecificacionInvalida as e:
        raise EntradaInvalida(str(e)) from e


def _senales_del_excel(ruta: Path, hoja: str | None) -> list[str]:
    try:
        senales, omitidas = excel.leer_senales(ruta, hoja)
    except excel.ExcelInvalido as e:
        raise EntradaInvalida(str(e)) from e
    return [f"# {len(senales)} señales de '{ruta.name}' (el Excel no se modifica). Para usarlas sin copiarlas: "
            f"excel: {{archivo: {ruta.name}}} en la especificación.", excel.como_yaml(senales).rstrip(),
            *(f"# NO LEÍDA: {omitida}" for omitida in omitidas)]

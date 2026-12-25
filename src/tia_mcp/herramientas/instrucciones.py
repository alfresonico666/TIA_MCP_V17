"""Herramienta `tia_instrucciones`: qué instrucciones hay para S7-1200 y cómo se usa cada una."""
from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..catalogo import paleta as paleta_tia
from ..simaticml.kop import instrucciones as kop
from .contexto import LECTURA, Contexto, accion_desconocida, requerido


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_instrucciones(action: Literal["listar", "ayuda", "catalogo_kop"], nombre: str | None = None,
                                paleta: Literal["basicas", "extendidas", "tecnologia", "comunicacion",
                                                "opcionales"] | None = None,
                                familia: str | None = None, filtro: str | None = None,
                                limite: int = 150) -> str:
        """Instrucciones de S7-1200 en este TIA Portal V17 (no necesita proyecto abierto).

        - listar: todas las instrucciones de la Task Card (`paleta` y `filtro` opcionales), con grupo,
          lenguajes (LAD/FBD/SCL) y versiones instaladas.
        - ayuda: ficha de `nombre` (TON, MOVE, IN_RANGE, TSEND_C...): pines con su tipo, plantillas, instancia,
          ejemplo JSON para crear_kop y si está verificada en TIA V17. Para las que no son cajas del catálogo
          KOP indica cómo usarlas (caja_libre o SCL).
        - catalogo_kop: cajas que genera crear_kop, por `familia` (bits, temporizadores, contadores, comparacion,
          matematicas, transferencia, conversion, logica_palabras, desplazamiento, regulacion).
        """
        def ejecutar():
            if action == "catalogo_kop":
                return "\n".join(["Cajas KOP (usar en crear_kop con {\"caja\": NOMBRE, ...}):",
                                  *kop.resumen_catalogo(familia),
                                  "", "Elementos básicos (nodos propios):",
                                  *(f"  {n}: {d[0]}  Ej.: {d[1]}" for n, d in kop.ELEMENTOS_BASICOS.items())])
            if action == "listar":
                filas = [i.linea() for i in paleta_tia.instrucciones(ctx.config.dir_tia)
                         if paleta is None or i.paleta == paleta]
                return formato.lineas("Instrucciones S7-1200", formato.filtrar(filas, filtro), limite)
            if action == "ayuda":
                return _ayuda(ctx, requerido(nombre, "nombre", action))
            raise accion_desconocida(action, ["listar", "ayuda", "catalogo_kop"])
        return await ctx.ejecutar(ejecutar)


def _ayuda(ctx: Contexto, nombre: str) -> str:
    en_tia = paleta_tia.buscar(ctx.config.dir_tia, nombre)
    lineas = [kop.ayuda_instruccion(nombre)]
    if en_tia:
        lineas += ["", "En TIA Portal:", *(f"  {i.linea()}" for i in en_tia)]
        if kop.clave_canonica(nombre) not in kop.CATALOGO and not kop.elemento_basico(nombre):
            en_kop = any("LAD" in i.lenguajes for i in en_tia)
            lineas.append("Uso: " + ("en KOP con `caja_libre` (parte = nombre, version, pines de su interfaz) o, "
                                     "más simple, llamándola desde SCL." if en_kop else "solo desde SCL."))
    elif kop.clave_canonica(nombre) not in kop.CATALOGO and not kop.elemento_basico(nombre):
        lineas.append("No aparece en la paleta de S7-1200 de esta instalación.")
    return "\n".join(lineas)

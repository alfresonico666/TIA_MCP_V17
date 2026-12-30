"""Herramienta `tia_instrucciones`: qué instrucciones hay para S7-1200 y cómo se usa cada una."""
from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..catalogo import ayuda as ayuda_tia
from ..catalogo import esqueleto, verificacion_scl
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
        - ayuda: ficha de `nombre` (TON, MOVE, RDREC, WRREC, TSEND_C, MC_Power, PID_Compact...): parámetros
          con declaración, tipo y descripción (leídos de la ayuda instalada de TIA), la llamada en SCL, la caja
          para crear_kop y si está verificada en TIA V17.
        - catalogo_kop: cajas que genera crear_kop, por `familia` (bits, temporizadores, contadores, comparacion,
          matematicas, transferencia, conversion, logica_palabras, desplazamiento, control_programa, regulacion).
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
        return await ctx.ejecutar(ejecutar, "tia_instrucciones", action)


def _ayuda(ctx: Contexto, nombre: str) -> str:
    en_tia = paleta_tia.buscar(ctx.config.dir_tia, nombre)
    en_catalogo = kop.clave_canonica(nombre) in kop.CATALOGO or bool(kop.elemento_basico(nombre))
    con_ficha_kop = en_catalogo or not en_tia or kop.clave_canonica(nombre) in kop.MEJOR_EN_SCL
    lineas = [kop.ayuda_instruccion(nombre)] if con_ficha_kop else []
    if en_tia:
        lineas += ["", "En TIA Portal:", *(f"  {i.linea()}" for i in en_tia)]
    elif not en_catalogo:
        lineas.append("No aparece en la paleta de S7-1200 de esta instalación.")
    lineas += _parametros_y_llamadas(ctx, nombre, en_tia, en_catalogo)
    return "\n".join(lineas).strip()


def _parametros_y_llamadas(ctx: Contexto, nombre: str, en_tia: list, en_catalogo: bool) -> list[str]:
    """Tabla de parámetros de la ayuda instalada de TIA y cómo llamar la instrucción en SCL y en KOP."""
    pagina = ayuda_tia.parametros(ctx.config.dir_tia, nombre, verificacion_scl.pagina(nombre))
    if pagina is None:
        if en_tia and not en_catalogo:
            return ["", "La ayuda instalada no trae su tabla de parámetros: insértala una vez en TIA para ver su "
                        "interfaz, o consulta la ayuda (F1) sobre la instrucción."]
        return []
    parametros = esqueleto.visibles(pagina.parametros)
    ancho = max(len(p.nombre) for p in parametros)
    lineas = ["", f"Parámetros — {pagina.titulo} [ayuda de TIA: {pagina.referencia}]",
              *(f"  {p.nombre:{ancho}}  {p.declaracion or '-':7} {p.tipo:22} {p.descripcion[:150]}"
                for p in parametros)]
    de_libreria = next((i for i in en_tia if i.clase or i.paleta != "basicas"), None)
    if de_libreria is None or "SCL" not in de_libreria.lenguajes:
        return lineas                 # operación básica: su sintaxis SCL propia está en la habilidad plc-scl
    con_instancia = esqueleto.es_bloque_con_instancia(de_libreria.clase) or verificacion_scl.con_instancia(nombre)
    estado = verificacion_scl.estado(nombre)
    omitidos = verificacion_scl.omitidos(nombre)
    parametros = [p for p in parametros if p.nombre not in omitidos]
    lineas += ["", f"Llamada en SCL ({'FB: necesita instancia' if con_instancia else 'función: sin instancia'}; "
                   f"{verificacion_scl.TEXTO[estado]}):",
               esqueleto.llamada_scl(de_libreria.nombre, parametros, con_instancia)]
    if omitidos:
        lineas.append(f"  La ayuda lista también {', '.join(omitidos)}, pero TIA no los acepta en la versión de "
                      f"esta CPU: no van en la llamada.")
    if estado == "falla":
        lineas.append(f"  TIA respondió: {verificacion_scl.detalle(nombre)}")
    if con_instancia:
        lineas.append(f"  Instancia: en la sección Static del FB que llama → Inst_{de_libreria.nombre} : "
                      f"{esqueleto.tipo_de_instancia(de_libreria.nombre)};  (o un DB de instancia propio)")
    if "LAD" in de_libreria.lenguajes and not en_catalogo:
        lineas += ["", "En KOP (crear_kop), como nodo de la red:",
                   esqueleto.caja_libre_kop(de_libreria.nombre, de_libreria.versiones[-1], parametros, con_instancia)]
    return lineas

"""Herramienta `tia_tags`: variables, constantes de usuario, ocupación, organización y tablas de observación."""
from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..analisis.direcciones import siguiente_libre, solapamientos
from ..analisis.organizar_tags import REGLAS_SUGERIDAS
from ..openness import hardware, observacion, tags
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido

_ACCIONES = ["tablas", "leer_tabla", "buscar", "crear", "borrar", "constantes", "crear_constantes",
             "borrar_constante", "ocupacion", "siguiente_libre", "reglas_sugeridas", "organizar", "observacion",
             "crear_observacion", "borrar_observacion"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_tags(action: Literal["tablas", "leer_tabla", "buscar", "crear", "borrar", "constantes",
                                       "crear_constantes", "borrar_constante", "ocupacion", "siguiente_libre",
                                       "reglas_sugeridas", "organizar", "observacion", "crear_observacion",
                                       "borrar_observacion"],
                       plc: str | None = None, tabla: str | None = None, filtro: str | None = None,
                       nuevos: list[dict[str, Any]] | None = None, nombre: str | None = None,
                       area: Literal["I", "Q", "M"] | None = None, tipo: str = "Bool",
                       reglas: list[dict[str, Any]] | None = None, aplicar: bool = False,
                       limite: int = formato.LIMITE_POR_DEFECTO) -> str:
        """Variables PLC (tablas de tags), constantes de usuario y tablas de observación.

        - tablas | leer_tabla (`tabla`) | buscar (`filtro` en nombre, dirección o comentario).
        - crear: `tabla` + `nuevos` = [{"nombre", "tipo", "direccion", "comentario"}] (crea o actualiza;
          si el tag existe en otra tabla se actualiza allí). Tipos UDT entre comillas: "\\"UDT_Motor\\"".
        - borrar: `nombre`.
        - constantes: constantes de usuario del PLC con tipo, valor y tabla (`filtro` por texto).
        - crear_constantes: `tabla` + `nuevos` = [{"nombre", "tipo", "valor", "comentario"}] (crea o actualiza).
          En el programa se escriben por su nombre entre comillas: "VEL_MAX".
        - borrar_constante: `nombre`.
        - ocupacion: direcciones usadas y SOLAPAMIENTOS entre tags.
        - siguiente_libre: `area` (I/Q/M) + `tipo` (Bool, Int, Real...) → próxima dirección libre.
        - reglas_sugeridas: reglas de categoría por defecto (LVDTs, finales de carrera, pulsadores...).
        - organizar: mueve los tags a tablas por categoría según `reglas` (o las sugeridas).
          Cada regla: {"tabla", "prefijos", "contiene", "comentario", "direcciones" ("%IW*"), "tipos", "todas"}.
          Gana la primera regla que coincide. Por defecto es SIMULACIÓN: muestra el plan;
          con `aplicar`=true lo ejecuta (`tabla` limita a los tags de esa tabla de origen).
        - observacion: tablas de observación del PLC; con `tabla`, sus entradas.
        - crear_observacion: `tabla` + `nuevos` = [{"nombre": "\"Motor\"" o "\"DB_X\".campo", "direccion"
          (opcional), "formato" (opcional: Bool, Hex, DEC_signed, DEC_unsigned, Float, Time...)}]. Crea o reemplaza
          la tabla con las señales de una prueba; el usuario la abre en TIA y pulsa Observar cuando esté online.
          Solo observar: no admite valores de modificación ni forzado.
        - borrar_observacion: `tabla`.
        """
        def ejecutar():
            s = ctx.sesion
            sw = hardware.plc(s, plc)
            if action == "tablas":
                return formato.lineas("Tablas de variables", [
                    formato.fila(str(t.Name), carpeta=c, tags=len(list(t.Tags))) for t, c in tags.recorrer_tablas(sw)])
            if action in ("leer_tabla", "buscar"):
                lista = tags.de_tabla(s, sw, requerido(tabla, "tabla", action)) if action == "leer_tabla" \
                    else tags.todos(s, sw)
                filas = [formato.fila(t.nombre, tipo=t.tipo, dir=t.direccion, tabla=t.tabla, coment=t.comentario)
                         for t in lista]
                return formato.lineas("Tags", formato.filtrar(filas, filtro), limite)
            if action == "constantes":
                filas = [formato.fila(c.nombre, tipo=c.tipo, valor=c.valor, tabla=c.tabla, coment=c.comentario)
                         for c in tags.constantes_usuario(s, sw)]
                return formato.lineas("Constantes de usuario", formato.filtrar(filas, filtro), limite)
            if action == "ocupacion":
                pares = [(t.nombre, t.direccion) for t in tags.todos(s, sw)]
                conflictos = [f"{a} {da}  <->  {b} {db}" for a, da, b, db in solapamientos(pares)]
                usadas = sorted(f"{d} {n}" for n, d in pares if d)
                return formato.secciones(formato.lineas("SOLAPAMIENTOS", conflictos),
                                         formato.lineas("Direcciones usadas", usadas, limite))
            if action == "siguiente_libre":
                pares = [(t.nombre, t.direccion) for t in tags.todos(s, sw)]
                return siguiente_libre(pares, requerido(area, "area", action), tipo)
            if action == "reglas_sugeridas":
                return [f"{r.tabla}: " + formato.clave_valor(prefijos=list(r.prefijos), comentario=list(r.comentario),
                                                              direcciones=list(r.direcciones))
                        for r in REGLAS_SUGERIDAS]
            if action == "organizar":
                if aplicar:
                    ctx.exigir_escritura()
                return tags.organizar(s, sw, reglas, aplicar, tabla)
            if action == "observacion":
                return _observacion(sw, tabla, limite)
            ctx.exigir_escritura()
            return _escribir(ctx, sw, action, tabla, nuevos, nombre)
        return await ctx.ejecutar(ejecutar, "tia_tags", action)


_CREAR = {"crear": tags.crear_o_actualizar, "crear_constantes": tags.crear_o_actualizar_constantes,
          "crear_observacion": observacion.crear}
_BORRAR = {"borrar": tags.borrar, "borrar_constante": tags.borrar_constante}


def _escribir(ctx: Contexto, sw, action: str, tabla: str | None, nuevos: list[dict[str, Any]] | None,
              nombre: str | None):
    if action in _CREAR:
        return _CREAR[action](ctx.sesion, sw, requerido(tabla, "tabla", action), requerido(nuevos, "nuevos", action))
    if action == "borrar_observacion":
        return observacion.borrar(sw, requerido(tabla, "tabla", action))
    if action in _BORRAR:
        return _BORRAR[action](sw, requerido(nombre, "nombre", action))
    raise accion_desconocida(action, _ACCIONES)


def _observacion(sw, tabla: str | None, limite: int) -> str:
    if tabla is None:
        return formato.lineas("Tablas de observación", [
            formato.fila(nombre, carpeta=carpeta, entradas=n) for nombre, carpeta, n in observacion.listar(sw)])
    return formato.lineas(f"Tabla de observación {tabla}", [
        formato.fila(e.nombre or e.direccion, dir=e.direccion if e.nombre else None, formato=e.formato,
                     aviso="tiene un valor de modificación puesto en TIA" if e.modifica else None)
        for e in observacion.leer(sw, tabla)], limite)


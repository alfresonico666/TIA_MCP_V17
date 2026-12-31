"""Herramientas MCP agrupadas por área; cada módulo expone `registrar(servidor, ctx)`."""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import (
    analisis,
    campo,
    especificacion,
    hardware_red,
    hmi,
    instrucciones,
    online,
    programa,
    sesion_proyecto,
    tecnologia,
    variables,
)
from .contexto import Contexto

_MODULOS = (sesion_proyecto, hardware_red, programa, instrucciones, variables, tecnologia, analisis, hmi, online,
            campo, especificacion)


def registrar_todas(servidor: MCPServer, ctx: Contexto) -> None:
    for modulo in _MODULOS:
        modulo.registrar(servidor, ctx)

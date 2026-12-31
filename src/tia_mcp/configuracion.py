"""Configuración del servidor, leída de variables de entorno con valores por defecto.

Variables (todas opcionales):
    TIA_MCP_DIR_TIA            Carpeta de instalación de TIA Portal V17.
    TIA_MCP_RUTAS_PERMITIDAS   Carpetas donde se permite abrir/crear proyectos, separadas por ';'.
                               Acepta comodines: C:\\Users\\yo\\Proyectos\\*\\tia_proyecto
    TIA_MCP_DIR_CONOCIMIENTO   Dónde se guarda lo extraído de proyectos anteriores.
    TIA_MCP_DIR_TRABAJO        Carpeta temporal para exportaciones intermedias.
    TIA_MCP_RESPALDO_AUTOMATICO  0 = no archivar el proyecto antes del primer cambio (por defecto se archiva).
    TIA_MCP_PRESUPUESTO_RESPUESTA  Caracteres como máximo por respuesta de una herramienta (0 = sin tope).
    TIA_MCP_WEB_USUARIO        Usuario del servidor web del CPU para leer valores (por defecto, Everybody).
    TIA_MCP_WEB_CLAVE          Su contraseña. Solo se lee de aquí: nunca es parámetro de una herramienta.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# Caracteres por respuesta de una herramienta: unas 10 000 fichas, donde Claude Code empieza a avisar del tamaño.
PRESUPUESTO_POR_DEFECTO = 40_000
# El usuario sin contraseña del servidor web de un CPU: la API web solo lo admite con su nombre en inglés.
USUARIO_WEB_SIN_CLAVE = "Everybody"
_DIR_TIA_POR_DEFECTO = Path(r"C:\Program Files\Siemens\Automation\Portal V17")


def _carpetas_por_defecto() -> tuple[Path, Path]:
    """(carpeta de proyectos, carpeta de conocimiento) cuando no se indican por variables de entorno.

    Si este repo vive dentro de un proyecto central (`<central>\\mcp\\<repo>`, con `proyectos` y `agentes` al
    lado), se usan sus carpetas; si no, `~\\Proyectos` como en las primeras versiones.
    """
    central = Path(__file__).resolve().parents[4]
    if (central / "proyectos").is_dir() and (central / "agentes").is_dir():
        return central / "proyectos", central / "agentes" / "plc" / "ejemplos" / "_aprendido"
    proyectos = Path.home() / "Proyectos"
    return proyectos, proyectos / "_conocimiento_tia"


_PROYECTOS, _CONOCIMIENTO = _carpetas_por_defecto()
_RUTAS_PERMITIDAS_POR_DEFECTO = (
    str(_PROYECTOS / "_copias"),
    str(_PROYECTOS / "*" / "tia_proyecto"),
)


@dataclass(frozen=True)
class Configuracion:
    dir_tia: Path
    rutas_permitidas: tuple[str, ...]
    dir_conocimiento: Path
    dir_trabajo: Path
    respaldo_automatico: bool = True
    presupuesto_respuesta: int = PRESUPUESTO_POR_DEFECTO
    usuario_web: str = USUARIO_WEB_SIN_CLAVE
    clave_web: str = field(default="", repr=False)

    @property
    def dll_openness(self) -> Path:
        return self.dir_tia / "PublicAPI" / "V17" / "Siemens.Engineering.dll"

    @property
    def dll_openness_hmi(self) -> Path:
        return self.dir_tia / "PublicAPI" / "V17" / "Siemens.Engineering.Hmi.dll"

    @property
    def dir_dependencias_openness(self) -> Path:
        return self.dir_tia / "Bin" / "PublicAPI"

    @property
    def dir_esquemas(self) -> Path:
        return self.dir_tia / "PublicAPI" / "V17" / "Schemas"

    @classmethod
    def desde_entorno(cls) -> Configuracion:
        rutas = os.environ.get("TIA_MCP_RUTAS_PERMITIDAS")
        return cls(
            dir_tia=Path(os.environ.get("TIA_MCP_DIR_TIA", _DIR_TIA_POR_DEFECTO)),
            rutas_permitidas=_separar_rutas(rutas) if rutas else _RUTAS_PERMITIDAS_POR_DEFECTO,
            dir_conocimiento=Path(os.environ.get("TIA_MCP_DIR_CONOCIMIENTO", _CONOCIMIENTO)),
            dir_trabajo=Path(os.environ.get("TIA_MCP_DIR_TRABAJO",
                                            Path(tempfile.gettempdir()) / "tia_mcp")),
            respaldo_automatico=os.environ.get("TIA_MCP_RESPALDO_AUTOMATICO", "1") != "0",
            presupuesto_respuesta=int(os.environ.get("TIA_MCP_PRESUPUESTO_RESPUESTA", PRESUPUESTO_POR_DEFECTO)),
            usuario_web=os.environ.get("TIA_MCP_WEB_USUARIO", USUARIO_WEB_SIN_CLAVE),
            clave_web=os.environ.get("TIA_MCP_WEB_CLAVE", ""),
        )


def _separar_rutas(texto: str) -> tuple[str, ...]:
    return tuple(r.strip() for r in texto.split(";") if r.strip())

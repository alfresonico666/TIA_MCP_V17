"""GSDML instalados en TIA Portal: equipos PROFINET con sus cabeceras (DAP), módulos y submódulos.

TIA guarda cada GSDML instalado en
`ProgramData\\Siemens\\Automation\\Portal V17\\data\\xdd\\gsd\\<carpeta>\\<archivo>.xml`.
Aquí se leen para dar los identificadores con que Openness crea el equipo y le enchufa módulos:

    GSD:<ARCHIVO EN MAYÚSCULAS>/DAP/<id>     cabecera del equipo (Devices.CreateWithItem)
    GSD:<ARCHIVO EN MAYÚSCULAS>/M/<id>       módulo (PlugNew en una ranura)
    GSD:<ARCHIVO EN MAYÚSCULAS>/SM/<id>      submódulo (PlugNew dentro de un módulo)

Instalar un GSDML no se puede por Openness V17: se hace una vez en TIA (Opciones › Administrar archivos de
descripción de dispositivos). Python puro; no copia nada de los archivos al repositorio.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from lxml import etree

_RELATIVA = Path("Siemens") / "Automation" / "Portal V17" / "data" / "xdd" / "gsd"


@dataclass(frozen=True)
class Submodulo:
    id: str
    nombre: str
    subranuras: str = ""          # donde se puede enchufar, como lo escribe el GSDML ("2", "2..5")
    de_fabrica: str = ""          # subranuras donde ya viene puesto al crear el módulo


@dataclass(frozen=True)
class Modulo:
    id: str
    nombre: str
    referencia: str = ""
    ranuras: str = ""             # ranuras permitidas ("1..16"); vacío si el GSDML no lo dice
    de_fabrica: str = ""          # ranuras donde ya viene puesto al crear el equipo (se puede quitar)
    fijo: str = ""                # ranuras donde viene puesto y no se puede quitar
    submodulos: tuple[Submodulo, ...] = ()


@dataclass(frozen=True)
class Cabecera:
    """Punto de acceso del equipo (DAP): lo que se da de alta como dispositivo."""
    id: str
    nombre: str
    referencia: str = ""
    ranuras: str = ""             # ranuras físicas ("0..8")
    modulos: tuple[Modulo, ...] = ()


@dataclass(frozen=True)
class Gsdml:
    archivo: str
    fabricante: str = ""
    familia: str = ""
    cabeceras: tuple[Cabecera, ...] = ()

    def identificador(self, clase: str, id_elemento: str) -> str:
        """`clase`: DAP (cabecera), M (módulo) o SM (submódulo)."""
        return f"GSD:{self.archivo.upper()}/{clase}/{id_elemento}"


def carpeta_instalados() -> Path:
    """Carpeta donde TIA Portal V17 deja los GSDML instalados (`TIA_MCP_DIR_GSD` la cambia)."""
    propia = os.environ.get("TIA_MCP_DIR_GSD")
    return Path(propia) if propia else Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / _RELATIVA


def instalados(carpeta: Path | None = None) -> list[Gsdml]:
    """Todos los GSDML instalados que se pueden leer, por nombre de archivo."""
    carpeta = carpeta or carpeta_instalados()
    if not carpeta.is_dir():
        return []
    archivos = sorted({*carpeta.glob("*.xml"), *carpeta.glob("*/*.xml")}, key=lambda a: a.name.lower())
    leidos = (_leer(str(archivo), archivo.stat().st_mtime) for archivo in archivos)
    return [g for g in leidos if g is not None and g.cabeceras]


def buscar(texto: str, carpeta: Path | None = None) -> list[Gsdml]:
    """Los instalados cuyo archivo, fabricante, familia, o nombre o referencia de una cabecera contienen `texto`."""
    clave = texto.strip().lower()
    return [g for g in instalados(carpeta) if not clave or any(clave in campo.lower() for campo in (
        g.archivo, g.fabricante, g.familia, *(c.nombre for c in g.cabeceras), *(c.referencia for c in g.cabeceras)))]


def leer(ruta: Path) -> Gsdml | None:
    """Un archivo GSDML (None si no es un GSDML válido)."""
    return _leer(str(ruta), ruta.stat().st_mtime)


def resumen(g: Gsdml) -> str:
    """Una línea por archivo, con sus cabeceras."""
    cabeceras = "; ".join(f"{c.nombre or c.id}" + (f" ({c.referencia})" if c.referencia else "") for c in g.cabeceras)
    datos = ", ".join(f"{k}={v}" for k, v in (("fabricante", g.fabricante), ("familia", g.familia)) if v)
    return f"{g.archivo}  [{datos}]  cabeceras: {cabeceras}"


def detalle(g: Gsdml, filtro_modulo: str | None = None, limite: int = 60) -> list[str]:
    """Cabeceras y módulos de un GSDML con el identificador que pide TIA para cada uno."""
    clave = (filtro_modulo or "").strip().lower()
    lineas = [resumen(g)]
    for c in g.cabeceras:
        lineas.append(f"Cabecera '{c.nombre or c.id}'" + (f" ref. {c.referencia}" if c.referencia else "")
                      + (f", ranuras {c.ranuras}" if c.ranuras else ""))
        lineas.append(f"  identificador: {g.identificador('DAP', c.id)}")
        puestos = [f"{m.nombre or m.id} en {m.fijo or m.de_fabrica}" + (" (fijo)" if m.fijo else "")
                   for m in c.modulos if m.fijo or m.de_fabrica]
        if puestos:
            lineas.append(f"  ya vienen puestos al crear el equipo: {'; '.join(puestos)}")
        elegidos = [m for m in c.modulos if not clave or clave in f"{m.nombre} {m.referencia} {m.id}".lower()]
        lineas.append(f"  módulos ({len(elegidos)} de {len(c.modulos)}):")
        for m in elegidos[:limite]:
            datos = ", ".join(f"{k} {v}" for k, v in (("ref.", m.referencia), ("ranuras", m.ranuras)) if v)
            lineas.append(f"    {m.nombre or m.id}" + (f" [{datos}]" if datos else "")
                          + f"  ->  {g.identificador('M', m.id)}")
            for s in m.submodulos[:limite]:
                donde = (f" [subranuras {s.subranuras}" + (f", de fábrica en {s.de_fabrica}" if s.de_fabrica else "")
                         + "]") if s.subranuras or s.de_fabrica else ""
                lineas.append(f"      submódulo {s.nombre or s.id}{donde}  ->  {g.identificador('SM', s.id)}")
            if len(m.submodulos) > limite:
                lineas.append(f"      AVISO: {len(m.submodulos) - limite} submódulos más; sube `limite`.")
        if len(elegidos) > limite:
            lineas.append(f"    AVISO: se muestran {limite} de {len(elegidos)}; filtra con `modulo` o sube `limite`.")
    return lineas


def archivo_de(identificador: str) -> str:
    """Nombre de archivo dentro de un identificador `GSD:<ARCHIVO>/...` ('' si no es de GSD)."""
    return identificador[4:].split("/", 1)[0] if identificador.upper().startswith("GSD:") else ""


@lru_cache(maxsize=64)
def _leer(ruta: str, _modificado: float) -> Gsdml | None:
    try:
        raiz = etree.parse(ruta).getroot()
    except (etree.XMLSyntaxError, OSError):
        return None
    textos = {t.get("TextId", ""): t.get("Value", "") for t in raiz.iterfind(".//{*}PrimaryLanguage/{*}Text")}
    modulos = {m.get("ID", ""): m for m in raiz.iterfind(".//{*}ModuleList/{*}ModuleItem")}
    submodulos = {s.get("ID", ""): s for s in raiz.iterfind(".//{*}SubmoduleList/{*}SubmoduleItem")}

    def nombre_y_referencia(elemento: etree._Element) -> tuple[str, str]:
        nombre = elemento.find("{*}ModuleInfo/{*}Name")
        referencia = elemento.find("{*}ModuleInfo/{*}OrderNumber")
        return (textos.get(nombre.get("TextId", ""), "") if nombre is not None else "",
                referencia.get("Value", "") if referencia is not None else "")

    def enchufables(elemento: etree._Element) -> tuple[Submodulo, ...]:
        lista = []
        for cita in elemento.iterfind("{*}UseableSubmodules/{*}SubmoduleItemRef"):
            destino = submodulos.get(cita.get("SubmoduleItemTarget", ""))
            if destino is not None:
                lista.append(Submodulo(destino.get("ID", ""), nombre_y_referencia(destino)[0],
                                       cita.get("AllowedInSubslots", ""),
                                       cita.get("FixedInSubslots", "") or cita.get("UsedInSubslots", "")))
        return tuple(lista)

    cabeceras = []
    for dap in raiz.iterfind(".//{*}DeviceAccessPointList/{*}DeviceAccessPointItem"):
        del_dap = []
        for cita in dap.iterfind("{*}UseableModules/{*}ModuleItemRef"):
            destino = modulos.get(cita.get("ModuleItemTarget", ""))
            if destino is not None:
                nombre, referencia = nombre_y_referencia(destino)
                del_dap.append(Modulo(destino.get("ID", ""), nombre, referencia, cita.get("AllowedInSlots", ""),
                                      cita.get("UsedInSlots", ""), cita.get("FixedInSlots", ""),
                                      enchufables(destino)))
        nombre, referencia = nombre_y_referencia(dap)
        cabeceras.append(Cabecera(dap.get("ID", ""), nombre, referencia, dap.get("PhysicalSlots", ""), tuple(del_dap)))
    fabricante = raiz.find(".//{*}DeviceIdentity/{*}VendorName")
    familia = raiz.find(".//{*}DeviceFunction/{*}Family")
    return Gsdml(Path(ruta).name, fabricante.get("Value", "") if fabricante is not None else "",
                 " / ".join(dict.fromkeys(v for v in (familia.get("MainFamily", ""), familia.get("ProductFamily", ""))
                                          if v)) if familia is not None else "",
                 tuple(cabeceras))

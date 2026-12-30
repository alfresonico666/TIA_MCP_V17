"""Tablas de observación del PLC: listar, leer, crear y borrar. Las tablas de forzado no se tocan.

Openness V17 deja leer las entradas pero no escribirlas por propiedades: una tabla se crea importando su XML.
`Entries.Create()` y recorrer las entradas de una tabla inconsistente cierran TIA: no se usan.
"""
from __future__ import annotations

import difflib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

from ..errores import NoEncontrado, OperacionTiaFallida
from ..simaticml import observacion as xml_observacion
from . import tags
from .cargador import implementacion
from .proyecto import detalle_error
from .sesion import SesionTia


@dataclass(frozen=True)
class EntradaLeida:
    nombre: str
    direccion: str
    formato: str
    modifica: bool      # alguien le puso en TIA un valor de modificación (este servidor nunca lo hace)


def recorrer(plc) -> Iterator[tuple[object, str]]:
    """(tabla de observación, carpeta) de todo el PLC."""
    yield from _recorrer_grupo(plc.WatchAndForceTableGroup, "")


def listar(plc) -> list[tuple[str, str, int | str]]:
    """(nombre, carpeta, número de entradas); una tabla inconsistente no se recorre y lo dice en su lugar."""
    return [(str(tabla.Name), carpeta, len(_entradas(tabla)) if tabla.IsConsistent else "inconsistente")
            for tabla, carpeta in recorrer(plc)]


def buscar(plc, nombre: str):
    nombres = []
    for tabla, _ in recorrer(plc):
        if str(tabla.Name) == nombre:
            return tabla
        nombres.append(str(tabla.Name))
    raise NoEncontrado("la tabla de observación", nombre, difflib.get_close_matches(nombre, nombres))


def leer(plc, nombre: str) -> list[EntradaLeida]:
    return _entradas(buscar(plc, nombre))


def crear(sesion: SesionTia, plc, nombre: str, definiciones: list[dict]) -> str:
    """Crea o reemplaza la tabla `nombre`. definiciones: [{"nombre", "direccion", "formato"}]."""
    tipos = {t.nombre: (t.tipo, t.direccion) for t in tags.todos(sesion, plc)}
    entradas = [xml_observacion.entrada_desde_json(d, tipos) for d in definiciones]
    carpeta = sesion.config.dir_trabajo
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / f"observacion_{uuid.uuid4().hex[:8]}.xml"
    archivo.write_text(xml_observacion.documento(nombre, entradas), encoding="utf-8")
    try:
        plc.WatchAndForceTableGroup.WatchTables.Import(sesion.sis.FileInfo(str(archivo)),
                                                       sesion.eng.ImportOptions.Override)
    except Exception as e:
        raise OperacionTiaFallida(f"TIA rechazó la tabla de observación '{nombre}': {detalle_error(e)}") from e
    finally:
        archivo.unlink(missing_ok=True)
    sin_resolver = [e.nombre for e in entradas if e.nombre and not e.direccion and "." not in e.nombre]
    aviso = (f" AVISO: no encontré como variable PLC: {', '.join(sin_resolver)} (revisa el nombre)."
             if sin_resolver else "")
    return (f"Tabla de observación '{nombre}' creada con {len(entradas)} entradas. El usuario la abre en TIA "
            f"(Tablas de observación y forzado) y pulsa Observar cuando esté online.{aviso}")


def borrar(plc, nombre: str) -> str:
    buscar(plc, nombre).Delete()
    return f"Tabla de observación '{nombre}' borrada."


# --------------------------------------------------------------------------- internos
def _recorrer_grupo(grupo, carpeta: str) -> Iterator[tuple[object, str]]:
    for tabla in grupo.WatchTables:
        yield tabla, carpeta
    for subgrupo in grupo.Groups:
        yield from _recorrer_grupo(subgrupo, f"{carpeta}/{subgrupo.Name}".strip("/"))


def _entradas(tabla) -> list[EntradaLeida]:
    if not tabla.IsConsistent:      # recorrer las entradas de una tabla inconsistente cierra TIA (visto en V17)
        raise OperacionTiaFallida(f"La tabla de observación '{tabla.Name}' está inconsistente en TIA y no se puede "
                                  f"leer desde aquí: ábrela en TIA y corrige las filas marcadas, o vuelve a crearla.")
    leidas = []
    for entrada in tabla.Entries:
        concreta = implementacion(entrada)
        if concreta.GetType().Name != "PlcWatchTableEntry":     # las filas de comentario no llevan variable
            continue
        leidas.append(EntradaLeida(nombre=str(concreta.Name or ""), direccion=str(concreta.Address or ""),
                                   formato=str(concreta.DisplayFormat),
                                   modifica=bool(concreta.ModifyIntention) or bool(str(concreta.ModifyValue or ""))))
    return leidas

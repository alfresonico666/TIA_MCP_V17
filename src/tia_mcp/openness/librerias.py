"""Librerías de TIA: las globales (las de Siemens, la LGF, las del equipo) y la del proyecto.

Se lee lo que traen (copias maestras y tipos con sus versiones) y se copia al PLC del proyecto de trabajo.

Reglas de este módulo:
- Una librería global se abre SIEMPRE en solo lectura: es un archivo del usuario o de Siemens y no se modifica.
  Por eso tampoco se actualiza una librería de una versión anterior de TIA (eso escribe en su carpeta).
- Lo único que se escribe es en el proyecto de trabajo: el PLC (bloques, tipos, tablas de variables) y la
  librería del propio proyecto (copias maestras).
"""
from __future__ import annotations

import difflib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..errores import EntradaInvalida, NoEncontrado, OperacionTiaFallida
from . import bloques, tags, tipos
from .cargador import implementacion
from .proyecto import detalle_error
from .sesion import SesionTia

DEL_PROYECTO = "proyecto"
EXTENSION = ".al17"
# Tipo de contenido de una copia maestra (nombre de la clase de Openness) → a qué parte del PLC va.
_BLOQUES = frozenset({"PlcBlock", "FB", "FC", "OB", "GlobalDB", "InstanceDB", "ArrayDB", "DataBlock", "CodeBlock"})
_CARPETAS_DE_BLOQUES = frozenset({"PlcBlockUserGroup"})
_TIPOS = frozenset({"PlcStruct", "PlcType"})
_TABLAS = frozenset({"PlcTagTable"})
_OBJETOS_TECNOLOGICOS = frozenset({"TechnologicalInstanceDB"})


@dataclass(frozen=True)
class InfoLibreria:
    nombre: str
    clase: str          # System (de Siemens), Corporate (de la empresa), User (un archivo .al17), o 'proyecto'
    ruta: str
    abierta: bool


@dataclass(frozen=True)
class Elemento:
    """Una copia maestra o un tipo de una librería, con la ruta de carpetas donde está."""
    ruta: str                       # 'Carpeta/Subcarpeta/Nombre'
    es_tipo: bool
    detalle: str                    # contenido de la copia maestra, o versiones del tipo
    objeto: object

    @property
    def nombre(self) -> str:
        return self.ruta.rsplit("/", 1)[-1]

    def linea(self) -> str:
        return f"{'tipo' if self.es_tipo else 'copia maestra'}  {self.ruta}  [{self.detalle}]"


# --------------------------------------------------------------------------- librerías
def globales(sesion: SesionTia) -> list[InfoLibreria]:
    """Las librerías globales que TIA conoce y las que están abiertas en esta sesión."""
    coleccion = sesion.tia.GlobalLibraries
    abiertas = {str(b.Name): b for b in coleccion}
    resultado = [InfoLibreria(str(i.Name), str(i.LibraryType), _ruta(i.Path), bool(i.IsOpen) or str(i.Name) in abiertas)
                 for i in coleccion.GetGlobalLibraryInfos()]
    conocidas = {r.nombre for r in resultado}
    resultado += [InfoLibreria(nombre, "User", _ruta(b.Path), True)
                  for nombre, b in abiertas.items() if nombre not in conocidas]
    return sorted(resultado, key=lambda r: (r.clase != "User", r.nombre.lower()))


def abrir(sesion: SesionTia, origen: str) -> str:
    """Abre en solo lectura una librería global: `origen` es la ruta de su archivo .al17 o su nombre en `globales`."""
    coleccion = sesion.tia.GlobalLibraries
    archivo = Path(origen).expanduser()
    if archivo.suffix.lower() == EXTENSION or archivo.is_file():
        return _abrir_archivo(sesion, archivo)
    if origen in {str(b.Name) for b in coleccion}:
        return f"La librería '{origen}' ya estaba abierta."
    info = next((i for i in coleccion.GetGlobalLibraryInfos() if str(i.Name) == origen), None)
    if info is None:
        nombres = [str(i.Name) for i in coleccion.GetGlobalLibraryInfos()]
        raise NoEncontrado("la librería global", origen, difflib.get_close_matches(origen, nombres, n=5) or nombres[:8])
    if str(info.LibraryType) == "User" and info.Path is not None:
        return _abrir_archivo(sesion, Path(_ruta(info.Path)))       # las del usuario, siempre en solo lectura
    try:
        libreria = coleccion.Open(info)
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no pudo abrir la librería '{origen}': {detalle_error(e)}") from e
    return f"Librería '{libreria.Name}' abierta ({info.LibraryType})."


def cerrar(sesion: SesionTia, nombre: str) -> str:
    libreria = implementacion(_global_abierta(sesion, nombre))
    if not hasattr(libreria, "Close"):
        return f"'{nombre}' es una librería de Siemens o de la empresa: TIA la mantiene abierta."
    libreria.Close()                                        # se abrió en solo lectura: no hay nada que guardar
    return f"Librería '{nombre}' cerrada."


def buscar_libreria(sesion: SesionTia, nombre: str):
    """La librería del proyecto (`proyecto`) o una global ya abierta, por nombre."""
    if nombre.strip().lower() == DEL_PROYECTO:
        return sesion.proyecto.ProjectLibrary
    return _global_abierta(sesion, nombre)


# --------------------------------------------------------------------------- contenido
def elementos(libreria) -> list[Elemento]:
    return [*_copias(libreria.MasterCopyFolder, ""), *_tipos(libreria.TypeFolder, "")]


def contenido(sesion: SesionTia, nombre: str, filtro: str | None = None) -> list[str]:
    todos = elementos(buscar_libreria(sesion, nombre))
    lineas = [e.linea() for e in todos if not filtro or filtro.lower() in e.linea().lower()]
    copias = sum(not e.es_tipo for e in todos)
    return [f"Librería '{nombre}': {copias} copias maestras y {len(todos) - copias} tipos"
            + (f"; {len(lineas)} con '{filtro}'" if filtro else ""), *lineas]


def buscar_elemento(libreria, nombre: str) -> Elemento:
    """Por ruta completa ('Carpeta/Nombre') o por nombre si es único en la librería."""
    todos = elementos(libreria)
    clave = nombre.strip().strip("/")
    hallados = [e for e in todos if e.ruta == clave] or [e for e in todos if e.nombre == clave]
    if len(hallados) == 1:
        return hallados[0]
    if hallados:
        raise EntradaInvalida(f"Hay {len(hallados)} elementos llamados '{clave}': indica la ruta completa, una de: "
                              f"{', '.join(e.ruta for e in hallados)}.")
    raise NoEncontrado("en la librería el elemento", nombre,
                       difflib.get_close_matches(clave, [e.nombre for e in todos], n=6))


# --------------------------------------------------------------------------- copiar al PLC
def copiar(sesion: SesionTia, plc, nombre_libreria: str, nombre_elemento: str, carpeta: str | None = None,
           version: str | None = None) -> str:
    """Copia al PLC una copia maestra, o crea una instancia de un tipo (su versión por defecto o `version`)."""
    elemento = buscar_elemento(buscar_libreria(sesion, nombre_libreria), nombre_elemento)
    try:
        if elemento.es_tipo:
            return _instanciar_tipo(sesion, plc, elemento, carpeta, version)
        return _copiar_maestra(plc, elemento, carpeta)
    except (EntradaInvalida, NoEncontrado):
        raise
    except Exception as e:
        raise OperacionTiaFallida(
            f"TIA no pudo copiar '{elemento.ruta}' al PLC: {detalle_error(e)}. Causas habituales: el elemento no es "
            f"para S7-1200 o para este firmware, o depende de otro que hay que copiar antes.") from e


def guardar(sesion: SesionTia, plc, nombre: str, carpeta: str | None = None) -> str:
    """Guarda un bloque, un UDT o una tabla de variables del PLC como copia maestra en la librería del proyecto."""
    objeto = (bloques.buscar_o_nada(plc, nombre)
              or next((t for t, _ in tipos.recorrer(plc) if str(t.Name) == nombre), None)
              or next((t for t, _ in tags.recorrer_tablas(plc) if str(t.Name) == nombre), None))
    if objeto is None:
        raise NoEncontrado("un bloque, UDT o tabla de variables llamado", nombre)
    destino = sesion.proyecto.ProjectLibrary.MasterCopyFolder
    for parte in [p for p in (carpeta or "").split("/") if p]:
        destino = destino.Folders.Find(parte) or destino.Folders.Create(parte)
    if destino.MasterCopies.Find(nombre) is not None:
        raise EntradaInvalida(f"La librería del proyecto ya tiene una copia maestra '{nombre}' en esa carpeta. "
                              f"Bórrala en TIA o guarda en otra carpeta.")
    try:
        copia = destino.MasterCopies.Create(implementacion(objeto))
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no pudo guardar '{nombre}' como copia maestra: {detalle_error(e)}") from e
    return f"Copia maestra '{copia.Name}' guardada en la librería del proyecto ({carpeta or 'raíz'})."


# --------------------------------------------------------------------------- internos
def _abrir_archivo(sesion: SesionTia, archivo: Path) -> str:
    if archivo.suffix.lower() != EXTENSION:
        raise EntradaInvalida(
            f"Se esperaba el archivo {EXTENSION} de la librería y llegó '{archivo.name}'. Una librería comprimida "
            f"(.zal17) o de otra versión de TIA se abre primero en TIA (Librerías globales → Abrir o Desarchivar): "
            f"este servidor no la convierte porque eso escribe en la carpeta de la librería.")
    if not archivo.is_file():
        raise EntradaInvalida(f"No existe {archivo}.")
    coleccion = sesion.tia.GlobalLibraries
    ya = next((b for b in coleccion if _ruta(b.Path).lower() == str(archivo).lower()), None)
    if ya is not None:
        return f"La librería '{ya.Name}' ya estaba abierta."
    from Siemens.Engineering import OpenMode  # noqa: PLC0415 - solo existe con Openness cargado

    try:
        libreria = coleccion.Open(sesion.sis.FileInfo(str(archivo)), OpenMode.ReadOnly)
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no pudo abrir {archivo.name}: {detalle_error(e)}") from e
    return f"Librería '{libreria.Name}' abierta en solo lectura ({archivo})."


def _global_abierta(sesion: SesionTia, nombre: str):
    abiertas = {str(b.Name): b for b in sesion.tia.GlobalLibraries}
    if nombre not in abiertas:
        raise NoEncontrado("abierta la librería global", nombre,
                           [*abiertas, f"'{DEL_PROYECTO}' (la del proyecto)"] if abiertas
                           else [f"'{DEL_PROYECTO}' (la del proyecto); las globales se abren con action='abrir'"])
    return abiertas[nombre]


def _copias(carpeta, ruta: str) -> Iterator[Elemento]:
    for copia in carpeta.MasterCopies:
        partes = [f"{d.ContentName}: {clase_de(d.ContentType)}" for d in copia.ContentDescriptions]
        yield Elemento(f"{ruta}{copia.Name}", False, "; ".join(partes) or "vacía", copia)
    for sub in carpeta.Folders:
        yield from _copias(sub, f"{ruta}{sub.Name}/")


def _tipos(carpeta, ruta: str) -> Iterator[Elemento]:
    for tipo in carpeta.Types:
        versiones = [f"{v.VersionNumber}{' (por defecto)' if v.IsDefault else ''}"
                     f"{' en edición' if str(v.State) == 'InWork' else ''}" for v in tipo.Versions]
        clase = str(implementacion(tipo).GetType().Name).replace("LibraryType", "")
        yield Elemento(f"{ruta}{tipo.Name}", True, f"{clase}; versiones: {', '.join(versiones) or 'ninguna'}", tipo)
    for sub in carpeta.Folders:
        yield from _tipos(sub, f"{ruta}{sub.Name}/")


def _copiar_maestra(plc, elemento: Elemento, carpeta: str | None) -> str:
    descripciones = list(elemento.objeto.ContentDescriptions)
    if len(descripciones) != 1:
        raise EntradaInvalida(
            f"La copia maestra '{elemento.ruta}' agrupa {len(descripciones)} objetos ({elemento.detalle}). Openness "
            f"solo copia las de un objeto: arrástrala en TIA desde la librería, o pide copias sueltas.")
    nombre, clase = str(descripciones[0].ContentName), clase_de(descripciones[0].ContentType)
    if clase in _BLOQUES:
        _exigir_libre(bloques.buscar_o_nada(plc, nombre), "el bloque", nombre)
        creado = bloques.grupo_por_ruta(plc, carpeta, crear=True).Blocks.CreateFrom(elemento.objeto)
        return f"Bloque '{creado.Name}' copiado de la librería a {carpeta or 'la raíz de bloques'}. Falta compilar."
    if clase in _CARPETAS_DE_BLOQUES:
        destino = bloques.grupo_por_ruta(plc, carpeta, crear=True)
        _exigir_libre(destino.Groups.Find(nombre), "la carpeta de bloques", nombre)
        creado = destino.Groups.CreateFrom(elemento.objeto)
        return f"Carpeta de bloques '{creado.Name}' copiada de la librería con todo su contenido. Falta compilar."
    if clase in _TIPOS:
        _exigir_libre(next((t for t, _ in tipos.recorrer(plc) if str(t.Name) == nombre), None), "el UDT", nombre)
        creado = plc.TypeGroup.Types.CreateFrom(elemento.objeto)
        return f"UDT '{creado.Name}' copiado de la librería."
    if clase in _TABLAS:
        _exigir_libre(next((t for t, _ in tags.recorrer_tablas(plc) if str(t.Name) == nombre), None),
                      "la tabla de variables", nombre)
        creado = plc.TagTableGroup.TagTables.CreateFrom(elemento.objeto)
        return f"Tabla de variables '{creado.Name}' copiada de la librería."
    if clase in _OBJETOS_TECNOLOGICOS:
        creado = implementacion(plc.TechnologicalObjectGroup).TechnologicalObjects.CreateFrom(elemento.objeto)
        return f"Objeto tecnológico '{creado.Name}' copiado de la librería."
    raise EntradaInvalida(f"'{elemento.ruta}' contiene un {clase}: no es un objeto del programa del PLC (bloque, "
                          f"carpeta de bloques, UDT, tabla de variables u objeto tecnológico).")


def _instanciar_tipo(sesion: SesionTia, plc, elemento: Elemento, carpeta: str | None, version: str | None) -> str:
    tipo = elemento.objeto
    disponibles = list(tipo.Versions)
    if version:
        elegida = tipo.Versions.Find(sesion.sis.Version(version.lstrip("Vv")))
        if elegida is None:
            raise NoEncontrado(f"la versión de '{elemento.nombre}'", version,
                               [str(v.VersionNumber) for v in disponibles])
    else:
        elegida = next((v for v in disponibles if v.IsDefault), None) or (disponibles[-1] if disponibles else None)
        if elegida is None:
            raise EntradaInvalida(f"El tipo '{elemento.ruta}' no tiene ninguna versión publicada.")
    clase = str(implementacion(tipo).GetType().Name)
    if clase == "CodeBlockLibraryType":
        _exigir_libre(bloques.buscar_o_nada(plc, elemento.nombre), "el bloque", elemento.nombre)
        creado = bloques.grupo_por_ruta(plc, carpeta, crear=True).Blocks.CreateFrom(implementacion(elegida))
    elif clase == "PlcTypeLibraryType":
        _exigir_libre(next((t for t, _ in tipos.recorrer(plc) if str(t.Name) == elemento.nombre), None), "el UDT",
                      elemento.nombre)
        creado = plc.TypeGroup.Types.CreateFrom(implementacion(elegida))
    else:
        raise EntradaInvalida(f"'{elemento.ruta}' es un tipo de {clase.replace('LibraryType', '')}: no es del PLC.")
    return (f"'{creado.Name}' creado en el PLC como instancia del tipo de librería '{elemento.ruta}' "
            f"V{elegida.VersionNumber}. TIA añade el tipo (y los que necesita) a la librería del proyecto: el "
            f"bloque queda protegido contra cambios, como en TIA. Falta compilar.")


def _exigir_libre(existente, que: str, nombre: str) -> None:
    if existente is not None:
        raise EntradaInvalida(f"El PLC ya tiene {que} '{nombre}'. Si es el mismo de la librería, no hace falta "
                              f"copiarlo; si es otro, renómbralo o bórralo antes.")


def clase_de(tipo_net) -> str:
    """Nombre de la clase de Openness; de un dispositivo TIA da la interna (`DeviceImpl`): se le quita el sufijo."""
    return str(getattr(tipo_net, "Name", tipo_net) or "?").removesuffix("Impl")


def _ruta(info_archivo) -> str:
    return str(info_archivo.FullName) if info_archivo is not None else ""

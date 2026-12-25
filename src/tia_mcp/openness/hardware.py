"""Dispositivos del proyecto y acceso al software de cada PLC."""
from __future__ import annotations

import difflib
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..errores import EntradaInvalida, NoEncontrado, OperacionTiaFallida
from .cargador import implementacion
from .sesion import SesionTia

_PREFIJOS = ("OrderNumber:", "GSD:", "System:")


@dataclass
class Modulo:
    nombre: str
    referencia: str         # '6ES7 223-1PL32-0XB0/V2.0' o, en un equipo GSDML, 'DAP/DAP 1', 'M/201', 'SM/…'
    posicion: int | None
    ip: str | None = None
    contenedor: str = ""    # dónde está enchufado (bastidor, CPU o módulo)


@dataclass
class Dispositivo:
    nombre: str
    tipo: str
    plc: str | None = None
    modulos: list[Modulo] = field(default_factory=list)
    gsdml: str = ""         # archivo GSDML del que sale el equipo ('' si es de catálogo)


def dispositivos(sesion: SesionTia) -> list[Dispositivo]:
    return [_describir(sesion, d) for d in todos_los_dispositivos(sesion.proyecto)]


def agregar_plc(sesion: SesionTia, nombre: str, referencia: str) -> str:
    """referencia: '6ES7 214-1BG40-0XB0/V4.5' (referencia de catálogo/versión de firmware)."""
    if "/" not in referencia:
        raise EntradaInvalida("La referencia debe incluir el firmware, p. ej. '6ES7 214-1BG40-0XB0/V4.5'.")
    if any(p.Name == nombre for _, p in plcs(sesion)):
        raise EntradaInvalida(f"Ya existe un PLC llamado '{nombre}'.")
    sesion.proyecto.Devices.CreateWithItem(f"OrderNumber:{referencia}", nombre, nombre)
    return f"CPU {referencia} agregada como '{nombre}'."


def versiones(sesion: SesionTia, referencia: str) -> list[str]:
    """Identificadores de catálogo de una referencia, uno por versión ('OrderNumber:6ES7 …/V4.5').

    La referencia va completa, como en la placa, y sin versión: TIA no busca por fragmentos. También admite
    'GSD:<ARCHIVO>/DAP' y 'GSD:<ARCHIVO>/M' (cabeceras y módulos de un GSDML instalado).
    """
    try:
        return [str(tipo) for tipo in _catalogo(sesion.proyecto).FindModuleTypes(identificador_completo(referencia))]
    except Exception as e:
        raise NoEncontrado(
            "en el catálogo de TIA la referencia", referencia.strip()) from e


def lugares(sesion: SesionTia, nombre_dispositivo: str, identificador: str | None = None) -> dict[str, list[int]]:
    """Posiciones libres por contenedor (bastidor, CPU, módulo con subranuras).

    Con `identificador`, solo las posiciones donde TIA acepta enchufar ese módulo.
    """
    dispositivo = buscar_dispositivo(sesion, nombre_dispositivo)
    tipo = identificador_completo(identificador) if identificador else None
    libres: dict[str, list[int]] = {}
    for contenedor in items_recursivos(dispositivo.DeviceItems):
        posiciones = sorted(int(lugar.PositionNumber) for lugar in contenedor.GetPlugLocations())
        if tipo:
            posiciones = [p for p in posiciones if contenedor.CanPlugNew(tipo, "Nuevo", p)]
        if posiciones:
            libres[str(contenedor.Name)] = posiciones
    return libres


def borrar_dispositivo(sesion: SesionTia, nombre: str) -> str:
    """Quita del proyecto un equipo de la red. Nunca un PLC ni un panel: con ellos se iría su programa."""
    dispositivo = buscar_dispositivo(sesion, nombre)
    if _tiene_software(sesion, dispositivo):
        raise EntradaInvalida(f"'{nombre}' contiene programa o pantallas: no se borra desde aquí. "
                              f"Si de verdad sobra, bórralo en TIA (árbol del proyecto, clic derecho, Borrar).")
    try:
        dispositivo.Delete()
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no pudo borrar '{nombre}': {e}") from e
    return f"Dispositivo '{nombre}' borrado del proyecto."


def plcs(sesion: SesionTia) -> list[tuple[object, object]]:
    """[(dispositivo, PlcSoftware)] de todo el proyecto."""
    resultado = []
    for dispositivo in todos_los_dispositivos(sesion.proyecto):
        software = _software_plc(sesion, dispositivo)
        if software is not None:
            resultado.append((dispositivo, software))
    return resultado


def plc(sesion: SesionTia, nombre: str | None = None):
    """PlcSoftware por nombre del PLC o del dispositivo; si hay uno solo, el nombre es opcional."""
    encontrados = plcs(sesion)
    if not encontrados:
        raise NoEncontrado("ningún PLC en el proyecto", "", None)
    if nombre is None:
        if len(encontrados) > 1:
            nombres = [str(s.Name) for _, s in encontrados]
            raise EntradaInvalida(f"Hay varios PLC; indica `plc` (uno de: {', '.join(nombres)}).")
        return encontrados[0][1]
    for dispositivo, software in encontrados:
        if nombre in (str(software.Name), str(dispositivo.Name)):
            return software
    nombres = [str(s.Name) for _, s in encontrados]
    raise NoEncontrado("el PLC", nombre, difflib.get_close_matches(nombre, nombres))


def dispositivo_del_plc(sesion: SesionTia, nombre: str | None = None):
    """El dispositivo (estación) de un PLC; si hay uno solo, el nombre es opcional."""
    software = plc(sesion, nombre)
    return next(d for d, s in plcs(sesion) if s.Name == software.Name)


def buscar_dispositivo(sesion: SesionTia, nombre: str):
    todos = list(todos_los_dispositivos(sesion.proyecto))
    for dispositivo in todos:
        if str(dispositivo.Name) == nombre:
            return dispositivo
    nombres = [str(d.Name) for d in todos]
    raise NoEncontrado("el dispositivo", nombre, difflib.get_close_matches(nombre, nombres))


def buscar_item(dispositivo, nombre: str):
    """Un módulo o subelemento del dispositivo por su nombre."""
    nombres = []
    for item in items_recursivos(dispositivo.DeviceItems):
        if str(item.Name) == nombre:
            return item
        nombres.append(str(item.Name))
    raise NoEncontrado(f"el módulo de {dispositivo.Name}", nombre, difflib.get_close_matches(nombre, nombres))


def identificador_completo(texto: str) -> str:
    """Una referencia de catálogo sin prefijo pasa a 'OrderNumber:…'; lo demás se deja igual."""
    texto = texto.strip()
    return texto if texto.startswith(_PREFIJOS) else f"OrderNumber:{texto}"


# --------------------------------------------------------------------------- internos
def todos_los_dispositivos(proyecto) -> Iterator:
    vistos: set[str] = set()
    fuentes = (proyecto.Devices, _dispositivos_en_grupos(proyecto.DeviceGroups),
               proyecto.UngroupedDevicesGroup.Devices)
    for fuente in fuentes:
        for dispositivo in fuente:
            if str(dispositivo.Name) not in vistos:  # un dispositivo puede aparecer en dos colecciones
                vistos.add(str(dispositivo.Name))
                yield dispositivo


def _dispositivos_en_grupos(grupos) -> Iterator:
    for grupo in grupos:
        yield from grupo.Devices
        yield from _dispositivos_en_grupos(grupo.Groups)


def items_recursivos(items) -> Iterator:
    for item in items:
        yield item
        yield from items_recursivos(item.DeviceItems)


def _catalogo(proyecto):
    for utilidad in proyecto.HwUtilities:
        if str(utilidad.GetType().Name) == "ModuleInformationProvider":
            return implementacion(utilidad)
    raise OperacionTiaFallida("Esta instalación de TIA no ofrece la búsqueda en el catálogo de hardware.")


def _tiene_software(sesion: SesionTia, dispositivo) -> bool:
    for item in items_recursivos(dispositivo.DeviceItems):
        contenedor = item.GetService[sesion.eng.SoftwareContainer]()
        if contenedor is not None and contenedor.Software is not None:
            return True
    return False


def _software_plc(sesion: SesionTia, dispositivo):
    for item in items_recursivos(dispositivo.DeviceItems):
        contenedor = item.GetService[sesion.eng.SoftwareContainer]()
        if contenedor is not None:
            software = implementacion(contenedor.Software)
            if isinstance(software, sesion.eng.PlcSoftware):
                return software
    return None


def _describir(sesion: SesionTia, dispositivo) -> Dispositivo:
    software = _software_plc(sesion, dispositivo)
    descripcion = Dispositivo(nombre=str(dispositivo.Name), tipo=str(dispositivo.TypeIdentifier or ""),
                              plc=str(software.Name) if software is not None else None)
    for item in items_recursivos(dispositivo.DeviceItems):
        tipo = str(item.TypeIdentifier or "")
        if tipo.startswith("OrderNumber:"):
            referencia = tipo.removeprefix("OrderNumber:")
        elif tipo.startswith("GSD:") and "/R/" not in tipo and not item.IsBuiltIn:
            descripcion.gsdml, _, referencia = tipo.removeprefix("GSD:").partition("/")
        else:
            continue                     # bastidores y subelementos integrados (interfaz, puertos, E/S de la CPU)
        descripcion.modulos.append(Modulo(nombre=str(item.Name), referencia=referencia, posicion=_posicion(item),
                                          ip=_ip(sesion, item), contenedor=_nombre_contenedor(item)))
    if descripcion.gsdml:
        descripcion.tipo = "equipo GSDML"
    return descripcion


def _nombre_contenedor(item) -> str:
    try:
        return str(item.Container.Name)
    except Exception:
        return ""


def _posicion(item) -> int | None:
    try:
        return int(item.PositionNumber)
    except Exception:
        return None


def _ip(sesion: SesionTia, item) -> str | None:
    for sub in items_recursivos(item.DeviceItems):
        interfaz = sub.GetService[sesion.eng.NetworkInterface]()
        if interfaz is None:
            continue
        for nodo in interfaz.Nodes:
            try:
                return str(nodo.GetAttribute("Address"))
            except Exception:
                continue
    return None

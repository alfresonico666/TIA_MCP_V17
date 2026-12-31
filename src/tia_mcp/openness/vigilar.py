"""Red de seguridad de la sesión, lado TIA: respaldo antes del primer cambio, cambios sin guardar y fecha de
cambio de bloques y UDT. Las reglas y las rutas están en `tia_mcp.vigilancia` (sin Openness, con pruebas).
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path

from .. import formato, vigilancia
from ..errores import ErrorTia, OperacionTiaFallida
from ..vigilancia import CambioAjeno
from . import bloques, hardware, tipos
from .proyecto import archivar, modificado
from .sesion import SesionTia, ruta_proyecto


# --------------------------------------------------------------------------- primer cambio
def antes_del_primer_cambio(sesion: SesionTia) -> str | None:
    """Se llama antes de cada cambio y solo actúa en el primero desde que se abrió el proyecto.

    Anota lo que había (para no escribir encima sin leerlo) y deja a salvo el estado anterior. Devuelve el
    aviso para el agente, o None si ya estaba hecho. Si no puede dejar el respaldo, lanza: no se cambia nada.
    """
    proyecto = sesion.proyecto
    ruta = ruta_proyecto(proyecto)
    estado = sesion.vigilancia.de(ruta)
    if estado.respaldo:
        return None
    if not estado.origen and sesion.pid_propio is None and modificado(proyecto):
        raise CambioAjeno(
            "El proyecto está abierto en el TIA del usuario y tiene cambios sin guardar que no hizo este servidor. "
            "No se cambió nada: pídele que los guarde en TIA (o guárdalos con tia_proyecto action='guardar' si él "
            "lo autoriza) y repite.")
    if estado.previos is None:
        estado.previos = frozenset(clave for clave, _ in _objetos(sesion))
    estado.respaldo = _respaldar(sesion, ruta, estado.origen)
    vigilancia.anotar(ruta, f"=== Primer cambio desde que se abrió el proyecto. Estado anterior: {estado.respaldo}")
    return f"Primer cambio desde que se abrió el proyecto. Estado anterior: {estado.respaldo}"


def _respaldar(sesion: SesionTia, ruta: Path, origen: str) -> str:
    if origen:
        return origen
    if not sesion.config.respaldo_automatico:
        return "sin respaldo (TIA_MCP_RESPALDO_AUTOMATICO=0)"
    carpeta = vigilancia.carpeta_respaldos(ruta)
    nombre = vigilancia.nombre_respaldo(ruta, datetime.now())
    try:
        archivar(sesion, str(carpeta), nombre)
    except ErrorTia as e:
        raise OperacionTiaFallida(
            f"No se pudo archivar el proyecto antes del primer cambio, así que no se cambió nada ({e}). Guarda el "
            f"proyecto (tia_proyecto action='guardar') y repite; si sigue fallando, díselo al usuario antes de "
            f"seguir sin respaldo.") from e
    for viejo in vigilancia.sobrantes(ruta):
        viejo.unlink(missing_ok=True)
    return str(carpeta / f"{nombre}{vigilancia.EXTENSION_RESPALDO}")


# --------------------------------------------------------------------------- bloques y UDT: leídos y sobrescritos
def visto(sesion: SesionTia, plc, objeto) -> None:
    """El agente acaba de leer (o de escribir) este bloque o UDT."""
    sesion.vigilancia.visto(ruta_proyecto(sesion.proyecto), _clave(plc, objeto), _sello(objeto))


def vistos(sesion: SesionTia, plc, nombres: Iterable[str]) -> None:
    for objeto in _con_nombre(plc, nombres):
        visto(sesion, plc, objeto)


@contextlib.contextmanager
def cambio_propio(sesion: SesionTia) -> Iterator[None]:
    """Compilar cambia la fecha de los bloques (también la de los que dependen de uno recién importado). Lo que
    antes estaba como se leyó sigue contando como leído después; lo que ya había cambiado otro, no."""
    estado = sesion.vigilancia.de(ruta_proyecto(sesion.proyecto))
    intactos = {clave for clave, objeto in _objetos(sesion) if estado.sellos.get(clave) == _sello(objeto)
                and clave in estado.sellos} if estado.sellos else set()
    try:
        yield
    finally:
        with contextlib.suppress(Exception):        # si TIA cayó, que se vea el error de lo que se hacía
            for clave, objeto in _objetos(sesion) if intactos else ():
                if clave in intactos:
                    estado.sellos[clave] = _sello(objeto)


def compilar_si_hace_falta(sesion: SesionTia, bloque) -> None:
    """`bloques.asegurar_consistente` sin que su compilación parezca después un cambio ajeno."""
    if not bool(bloque.IsConsistent):
        with cambio_propio(sesion):
            bloques.asegurar_consistente(sesion, bloque)


def exigir_sobrescribibles(sesion: SesionTia, plc, nombres: Iterable[str]) -> None:
    """Antes de importar encima de `nombres`: los que ya existían tienen que haberse leído y no haber cambiado."""
    ruta = ruta_proyecto(sesion.proyecto)
    if sesion.vigilancia.de(ruta).previos is None:
        return
    for objeto in _con_nombre(plc, nombres):
        sesion.vigilancia.exigir_sobrescribible(ruta, _clave(plc, objeto), _sello(objeto))


# --------------------------------------------------------------------------- objetos de un panel HMI
_LEER_HMI = ("Léelo antes (tia_hmi action='leer' o 'especificacion') y trabaja sobre lo que hay. Solo si el usuario "
             "pidió reemplazarlo sin más: repite con sobrescribir=true.")


def visto_hmi(sesion: SesionTia, hmi, tipo: str, objeto) -> None:
    """El agente acaba de leer (o de escribir) esta pantalla, plantilla, tabla de variables o lista del panel."""
    sesion.vigilancia.visto(ruta_proyecto(sesion.proyecto), _clave_hmi(hmi, tipo, objeto), _sello(objeto))


def exigir_hmi_leido(sesion: SesionTia, hmi, tipo: str, objeto) -> None:
    """Antes de importar encima de un objeto del panel que ya existe: tiene que haberse leído en esta sesión."""
    sesion.vigilancia.exigir_leido(ruta_proyecto(sesion.proyecto), _clave_hmi(hmi, tipo, objeto), _sello(objeto),
                                   _LEER_HMI)


def _clave_hmi(hmi, tipo: str, objeto) -> str:
    return f"{hmi.Name}/{tipo} {objeto.Name}"


# --------------------------------------------------------------------------- informes
def resumen(sesion: SesionTia) -> str:
    """Una línea para `tia_sesion estado`: dónde está el respaldo y la bitácora del proyecto activo."""
    ruta = ruta_proyecto(sesion.proyecto)
    respaldo = sesion.vigilancia.de(ruta).respaldo or "se hará antes del primer cambio"
    return f"Estado anterior del proyecto: {respaldo} | bitácora: {vigilancia.archivo_bitacora(ruta)}"


def bitacora(sesion: SesionTia, limite: int) -> str:
    """Las últimas `limite` líneas de la bitácora del proyecto activo y dónde están sus respaldos."""
    ruta = ruta_proyecto(sesion.proyecto)
    todas, guardados = vigilancia.bitacora(ruta, 0), vigilancia.respaldos(ruta)
    ultimas = todas[-limite:] if limite > 0 else todas
    return formato.secciones(
        f"Bitácora de {ruta.stem}: últimas {len(ultimas)} de {len(todas)} líneas "
        f"({vigilancia.archivo_bitacora(ruta)})\n"
        + ("\n".join(f"  {linea}" for linea in ultimas) or "  (todavía no hay cambios anotados)"),
        f"Respaldos automáticos: {len(guardados)} en {vigilancia.carpeta_respaldos(ruta)}"
        + (f" (el último: {guardados[-1].name})" if guardados else "")
        + f". Se conservan los {vigilancia.RESPALDOS_QUE_SE_CONSERVAN} más recientes.")


# --------------------------------------------------------------------------- internos
def _objetos(sesion: SesionTia) -> Iterator[tuple[str, object]]:
    for _, plc in hardware.plcs(sesion):
        for objeto in _bloques_y_tipos(plc):
            yield _clave(plc, objeto), objeto


def _bloques_y_tipos(plc) -> Iterator[object]:
    for objeto, _ in bloques.recorrer(plc):
        yield objeto
    for objeto, _ in tipos.recorrer(plc):
        yield objeto


def _con_nombre(plc, nombres: Iterable[str]) -> list[object]:
    buscados = set(nombres)
    return [objeto for objeto in _bloques_y_tipos(plc) if str(objeto.Name) in buscados] if buscados else []


def _clave(plc, objeto) -> str:
    return f"{plc.Name}/{objeto.Name}"


def _sello(objeto) -> str | None:
    """Fecha del último cambio que guarda TIA; None si el objeto no la da (entonces solo cuenta haberlo leído)."""
    try:
        return str(objeto.GetAttribute("ModifiedDate"))
    except Exception:
        return None

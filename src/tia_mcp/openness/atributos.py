"""Atributos de hardware por Openness: leerlos todos y cambiar solo los comprobados en TIA V17.

Dos precauciones aprendidas con TIA real:
- pythonnet entrega un entero de Python a `SetAttribute(nombre, object)` como un objeto `PyInt`, y TIA Portal se
  cierra al recibirlo. Por eso todo valor se convierte antes al tipo .NET exacto del atributo (`poner`).
- solo se escriben los atributos de `COMPROBADOS`: cada uno se cambió y se volvió a leer en el banco de hardware.
  Los demás se leen, y se cambian a mano en TIA.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..errores import EntradaInvalida, ErrorTia, OperacionTiaFallida
from .hardware import buscar_dispositivo, buscar_item, items_recursivos
from .proyecto import detalle_error
from .sesion import SesionTia

# objeto → atributos cuya escritura está comprobada. '' es el propio dispositivo o módulo.
COMPROBADOS: dict[str, tuple[str, ...]] = {
    "": ("Name", "Comment"),
    "nodo": ("Address", "SubnetMask", "PnDeviceNameAutoGeneration", "PnDeviceName", "UseRouter", "RouterAddress"),
    "conector_io": ("PnDeviceNumber", "PnUpdateTimeAutoCalculation", "PnUpdateTime", "PnWatchdogFactor"),
}
_VERDADERO = frozenset({"true", "1", "si", "sí", "verdadero", "on"})
_FALSO = frozenset({"false", "0", "no", "falso", "off"})


@dataclass(frozen=True)
class Atributo:
    objeto: str            # '' (el elemento), 'nodo' (dirección IP y nombre), 'conector_io' (enlace con el PLC)
    nombre: str
    valor: str
    lo_permite_tia: bool   # TIA lo marca como de escritura en este estado
    comprobado: bool       # este servidor lo sabe cambiar

    @property
    def clave(self) -> str:
        return f"{self.objeto}.{self.nombre}" if self.objeto else self.nombre


def leer(sesion: SesionTia, nombre_dispositivo: str, modulo: str | None = None) -> list[Atributo]:
    """Atributos simples (texto, número, sí/no, opción) del dispositivo o de uno de sus módulos, con su red."""
    resultado = []
    for nombre_objeto, objeto in _objetos(sesion, nombre_dispositivo, modulo).items():
        for info in objeto.GetAttributeInfos():
            nombre = str(info.Name)
            valor = _leer(objeto, nombre)
            if valor is not None:
                resultado.append(Atributo(nombre_objeto, nombre, valor, "Write" in str(info.AccessMode),
                                          nombre in COMPROBADOS.get(nombre_objeto, ())))
    return resultado


def cambiar(sesion: SesionTia, nombre_dispositivo: str, modulo: str | None, atributo: str, valor: object) -> str:
    """Cambia un atributo comprobado y devuelve 'anterior -> nuevo'. `atributo`: 'Name', 'nodo.UseRouter'..."""
    nombre_objeto, _, nombre = atributo.strip().rpartition(".")
    if nombre not in COMPROBADOS.get(nombre_objeto, ()):
        raise EntradaInvalida(
            f"'{atributo}' no está entre los atributos comprobados con este servidor: cámbialo en TIA (Propiedades "
            f"del equipo). Comprobados: {', '.join(_claves_comprobadas())}.")
    objetos = _objetos(sesion, nombre_dispositivo, modulo)
    if nombre_objeto not in objetos:
        raise EntradaInvalida(f"'{modulo or nombre_dispositivo}' no tiene '{nombre_objeto}'. Usa action='atributos' "
                              f"para ver lo que tiene (un equipo sin asignar a un PLC no tiene conector_io).")
    objeto = objetos[nombre_objeto]
    anterior = _leer(objeto, nombre)
    poner(sesion, objeto, nombre, valor)
    nota = (_renombrar_cabeza(sesion, objeto, anterior, valor)
            if nombre == "Name" and not nombre_objeto and not modulo else "")
    return f"{modulo or nombre_dispositivo} {atributo}: {anterior} -> {_leer(objeto, nombre)}{nota}"


def poner(sesion: SesionTia, objeto, nombre: str, valor: object) -> None:
    """`SetAttribute` con el valor convertido al tipo .NET del atributo."""
    info = next((i for i in objeto.GetAttributeInfos() if str(i.Name) == nombre), None)
    if info is None:
        raise EntradaInvalida(f"El atributo '{nombre}' no existe en este objeto.")
    if "Write" not in str(info.AccessMode):
        raise EntradaInvalida(f"TIA no deja cambiar '{nombre}' en este estado (p. ej. un valor automático: "
                              f"desactiva primero su cálculo o generación automática).")
    try:
        objeto.SetAttribute(nombre, valor_net(sesion, tipo_net(sesion, objeto, nombre), valor))
    except ErrorTia:
        raise
    except Exception as e:
        raise OperacionTiaFallida(f"TIA rechazó {nombre} = {valor}: {detalle_error(e)}") from e


def booleano(valor: object) -> bool:
    if isinstance(valor, bool):
        return valor
    texto = str(valor).strip().lower()
    if texto in _VERDADERO:
        return True
    if texto in _FALSO:
        return False
    raise EntradaInvalida(f"Se esperaba sí o no (true/false) y llegó '{valor}'.")


def entero(valor: object) -> int:
    if isinstance(valor, bool):
        raise EntradaInvalida(f"Se esperaba un número entero y llegó '{valor}'.")
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    try:
        return int(str(valor).strip())
    except ValueError as e:
        raise EntradaInvalida(f"Se esperaba un número entero y llegó '{valor}'.") from e


def real(valor: object) -> float:
    if isinstance(valor, bool):
        raise EntradaInvalida(f"Se esperaba un número y llegó '{valor}'.")
    try:
        return float(str(valor).strip().replace(",", "."))
    except ValueError as e:
        raise EntradaInvalida(f"Se esperaba un número y llegó '{valor}'.") from e


def tipo_net(sesion: SesionTia, objeto, nombre: str) -> str | None:
    """Nombre del tipo .NET del valor actual, leído sin pasar el valor por Python."""
    sis = sesion.sis
    valores = sis.Enumerable.ToArray[sis.Object](objeto.GetAttributes(sis.Array[sis.String]([nombre])))
    try:
        return str(sis.Type.GetTypeArray(valores)[0].FullName)
    except Exception:
        return None                      # valor vacío (null): no hay tipo que leer


def valor_net(sesion: SesionTia, tipo: str | None, valor: object):
    """`valor` convertido al tipo .NET `tipo`. Un entero de Python sin convertir cierra TIA Portal."""
    if tipo == "System.Boolean":
        return booleano(valor)
    if tipo in sesion.sis.enteros:
        return sesion.sis.enteros[tipo](entero(valor))
    if tipo in sesion.sis.reales:
        return sesion.sis.reales[tipo](real(valor))
    if tipo in ("System.String", None):
        return str(valor)
    raise EntradaInvalida(f"Este servidor no escribe valores de tipo {tipo}: cámbialo en TIA.")


# --------------------------------------------------------------------------- internos
def _renombrar_cabeza(sesion: SesionTia, dispositivo, anterior: str | None, nuevo: object) -> str:
    """Un equipo es una estación con su cabeza (CPU, cabecera) del mismo nombre: se renombran las dos.

    El nombre PROFINET automático sale del de la cabeza; si no se renombra, el equipo conserva el nombre viejo.
    Devuelve una nota para el informe ('' si no había cabeza con ese nombre).
    """
    for item in items_recursivos(dispositivo.DeviceItems):
        if str(item.Name) == anterior and not item.IsBuiltIn:
            try:
                poner(sesion, item, "Name", nuevo)
            except ErrorTia as e:
                return f" (su cabecera conserva el nombre '{anterior}': {e})"
            return " (también su cabecera)"
    return ""


def _objetos(sesion: SesionTia, nombre_dispositivo: str, modulo: str | None) -> dict[str, object]:
    dispositivo = buscar_dispositivo(sesion, nombre_dispositivo)
    base = buscar_item(dispositivo, modulo) if modulo else dispositivo
    objetos: dict[str, object] = {"": base}
    for item in ([base] if modulo else items_recursivos(dispositivo.DeviceItems)):
        interfaz = item.GetService[sesion.eng.NetworkInterface]()
        if interfaz is None or len(list(interfaz.Nodes)) == 0:
            continue
        objetos["nodo"] = interfaz.Nodes[0]
        conector = next((c for c in interfaz.IoConnectors if c.ConnectedToIoSystem is not None), None)
        if conector is not None:
            objetos["conector_io"] = conector
        break
    return objetos


def _leer(objeto, nombre: str) -> str | None:
    """Valor como texto; None si no se puede leer o no es un valor simple (colecciones, objetos)."""
    try:
        valor = objeto.GetAttribute(nombre)
    except Exception:
        return None
    if valor is None:
        return None
    texto = str(valor)
    return None if texto.startswith(("Siemens.Engineering.", "System.")) else texto


def _claves_comprobadas() -> list[str]:
    return [f"{objeto}.{nombre}" if objeto else nombre for objeto, nombres in COMPROBADOS.items() for nombre in nombres]

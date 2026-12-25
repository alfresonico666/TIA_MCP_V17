"""Protección del CPU en el proyecto: datos confidenciales y nivel de acceso (S7-1200 desde firmware V4.5).

Un CPU V4.5 recién creado queda sin decidir: la compilación de hardware falla hasta que se elige protección.
Este servidor solo sabe dejarlo SIN contraseñas, y solo cuando se le pide: es una decisión del usuario.
Las contraseñas nunca pasan por aquí: quien las quiera las pone en TIA.
"""
from __future__ import annotations

from ..errores import EntradaInvalida, OperacionTiaFallida
from .hardware import dispositivo_del_plc, items_recursivos
from .sesion import SesionTia

_NIVELES = {
    "FullAccess": "acceso total sin contraseña",
    "ReadAccess": "leer sin contraseña; escribir exige contraseña",
    "HMIAccess": "solo los paneles entran sin contraseña",
    "NoAccess": "todo exige contraseña",
    "FullAccessIncludingFailsafe": "acceso total sin contraseña, incluida la parte de seguridad",
}
_DATOS = {"WithPassword": "protegidos con contraseña",
          "WithoutPassword": "protección pedida pero sin contraseña puesta: así no compila el hardware",
          "None": "sin protección"}
_EN_TIA = "Propiedades del CPU › Protección y seguridad"


def estado(sesion: SesionTia, nombre_plc: str | None = None) -> list[str]:
    cpu, secreto, acceso = _servicios(sesion, nombre_plc)
    lineas = [f"CPU {cpu.Name}:"]
    if secreto is None and acceso is None:
        return [*lineas, "  Este CPU no tiene ajustes de protección que este servidor pueda leer."]
    if secreto is not None:
        lineas.append(f"  Datos confidenciales del PLC: {_texto(_DATOS, secreto.MasterSecretConfiguration)}")
    if acceso is not None:
        lineas.append(f"  Nivel de acceso: {_texto(_NIVELES, acceso.PlcProtectionAccessLevel)}")
    lineas.append(f"  Si la compilación de hardware pide una contraseña, falta decidir la protección: sin contraseñas "
                  f"(valor='sin_proteccion') o con contraseñas, que pone el usuario en TIA ({_EN_TIA}).")
    return lineas


def sin_proteccion(sesion: SesionTia, nombre_plc: str | None = None) -> list[str]:
    """Deja el CPU sin contraseña de datos confidenciales y con acceso total. Solo por decisión del usuario."""
    cpu, secreto, acceso = _servicios(sesion, nombre_plc)
    if secreto is None and acceso is None:
        raise EntradaInvalida(f"El CPU {cpu.Name} no tiene ajustes de protección que cambiar.")
    cambios = [f"CPU {cpu.Name}: protección quitada en el proyecto (no toca ningún PLC real)."]
    try:
        if secreto is not None:
            antes = _texto(_DATOS, secreto.MasterSecretConfiguration)
            secreto.Unprotect()
            cambios.append(f"  Datos confidenciales: {antes} -> {_texto(_DATOS, secreto.MasterSecretConfiguration)}")
        if acceso is not None:
            antes = _texto(_NIVELES, acceso.PlcProtectionAccessLevel)
            acceso.PlcProtectionAccessLevel = sesion.eng.PlcProtectionAccessLevel.FullAccess
            cambios.append(f"  Nivel de acceso: {antes} -> {_texto(_NIVELES, acceso.PlcProtectionAccessLevel)}")
    except Exception as e:
        raise OperacionTiaFallida(
            f"TIA no dejó quitar la protección ({str(e).splitlines()[0]}). Si el CPU ya tiene contraseña, solo "
            f"se cambia en TIA: {_EN_TIA}.") from e
    cambios.append("  Cualquiera con acceso a la red podrá leer y cargar este PLC: si la planta pide contraseña, "
                   f"el usuario la pone en TIA ({_EN_TIA}).")
    return cambios


def _servicios(sesion: SesionTia, nombre_plc: str | None):
    dispositivo = dispositivo_del_plc(sesion, nombre_plc)
    cpu = next(i for i in items_recursivos(dispositivo.DeviceItems) if str(i.Classification) == "CPU")
    return (cpu, cpu.GetService[sesion.eng.PlcMasterSecretConfigurator](),
            cpu.GetService[sesion.eng.PlcAccessLevelProvider]())


def _texto(nombres: dict[str, str], valor) -> str:
    return f"{nombres.get(str(valor), '?')} ({valor})"

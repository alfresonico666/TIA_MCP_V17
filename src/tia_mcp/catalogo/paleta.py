"""Qué instrucciones existen para S7-1200 en ESTA instalación de TIA Portal, con lenguajes y versiones.

Se lee de los archivos de paleta que TIA instala (`lib\\Spec\\<id>\\<id>_content.xml`): la misma lista que
muestra la Task Card "Instrucciones". No se copia nada de Siemens al repositorio: se consulta en la PC.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

_NS = "{http://www.siemens.com/automation/2010/IECPL}"
_FAMILIA_PLC = "S71200"
_IDENTIFICADOR = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_Acumulado = dict[tuple[str, str], dict[str, Any]]
PALETAS = {"Basic Instructions": "basicas", "Extended Instructions": "extendidas", "Technology": "tecnologia",
           "Communication": "comunicacion", "Optional Instructions": "opcionales"}
_GRUPOS = {
    "HeadingBinaryLogic": "Operaciones lógicas con bits", "HeadingTimer": "Temporizadores",
    "HeadingCounter": "Contadores", "HeadingCompare": "Comparación", "HeadingMath": "Funciones matemáticas",
    "HeadingMove": "Transferencia", "HeadingConverter": "Conversión", "HeadingProgramflow": "Control del programa",
    "HeadingLogic": "Operaciones lógicas con palabras", "HeadingShift/Rotate": "Desplazamiento y rotación",
    "HeadingGeneral": "General", "Header_Variant": "Variant", "Header_ArrayStar": "Array[*]", "Header_Legacy": "Legacy",
    "Header_DateAndTimeOfDay": "Fecha y hora", "Header_StringAndCharacter": "Cadenas y caracteres",
    "Header_Runtime": "Información de runtime", "Header_DistributedIO": "Periferia descentralizada",
    "Header_DistributedIO_Others": "Otros", "Header_Pulse": "Impulsos (PWM / PTO)", "Header_Diagnostics": "Diagnóstico",
    "Header_DataBlockControl": "Funciones de bloques de datos", "Header_Interrupts": "Alarmas",
    "Header_FileHandling": "Archivos y recetas", "Header_Addressing": "Direccionamiento", "Header_Alarming": "Avisos",
    "Header_SafetyExtensions": "Seguridad", "Header_BasicMotionControl": "Motion Control", "Header_PidCntrl": "PID",
    "Header_CompactPID": "Compact PID", "Header_AuxFct": "Funciones auxiliares", "HeadingHSPCounter": "Contaje rápido",
    "Header_Alarming_Others": "Otros", "FolderId_Sinamics": "SINAMICS", "Header_S7Communication": "Comunicación S7",
    "Header_OpenUserCommunication": "Open User Communication", "Header_Others": "Otros",
    "Header_OtherCommunication": "Otras comunicaciones", "Header_MODBUSTCP": "MODBUS TCP",
    "Header_CommunicationProcessor": "Procesador de comunicaciones", "Header_MODBUS_RTU": "MODBUS RTU",
    "Header_MODBUS": "MODBUS (antiguo)", "Header_USS": "USS (antiguo)", "Header_USS_Communication": "USS",
    "Header_PointToPoint": "Punto a punto (antiguo)", "Header_PtP_Communication": "Punto a punto",
    "Header_GPRSComm": "GPRS", "Header_WebServer": "Servidor web", "Header_OPCUA": "OPC UA",
    "Header_OPCUA_Server": "Servidor OPC UA", "Header_TeleService": "TeleService", "SimaticIdentResId": "SIMATIC Ident",
    "Header_ClockFunctions": "Reloj", "Header_RecipeDataLogging": "Recetas y registros de datos",
    "Header_Recipe": "Recetas", "Header_DataLogging": "Registros de datos (data log)",
    "Header_DPProfinet": "PROFINET", "Header_DPProfibus": "PROFIBUS", "Header_DPDeviceSlave": "I-Device / esclavo",
    "Header_CyclicInterrupt": "Alarma cíclica", "Header_TimeOfDayInterrupt": "Alarma horaria",
    "Header_TimeDelayInterrupt": "Alarma de retardo", "Header_AsynchronEvent": "Eventos asíncronos",
    "HeadingRuntimeControl": "Control de runtime", "Header_ReadWrite": "Lectura y escritura",
    "Header_MODBUSTCP_Redundancy": "MODBUS TCP redundante", "ProfiEnergy": "PROFIenergy",
    "iDevice_iSlave": "I-Device / I-Slave", "FolderId_EnergyExtensions": "Energía",
    "InstructionFolderConvert": "Conversión", "InstructionFolderMove": "Transferencia",
    "InstructionFolderProgramControl": "Control del programa", "InstructionFolderTimers": "Temporizadores",
}
# Nombre visible de las instrucciones básicas cuyo identificador interno no es el que se ve en TIA.
_NOMBRES = {
    "LADContact": "CONTACTO", "LADNegContact": "CONTACTO_NC", "LADNegation": "NOT", "Coil": "BOBINA",
    "NegCoil": "BOBINA_NEGADA", "CoilR": "RESET", "CoilS": "SET", "SBitField": "SET_BF", "RBitField": "RESET_BF",
    "PContact": "FLANCO_P (contacto)", "NContact": "FLANCO_N (contacto)", "PCoil": "FLANCO_P (bobina)",
    "NCoil": "FLANCO_N (bobina)", "PBox": "P_TRIG", "NBox": "N_TRIG", "Compare==": "CMP ==", "Compare<>": "CMP <>",
    "Compare>=": "CMP >=", "Compare<=": "CMP <=", "Compare>": "CMP >", "Compare<": "CMP <", "ok": "OK",
    "Converter": "CONVERT", "CALC": "CALCULATE", "Frac": "FRAC", "MoveBlockI": "MOVE_BLK", "MoveBlockU": "UMOVE_BLK",
    "FillBlockI": "FILL_BLK", "FillBlockU": "UFILL_BLK", "Swap": "SWAP", "VariantGet": "VARIANT_GET",
    "VariantPut": "VARIANT_PUT", "CountOfElements": "COUNT_OF_ELEMENTS", "CoilJMP": "JMP", "CoilJMPN": "JMPN",
    "Label": "LABEL", "CoilRetValue": "RET", "CoilTP": "TP (bobina)", "CoilTON": "TON (bobina)",
    "CoilTOF": "TOF (bobina)", "CoilTONR": "TONR (bobina)", "ResetIECTimerCoil": "RT", "PtCoil": "PT",
    "Deserialize": "DESERIALIZE", "Serialize": "SERIALIZE",
}
_NO_SON_INSTRUCCIONES = ("IECPL.", "Function")


@dataclass(frozen=True)
class InstruccionPaleta:
    nombre: str
    paleta: str                    # basicas | extendidas | tecnologia | comunicacion | opcionales
    grupo: str
    lenguajes: tuple[str, ...]     # LAD, FBD, SCL
    versiones: tuple[str, ...]     # V1.0, V2.2...
    clase: str = ""                # "FB 1107", "SFC 14"... si TIA lo indica

    def linea(self) -> str:
        clase = f"; {self.clase}" if self.clase else ""
        return (f"{self.nombre} [{self.paleta} › {self.grupo}] lenguajes: {'/'.join(self.lenguajes)}; "
                f"versiones: {', '.join(self.versiones)}{clase}")


def instrucciones(dir_tia: Path) -> list[InstruccionPaleta]:
    return list(_leer(str(dir_tia)))


def buscar(dir_tia: Path, nombre: str) -> list[InstruccionPaleta]:
    clave = nombre.strip().upper()
    return [i for i in _leer(str(dir_tia)) if i.nombre.upper() == clave or i.nombre.upper().split(" ")[0] == clave]


@lru_cache(maxsize=2)
def _leer(dir_tia: str) -> tuple[InstruccionPaleta, ...]:
    acumulado: _Acumulado = {}
    for archivo in sorted(Path(dir_tia, "lib", "Spec").glob("*/*_content.xml")):
        try:
            raiz = ET.parse(archivo).getroot()
        except (ET.ParseError, OSError):
            continue
        for recurso in raiz.iter(f"{_NS}UIResource"):
            paleta = PALETAS.get(recurso.get("Palette", ""))
            if paleta:
                _recorrer(recurso, [], paleta, acumulado)
    return tuple(sorted((InstruccionPaleta(nombre, paleta, d["grupo"], tuple(sorted(d["lenguajes"])),
                                           tuple(sorted(d["versiones"], key=_orden_version)), d["clase"])
                         for (paleta, nombre), d in acumulado.items()), key=lambda i: (i.paleta, i.grupo, i.nombre)))


def _recorrer(nodo: ET.Element, ruta: list[str], paleta: str, acumulado: _Acumulado) -> None:
    for hijo in nodo:
        etiqueta = hijo.tag.replace(_NS, "")
        if etiqueta in ("UILibFolder", "UILibCategory"):   # carpetas y subgrupos de la Task Card
            vis = hijo.find(f"{_NS}Visualization")
            _recorrer(hijo, [*ruta, vis.get("NameResID", "") if vis is not None else ""], paleta, acumulado)
        elif etiqueta == "UILibElement":
            _agregar(hijo, ruta, paleta, acumulado)


def _agregar(elemento: ET.Element, ruta: list[str], paleta: str, acumulado: _Acumulado) -> None:
    interno = elemento.get("ArgumentValue") or ""
    if not interno or interno.startswith(_NO_SON_INSTRUCCIONES):
        return
    for version in elemento.iter(f"{_NS}Version"):
        for plc in version.iter(f"{_NS}PLC"):
            if _FAMILIA_PLC not in (plc.findtext(f"{_NS}Family") or "").split():
                continue
            lenguajes = {x for leng in plc.iter(f"{_NS}Language") for x in leng.get("Name", "").split()
                         if x in ("LAD", "FBD", "SCL")}
            if not lenguajes:
                continue
            nombres = {n.get("NameKind"): n.get("Name") for n in plc.iter(f"{_NS}SpecificName")}
            visible = nombres.get("LDT") or ""
            nombre = _NOMBRES.get(interno) or (visible if _IDENTIFICADOR.match(visible) else interno)
            nombre = nombre.removeprefix("InstructionElement")   # estructuras de SCL: IFTHEN, CASEOF, FORTODO...
            clase = next((f"{k} {v}" for k, v in nombres.items() if k in ("FB", "FC", "SFB", "SFC") and v), "")
            dato = acumulado.setdefault((paleta, nombre), {"grupo": _grupo(ruta), "lenguajes": set(),
                                                           "versiones": set(), "clase": clase})
            dato["lenguajes"] |= lenguajes
            dato["versiones"].add(version.get("DisplayVersion", ""))


def _grupo(ruta: list[str]) -> str:
    partes = [_GRUPOS.get(r, re.sub(r"^(Header_|Heading|FolderId_)", "", r)) for r in ruta if r]
    return " › ".join(partes) or "General"


def _orden_version(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))

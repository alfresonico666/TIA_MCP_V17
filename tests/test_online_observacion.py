"""Online de solo lectura y tablas de observación: lo que se puede comprobar sin TIA."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from lxml import etree

from tia_mcp.errores import EntradaInvalida
from tia_mcp.openness import online
from tia_mcp.simaticml import observacion

FUENTES = Path(__file__).resolve().parents[1] / "src" / "tia_mcp"


# --------------------------------------------------------------------------- seguridad
PROHIBIDO = {
    "GoOnline": "poner un PLC en línea",
    "GoOffline": "cortar la conexión del usuario",
    "DownloadProvider": "cargar al PLC",
    ".Download(": "cargar al PLC",
    ".ForceTables": "tablas de forzado",
    "PlcForceTable": "tablas de forzado",
    "ForceIntention": "forzar valores",
    "ForceValue": "forzar valores",
    "SecureString": "manejar contraseñas",
    "SetPlcMasterSecret": "manejar contraseñas",
    ".Protect(": "poner contraseñas",
    "ChangePassword": "cambiar contraseñas",
    # La IP de un equipo real solo la escribe `campo/dcp.py` (asignar_ip): lo vigila tests/test_dcp.py.
    "reset_to_factory": "restablecer de fábrica un equipo real",
    "factory_reset": "restablecer de fábrica un equipo real",
}


def test_el_codigo_no_contiene_ninguna_llamada_peligrosa():
    """Regla no negociable: nada de descarga, forzado, conexión a un PLC ni contraseñas, ni por descuido."""
    hallados = [f"{archivo.relative_to(FUENTES)}: {texto} ({motivo})"
                for archivo in FUENTES.rglob("*.py")
                for texto, motivo in PROHIBIDO.items() if texto in archivo.read_text(encoding="utf-8")]
    assert hallados == []


def test_la_tabla_de_observacion_nunca_lleva_valores_de_modificacion():
    xml = observacion.documento("Prueba", [observacion.Entrada(nombre='"Motor"', direccion="%Q0.0", formato="Bool")])
    assert "Modify" not in xml          # TIA V17 rechaza la tabla si lleva ModifyIntention (solo lectura)
    for campo in ("valor", "modificar", "ModifyValue", "forzar"):
        with pytest.raises(EntradaInvalida, match="solo observa"):
            observacion.entrada_desde_json({"nombre": "Motor", campo: "1"})


# --------------------------------------------------------------------------- tablas de observación
def test_la_entrada_se_escribe_como_la_exporta_tia():
    xml = observacion.documento("Prueba", [observacion.Entrada(nombre='"Motor"', direccion="%Q0.0", formato="Bool"),
                                           observacion.Entrada(direccion="%M100.0")])
    filas = re.findall(r"<AttributeList>(.*?)</AttributeList></SW", xml)
    assert filas == ["<DisplayFormat>Bool</DisplayFormat><MonitorTrigger>Permanent</MonitorTrigger>"
                     "<Name>\"Motor\"</Name>",
                     "<Address>%M100.0</Address><MonitorTrigger>Permanent</MonitorTrigger>"]


def test_entradas_con_formato_segun_el_tipo_de_la_variable():
    tipos = {"Motor": ("Bool", "%Q0.0"), "Nivel": ("Int", "%IW64"), "Caudal": ("Real", "%MD10"),
             "Estado": ("Word", "%MW20"), "T_Espera": ("Time", "%MD30")}
    entradas = [observacion.entrada_desde_json({"nombre": n}, tipos) for n in tipos]
    assert [(e.nombre, e.direccion, e.formato) for e in entradas] == [
        ('"Motor"', "%Q0.0", "Bool"), ('"Nivel"', "%IW64", "DEC_signed"), ('"Caudal"', "%MD10", "Float"),
        ('"Estado"', "%MW20", "Hex"), ('"T_Espera"', "%MD30", "Time")]
    miembro = observacion.entrada_desde_json({"nombre": "DB_Bomba.Velocidad", "formato": "Float"}, tipos)
    assert (miembro.nombre, miembro.direccion, miembro.formato) == ('"DB_Bomba".Velocidad', "", "Float")
    assert observacion.entrada_desde_json({"direccion": "%I0.3"}).nombre == ""
    assert observacion.como_operando('"Ya"."con".comillas') == '"Ya"."con".comillas'


def test_entradas_invalidas():
    with pytest.raises(EntradaInvalida, match="nombre"):
        observacion.entrada_desde_json({})
    with pytest.raises(EntradaInvalida, match="Formato"):
        observacion.entrada_desde_json({"nombre": "Motor", "formato": "Decimal"})
    with pytest.raises(EntradaInvalida, match="al menos una"):
        observacion.documento("Vacia", [])


def test_documento_de_la_tabla():
    entradas = [observacion.Entrada(nombre='"Motor"', direccion="%Q0.0", formato="Bool"),
                observacion.Entrada(nombre='"DB_Bomba".Velocidad')]
    raiz = etree.fromstring(observacion.documento("Bomba <1>", entradas).encode("utf-8"))
    tabla = raiz.find("SW.WatchAndForceTables.PlcWatchTable")
    assert tabla.findtext("AttributeList/Name") == "Bomba <1>"
    filas = tabla.findall("ObjectList/SW.WatchAndForceTables.PlcWatchTableEntry")
    assert [f.get("ID") for f in filas] == ["1", "2"] and {f.get("CompositionName") for f in filas} == {"Entries"}
    assert filas[0].find("AttributeList/Address") is None       # con nombre, TIA no exporta la dirección
    assert filas[0].findtext("AttributeList/DisplayFormat") == "Bool"
    assert filas[1].findtext("AttributeList/Name") == '"DB_Bomba".Velocidad'
    assert filas[1].find("AttributeList/Address") is None and filas[1].find("AttributeList/DisplayFormat") is None
    assert {f.findtext("AttributeList/MonitorTrigger") for f in filas} == {"Permanent"}


# --------------------------------------------------------------------------- comparación con el PLC
@dataclass
class Elemento:
    LeftName: str
    RightName: str
    ComparisonResult: str
    DetailedInformation: str = ""
    Elements: list = field(default_factory=list)


def test_diferencias_de_la_comparacion_solo_las_hojas_distintas():
    arbol = Elemento("PLC_1", "PLC_1", "FolderContentsDifferent", Elements=[
        Elemento("Program blocks", "Program blocks", "FolderContentsDifferent", Elements=[
            Elemento("FB_Motor", "FB_Motor", "ObjectsDifferent", "Code differs"),
            Elemento("FC_Nuevo", "", "RightMissing"),
            Elemento("Main", "Main", "ObjectsIdentical")]),
        Elemento("PLC tags", "PLC tags", "FolderContentsIdentical")])
    lineas = list(online._diferencias(arbol, []))
    assert len(lineas) == 2
    assert lineas[0].startswith("  PLC_1 › Program blocks › FB_Motor: distinto en el proyecto y en el PLC")
    assert lineas[0].endswith("(Code differs)")
    assert "FC_Nuevo" in lineas[1] and "[proyecto: FC_Nuevo | PLC: —]" in lineas[1]


def test_estados_de_conexion_en_claro():
    assert online._texto_estado("Online") == "en línea"
    assert "no alcanzable" in online._texto_estado("NotReachable")
    assert "desconocido (Raro)" in online._texto_estado("Raro")

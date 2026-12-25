"""Lector de GSDML instalados. El archivo de ejemplo está escrito aquí: no es de ningún fabricante."""
from __future__ import annotations

import pytest

from tia_mcp.catalogo import gsdml

GSDML = """<?xml version="1.0" encoding="utf-8"?>
<ISO15745Profile xmlns="http://www.profibus.com/GSDML/2003/11/DeviceProfile">
 <ProfileBody>
  <DeviceIdentity VendorID="0x0FFF" DeviceID="0x0001"><VendorName Value="Fabricante de Prueba"/></DeviceIdentity>
  <DeviceFunction><Family MainFamily="I/O" ProductFamily="Isla Demo"/></DeviceFunction>
  <ApplicationProcess>
   <DeviceAccessPointList>
    <DeviceAccessPointItem ID="DAP 1" PhysicalSlots="0..4" FixedInSlots="0">
     <ModuleInfo><Name TextId="T_DAP"/><OrderNumber Value="DEMO-100"/></ModuleInfo>
     <UseableModules>
      <ModuleItemRef ModuleItemTarget="M_DI8" AllowedInSlots="2..4" UsedInSlots="2"/>
      <ModuleItemRef ModuleItemTarget="M_EJE" FixedInSlots="1"/>
      <ModuleItemRef ModuleItemTarget="M_NO_EXISTE" AllowedInSlots="2"/>
     </UseableModules>
    </DeviceAccessPointItem>
   </DeviceAccessPointList>
   <ModuleList>
    <ModuleItem ID="M_DI8"><ModuleInfo><Name TextId="T_DI8"/><OrderNumber Value="DEMO-DI8"/></ModuleInfo></ModuleItem>
    <ModuleItem ID="M_EJE"><ModuleInfo><Name TextId="T_EJE"/></ModuleInfo>
     <UseableSubmodules>
      <SubmoduleItemRef SubmoduleItemTarget="S_TEL1" AllowedInSubslots="2" UsedInSubslots="2"/>
     </UseableSubmodules>
    </ModuleItem>
   </ModuleList>
   <SubmoduleList>
    <SubmoduleItem ID="S_TEL1"><ModuleInfo><Name TextId="T_TEL1"/></ModuleInfo></SubmoduleItem>
   </SubmoduleList>
   <ExternalTextList><PrimaryLanguage>
    <Text TextId="T_DAP" Value="Cabecera demo"/><Text TextId="T_DI8" Value="8 entradas"/>
    <Text TextId="T_EJE" Value="Eje"/><Text TextId="T_TEL1" Value="Telegrama 1"/>
   </PrimaryLanguage></ExternalTextList>
  </ApplicationProcess>
 </ProfileBody>
</ISO15745Profile>"""


@pytest.fixture
def carpeta(tmp_path):
    (tmp_path / "isla").mkdir()
    (tmp_path / "isla" / "GSDML-V2.3-Prueba-Isla-20200101.xml").write_text(GSDML, encoding="utf-8")
    (tmp_path / "roto").mkdir()
    (tmp_path / "roto" / "GSDML-roto.xml").write_text("<ISO15745Profile>", encoding="utf-8")
    return tmp_path


def test_lee_cabeceras_modulos_y_submodulos(carpeta):
    (isla,) = gsdml.instalados(carpeta)                       # el archivo roto se ignora
    assert (isla.fabricante, isla.familia) == ("Fabricante de Prueba", "I/O / Isla Demo")
    (cabecera,) = isla.cabeceras
    assert (cabecera.id, cabecera.nombre, cabecera.referencia, cabecera.ranuras) == (
        "DAP 1", "Cabecera demo", "DEMO-100", "0..4")
    entradas, eje = cabecera.modulos                          # el módulo citado que no existe se descarta
    assert (entradas.id, entradas.nombre, entradas.referencia, entradas.ranuras, entradas.de_fabrica) == (
        "M_DI8", "8 entradas", "DEMO-DI8", "2..4", "2")
    assert (eje.fijo, eje.ranuras) == ("1", "")
    assert eje.submodulos == (gsdml.Submodulo("S_TEL1", "Telegrama 1", "2", "2"),)


def test_identificadores_como_los_pide_tia(carpeta):
    (isla,) = gsdml.instalados(carpeta)
    assert isla.identificador("DAP", "DAP 1") == "GSD:GSDML-V2.3-PRUEBA-ISLA-20200101.XML/DAP/DAP 1"
    assert isla.identificador("M", "M_DI8") == "GSD:GSDML-V2.3-PRUEBA-ISLA-20200101.XML/M/M_DI8"
    assert gsdml.archivo_de("GSD:GSDML-X.XML/DAP/DAP 1") == "GSDML-X.XML"
    assert gsdml.archivo_de("OrderNumber:6ES7 214-1BG40-0XB0/V4.5") == ""


def test_buscar_por_archivo_fabricante_o_referencia(carpeta):
    assert [g.archivo for g in gsdml.buscar("demo-100", carpeta)] == ["GSDML-V2.3-Prueba-Isla-20200101.xml"]
    assert gsdml.buscar("prueba", carpeta) and not gsdml.buscar("otra marca", carpeta)
    assert gsdml.instalados(carpeta / "no_existe") == []

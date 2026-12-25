"""Lector de la paleta de instrucciones de TIA (se omite si TIA Portal V17 no está instalado)."""
import pytest

from tia_mcp.catalogo import paleta
from tia_mcp.configuracion import Configuracion
from tia_mcp.simaticml.kop.instrucciones import CATALOGO

DIR_TIA = Configuracion.desde_entorno().dir_tia
pytestmark = pytest.mark.skipif(not (DIR_TIA / "lib" / "Spec").is_dir(), reason="TIA Portal V17 no instalado")


def test_la_paleta_trae_las_cinco_task_cards():
    todas = paleta.instrucciones(DIR_TIA)
    assert {i.paleta for i in todas} == set(paleta.PALETAS.values())
    assert len(todas) > 250


@pytest.mark.parametrize("nombre, paleta_esperada, lenguaje", [
    ("TON", "basicas", "SCL"), ("MOVE_BLK", "basicas", "LAD"), ("P_TRIG", "basicas", "FBD"),
    ("PID_Compact", "tecnologia", "SCL"), ("TSEND_C", "comunicacion", "LAD"), ("MC_Power", "tecnologia", "LAD"),
])
def test_instrucciones_conocidas(nombre, paleta_esperada, lenguaje):
    encontradas = paleta.buscar(DIR_TIA, nombre)
    assert encontradas, nombre
    assert any(i.paleta == paleta_esperada and lenguaje in i.lenguajes and i.versiones for i in encontradas)


def test_cajas_del_catalogo_kop_existen_en_tia():
    nombres = {i.nombre.upper() for i in paleta.instrucciones(DIR_TIA)}
    faltan = sorted(c for c in CATALOGO if c not in nombres)
    assert faltan == [], f"en el catálogo KOP pero no en la paleta de S7-1200: {faltan}"

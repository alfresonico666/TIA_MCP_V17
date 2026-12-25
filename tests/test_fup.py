"""Generador FUP: mismas especificaciones que KOP, con cajas AND/OR y negación en el pin."""
from __future__ import annotations

import pytest

from tia_mcp.errores import EntradaInvalida
from tia_mcp.simaticml.estilos import maquina_estados
from tia_mcp.simaticml.kop.desde_json import bloque_desde_json
from tia_mcp.simaticml.kop.fup import documento_fup
from tia_mcp.simaticml.kop.generador import documento
from tia_mcp.simaticml.lector import leer_bloque

RETENCION = [{"paralelo": [{"contacto": "#Marcha"}, {"contacto": "#Motor"}]},
             {"contacto": "#Paro", "negado": True}, {"bobina": "#Motor"}]
TON = {"caja": "TON", "instancia": "#T_Espera", "entradas": {"PT": "T#2s"}}
ESTATICAS = {"Static": [{"nombre": "T_Espera", "tipo": "TON_TIME"}]}


def _fup(logica, validador=None, **extra):
    datos = {"tipo": "FB", "nombre": "FB_Prueba", "numero": 5, "interfaz": ESTATICAS,
             "redes": [{"titulo": "R1", "logica": logica}], **extra}
    xml = documento_fup(bloque_desde_json(datos))
    if validador is not None:
        assert validador.errores(xml) == []
    return xml, leer_bloque(xml)


def test_retencion_se_genera_con_cajas_y_sin_barra(validador):
    xml, bloque = _fup(RETENCION, validador)
    assert bloque.lenguaje == "FBD"
    assert "<Powerrail" not in xml and 'Name="Contact"' not in xml
    assert xml.count("<ProgrammingLanguage>FBD</ProgrammingLanguage>") == 2   # el bloque y su red
    assert '<Part Name="A" UId="26"><TemplateValue Name="Card" Type="Cardinality">2</TemplateValue>' \
           '<Negated Name="in2" /></Part>' in xml
    assert bloque.redes[0].sentencias == ["#Motor := (#Marcha OR #Motor) AND NOT #Paro"]


@pytest.mark.parametrize("logica", [
    RETENCION,
    [{"contacto": "#Auto"}, {"comparar": ["#Nivel", ">", "50"], "tipo": "Int"}, {"set": "#Alto"}],
    [{"contacto": "#Marcha"}, TON, {"bobina": "#Listo"}],
    [{"contacto": "#A"}, {"contacto": "#B"}, {"derivar": [{"bobina": "#X"}, [{"contacto": "#C"}, {"reset": "#Y"}]]}],
    [{"contacto": "#A"}, {"bobina": "#X"}, {"bobina": "#Y"}],
])
def test_fup_dice_lo_mismo_que_kop(validador, logica):
    datos = {"tipo": "FB", "nombre": "FB_Prueba", "numero": 5, "interfaz": ESTATICAS,
             "redes": [{"titulo": "R1", "logica": logica}]}
    definicion = bloque_desde_json(datos)
    en_kop = leer_bloque(documento(definicion)).redes[0].sentencias
    xml = documento_fup(definicion)
    assert validador.errores(xml) == []
    assert leer_bloque(xml).redes[0].sentencias == en_kop


def test_un_solo_operando_va_directo_y_la_negacion_en_el_pin(validador):
    xml, bloque = _fup([{"contacto": "#Paro", "negado": True}, {"bobina": "#Motor"}], validador)
    assert '<Part Name="A"' not in xml                 # sin caja AND: el operando entra directo a la asignación
    assert '<Part Name="Coil" UId="21"><Negated Name="in" /></Part>' in xml
    assert bloque.redes[0].sentencias == ["#Motor := NOT #Paro"]


def test_not_niega_todo_lo_anterior(validador):
    xml, bloque = _fup([{"contacto": "#A"}, {"contacto": "#B"}, {"not": True}, {"bobina": "#X"}], validador)
    assert '<Negated Name="out" /></Part><Part Name="Coil" UId="24" />' in xml   # en la salida del AND, no en `in`
    assert bloque.redes[0].sentencias == ["#X := NOT (#A AND #B)"]
    with pytest.raises(EntradaInvalida, match="no puede ir al inicio"):
        _fup([{"not": True}, {"bobina": "#X"}])
    with pytest.raises(EntradaInvalida, match="negada y sin negar"):
        _fup([{"contacto": "#A"}, {"contacto": "#B"}, {"bobina": "#X"}, {"not": True}, {"bobina": "#Y"}])


def test_varias_salidas_comparten_una_sola_caja_and(validador):
    xml, bloque = _fup([{"contacto": "#A"}, {"contacto": "#B"},
                        {"derivar": [{"bobina": "#X"}, {"bobina": "#Y"}]}], validador)
    assert xml.count('<Part Name="A"') == 1
    assert bloque.redes[0].sentencias == ["#X := #A AND #B", "#Y := #A AND #B"]


def test_caja_con_memoria_en_un_paralelo_recibe_la_condicion_previa(validador):
    """Como en KOP: el temporizador de la rama ve también el contacto que va delante del paralelo."""
    _, bloque = _fup([{"contacto": "#Auto"}, {"paralelo": [[{"contacto": "#Marcha"}, TON], {"contacto": "#Motor"}]},
                      {"bobina": "#Listo"}], validador)
    assert bloque.redes[0].sentencias == ["#T_Espera TON(IN:=#Auto AND #Marcha, PT:=T#2s)",
                                          "#Listo := #T_Espera.Q OR #Auto AND #Motor"]


def test_paralelo_de_condiciones_no_repite_la_condicion_previa(validador):
    xml, bloque = _fup([{"contacto": "#Auto"}, {"paralelo": [{"contacto": "#A"}, {"contacto": "#B"}]},
                        {"bobina": "#X"}], validador)
    assert xml.count('<Component Name="Auto" />') == 1
    assert bloque.redes[0].sentencias == ["#X := #Auto AND (#A OR #B)"]


def test_caja_sin_condicion_queda_con_en_libre(validador):
    xml, bloque = _fup({"caja": "ADD", "entradas": {"in1": "#Nivel", "in2": "1"}, "salidas": {"out": "#Suma"}},
                       validador)
    assert '<OpenCon UId="22" /><NameCon UId="21" Name="en" />' in xml   # sin cable TIA rechaza la red
    assert bloque.redes[0].sentencias == ["Add(in1:=#Nivel, in2:=1, out=>#Suma)"]


def test_ramas_que_terminan_en_asignacion_se_rechazan():
    with pytest.raises(EntradaInvalida, match="derivar"):
        _fup([{"paralelo": [{"bobina": "#X"}, {"contacto": "#A"}]}])


def test_maquina_de_estados_admite_fup(validador):
    m = maquina_estados.leer_maquina({
        "nombre": "FB_Sec", "estilo": "moore", "lenguaje": "fup", "inicial": "REPOSO",
        "entradas": [{"nombre": "Arranque"}, {"nombre": "Paro"}], "salidas": [{"nombre": "Motor"}],
        "estados": [{"nombre": "REPOSO", "valor": 0}, {"nombre": "MARCHA", "valor": 10, "salidas": {"Motor": True}}],
        "transiciones": [{"desde": "REPOSO", "hacia": "MARCHA", "si": ["Arranque", "NOT Paro"]},
                         {"desde": "MARCHA", "hacia": "REPOSO", "si": ["Paro"]}]})
    assert m.lenguaje == "fup"
    xml = documento_fup(bloque_desde_json({"numero": 7, **maquina_estados.a_kop(m)}))
    assert validador.errores(xml) == []
    assert leer_bloque(xml).lenguaje == "FBD"

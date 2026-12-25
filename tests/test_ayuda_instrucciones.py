"""Lector de la ayuda instalada de TIA (tablas de parámetros) y esqueletos de llamada.

Las páginas de ejemplo están escritas aquí con la misma estructura que usa la ayuda; no son texto de Siemens.
"""
from __future__ import annotations

import json
import re

import pytest

from tia_mcp.catalogo import ayuda, esqueleto, verificacion_scl
from tia_mcp.catalogo.ayuda import Parametro
from tia_mcp.configuracion import Configuracion

DIR_TIA = Configuracion.desde_entorno().dir_tia
HAY_AYUDA = ayuda.carpeta_ayuda(DIR_TIA).is_dir()

PAGINA = """<html><head><title>LEER_X: Leer dato (S7-1200, S7-1500)</title></head><body>
<table><thead>
 <tr><th rowspan="2"><p>Parameter</p></th><th rowspan="2"><p>Declaration</p></th>
     <th colspan="2"><p>Data type</p></th><th rowspan="2"><p>Description</p></th></tr>
 <tr><th><p>S7-1200</p></th><th><p>S7-1500</p></th></tr></thead>
<tbody>
 <tr><td><p>EN</p></td><td><p>Input</p></td><td><p>BOOL</p></td><td><p>BOOL</p></td><td><p>Habilita</p></td></tr>
 <tr><td><p>REQ</p></td><td><p>Input</p></td><td><p>BOOL</p></td><td><p>BOOL</p></td><td><p>Arranca</p></td></tr>
 <tr><td><p>ID</p></td><td><p>Input</p></td><td><p>HW_IO</p></td><td><p>HW_IO, WORD</p></td><td><p>Equipo</p></td></tr>
 <tr><td><p>RET_VAL</p></td><td><p>Return</p></td><td><p>INT</p></td><td><p>INT</p></td><td><p>Estado</p></td></tr>
 <tr><td><p>DATO</p></td><td><p>InOut</p></td><td><p>VARIANT</p></td><td><p>VARIANT</p></td><td><p>Destino</p></td></tr>
 <tr><td colspan="5"><p>* Nota al pie que no es un parámetro</p></td></tr>
</tbody></table>
<table><thead><tr><th>Parameter</th><th>Data type</th><th>Description</th></tr></thead>
<tbody><tr><td>Campo_De_Estructura</td><td>WORD</td><td>No es de la interfaz</td></tr></tbody></table>
</body></html>"""


def test_lee_la_tabla_de_parametros_con_la_columna_de_s7_1200():
    parametros = ayuda.parametros_de_html(PAGINA)
    assert [(p.nombre, p.declaracion, p.tipo) for p in parametros] == [
        ("EN", "Input", "BOOL"), ("REQ", "Input", "BOOL"), ("ID", "Input", "HW_IO"), ("RET_VAL", "Return", "INT"),
        ("DATO", "InOut", "VARIANT")]                      # sin la nota al pie ni la tabla de la estructura
    assert parametros[2].descripcion == "Equipo"


def test_paginas_de_entradas_y_salidas_toman_la_declaracion_del_titulo():
    tabla = ("<table><tr><th>Parameter</th><th>Data type</th><th>Default</th><th>Description</th></tr>"
             "<tr><td>Setpoint</td><td>REAL</td><td>0.0</td><td>Consigna</td></tr></table>")
    assert ayuda.parametros_de_html(tabla, "Input") == [Parametro("Setpoint", "Input", "REAL", "Consigna")]


@pytest.mark.parametrize("titulo, esperado", [
    ("RDREC: Read data record (S7-1200, S7-1500)", ("RDREC", "principal")),
    ("Description of MB_CLIENT (S7-1200)", ("MB_CLIENT", "descripcion")),
    ("Input parameters of PID_Compact V2 (S7-1200, S7-1500)", ("PID_COMPACT", "entradas")),
    ("PID_3Step V1 output parameters  (S7-1200)", ("PID_3STEP", "salidas")),
    ("RDREC: Read data record (S7-300, S7-400)", None),
    ("Program example for RALRM (S7-1200, S7-1500)", None),
    ("Input interface of the SinaPos", None),                 # sin "(S7-1200...)": solo vale en su propio archivo
])
def test_clasifica_los_titulos_de_la_ayuda(titulo, esperado):
    assert ayuda.clasificar(titulo) == esperado


def test_bloques_sinamics_titulo_sin_alcance_y_tabla_de_senales():
    assert ayuda.clasificar("Input interface of the SinaPos", exige_alcance=False) == ("SINAPOS", "entradas")
    assert ayuda.clasificar("Output interface of SinaSpeed", exige_alcance=False) == ("SINASPEED", "salidas")
    tabla = ("<table><tr><th>Input signal</th><th>Type</th><th>Default</th><th>Meaning</th></tr>"
             "<tr><td>ModePos</td><td>INT</td><td>0</td><td>Modo</td></tr></table>")
    assert ayuda.parametros_de_html(tabla, "Input") == [Parametro("ModePos", "Input", "INT", "Modo")]


@pytest.mark.parametrize("tipo_ayuda, esperado", [
    ("BOOL", "Bool"), ("HW_ANY (UINT)", "HW_ANY"), ("INT, DINT, REAL", "Int"), ("VARIANT", "Array[0..31] of Byte"),
    ("TCON_Param", "TCON_Param"), ("TO_PositioningAxis", "TO_PositioningAxis"), ("Bit strings, integers", "Word"),
])
def test_tipo_para_declarar_en_scl(tipo_ayuda, esperado):
    assert esqueleto.tipo_scl(tipo_ayuda) == esperado


def test_llamadas_de_fb_y_de_funcion():
    parametros = ayuda.parametros_de_html(PAGINA)
    fb = esqueleto.llamada_scl("LEER_X", parametros, con_instancia=True)
    assert fb.startswith("#Inst_LEER_X(REQ := <BOOL>,") and "DATO := <VARIANT>);" in fb and "EN " not in fb
    funcion = esqueleto.llamada_scl("LEER_X", [p for p in parametros if p.nombre != "DATO"], con_instancia=False)
    assert funcion.startswith("<INT> := LEER_X(REQ := <BOOL>,")
    solo_salida = esqueleto.llamada_scl("X", [Parametro("OUT", "Output", "DTL", "")], con_instancia=False)
    assert solo_salida == "X(OUT => <DTL>);"


def test_caja_libre_para_kop():
    nodo = json.loads(esqueleto.caja_libre_kop("LEER_X", "V1.0", ayuda.parametros_de_html(PAGINA), True))
    assert nodo["caja_libre"] == {"parte": "LEER_X", "version": "1.0", "flujo": ["en", "eno"]}
    assert nodo["instancia"] == "#Inst_LEER_X"
    assert list(nodo["entradas"]) == ["REQ", "ID", "DATO"] and list(nodo["salidas"]) == ["RET_VAL"]


@pytest.mark.skipif(not HAY_AYUDA, reason="TIA Portal V17 no instalado")
def test_parametros_reales_de_la_instalacion():
    rdrec = ayuda.parametros(DIR_TIA, "rdrec")
    assert [p.nombre for p in rdrec.parametros][:4] == ["REQ", "ID", "INDEX", "MLEN"]
    assert {p.nombre: p.declaracion for p in rdrec.parametros}["RECORD"] == "InOut"
    pid = ayuda.parametros(DIR_TIA, "PID_Compact")              # entradas y salidas en páginas separadas
    declaraciones = {p.declaracion for p in pid.parametros}
    assert {"Input", "Output"} <= declaraciones and "Setpoint" in [p.nombre for p in pid.parametros]
    assert ayuda.parametros(DIR_TIA, "MC_Power").parametros[0].nombre == "Axis"
    versiones = ayuda.candidatas(DIR_TIA, "MB_CLIENT")           # la ayuda documenta dos interfaces distintas
    assert len(versiones) >= 2 and "CONNECT" in [p.nombre for p in versiones[0].parametros]
    assert ayuda.parametros(DIR_TIA, "MB_CLIENT", versiones[1].referencia) == versiones[1]


def test_declaraciones_abreviadas_y_parametros_que_no_existen_en_s7_1200():
    pagina = ("<table><tr><th rowspan='2'>Parameter</th><th rowspan='2'>Declaration</th>"
              "<th colspan='2'>Data type</th><th rowspan='2'>Description</th></tr>"
              "<tr><th>S7-1200</th><th>S7-1500</th></tr>"
              "<tr><td>REQ</td><td>In</td><td>Bool</td><td>Bool</td><td>a</td></tr>"
              "<tr><td>COM_RST</td><td>InOut</td><td>---</td><td>Bool</td><td>solo S7-1500</td></tr>"
              "<tr><td>DONE</td><td>Out</td><td>Bool</td><td>Bool</td><td>b</td></tr>"
              "<tr><td>DATO</td><td>In/Out</td><td>Variant</td><td>Variant</td><td>c</td></tr>"
              "<tr><td>STEP</td><td>Output 1)</td><td>Int</td><td>Int</td><td>d</td></tr>"
              "<tr><td>SERVIDOR</td><td>Static*</td><td>String</td><td>String</td><td>e</td></tr></table>")
    parametros = ayuda.parametros_de_html(pagina)
    assert [(p.nombre, p.declaracion) for p in parametros] == [
        ("REQ", "Input"), ("DONE", "Output"), ("DATO", "InOut"), ("STEP", "Output"), ("SERVIDOR", "Static")]
    llamada = esqueleto.llamada_scl("X", parametros, con_instancia=True)
    assert "DONE => <Bool>" in llamada and "SERVIDOR" not in llamada      # lo estático no va en la llamada


def test_solo_cuenta_la_primera_tabla_con_declaracion():
    cabecera = "<tr><th>Parameter</th><th>Declaration</th><th>Data type</th><th>Description</th></tr>"
    pagina = (f"<table>{cabecera}<tr><td>HSC</td><td>Input</td><td>HW_HSC</td><td>Contador</td></tr></table>"
              f"<table>{cabecera}<tr><td>EnHSC</td><td>In</td><td>BOOL</td><td>Campo de estructura</td></tr></table>")
    assert [p.nombre for p in ayuda.parametros_de_html(pagina)] == ["HSC"]


@pytest.mark.parametrize("tipo_ayuda, esperado", [
    ("STRING WSTRING", "String"), ("INT*", "Int"), ("OB_CYCLIC (INT", "OB_CYCLIC"), ("UINT / HW_ANY", "UInt"),
    ("HW IO", "HW_IO"), ("STRING[2]", "String[2]"),
])
def test_tipos_escritos_de_forma_irregular_en_la_ayuda(tipo_ayuda, esperado):
    assert esqueleto.tipo_scl(tipo_ayuda) == esperado


def test_ret_val_es_el_valor_devuelto_solo_en_las_funciones():
    parametros = [Parametro("REQ", "Input", "BOOL", ""), Parametro("RET_VAL", "Output", "INT", "")]
    assert esqueleto.llamada_scl("X", parametros, con_instancia=False) == "<INT> := X(REQ := <BOOL>);"
    assert "RET_VAL => <INT>" in esqueleto.llamada_scl("X", parametros, con_instancia=True)


def test_bloque_de_prueba_para_el_banco():
    parametros = [Parametro("Axis", "Input", "TO_PositioningAxis", ""), Parametro("Execute", "Input", "BOOL", ""),
                  Parametro("Done", "Output", "BOOL", "")]
    codigo = esqueleto.bloque_de_prueba("SCL_MC_HOME", "MC_Home", parametros, con_instancia=True)
    entradas, resto = codigo.split("END_VAR", 1)
    assert "VAR_INPUT" in entradas and "v_Axis : TO_PositioningAxis;" in entradas     # objeto tecnológico: parámetro
    assert "Inst : MC_Home;" in resto and "v_Execute : Bool;" in resto
    assert "#Inst(Axis := #v_Axis," in codigo and "Done => #v_Done);" in codigo
    assert "Inst : TON_TIME;" in esqueleto.bloque_de_prueba("SCL_TON", "TON", parametros[1:], con_instancia=True)
    remoto = [Parametro("ADDR_1", "InOut", "REMOTE", "")]            # TIA: "Data type Remote is not allowed here"
    codigo = esqueleto.bloque_de_prueba("SCL_GET", "GET", remoto, True, frozenset({"REMOTE"}))
    assert "VAR_IN_OUT\n      v_ADDR_1 : REMOTE;" in codigo


def test_el_resultado_del_banco_solo_guarda_estado_mensaje_y_referencia():
    """Regla del repositorio: de la ayuda de TIA se guarda la referencia de la página, nunca su texto."""
    datos = json.loads(verificacion_scl.RUTA.read_text(encoding="utf-8"))
    assert set(datos) == {"cpu", "sin_tabla", "instrucciones"}
    for clave, resultado in datos["instrucciones"].items():
        assert set(resultado) <= {"estado", "detalle", "pagina", "omitidos", "instancia"}, clave
        assert resultado["estado"] in ("ok", "falla"), clave
        assert bool(resultado["detalle"]) == (resultado["estado"] == "falla"), clave     # solo el mensaje de TIA
        assert re.fullmatch(r"[\w.]+\.zip › [\w./-]+\.htm(?: \+ [\w./-]+\.htm)*", resultado["pagina"]), clave
    assert verificacion_scl.estado("rdrec") == "ok" and verificacion_scl.estado("NO_EXISTE") == "sin_probar"

"""Partes de hardware que no necesitan TIA: clases de OB, atributos permitidos, pistas de compilación, formato."""
from __future__ import annotations

import asyncio

import pytest
from lxml import etree
from test_gsdml import GSDML

from tia_mcp import formato
from tia_mcp.analisis.errores_conocidos import pistas
from tia_mcp.errores import EntradaInvalida
from tia_mcp.openness import atributos, red
from tia_mcp.openness.programacion import _exigir_ciclica
from tia_mcp.servidor import crear_servidor
from tia_mcp.simaticml import ob
from tia_mcp.simaticml.kop.desde_json import bloque_desde_json
from tia_mcp.simaticml.kop.generador import NS_INTERFAZ_V17


# --------------------------------------------------------------------------- clases de OB
def test_clase_de_ob_se_normaliza_y_se_rechaza_la_inventada():
    assert ob.clase_ob("cyclicinterrupt").clase == "CyclicInterrupt"
    with pytest.raises(EntradaInvalida, match="CyclicInterrupt"):
        ob.clase_ob("CyclicInterupt")
    with pytest.raises(EntradaInvalida, match="MC-Servo"):
        ob.clase_ob("ProgrammingError")          # existe en S7-1500, no en S7-1200


def test_numero_de_un_ob_nuevo():
    assert ob.numero_para("Startup", {1}) == 100                      # el habitual si está libre
    assert ob.numero_para("CyclicInterrupt", {1, 30, 123}) == 124     # si no, el primero libre desde 123
    with pytest.raises(EntradaInvalida, match="OB80"):
        ob.numero_para("TimeErrorInterrupt", {80})                    # clase de un solo OB


def test_especificacion_kop_valida_la_clase_del_ob():
    datos = {"tipo": "OB", "nombre": "OB_Lazo", "numero": 30, "tipo_ob": "cyclicinterrupt",
             "redes": [{"logica": [{"contacto": '"A"'}, {"bobina": '"B"'}]}]}
    assert bloque_desde_json(datos).tipo_ob == "CyclicInterrupt"
    with pytest.raises(EntradaInvalida, match="no es una clase de OB"):
        bloque_desde_json({**datos, "tipo_ob": "Ciclico"})


def test_ob_vacio_en_scl_es_xml_con_su_clase():
    raiz = etree.fromstring(ob.ob_vacio_scl("OB <Arranque>", 100, "startup", NS_INTERFAZ_V17).encode("utf-8"))
    atributos_ob = raiz.find("SW.Blocks.OB/AttributeList")
    assert atributos_ob.findtext("Name") == "OB <Arranque>" and atributos_ob.findtext("Number") == "100"
    assert atributos_ob.findtext("SecondaryType") == "Startup"
    assert atributos_ob.findtext("ProgrammingLanguage") == "SCL"
    assert len(ob.ayuda_clases()) == len(ob.CLASES_OB) == 15


def test_tiempo_de_ciclo_solo_en_alarma_ciclica():
    _exigir_ciclica("CyclicInterrupt", {"tiempo_ciclo_ms": 50, "desfase_ms": 0})
    _exigir_ciclica("Startup", {})
    for clase, datos in (("Startup", {"tiempo_ciclo_ms": 50}), (None, {"desfase_ms": 1}),
                         ("CyclicInterrupt", {"tiempo_ciclo_ms": 0}), ("CyclicInterrupt", {"tiempo_ciclo_ms": "ya"}),
                         ("CyclicInterrupt", {"desfase_ms": -1})):
        with pytest.raises(EntradaInvalida):
            _exigir_ciclica(clase, datos)


# --------------------------------------------------------------------------- atributos
def test_valores_de_atributos():
    assert atributos.booleano("Sí") is True and atributos.booleano("no") is False and atributos.booleano(True) is True
    assert atributos.entero(" 2000000 ") == 2_000_000 and atributos.entero(8) == 8
    for mal, conversion in (("quizá", atributos.booleano), ("2 ms", atributos.entero), (True, atributos.entero)):
        with pytest.raises(EntradaInvalida):
            conversion(mal)


def test_solo_se_cambian_atributos_comprobados():
    """La lista se revisa antes de tocar TIA: por eso aquí no hace falta sesión."""
    with pytest.raises(EntradaInvalida, match=r"no está entre los atributos comprobados.*conector_io\.PnUpdateTime"):
        atributos.cambiar(None, "PLC_1", "PLC_1", "WebserverActivate", "true")
    with pytest.raises(EntradaInvalida, match="comprobados"):
        atributos.cambiar(None, "PLC_1", None, "conector_io.PnWatchdogTime", "9")      # es de solo lectura


def test_la_red_no_escribe_enteros_sin_tipo():
    """Un entero de Python entregado a SetAttribute cierra TIA: `_poner` solo acepta texto y sí/no."""
    with pytest.raises(TypeError, match=r"atributos\.poner"):
        red._poner(object(), "PnDeviceNumber", 7)


# --------------------------------------------------------------------------- compilación de hardware
def test_pistas_de_mensajes_conocidos():
    mensajes = ["Password must not be empty",
                "Password for confidential PLC configuration data is not configured in the PLC.",
                "No start screen defined or the start screen has been deleted.", "Otro mensaje cualquiera"]
    encontradas = pistas(mensajes)
    assert len(encontradas) == 2                                   # la de protección no se repite
    assert "sin_proteccion" in encontradas[0] and "pantalla inicial" in encontradas[1]
    assert pistas(["Compiling finished (errors: 0; warnings: 0)"]) == []


# --------------------------------------------------------------------------- formato y herramienta
def test_rangos():
    assert formato.rangos([3, 2, 4, 7, 101, 102, 2]) == "2..4, 7, 101..102"
    assert formato.rangos([]) == "" and formato.rangos([5]) == "5"


@pytest.fixture
def preguntar(tmp_path, monkeypatch):
    (tmp_path / "isla").mkdir()
    (tmp_path / "isla" / "GSDML-V2.3-Prueba-Isla-20200101.xml").write_text(GSDML, encoding="utf-8")
    (tmp_path / "otro").mkdir()
    (tmp_path / "otro" / "GSDML-V2.3-Prueba-Lector-20200101.xml").write_text(
        GSDML.replace("Isla Demo", "Lector Demo").replace("DEMO-100", "LECTOR-7"), encoding="utf-8")
    monkeypatch.setenv("TIA_MCP_DIR_GSD", str(tmp_path))
    servidor, ctx = crear_servidor()

    def _preguntar(herramienta: str, **argumentos) -> str:
        resultado = asyncio.run(servidor.call_tool(herramienta, argumentos))
        contenido = resultado[0] if isinstance(resultado, tuple) else getattr(resultado, "content", resultado)
        return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)

    yield _preguntar
    ctx.ejecutor.cerrar()


def test_gsdml_instalados_sin_abrir_tia(preguntar):
    lista = preguntar("tia_hardware", action="gsdml")
    assert "(2)" in lista.splitlines()[0] and "Isla-20200101.xml" in lista and "Lector-20200101.xml" in lista
    detalle = preguntar("tia_hardware", action="gsdml", filtro="demo-100")
    assert "identificador: GSD:GSDML-V2.3-PRUEBA-ISLA-20200101.XML/DAP/DAP 1" in detalle
    assert "8 entradas [ref. DEMO-DI8, ranuras 2..4]  ->  GSD:GSDML-V2.3-PRUEBA-ISLA-20200101.XML/M/M_DI8" in detalle
    assert "ya vienen puestos al crear el equipo: 8 entradas en 2; Eje en 1 (fijo)" in detalle
    assert "submódulo Telegrama 1 [subranuras 2, de fábrica en 2]" in detalle
    solo_eje = preguntar("tia_hardware", action="gsdml", filtro="isla", modulo="eje")
    assert "módulos (1 de 2)" in solo_eje and "M_DI8" not in solo_eje


def test_gsdml_que_falta_dice_como_instalarlo(preguntar):
    with pytest.raises(Exception, match="Administrar archivos"):
        preguntar("tia_hardware", action="gsdml", filtro="marca que no está")


def test_ayuda_de_ob_y_proteccion_solo_sin_contrasena(preguntar):
    ayuda = preguntar("tia_programar", action="ayuda_ob")
    assert "CyclicInterrupt: OB30 (o libre desde 123)" in ayuda and "crear_ob" in ayuda
    with pytest.raises(Exception, match="conexión con TIA"):                 # leer el estado exige proyecto abierto
        preguntar("tia_hardware", action="proteccion")

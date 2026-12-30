"""La herramienta `tia_instrucciones` responde sin proyecto ni TIA abierto."""
import asyncio

import pytest

from tia_mcp.configuracion import Configuracion
from tia_mcp.servidor import crear_servidor
from tia_mcp.simaticml.kop import instrucciones as cat

HAY_TIA = (Configuracion.desde_entorno().dir_tia / "lib" / "Spec").is_dir()


@pytest.fixture(scope="module")
def preguntar():
    servidor, ctx = crear_servidor()

    def _preguntar(**argumentos) -> str:
        resultado = asyncio.run(servidor.call_tool("tia_instrucciones", argumentos))
        contenido = resultado[0] if isinstance(resultado, tuple) else getattr(resultado, "content", resultado)
        return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)

    yield _preguntar
    ctx.ejecutor.cerrar()


def test_ficha_de_una_caja(preguntar):
    ficha = preguntar(action="ayuda", nombre="ton")
    assert "Instancia obligatoria" in ficha and '"caja": "TON"' in ficha and "Estado: ok" in ficha


@pytest.mark.parametrize("nombre, esperado", [
    ("JMP", '{"saltar": "FIN"}'), ("RET", '{"retornar": true}'), ("RT", "reset_temporizador"),
    ("contacto", '"negado": true'), ("JMP_LIST", '"saltar_lista": "#Paso"'), ("SWITCH", '"saltar_segun"'),
])
def test_ficha_de_elementos_basicos_y_no_soportados(preguntar, nombre, esperado):
    assert esperado in preguntar(action="ayuda", nombre=nombre)


def test_catalogo_por_familia(preguntar):
    texto = preguntar(action="catalogo_kop", familia="temporizadores")
    assert "[temporizadores] TON" in texto and "[matematicas]" not in texto and "saltar / saltar_si_no" in texto


@pytest.mark.skipif(not HAY_TIA, reason="TIA Portal V17 no instalado")
def test_instrucciones_de_la_instalacion(preguntar):
    assert "FB 1030" in preguntar(action="ayuda", nombre="TSEND_C")          # no es caja KOP: solo paleta
    assert "caja_libre" in preguntar(action="ayuda", nombre="RD_SYS_T")
    listado = preguntar(action="listar", paleta="tecnologia", filtro="PID")
    assert "PID_Compact" in listado and "TSEND_C" not in listado


@pytest.mark.skipif(not HAY_TIA, reason="TIA Portal V17 no instalado")
def test_ficha_de_una_instruccion_de_libreria_con_parametros_y_llamadas(preguntar):
    ficha = preguntar(action="ayuda", nombre="rdrec")
    assert "RECORD  InOut   VARIANT" in ficha                                 # tabla leída de la ayuda de TIA
    assert "#Inst_RDREC(REQ := <BOOL>," in ficha and "Inst_RDREC : RDREC;" in ficha
    assert '"caja_libre": {"parte": "RDREC"' in ficha
    funcion = preguntar(action="ayuda", nombre="LED")
    assert "<INT> := LED(LADDR := <HW_IO>," in funcion and "sin instancia" in funcion
    assert "Llamada en SCL" not in preguntar(action="ayuda", nombre="TON")    # básica: su sintaxis está en plc-scl


@pytest.mark.skipif(not HAY_TIA, reason="TIA Portal V17 no instalado")
def test_la_ficha_aplica_lo_que_respondio_tia_en_el_banco(preguntar):
    udp = preguntar(action="ayuda", nombre="TURCV")           # la paleta no dice que es FB; TIA sí lo exige
    assert "FB: necesita instancia" in udp and "#Inst_TURCV(EN_R := " in udp
    maestro = preguntar(action="ayuda", nombre="Modbus_Master")
    assert "DONE => <Bool>" in maestro and "COM_RST" not in maestro      # "Out" abreviado; COM_RST no es de S7-1200


def test_todo_el_catalogo_esta_verificado_en_tia():
    pendientes = [c for c in cat.CATALOGO if c != "PID_COMPACT" and cat.estado_verificacion(c) != "ok"]
    assert pendientes == [], f"sin verificar en TIA V17 (ejecutar scripts/banco_instrucciones.py): {pendientes}"

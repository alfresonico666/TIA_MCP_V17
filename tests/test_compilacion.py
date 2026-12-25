"""El resumen de compilación que lee el LLM: todos los mensajes, los errores primero."""
from tia_mcp.analisis.errores_conocidos import CONOCIDOS, pistas
from tia_mcp.openness.compilacion import MensajeCompilacion, ResultadoCompilacion


def test_los_errores_van_antes_que_las_advertencias_y_conservan_el_orden_de_tia():
    resultado = ResultadoCompilacion("Error", 2, 1, [
        MensajeCompilacion("Warning", "PLC_1 › FB_A", "aviso"),
        MensajeCompilacion("Error", "PLC_1 › FB_B", "primero"),
        MensajeCompilacion("Error", "PLC_1 › FB_A", "segundo")])
    lineas = resultado.resumen().splitlines()
    assert lineas[0] == "Compilación: Error | errores: 2 | advertencias: 1"
    assert [linea.rsplit(": ", 1)[-1] for linea in lineas[1:]] == ["primero", "segundo", "aviso"]
    assert lineas[1].startswith("  [Error] PLC_1 › FB_B")


def test_el_resumen_dice_que_hacer_con_los_mensajes_conocidos():
    resultado = ResultadoCompilacion("Error", 3, 0, [
        MensajeCompilacion("Error", "PLC_1 › FC_A", "Tag 'Nivel' is not declared."),
        MensajeCompilacion("Error", "PLC_1 › FC_B", "Tag 'Otra' is not declared."),
        MensajeCompilacion("Error", "PLC_1 › FC_C", "Mensaje que nadie ha visto antes")])
    lineas = resultado.resumen().splitlines()
    assert lineas.count("Qué hacer:") == 1
    consejos = lineas[lineas.index("Qué hacer:") + 1:]
    assert len(consejos) == 1 and "sin declarar" in consejos[0]            # una vez, aunque el mensaje se repita


def test_sin_mensajes_conocidos_no_hay_apartado_de_consejos():
    assert "Qué hacer" not in ResultadoCompilacion("Success", 0, 0, []).resumen()
    assert pistas(["Compiling finished (errors: 0; warnings: 0)"]) == []


def test_cada_entrada_del_catalogo_tiene_fragmento_y_arreglo_utiles():
    fragmentos = [f for f, _ in CONOCIDOS]
    assert len(fragmentos) == len(set(fragmentos))
    for fragmento, arreglo in CONOCIDOS:
        assert len(fragmento) >= 10 and len(arreglo) >= 40, fragmento


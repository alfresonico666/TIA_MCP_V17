"""El resumen de compilación que lee el LLM: todos los mensajes, los errores primero."""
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

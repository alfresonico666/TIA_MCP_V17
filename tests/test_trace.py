"""Análisis de mediciones de Trace exportadas a CSV: mediciones sintéticas con resultado conocido."""
from __future__ import annotations

import asyncio
import math
import re

import pytest

from tia_mcp.analisis import trace
from tia_mcp.errores import EntradaInvalida
from tia_mcp.servidor import crear_servidor

# Cilindro: la orden sube en t=100 ms y el sensor llega 120 ms después; segundo ciclo, 130 ms.
CILINDRO = ('"Sample";"Time [ms]";"EV1_Avanzar";"SEN_Adelante";"Tiempo_Avance"\n'
            + "".join(f'{k};{k * 10};{"TRUE" if 100 <= k * 10 < 400 or 600 <= k * 10 < 900 else "FALSE"};'
                      f'{"TRUE" if 220 <= k * 10 < 400 or 730 <= k * 10 < 900 else "FALSE"};{k * 1.5:.1f}\n'
                      .replace(".", ",") for k in range(100)))


def _primer_orden(ganancia: float, constante: float, muerto: float, paso: float = 0.1, duracion: float = 60.0) -> str:
    """Salida que pasa de 20 a 30 % en t=5 s; la medida responde como un primer orden con tiempo muerto."""
    filas = ["Time [s],Salida,Medida"]
    for k in range(int(duracion / paso) + 1):
        t = k * paso
        salida = 30.0 if t >= 5.0 else 20.0
        desde = t - 5.0 - muerto
        medida = 50.0 + (ganancia * 10.0 * (1 - math.exp(-desde / constante)) if desde > 0 else 0.0)
        filas.append(f"{t:.1f},{salida},{medida:.5f}")
    return "\n".join(filas)


def _segundo_orden(amortiguamiento: float = 0.3, pulsacion: float = 2.0) -> str:
    """Lazo cerrado subamortiguado: la consigna pasa de 0 a 100 en t=1 s."""
    filas = ["Tiempo [s];Consigna;Medida"]
    amortiguada = pulsacion * math.sqrt(1 - amortiguamiento ** 2)
    fase = math.acos(amortiguamiento)
    for k in range(2001):
        t = k * 0.01
        desde = t - 1.0
        medida = 0.0 if desde < 0 else 100.0 * (1 - math.exp(-amortiguamiento * pulsacion * desde)
                                                / math.sqrt(1 - amortiguamiento ** 2)
                                                * math.sin(amortiguada * desde + fase))
        filas.append(f"{t:.2f};{100 if desde >= 0 else 0};{medida:.4f}".replace(".", ","))
    return "\n".join(filas)


def _numero(lineas: list[str], patron: str) -> float:
    return float(re.search(patron, "\n".join(lineas)).group(1))


# --------------------------------------------------------------------------- lectura
def test_detecta_el_formato_y_no_confunde_una_senal_con_el_tiempo():
    m = trace.interpretar(CILINDRO)
    assert m.info["delimitador"] == "';'" and m.info["decimal"] == ","
    assert m.columna_tiempo == "Time [ms]" and m.unidad_tiempo == "s"
    assert m.senales == ["EV1_Avanzar", "SEN_Adelante", "Tiempo_Avance"]      # ni Sample ni Time
    assert m.paso == pytest.approx(0.010)
    assert m.columnas["Tiempo_Avance"][2] == pytest.approx(3.0)
    texto = "\n".join(trace.cabecera(m))
    assert "paso entre muestras: 0.01 s" in texto and "| \"Sample\"" in texto


def test_sin_columna_de_tiempo_cuenta_muestras_o_usa_el_periodo():
    csv = "A,B\n0,1.5\n1,2.5\n1,3.5\n0,4.5\n"
    m = trace.interpretar(csv)
    assert m.unidad_tiempo == "muestras" and "AVISO" in "\n".join(trace.cabecera(m))
    con_periodo = trace.interpretar(csv, trace.Opciones.desde_json({"periodo": 0.002}))
    assert con_periodo.unidad_tiempo == "s" and con_periodo.paso == pytest.approx(0.002)


def test_una_senal_tomada_por_tiempo_se_corrige_con_ninguna():
    csv = "Tiempo_Ciclo;Motor\n12;0\n14;1\n13;1\n12;0\n"
    assert trace.interpretar(csv).senales == ["Motor"]                       # la detección se equivoca...
    m = trace.interpretar(csv, trace.Opciones.desde_json({"columna_tiempo": "ninguna", "periodo": 0.01}))
    assert m.senales == ["Tiempo_Ciclo", "Motor"] and m.paso == pytest.approx(0.01)   # ...y se puede corregir


def test_tiempo_como_hora_del_dia():
    csv = "Timestamp;Motor\n10:15:02,000;0\n10:15:02,250;1\n10:15:02,500;1\n10:15:02,750;0\n"
    m = trace.interpretar(csv)
    assert m.tiempos == pytest.approx([0.0, 0.25, 0.5, 0.75])
    assert "t=0.25 s" in "\n".join(trace.flancos(m, "Motor"))


def test_opciones_y_senales_mal_escritas():
    with pytest.raises(EntradaInvalida, match="desconocidas"):
        trace.Opciones.desde_json({"separador": ";"})
    m = trace.interpretar(CILINDRO)
    assert m.columna('"sen_adelante"') == "SEN_Adelante" and m.columna("Avanzar") == "EV1_Avanzar"
    with pytest.raises(EntradaInvalida, match="no existe"):
        m.columna("Motor")
    with pytest.raises(EntradaInvalida, match="varias"):
        m.columna("a")
    with pytest.raises(EntradaInvalida, match="filas de datos"):
        trace.interpretar("esto no es\nuna medición\n")


# --------------------------------------------------------------------------- cálculos
def test_resumen_y_tiempo_entre_dos_senales():
    m = trace.interpretar(CILINDRO)
    resumen = "\n".join(trace.resumen(m))
    assert "[EV1_Avanzar]\n  binaria: empieza en 0, 2 flancos de subida y 2 de bajada" in resumen
    assert "tiempo en 1: mín 0.3, media 0.3, máx 0.3 s (n=2)" in resumen
    assert "[Tiempo_Avance]\n  mínimo 0 " in resumen
    entre = trace.entre(m, "EV1_Avanzar", "SEN_Adelante")
    assert entre[0] == "De EV1_Avanzar (subida) a SEN_Adelante (subida): 2 parejas"
    assert "mín 0.12, media 0.125, máx 0.13 s (n=2)" in entre[1] and "±0.01 s" in entre[1]
    al_reves = trace.entre(m, "SEN_Adelante", "EV1_Avanzar", "bajada", "subida")
    assert "1 parejas" in al_reves[0] and "1 flancos de SEN_Adelante sin respuesta" in "\n".join(al_reves)


def test_flancos_de_una_analogica_con_umbral():
    m = trace.interpretar(CILINDRO)
    assert trace.flancos(m, "Tiempo_Avance", "subida", 75.0)[1] == "  t=0.5 s"
    with pytest.raises(EntradaInvalida, match="subida"):
        trace.flancos(m, "Tiempo_Avance", "ambos")


def test_escalon_en_manual_da_el_modelo_del_proceso():
    m = trace.interpretar(_primer_orden(ganancia=2.0, constante=8.0, muerto=1.5))
    lineas = trace.escalon(m, "Medida", salida="Salida")
    assert "empieza en t=5 s" in lineas[0]
    assert _numero(lineas, r"cambio ([\d.]+)") == pytest.approx(20.0, rel=0.01)
    assert _numero(lineas, r"sobreimpulso ([\d.]+) %") == pytest.approx(0.0, abs=0.2)
    assert _numero(lineas, r"K = ([\d.]+)") == pytest.approx(2.0, rel=0.02)
    assert _numero(lineas, r"T = ([\d.]+) s") == pytest.approx(8.0, rel=0.06)
    assert _numero(lineas, r"L = ([\d.]+) s") == pytest.approx(1.5, abs=0.4)
    assert "sin oscilación" in "\n".join(lineas)


def test_escalon_en_lazo_cerrado_mide_sobreimpulso_y_oscilacion():
    m = trace.interpretar(_segundo_orden(amortiguamiento=0.3, pulsacion=2.0))
    lineas = trace.escalon(m, "Medida", consigna="Consigna")
    esperado = 100 * math.exp(-0.3 * math.pi / math.sqrt(1 - 0.09))            # 37,2 %
    assert _numero(lineas, r"sobreimpulso ([\d.]+) %") == pytest.approx(esperado, abs=0.5)
    periodo = 2 * math.pi / (2.0 * math.sqrt(1 - 0.09))                          # 3,29 s
    assert _numero(lineas, r"periodo mín [\d.]+, media ([\d.]+)") == pytest.approx(periodo, rel=0.02)
    texto = "\n".join(lineas)
    assert "se amortigua" in texto and "NO se amortigua" not in texto
    assert _numero(lineas, r"error al final \(consigna − medida\): (-?[\d.e-]+)") == pytest.approx(0.0, abs=0.5)
    assert "modelo del proceso" not in texto


def test_sin_escalon_lo_dice():
    m = trace.interpretar("Time [s];Nivel\n0;5\n1;5\n2;5\n3;5\n")
    assert "sin cambio" in trace.escalon(m, "Nivel")[0]


# --------------------------------------------------------------------------- herramienta
def test_herramienta_tia_trace_sin_tia(tmp_path):
    archivo = tmp_path / "medicion.csv"
    archivo.write_text(CILINDRO, encoding="utf-8")
    servidor, ctx = crear_servidor()
    try:
        def llamar(**argumentos) -> str:
            respuesta = asyncio.run(servidor.call_tool("tia_trace", {"archivo": str(archivo), **argumentos}))
            contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
            return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)

        assert "señales: EV1_Avanzar, SEN_Adelante, Tiempo_Avance" in llamar(action="cabecera")
        assert "media 0.125" in llamar(action="entre", senal="EV1_Avanzar", hasta="SEN_Adelante")
        with pytest.raises(Exception, match="necesita el parámetro `hasta`"):
            llamar(action="entre", senal="EV1_Avanzar")
        with pytest.raises(Exception, match="No existe el archivo"):
            asyncio.run(servidor.call_tool("tia_trace", {"action": "cabecera", "archivo": str(tmp_path / "no.csv")}))
    finally:
        ctx.ejecutor.cerrar()

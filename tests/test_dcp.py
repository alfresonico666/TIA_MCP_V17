"""PROFINET DCP: validaciones y protecciones, con un cliente simulado (ninguna prueba envía nada a la red)."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest

from tia_mcp.campo import dcp
from tia_mcp.errores import EntradaInvalida, ErrorTia, NoEncontrado, OperacionTiaFallida
from tia_mcp.servidor import crear_servidor

FUENTES = Path(__file__).resolve().parents[1] / "src" / "tia_mcp"
VARIADOR = "00:1b:1b:aa:bb:01"
ISLA = "00:1b:1b:aa:bb:02"
CPU = "28:63:36:00:00:10"


@dataclass
class Aparato:
    """Lo que la librería DCP devuelve por cada equipo que responde."""
    name_of_station: str
    MAC: str
    IP: str = "0.0.0.0"
    netmask: str = "0.0.0.0"
    gateway: str = "0.0.0.0"
    family: str = "SINAMICS"


class Respuesta:
    def __init__(self, correcta: bool, mensaje: str = "") -> None:
        self._correcta, self._mensaje = correcta, mensaje

    def __bool__(self) -> bool:
        return self._correcta

    def get_message(self) -> str:
        return self._mensaje


class ClienteSimulado:
    def __init__(self, aparatos: list[Aparato], acepta: bool = True) -> None:
        self.aparatos, self.acepta, self.escrituras, self.parpadeos = aparatos, acepta, [], []

    def identify_all(self):
        return list(self.aparatos)

    def blink(self, mac):
        self.parpadeos.append(mac)
        return Respuesta(True)

    def set_name_of_station(self, mac, nombre):
        self.escrituras.append((mac, nombre))
        if self.acepta:
            next(a for a in self.aparatos if a.MAC.lower().replace("-", ":") == mac).name_of_station = nombre
        return Respuesta(self.acepta, "Set not possible")

    def get_name_of_station(self, mac):
        return next(a for a in self.aparatos if a.MAC.lower().replace("-", ":") == mac).name_of_station


def _red() -> ClienteSimulado:
    return ClienteSimulado([Aparato("", "00-1B-1B-AA-BB-01", family="SINAMICS-G120"),
                            Aparato("isla-valvulas", "00:1B:1B:AA:BB:02", "192.168.0.20", family="ET200SP"),
                            Aparato("plc_1", CPU, "192.168.0.1", family="S7-1200")])


# --------------------------------------------------------------------------- validación
def test_mac_en_cualquier_formato():
    for texto in ("00:1B:1B:AA:BB:01", "00-1b-1b-aa-bb-01", "001b.1baa.bb01", "001B1BAABB01"):
        assert dcp.normalizar_mac(texto) == VARIADOR
    for mala in ("00:1b:1b:aa:bb", "variador", ""):
        with pytest.raises(EntradaInvalida, match="MAC"):
            dcp.normalizar_mac(mala)


def test_nombres_profinet_validos_e_invalidos():
    for bueno in ("variador-eje-x", "isla1", "linea3.estacion2.servo", "a"):
        assert dcp.validar_nombre(bueno) == bueno
    for malo in ("Variador_X", "servo eje", "-servo", "servo-", "192.168.0.10", "port-001", "ñandú", "", "a" * 64):
        with pytest.raises(EntradaInvalida):
            dcp.validar_nombre(malo)


# --------------------------------------------------------------------------- protecciones al dar el nombre
def test_sin_confirmacion_solo_simula():
    red = _red()
    lineas = dcp.asignar_nombre(red, "00-1B-1B-AA-BB-01", "variador-bomba")
    assert lineas[0].startswith("SIMULACIÓN") and red.escrituras == []
    assert "Nombre actual: no tiene." in lineas and f"confirmar_mac='{VARIADOR}'" in lineas[-1]
    assert dcp.asignar_nombre(red, VARIADOR, "variador-bomba", confirmar_mac=ISLA)[0].startswith("SIMULACIÓN")
    assert red.escrituras == []


def test_con_la_mac_confirmada_escribe_y_lee_de_vuelta():
    red = _red()
    lineas = dcp.asignar_nombre(red, VARIADOR, "variador-bomba", confirmar_mac="00-1B-1B-AA-BB-01")
    assert red.escrituras == [(VARIADOR, "variador-bomba")]
    assert "'' → 'variador-bomba', leído de vuelta" in lineas[0]
    assert "ya se llama" in dcp.asignar_nombre(red, VARIADOR, "variador-bomba", VARIADOR)[0]
    assert len(red.escrituras) == 1


def test_nunca_cambia_un_cpu_ni_repite_un_nombre_ni_escribe_a_ciegas():
    red = _red()
    with pytest.raises(EntradaInvalida, match="es un CPU"):
        dcp.asignar_nombre(red, CPU, "otro-nombre", CPU)
    with pytest.raises(EntradaInvalida, match="ya lo tiene otro equipo"):
        dcp.asignar_nombre(red, VARIADOR, "isla-valvulas", VARIADOR)
    with pytest.raises(NoEncontrado, match="en la red"):
        dcp.asignar_nombre(red, "00:1b:1b:aa:bb:99", "variador-bomba", "00:1b:1b:aa:bb:99")
    with pytest.raises(EntradaInvalida, match="nombre PROFINET válido"):
        dcp.asignar_nombre(red, VARIADOR, "Variador_Bomba", VARIADOR)
    assert red.escrituras == []


def test_avisa_si_el_equipo_ya_tenia_nombre_y_si_lo_rechaza():
    _, avisos = dcp.plan_nombre(dcp.buscar(_red()), ISLA, "isla-nueva")
    assert any("ya tiene nombre" in aviso for aviso in avisos)
    terca = _red()
    terca.acepta = False
    with pytest.raises(OperacionTiaFallida, match=r"Set not possible.*máquina detenida"):
        dcp.asignar_nombre(terca, VARIADOR, "variador-bomba", VARIADOR)


def test_parpadear_y_buscar():
    red = _red()
    assert VARIADOR in dcp.parpadear(red, "001B1BAABB01") and red.parpadeos == [VARIADOR]
    equipos = dcp.buscar(red)
    assert [e.nombre for e in equipos] == ["isla-valvulas", "plc_1", ""]           # los sin nombre, al final
    assert equipos[0].ip == "192.168.0.20" and equipos[2].ip == "" and equipos[1].es_cpu


# --------------------------------------------------------------------------- proyecto frente a la red
def test_comparar_proyecto_con_la_red():
    esperados = [dcp.Esperado("PLC_1", "plc_1", "192.168.0.1"),
                 dcp.Esperado("Isla_Valvulas", "isla-valvulas", "192.168.0.21"),
                 dcp.Esperado("Variador_Bomba", "variador-bomba", "192.168.0.30")]
    lineas = dcp.comparar(esperados, dcp.buscar(_red()))
    assert lineas[0] == "2 de 3 equipos del proyecto están en la red con su nombre."
    assert any(linea.startswith("OK PLC_1") and "IP" not in linea for linea in lineas)
    assert any(linea.startswith("OK Isla_Valvulas") and "en el proyecto 192.168.0.21" in linea for linea in lineas)
    assert any(linea.startswith("FALTA Variador_Bomba") for linea in lineas)
    assert f"  MAC {VARIADOR}  SINAMICS-G120  IP —" in lineas


def test_comparar_detecta_nombres_repetidos_y_equipos_de_mas():
    red = [dcp.Equipo("servo", VARIADOR, "", "", "", "V90"), dcp.Equipo("servo", ISLA, "", "", "", "V90"),
           dcp.Equipo("camara", "00:1b:1b:aa:bb:03", "192.168.0.50", "", "", "Lector")]
    lineas = dcp.comparar([dcp.Esperado("Servo_X", "servo", "192.168.0.40")], red)
    assert lineas[0].startswith("0 de 1") and lineas[1].startswith("DUPLICADO Servo_X: 2 equipos")
    assert "  'camara'  MAC 00:1b:1b:aa:bb:03  Lector  IP 192.168.0.50" in lineas


# --------------------------------------------------------------------------- seguridad y herramienta
def test_el_codigo_no_cambia_la_ip_ni_restablece_de_fabrica():
    prohibido = ("set_ip_address", "reset_to_factory", "factory_reset")
    hallados = [f"{archivo.relative_to(FUENTES)}: {texto}" for archivo in FUENTES.rglob("*.py")
                for texto in prohibido if texto in archivo.read_text(encoding="utf-8")]
    assert hallados == []


def test_sin_la_libreria_el_error_dice_como_instalarla():
    with pytest.raises(ErrorTia, match="pip install pnio-dcp"):
        dcp._importar("modulo_que_no_esta_instalado")


def test_herramienta_tia_dcp_exige_la_tarjeta_y_respeta_solo_lectura():
    servidor, ctx = crear_servidor()
    try:
        with pytest.raises(Exception, match="necesita el parámetro `ip_local`"):
            asyncio.run(servidor.call_tool("tia_dcp", {"action": "buscar"}))
        ctx.solo_lectura = True
        with pytest.raises(Exception, match="SOLO LECTURA"):
            asyncio.run(servidor.call_tool("tia_dcp", {"action": "asignar_nombre", "ip_local": "192.168.0.100",
                                                       "mac": VARIADOR, "nombre": "variador-bomba"}))
    finally:
        ctx.ejecutor.cerrar()

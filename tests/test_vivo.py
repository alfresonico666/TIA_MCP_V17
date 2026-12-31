"""Valores en vivo por la API web del CPU: solo lectura, con un CPU simulado (ninguna prueba abre una conexión)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path

import pytest

from tia_mcp.configuracion import Configuracion
from tia_mcp.errores import EntradaInvalida, OperacionTiaFallida
from tia_mcp.servidor import crear_servidor
from tia_mcp.vivo import cliente, protocolo

FUENTES = Path(__file__).resolve().parents[1] / "src" / "tia_mcp"
CLAVE = "clave-de-lectura-7"
HUELLA = cliente.huella(b"certificado del CPU simulado")

# Los únicos métodos de la API web que este servidor puede pedir. Añadir uno aquí es una decisión del usuario.
SOLO_ESTOS = {"Api.Login", "Api.Logout", "Api.Version", "Api.Browse", "Api.GetPermissions",
              "PlcProgram.Browse", "PlcProgram.Read", "Plc.ReadOperatingMode"}
# Familias de métodos de la API web (manual «Web server» de Siemens): lo que no sea de `SOLO_ESTOS` no se nombra.
FAMILIAS = ("Alarms|Api|DataLogs|DiagnosticBuffer|Failsafe|Files|Modules|Plc|PlcProgram|Project|Syslog|WebApp|"
            "WebServer")
OFRECE = [*sorted(SOLO_ESTOS), "PlcProgram.Write", "Plc.RequestChangeOperatingMode", "Api.Ping"]


class CpuSimulado:
    """Contesta como el servidor web de un CPU y anota todo lo que le llega."""
    SESION = "sesion-de-prueba"

    def __init__(self, permisos: tuple[str, ...] = ("read_value", "read_diagnostics")) -> None:
        self.permisos = permisos
        self.metodos: list[str] = []
        self.sesion_abierta = False
        self.valores = {'"PB_Marcha"': False, '"DB_HMI".Estacion.Marcha': True, '"DB_HMI".Estacion.Piezas': 42,
                        '"DB_HMI".Estacion.T_Ciclo': 3000, '"DB_HMI".Estacion.Nombre': "Banda", '"DB_HMI".Nivel': None}

    def __call__(self, cuerpo: bytes, cabeceras: dict[str, str]) -> bytes:
        llamadas = json.loads(cuerpo)
        self.metodos += [llamada["method"] for llamada in llamadas]
        con_sesion = self.sesion_abierta and cabeceras.get("X-Auth-Token") == self.SESION
        return json.dumps([{"jsonrpc": "2.0", "id": llamada["id"], **self._contestar(llamada, con_sesion)}
                           for llamada in llamadas]).encode()

    def _contestar(self, llamada: dict, con_sesion: bool) -> dict:
        metodo, parametros = llamada["method"], llamada.get("params", {})
        if metodo == "Api.Version":
            return {"result": 2.9}
        if metodo == "Api.Browse":
            return {"result": [{"name": nombre} for nombre in OFRECE]}
        if metodo == "Api.Login":
            if (parametros["user"], parametros["password"]) != ("lectura", CLAVE):
                return _error(100, "Login failed")
            self.sesion_abierta = True
            return {"result": {"token": self.SESION}}
        if metodo == "Api.Logout":
            self.sesion_abierta = False
            return {"result": True}
        if metodo == "Api.GetPermissions":
            return {"result": [{"name": permiso} for permiso in self.permisos] if con_sesion else []}
        if not con_sesion:
            return _error(2, "Permission denied")
        if metodo == "Plc.ReadOperatingMode":
            return {"result": "run"} if "read_diagnostics" in self.permisos else _error(2, "Permission denied")
        if "read_value" not in self.permisos:
            return _error(2, "Permission denied")
        if metodo == "PlcProgram.Read":
            variable = parametros["var"]
            return {"result": self.valores[variable]} if variable in self.valores else _error(
                200, "Address does not exist")
        if metodo == "PlcProgram.Browse":
            return {"result": _HIJOS.get(parametros.get("var", ""), [])}
        return _error(-32601, "Method not found")


_HIJOS = {
    "": [{"name": "DB_HMI", "has_children": True, "db_number": 2, "datatype": "datablock"},
         {"name": "PB_Marcha", "address": "%I0.0", "area": "I", "datatype": "bool"}],
    '"DB_HMI".Estacion': [
        {"name": "Marcha", "db_number": 2, "datatype": "bool"},
        {"name": "Nombre", "db_number": 2, "datatype": "string", "max_length": 20},
        {"name": "Ultimas piezas", "db_number": 2, "datatype": "int",
         "array_dimensions": [{"start_index": 0, "count": 3}]}],
}


def _error(codigo: int, mensaje: str) -> dict:
    return {"error": {"code": codigo, "message": mensaje}}


def _texto(respuesta) -> str:
    contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
    return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)


# --------------------------------------------------------------------------- seguridad
def test_solo_existen_metodos_que_leen():
    """Regla no negociable: por el servidor web no se escribe un valor ni se cambia el modo del CPU."""
    assert protocolo.METODOS == SOLO_ESTOS
    for metodo in ("PlcProgram.Write", "Plc.RequestChangeOperatingMode", "Files.Delete", "Api.ChangePassword"):
        with pytest.raises(ValueError, match="solo lee"):
            protocolo.llamada(1, metodo)


def test_el_codigo_no_nombra_ningun_otro_metodo_de_la_api_web():
    """Ni por descuido: en todo el servidor no aparece el nombre de un método que no sea de lectura."""
    patron = re.compile(rf"\b(?:{FAMILIAS})\.[A-Z][A-Za-z]+")
    nombrados = {metodo for archivo in FUENTES.rglob("*.py")
                 for metodo in patron.findall(archivo.read_text(encoding="utf-8"))}
    assert nombrados == SOLO_ESTOS


def test_las_consultas_solo_piden_lectura_y_cierran_la_sesion():
    cpu = CpuSimulado()
    cliente.estado(cpu, "lectura", CLAVE)
    cliente.explorar(cpu, "lectura", CLAVE, "DB_HMI.Estacion")
    cliente.leer(cpu, "lectura", CLAVE, ["PB_Marcha"])
    assert set(cpu.metodos) == SOLO_ESTOS       # y el CPU ofrecía escribir y cambiar el modo
    assert cpu.metodos[-1] == "Api.Logout" and not cpu.sesion_abierta


def test_un_usuario_que_puede_escribir_se_rechaza_sin_leer_nada():
    cpu = CpuSimulado(permisos=("read_value", "write_value", "change_operating_mode"))
    with pytest.raises(EntradaInvalida, match="solo lectura") as fallo:
        cliente.leer(cpu, "lectura", CLAVE, ["PB_Marcha"])
    assert "write_value (escribir variables)" in str(fallo.value)
    assert "change_operating_mode (cambiar RUN/STOP)" in str(fallo.value)
    assert "PlcProgram.Read" not in cpu.metodos
    assert cpu.metodos[-1] == "Api.Logout" and not cpu.sesion_abierta


def test_la_contrasena_no_sale_en_respuestas_ni_en_errores(monkeypatch):
    cpu = CpuSimulado()
    with pytest.raises(EntradaInvalida, match="TIA_MCP_WEB_CLAVE") as fallo:
        cliente.estado(cpu, "lectura", "otra-clave-9")
    assert cpu.metodos[-1] == "Api.Login"       # sin sesión no hay nada que cerrar ni que leer
    monkeypatch.setenv("TIA_MCP_WEB_USUARIO", "lectura")
    monkeypatch.setenv("TIA_MCP_WEB_CLAVE", CLAVE)
    config = Configuracion.desde_entorno()
    assert (config.usuario_web, config.clave_web) == ("lectura", CLAVE)
    textos = [str(fallo.value), repr(config), cliente.estado(cpu, "lectura", CLAVE),
              cliente.leer(cpu, "lectura", CLAVE, ["PB_Marcha", "No_Existe"])]
    assert not [texto for texto in textos if CLAVE in texto or "otra-clave-9" in texto]


def test_huella_del_certificado_y_direccion_del_cpu():
    assert re.fullmatch(r"([0-9A-F]{2}:){31}[0-9A-F]{2}", HUELLA)
    assert cliente.misma_huella(HUELLA, HUELLA.replace(":", " ").lower())
    assert not cliente.misma_huella(HUELLA, cliente.huella(b"otro certificado"))
    with pytest.raises(OperacionTiaFallida, match="ningún certificado"):
        cliente.huella(None)
    # Lo que no es una IP de red local se rechaza antes de abrir ninguna conexión.
    for mala in ("plc.ejemplo.com", "https://192.168.0.1", "192.168.0.1:8443", "8.8.8.8"):
        with pytest.raises(EntradaInvalida, match=r"dirección IP|red local"):
            cliente.certificado(mala)
        with pytest.raises(EntradaInvalida, match=r"dirección IP|red local"), cliente.conexion(mala, HUELLA):
            pass


# --------------------------------------------------------------------------- consultas
def test_estado_dice_que_puede_el_usuario():
    texto = cliente.estado(CpuSimulado(), "lectura", CLAVE)
    assert "API web versión 2.9" in texto and "Modo de operación: RUN" in texto
    assert "Usuario web: lectura (permisos: read_diagnostics, read_value)" in texto
    assert "Leer variables (web_leer): sí" in texto and "Explorar variables (web_explorar): sí" in texto
    sin_leer = cliente.estado(CpuSimulado(permisos=("read_diagnostics",)), "lectura", CLAVE)
    assert "Leer variables (web_leer): no: al usuario web le falta el permiso read_value" in sin_leer
    sin_diagnostico = cliente.estado(CpuSimulado(permisos=("read_value",)), "lectura", CLAVE)
    assert "Modo de operación: no disponible: al usuario web le falta el permiso read_diagnostics" in sin_diagnostico


def test_explorar_da_los_nombres_listos_para_leer():
    cpu = CpuSimulado()
    raiz = cliente.explorar(cpu, "lectura", CLAVE)
    assert "Bloques de datos y variables del CPU (2)" in raiz
    assert '"DB_HMI"  [tipo=datablock, db=2, miembros=sí]' in raiz
    assert '"PB_Marcha"  [tipo=bool, direccion=%I0.0]' in raiz
    miembros = cliente.explorar(cpu, "lectura", CLAVE, "DB_HMI.Estacion")
    assert '"DB_HMI".Estacion.Marcha  [tipo=bool, db=2]' in miembros
    assert '"DB_HMI".Estacion.Nombre  [tipo=string, db=2, largo=20]' in miembros
    assert '"DB_HMI".Estacion."Ultimas piezas"  [tipo=int, db=2, arreglo=0..2]' in miembros


def test_leer_da_cada_valor_y_el_motivo_de_la_que_no_se_pudo():
    cpu = CpuSimulado()
    texto = cliente.leer(cpu, "lectura", CLAVE, ["PB_Marcha", "DB_HMI.Estacion.Marcha", "DB_HMI.Estacion.Piezas",
                                                 '"DB_HMI".Estacion.Nombre', "DB_HMI.Nivel", "No_Existe"])
    for linea in ('"PB_Marcha" = FALSE', '"DB_HMI".Estacion.Marcha = TRUE', '"DB_HMI".Estacion.Piezas = 42',
                  "\"DB_HMI\".Estacion.Nombre = 'Banda'", '"DB_HMI".Nivel = (sin valor válido)'):
        assert linea in texto
    assert '"No_Existe": NO LEÍDA' in texto and "web_explorar" in texto and "error 200" in texto
    assert cpu.metodos.count("PlcProgram.Read") == 6 and cpu.metodos.count("Api.Login") == 1
    with pytest.raises(EntradaInvalida, match="por nombre"):
        cliente.leer(cpu, "lectura", CLAVE, ["%MW10"])
    with pytest.raises(EntradaInvalida, match="máximo"):
        cliente.leer(cpu, "lectura", CLAVE, ["A"] * 51)
    with pytest.raises(EntradaInvalida, match="Falta `variables`"):
        cliente.leer(cpu, "lectura", CLAVE, [])


def test_respuestas_que_no_son_de_la_api():
    with pytest.raises(OperacionTiaFallida, match=r"V4\.5"):
        protocolo.respuestas(b"<html>404</html>")
    with pytest.raises(OperacionTiaFallida, match="rechazó la petición"):
        protocolo.respuestas(b'{"jsonrpc": "2.0", "id": null, "error": {"code": -32700, "message": "Parse error"}}')
    sola = protocolo.respuestas(b'{"jsonrpc": "2.0", "id": 1, "result": true}')
    assert sola[1].correcta and sola[1].valor() is True
    assert not protocolo.SIN_RESPUESTA.correcta


# --------------------------------------------------------------------------- herramienta
def test_herramienta_tia_online_lee_por_el_servidor_web(monkeypatch):
    cpu = CpuSimulado()
    conexiones: list[tuple[str, str]] = []

    @contextlib.contextmanager
    def conexion(ip: str, esperada: str):
        conexiones.append((ip, esperada))
        yield cpu

    monkeypatch.setattr(cliente, "certificado", lambda ip: HUELLA)
    monkeypatch.setattr(cliente, "conexion", conexion)
    monkeypatch.setenv("TIA_MCP_WEB_USUARIO", "lectura")
    monkeypatch.setenv("TIA_MCP_WEB_CLAVE", CLAVE)
    servidor, ctx = crear_servidor()

    def llamar(**argumentos) -> str:
        return _texto(asyncio.run(servidor.call_tool("tia_online", argumentos)))

    try:
        with pytest.raises(Exception, match="necesita el parámetro `ip`"):
            llamar(action="web_leer", variables=["PB_Marcha"])
        # Sin huella confirmada: solo se enseña el certificado; no se abre sesión ni viaja la contraseña.
        primera = llamar(action="web_leer", ip="192.168.0.1", variables=["PB_Marcha"])
        assert HUELLA in primera and "no se envió ningún usuario" in primera
        assert conexiones == [] and cpu.metodos == []
        assert "Modo de operación: RUN" in llamar(action="web_estado", ip="192.168.0.1", huella=HUELLA)
        assert '"DB_HMI"' in llamar(action="web_explorar", ip="192.168.0.1", huella=HUELLA)
        assert '"PB_Marcha" = FALSE' in llamar(action="web_leer", ip="192.168.0.1", huella=HUELLA,
                                               variables=["PB_Marcha"])
        assert conexiones == [("192.168.0.1", HUELLA)] * 3
        herramienta = next(h for h in asyncio.run(servidor.list_tools()) if h.name == "tia_online")
        assert set(herramienta.input_schema["properties"]) == {     # ninguno lleva una contraseña
            "action", "pid", "plc", "carpeta", "ip", "huella", "variable", "variables"}
    finally:
        ctx.ejecutor.cerrar()

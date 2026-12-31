"""Sesión que aguanta que TIA se cierre solo, guardar antes de importar HMI y presupuesto por respuesta (sin TIA)."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from tia_mcp import formato, vigilancia
from tia_mcp.configuracion import PRESUPUESTO_POR_DEFECTO, Configuracion
from tia_mcp.errores import ErrorTia, TiaNoConectado
from tia_mcp.openness import hmi, proyecto
from tia_mcp.openness.sesion import PROCESO_TIA, SesionTia
from tia_mcp.seguridad import GuardiaRutas
from tia_mcp.servidor import crear_servidor


# --------------------------------------------------------------------------- simulados
class Proyecto:
    def __init__(self, ap17: str, modificado: bool = False) -> None:
        self.Path = SimpleNamespace(FullName=ap17)
        self.Name, self.modificado, self.guardado = Path(ap17).stem, modificado, False

    def GetAttribute(self, nombre: str) -> bool:
        assert nombre == "IsModified"
        return self.modificado

    def Save(self) -> None:
        self.guardado, self.modificado = True, False


class Abiertos(list):
    """`TiaPortal.Projects`: los proyectos abiertos, con `Count` y `Open` como en Openness."""
    @property
    def Count(self) -> int:
        return len(self)

    def Open(self, archivo: str, _credenciales: None, _modo: str) -> Proyecto:
        self.append(Proyecto(archivo))
        return self[-1]


class Tia:
    """Un TIA que se puede cerrar solo: desde entonces toda llamada falla, como pasa con Openness."""
    def __init__(self, modo: str, pid: int) -> None:
        self.modo, self.pid, self.vivo, self.abiertos = modo, pid, True, Abiertos()

    @property
    def Projects(self) -> Abiertos:
        if not self.vivo:
            raise RuntimeError("Access to a disposed object")
        return self.abiertos

    def GetCurrentProcess(self) -> SimpleNamespace:
        return SimpleNamespace(Id=self.pid)

    def Dispose(self) -> None:
        self.vivo = False


class Portal:
    """`Siemens.Engineering.TiaPortal`: inicia instancias y dice cuáles tiene abiertas el usuario."""
    def __init__(self) -> None:
        self.iniciados: list[Tia] = []
        self.del_usuario: list[Tia] = []

    def __call__(self, modo: str) -> Tia:
        self.iniciados.append(Tia(modo, 1000 + len(self.iniciados)))
        return self.iniciados[-1]

    def GetProcesses(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(Id=tia.pid, Attach=lambda tia=tia: tia) for tia in self.del_usuario]


class Procesos:
    """`System.Diagnostics.Process`: los procesos que siguen abiertos aunque su TIA ya no responda."""
    def __init__(self) -> None:
        self.abiertos: dict[int, SimpleNamespace] = {}
        self.terminados: list[int] = []

    def dejar_abierto(self, pid: int, nombre: str = PROCESO_TIA) -> None:
        self.abiertos[pid] = SimpleNamespace(ProcessName=nombre, Kill=lambda: self.terminados.append(pid),
                                             WaitForExit=lambda _ms: True)

    def GetProcessById(self, pid: int) -> SimpleNamespace:
        return self.abiertos[pid]           # sin ese PID lanza, como hace .NET


class Sesion(SesionTia):
    """La sesión de verdad sobre un Openness simulado."""
    def __init__(self, carpeta: Path) -> None:
        super().__init__(Configuracion.desde_entorno(), GuardiaRutas((str(carpeta),)))
        self.portal, self.procesos = Portal(), Procesos()

    @property
    def eng(self) -> SimpleNamespace:
        return SimpleNamespace(TiaPortal=self.portal, ImportOptions=SimpleNamespace(Override="reemplazar"),
                               TiaPortalMode=SimpleNamespace(WithUserInterface="con", WithoutUserInterface="sin"),
                               ProjectOpenMode=SimpleNamespace(Primary="normal", Secondary="lectura"))

    @property
    def sis(self) -> SimpleNamespace:
        return SimpleNamespace(FileInfo=str, DirectoryInfo=str, Process=self.procesos)


def _ap17(carpeta: Path) -> Path:
    ap17 = carpeta / "Linea 1" / "Linea 1.ap17"
    ap17.parent.mkdir()
    ap17.touch()
    return ap17


@pytest.fixture
def s(tmp_path):
    """Un proyecto abierto en un TIA sin interfaz que inició el servidor."""
    sesion = Sesion(tmp_path)
    sesion.conectar(con_interfaz=False, nueva_instancia=True)
    ap17 = _ap17(tmp_path)
    proyecto.abrir(sesion, str(ap17))
    return SimpleNamespace(sesion=sesion, ap17=ap17, portal=sesion.portal, tia=sesion.portal.iniciados[0])


@pytest.fixture
def del_usuario(tmp_path):
    """El mismo proyecto, con cambios sin guardar, abierto en el TIA del usuario; el servidor solo se adjunta."""
    sesion, tia = Sesion(tmp_path), Tia("con", 77)
    tia.abiertos.append(Proyecto(str(_ap17(tmp_path)), modificado=True))
    sesion.portal.del_usuario.append(tia)
    sesion.conectar()
    return SimpleNamespace(sesion=sesion, tia=tia, portal=sesion.portal)


# --------------------------------------------------------------------------- TIA se cierra solo
def test_tia_que_se_cierra_solo_se_inicia_de_nuevo_y_reabre_el_proyecto(s):
    assert proyecto.reanudar(s.sesion) is None                  # sigue vivo: nada que hacer
    s.tia.vivo = False
    aviso = proyecto.reanudar(s.sesion)
    assert aviso and str(s.ap17) in aviso and "último guardado" in aviso
    nuevo = s.portal.iniciados[1]
    assert nuevo.modo == "sin" and s.sesion.conectado and s.sesion.pid_propio == nuevo.pid
    assert Path(s.sesion.proyecto.Path.FullName) == s.ap17
    assert "TIA se cerró solo" in vigilancia.bitacora(s.ap17)[-1]
    assert proyecto.reanudar(s.sesion) is None and len(s.portal.iniciados) == 2      # lo dice una sola vez


def test_si_no_puede_reabrir_el_proyecto_lo_dice_sin_lanzar(s):
    s.tia.vivo = False
    s.ap17.unlink()
    aviso = proyecto.reanudar(s.sesion)
    assert aviso and "no pudo reabrir" in aviso and s.sesion.conectado and not s.sesion.hay_proyecto


def test_un_tia_sin_ventana_que_deja_de_responder_se_termina_antes_de_iniciar_otro(s):
    s.tia.vivo = False
    s.sesion.procesos.dejar_abierto(s.tia.pid)
    aviso = proyecto.reanudar(s.sesion)
    assert aviso and "reabrió" in aviso and s.sesion.procesos.terminados == [s.tia.pid]


def test_un_pid_que_ahora_es_de_otro_programa_no_se_toca(s):
    s.tia.vivo = False
    s.sesion.procesos.dejar_abierto(s.tia.pid, "notepad")
    aviso = proyecto.reanudar(s.sesion)
    assert aviso and "reabrió" in aviso and not s.sesion.procesos.terminados


def test_un_tia_con_ventana_que_deja_de_responder_no_se_toca(tmp_path):
    sesion = Sesion(tmp_path)
    sesion.conectar(con_interfaz=True, nueva_instancia=True)
    tia = sesion.portal.iniciados[0]
    tia.vivo = False
    sesion.procesos.dejar_abierto(tia.pid)
    aviso = proyecto.reanudar(sesion)
    assert aviso and "no se toca" in aviso
    assert not sesion.procesos.terminados and len(sesion.portal.iniciados) == 1 and not sesion.conectado


def test_el_tia_del_usuario_no_se_inicia_de_nuevo(del_usuario):
    del_usuario.tia.vivo = False
    aviso = proyecto.reanudar(del_usuario.sesion)
    assert aviso and "TIA del usuario" in aviso
    assert not del_usuario.sesion.conectado and not del_usuario.portal.iniciados


def test_la_llamada_que_descubre_el_cierre_lo_dice_y_la_siguiente_funciona(s, tmp_path):
    _, ctx = crear_servidor(replace(Configuracion.desde_entorno(), dir_trabajo=tmp_path / "trabajo"))
    ctx.sesion = s.sesion

    def abiertos() -> int:
        return ctx.sesion.tia.Projects.Count

    try:
        s.tia.vivo = False
        with pytest.raises(ToolError, match=r"TIA se cerró solo.*reabrió.*Repite la llamada"):
            asyncio.run(ctx.ejecutar(abiertos))
        assert asyncio.run(ctx.ejecutar(abiertos)) == "1"
    finally:
        ctx.ejecutor.cerrar()


def test_un_rechazo_que_cierra_tia_informa_del_rechazo_y_de_la_reapertura(s, tmp_path):
    _, ctx = crear_servidor(replace(Configuracion.desde_entorno(), dir_trabajo=tmp_path / "trabajo"))
    ctx.sesion = s.sesion

    def importar_algo_que_tia_rechaza() -> None:
        s.tia.vivo = False
        raise ErrorTia("TIA rechazó la importación de pantalla: invalid name for a system function")

    try:
        with pytest.raises(ToolError, match=r"(?s)invalid name for a system function.*TIA se cerró solo.*reabrió"):
            asyncio.run(ctx.ejecutar(importar_algo_que_tia_rechaza))
    finally:
        ctx.ejecutor.cerrar()
    assert s.sesion.conectado and s.sesion.hay_proyecto


# --------------------------------------------------------------------------- cerrar y desconectar sin TIA
def test_cerrar_no_falla_si_tia_ya_no_esta(s):
    s.sesion.vigilancia.de(s.ap17).respaldo = "algo"
    s.tia.vivo = False
    respuesta = proyecto.cerrar(s.sesion)
    assert "ya se había cerrado" in respuesta and str(s.ap17) in respuesta
    assert s.sesion.vigilancia.de(s.ap17).respaldo == ""
    assert proyecto.reanudar(s.sesion) is None and len(s.portal.iniciados) == 1     # no se inicia otro para cerrarlo


def test_cerrar_guardando_dice_que_ya_no_se_pudo_guardar(s):
    s.tia.vivo = False
    with pytest.raises(ErrorTia, match="No se pudo guardar"):
        proyecto.cerrar(s.sesion, guardar_cambios=True)
    assert len(s.portal.iniciados) == 1


def test_desconectar_no_falla_si_tia_ya_no_esta(s):
    s.tia.vivo = False
    proyecto.exigir_sin_cambios_pendientes(s.sesion)            # lo que hace la herramienta antes de desconectar
    assert "ya se había cerrado" in s.sesion.desconectar()
    assert s.sesion.desconectar() == "No había conexión." and len(s.portal.iniciados) == 1
    with pytest.raises(TiaNoConectado):
        _ = s.sesion.tia


# --------------------------------------------------------------------------- guardar antes de importar HMI
def _panel(guardado_al_importar: list[bool], trabajo: Proyecto) -> SimpleNamespace:
    def importar(_origen: str, _opcion: str) -> None:
        guardado_al_importar.append(trabajo.guardado)
    return SimpleNamespace(ImportScreenGlobalElements=importar)


def test_antes_de_importar_hmi_se_guarda_en_el_tia_que_inicio_el_servidor(s, tmp_path, monkeypatch):
    monkeypatch.setattr(hmi.tempfile, "gettempdir", lambda: str(tmp_path))
    trabajo, guardado_al_importar = s.sesion.proyecto, []
    panel = _panel(guardado_al_importar, trabajo)
    trabajo.modificado = True
    hmi.importar(s.sesion, panel, "global", "<x/>")
    assert guardado_al_importar == [True] and "antes de una importación HMI" in vigilancia.bitacora(s.ap17)[-1]
    trabajo.guardado = False                                    # sin cambios pendientes no hay nada que guardar
    hmi.importar(s.sesion, panel, "global", "<x/>")
    assert guardado_al_importar == [True, False]


def test_en_el_tia_del_usuario_no_se_guarda_por_el(del_usuario, tmp_path, monkeypatch):
    monkeypatch.setattr(hmi.tempfile, "gettempdir", lambda: str(tmp_path))
    trabajo, guardado_al_importar = del_usuario.sesion.proyecto, []
    hmi.importar(del_usuario.sesion, _panel(guardado_al_importar, trabajo), "global", "<x/>")
    assert guardado_al_importar == [False] and trabajo.modificado


# --------------------------------------------------------------------------- presupuesto por respuesta
LARGA = "\n".join(f"línea {n}" for n in range(200))


def test_una_respuesta_dentro_del_presupuesto_no_se_toca(tmp_path):
    entera = tmp_path / "respuesta.txt"
    assert formato.dentro_del_presupuesto("corta", 100, entera) == "corta"
    assert formato.dentro_del_presupuesto(LARGA, 0, entera) == LARGA        # 0 = sin tope
    assert not entera.exists()


def test_una_respuesta_que_se_pasa_se_corta_en_una_linea_y_queda_entera_en_un_archivo(tmp_path):
    entera = tmp_path / "respuestas" / "tia_x_leer.txt"
    cuerpo, aviso = formato.dentro_del_presupuesto(LARGA, 300, entera).split("\n\nAVISO: ")
    assert 150 <= len(cuerpo) <= 300 and LARGA.startswith(cuerpo) and LARGA[len(cuerpo)] == "\n"
    assert str(entera) in aviso and entera.read_text(encoding="utf-8") == LARGA


def test_toda_respuesta_de_herramienta_pasa_por_el_presupuesto(tmp_path):
    _, ctx = crear_servidor(replace(Configuracion.desde_entorno(), dir_trabajo=tmp_path, presupuesto_respuesta=300))
    try:
        respuesta = asyncio.run(ctx.ejecutar(LARGA.splitlines, "tia_x", "listar"))
    finally:
        ctx.ejecutor.cerrar()
    assert "AVISO: respuesta recortada" in respuesta and len(respuesta) < 600
    assert (tmp_path / "respuestas" / "tia_x_listar.txt").read_text(encoding="utf-8") == LARGA


@pytest.mark.parametrize(("herramienta", "accion"),
                         [("tia_programar", "ayuda_kop"), ("tia_programar", "ayuda_ob"), ("tia_hmi", "ayuda")])
def test_las_ayudas_fijas_caben_en_el_presupuesto(herramienta, accion):
    servidor, ctx = crear_servidor()
    try:
        respuesta = asyncio.run(servidor.call_tool(herramienta, {"action": accion}))
    finally:
        ctx.ejecutor.cerrar()
    contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
    texto = "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)
    assert 0 < len(texto) < PRESUPUESTO_POR_DEFECTO // 2 and "AVISO: respuesta recortada" not in texto


def test_terminar_un_tia_que_ya_se_estaba_cerrando():
    """Visto en TIA real: Windows contesta "Acceso denegado" a Kill si el proceso ya va de salida."""
    def negado() -> None:
        raise OSError("Acceso denegado")

    proyecto._terminar(SimpleNamespace(Kill=negado, WaitForExit=lambda _ms: True))
    with pytest.raises(ErrorTia, match="sigue abierto"):
        proyecto._terminar(SimpleNamespace(Kill=negado, WaitForExit=lambda _ms: False))

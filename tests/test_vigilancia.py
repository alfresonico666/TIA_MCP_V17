"""Red de seguridad de la sesión: respaldo antes del primer cambio, bitácora y cambios ajenos (sin TIA)."""
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from tia_mcp import vigilancia
from tia_mcp.errores import ErrorTia, OperacionTiaFallida
from tia_mcp.openness import programacion, proyecto, vigilar
from tia_mcp.servidor import crear_servidor
from tia_mcp.vigilancia import NUEVO, CambioAjeno, Vigilancia


# --------------------------------------------------------------------------- simulados
class Objeto:
    """Un bloque o un UDT: su nombre y la fecha de su último cambio."""
    def __init__(self, nombre: str, sello: str = "01/12/2026 10:00:00") -> None:
        self.Name, self.sello = nombre, sello

    def GetAttribute(self, nombre: str) -> str:
        assert nombre == "ModifiedDate"
        return self.sello

    def Delete(self) -> None:
        self.Name = f"(borrado) {self.Name}"


class Proyecto:
    def __init__(self, ap17: Path, modificado: bool = False) -> None:
        self.Path = SimpleNamespace(FullName=str(ap17))
        self.modificado, self.guardado, self.cerrado = modificado, False, False

    def GetAttribute(self, nombre: str) -> bool:
        assert nombre == "IsModified"
        return self.modificado

    def Save(self) -> None:
        self.guardado, self.modificado = True, False

    def Close(self) -> None:
        self.cerrado = True


def _plc(bloques=(), udt=()):
    return SimpleNamespace(Name="PLC_1", BlockGroup=SimpleNamespace(Blocks=list(bloques), Groups=[]),
                           TypeGroup=SimpleNamespace(Types=list(udt), Groups=[]))


@pytest.fixture
def e(tmp_path, monkeypatch):
    """Un proyecto que ya existía, abierto en un TIA que inició el servidor, con dos bloques y un UDT."""
    ap17 = tmp_path / "Linea 1" / "Linea 1.ap17"
    plc = _plc([Objeto("FB_Motor"), Objeto("Main")], [Objeto("UDT_Motor")])
    sesion = SimpleNamespace(proyecto=Proyecto(ap17), vigilancia=Vigilancia(), pid_propio=4321, conectado=True,
                             perdida=lambda: None,
                             config=SimpleNamespace(respaldo_automatico=True, dir_trabajo=tmp_path / "trabajo"),
                             olvidar_proyecto=lambda: None)
    archivados: list[str] = []

    def archivar(_sesion, carpeta: str, nombre: str) -> str:
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        (Path(carpeta) / f"{nombre}.zap17").write_bytes(b"zap")
        archivados.append(nombre)
        return "archivado"

    monkeypatch.setattr(vigilar, "archivar", archivar)
    monkeypatch.setattr(vigilar.hardware, "plcs", lambda _sesion: [(None, plc)])
    return SimpleNamespace(sesion=sesion, plc=plc, ap17=ap17, archivados=archivados,
                           respaldos=tmp_path / "_mcp" / "Linea 1" / "respaldos")


# --------------------------------------------------------------------------- rutas, rotación y bitácora
def test_la_carpeta_del_servidor_va_junto_a_la_del_proyecto():
    ap17 = Path("C:/x/_copias/Línea 1/Línea 1.ap17")
    assert vigilancia.carpeta_de(ap17) == Path("C:/x/_copias/_mcp/Línea 1")
    assert vigilancia.nombre_respaldo(ap17, datetime(2026, 12, 25, 9, 5, 7)) == "L_nea_1_20261225_090507"


def test_solo_sobran_los_respaldos_automaticos_mas_antiguos(tmp_path):
    ap17 = tmp_path / "P" / "P.ap17"
    carpeta = vigilancia.carpeta_respaldos(ap17)
    carpeta.mkdir(parents=True)
    for dia in range(1, 13):
        (carpeta / f"P_202612{dia:02d}_080000.zap17").write_bytes(b"")
    (carpeta / "antes_de_la_puesta_en_marcha.zap17").write_bytes(b"")       # lo dejó el usuario: no cuenta
    assert [a.name for a in vigilancia.sobrantes(ap17)] == ["P_20261201_080000.zap17", "P_20261202_080000.zap17"]
    assert len(vigilancia.respaldos(ap17)) == 12
    assert vigilancia.sobrantes(tmp_path / "Otro" / "Otro.ap17") == []


def test_bitacora_una_linea_por_cambio(tmp_path):
    ap17 = tmp_path / "P" / "P.ap17"
    assert vigilancia.bitacora(ap17) == []
    vigilancia.anotar(ap17, "tia_tags crear | Tabla 'Banco':\n   4 creados", datetime(2026, 12, 25, 8, 0, 0))
    vigilancia.anotar(ap17, "x" * 900)
    lineas = vigilancia.bitacora(ap17)
    assert lineas[0] == "2026-12-25 08:00:00 | tia_tags crear | Tabla 'Banco': 4 creados"
    assert len(lineas[1]) == len("2026-12-25 08:00:00 | ") + 300
    assert vigilancia.bitacora(ap17, limite=1) == lineas[1:]
    (tmp_path / "Q").mkdir()
    (tmp_path / "_mcp" / "Q").write_text("no es una carpeta")
    vigilancia.anotar(tmp_path / "Q" / "Q.ap17", "no se puede escribir, pero no interrumpe")


# --------------------------------------------------------------------------- respaldo antes del primer cambio
def test_el_primer_cambio_archiva_el_proyecto_una_sola_vez(e):
    aviso = vigilar.antes_del_primer_cambio(e.sesion)
    archivo = e.respaldos / f"{e.archivados[0]}.zap17"
    assert archivo.is_file() and str(archivo) in aviso and e.archivados[0].startswith("Linea_1_2")
    assert vigilar.antes_del_primer_cambio(e.sesion) is None and len(e.archivados) == 1
    estado = e.sesion.vigilancia.de(e.ap17)
    assert estado.previos == {"PLC_1/FB_Motor", "PLC_1/Main", "PLC_1/UDT_Motor"}
    assert "Primer cambio" in vigilancia.bitacora(e.ap17)[0] and str(archivo) in vigilar.resumen(e.sesion)


def test_no_se_archiva_lo_que_no_hace_falta(e):
    e.sesion.vigilancia.de(e.ap17).origen = NUEVO
    assert "se creó en esta sesión" in vigilar.antes_del_primer_cambio(e.sesion) and e.archivados == []
    e.sesion.vigilancia.olvidar(e.ap17)
    e.sesion.config.respaldo_automatico = False
    assert "TIA_MCP_RESPALDO_AUTOMATICO=0" in vigilar.antes_del_primer_cambio(e.sesion) and e.archivados == []


def test_sin_respaldo_no_hay_cambio(e, monkeypatch):
    def falla(*_):
        raise OperacionTiaFallida("TIA no pudo archivar: el proyecto está en uso")
    bueno = vigilar.archivar
    monkeypatch.setattr(vigilar, "archivar", falla)
    with pytest.raises(OperacionTiaFallida, match="no se cambió nada"):
        vigilar.antes_del_primer_cambio(e.sesion)
    monkeypatch.setattr(vigilar, "archivar", bueno)
    assert ".zap17" in vigilar.antes_del_primer_cambio(e.sesion)          # al repetir, lo vuelve a intentar


def test_al_archivar_se_quitan_solo_los_automaticos_que_sobran(e):
    e.respaldos.mkdir(parents=True)
    for dia in range(1, 12):
        (e.respaldos / f"Linea_1_202601{dia:02d}_080000.zap17").write_bytes(b"")
    (e.respaldos / "entrega_cliente.zap17").write_bytes(b"")
    vigilar.antes_del_primer_cambio(e.sesion)
    quedan = sorted(a.name for a in e.respaldos.iterdir())
    assert len(quedan) == 11 and "entrega_cliente.zap17" in quedan
    assert "Linea_1_20260101_080000.zap17" not in quedan and "Linea_1_20260103_080000.zap17" in quedan


def test_cambios_sin_guardar_del_usuario_en_su_propio_tia(e):
    e.sesion.pid_propio, e.sesion.proyecto.modificado = None, True
    with pytest.raises(CambioAjeno, match="cambios sin guardar"):
        vigilar.antes_del_primer_cambio(e.sesion)
    assert e.archivados == []
    e.sesion.pid_propio = 4321                      # en el TIA que inició el servidor no hay cambios de nadie más
    assert vigilar.antes_del_primer_cambio(e.sesion)


# --------------------------------------------------------------------------- no pisar lo ajeno
def test_lo_que_ya_estaba_se_lee_antes_de_escribir_encima(e):
    vigilar.antes_del_primer_cambio(e.sesion)
    motor, udt = e.plc.BlockGroup.Blocks[0], e.plc.TypeGroup.Types[0]
    for nombre in ("FB_Motor", "UDT_Motor"):
        with pytest.raises(CambioAjeno, match="no se ha leído"):
            vigilar.exigir_sobrescribibles(e.sesion, e.plc, [nombre])
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Que_No_Existe"])
    vigilar.visto(e.sesion, e.plc, motor)
    vigilar.visto(e.sesion, e.plc, udt)
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Motor", "UDT_Motor"])
    motor.sello = "25/12/2026 12:30:00"                                     # alguien lo cambió en TIA
    with pytest.raises(CambioAjeno, match="cambió en TIA"):
        vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Motor"])
    vigilar.visto(e.sesion, e.plc, motor)
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Motor"])


def test_lo_creado_en_la_sesion_y_el_uso_sin_herramientas_no_se_vigilan(e):
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Motor"])           # ningún cambio por las herramientas
    vigilar.antes_del_primer_cambio(e.sesion)
    e.plc.BlockGroup.Blocks.append(Objeto("FB_Creado_Ahora"))
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Creado_Ahora"])
    e.sesion.vigilancia.olvidar(e.ap17)                                     # proyecto cerrado: se empieza de cero
    assert e.sesion.vigilancia.de(e.ap17).previos is None


def test_compilar_no_parece_un_cambio_ajeno_pero_el_del_usuario_si(e):
    """Visto en TIA real: la compilación al final de una etapa cambia la fecha de lo recién importado."""
    motor, principal = e.plc.BlockGroup.Blocks
    vigilar.antes_del_primer_cambio(e.sesion)
    vigilar.vistos(e.sesion, e.plc, ["FB_Motor", "Main"])
    principal.sello = "02/12/2026 09:00:00"                 # lo tocó el usuario antes de compilar
    with vigilar.cambio_propio(e.sesion):
        motor.sello = principal.sello = "02/12/2026 10:00:00"
    vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["FB_Motor"])
    with pytest.raises(CambioAjeno, match="Main"):
        vigilar.exigir_sobrescribibles(e.sesion, e.plc, ["Main"])


def test_importar_exige_haber_leido_y_recuerda_lo_que_escribe(e, monkeypatch):
    respaldo = SimpleNamespace(respaldados=[], descartar=lambda: None, restaurar=list)
    monkeypatch.setattr(programacion.bloques, "RespaldoBloques", lambda *_: respaldo)
    monkeypatch.setattr(programacion, "compilar", lambda *_: SimpleNamespace(correcto=True, resumen=lambda: "0"))
    programador = object.__new__(programacion.Programador)
    programador._sesion, programador.sobrescribir_sin_leer = e.sesion, False
    importados: list[str] = []

    def importar(nombre: str):
        def hacerlo(_archivo):
            importados.append(nombre)
            existente = next((b for b in e.plc.BlockGroup.Blocks if b.Name == nombre), None)
            if existente is None:
                e.plc.BlockGroup.Blocks.append(Objeto(nombre, "25/12/2026 13:00:00"))
            else:
                existente.sello = "25/12/2026 13:00:00"
            return [nombre]
        return lambda: programador._importar(e.plc, [nombre], hacerlo, "codigo", ".scl", True, True)

    vigilar.antes_del_primer_cambio(e.sesion)
    with pytest.raises(CambioAjeno, match="FB_Motor"):
        importar("FB_Motor")()
    assert importados == []
    programador.sobrescribir_sin_leer = True                # el usuario pidió reemplazarlo entero
    assert "Importado: FB_Motor" in importar("FB_Motor")()
    programador.sobrescribir_sin_leer = False
    importar("FB_Motor")()                                  # lo escribió el servidor: ya lo conoce
    importar("FB_Nuevo")()
    e.plc.BlockGroup.Blocks[-1].sello = "25/12/2026 18:00:00"
    with pytest.raises(CambioAjeno, match="cambió en TIA"):
        importar("FB_Nuevo")()
    assert importados == ["FB_Motor", "FB_Motor", "FB_Nuevo"]


def test_borrar_pide_lo_mismo_que_escribir_encima(e, monkeypatch):
    monkeypatch.setattr(vigilar.hardware, "plc", lambda _sesion, _nombre=None: e.plc)
    servidor, ctx = crear_servidor()
    ctx.sesion = e.sesion
    motor, principal, udt = *e.plc.BlockGroup.Blocks, e.plc.TypeGroup.Types[0]

    def llamar(herramienta: str, **parametros) -> str:
        return _texto(asyncio.run(servidor.call_tool(herramienta, parametros)))

    try:
        with pytest.raises(ToolError, match=r"FB_Motor.*no se ha leído"):
            llamar("tia_programar", action="borrar_bloque", nombre="FB_Motor")
        with pytest.raises(ToolError, match=r"UDT_Motor.*no se ha leído"):
            llamar("tia_udt", action="borrar", nombre="UDT_Motor")
        assert (motor.Name, udt.Name) == ("FB_Motor", "UDT_Motor")
        respuesta = llamar("tia_programar", action="borrar_bloque", nombre="Main", sobrescribir=True)
        assert "Main borrado" in respuesta and "Estado anterior" in respuesta       # el aviso que quedó pendiente
        vigilar.visto(e.sesion, e.plc, motor)
        vigilar.visto(e.sesion, e.plc, udt)
        assert "borrado" in llamar("tia_programar", action="borrar_bloque", nombre="FB_Motor")
        assert "borrado" in llamar("tia_udt", action="borrar", nombre="UDT_Motor")
    finally:
        ctx.ejecutor.cerrar()
    assert [objeto.Name.startswith("(borrado)") for objeto in (motor, principal, udt)] == [True] * 3
    assert len(e.archivados) == 1


# --------------------------------------------------------------------------- cerrar y desconectar
def test_cerrar_no_descarta_los_cambios_del_usuario(e):
    del_usuario = e.sesion.proyecto
    e.sesion.pid_propio, del_usuario.modificado = None, True
    with pytest.raises(CambioAjeno, match="los descartaría"):
        proyecto.cerrar(e.sesion)
    assert not del_usuario.cerrado
    e.sesion.vigilancia.de(e.ap17).respaldo = "algo"
    assert "(guardado)" in proyecto.cerrar(e.sesion, guardar_cambios=True)
    assert del_usuario.guardado and del_usuario.cerrado and e.sesion.vigilancia.de(e.ap17).respaldo == ""
    propio = Proyecto(e.ap17, modificado=True)
    e.sesion.pid_propio, e.sesion.proyecto = 4321, propio
    assert "(sin guardar)" in proyecto.cerrar(e.sesion) and propio.cerrado


def test_desconectar_no_cierra_tia_con_cambios_sin_guardar(e):
    e.sesion.tia = SimpleNamespace(Projects=[Proyecto(e.ap17, modificado=True)])
    with pytest.raises(ErrorTia, match="se perderían"):
        proyecto.exigir_sin_cambios_pendientes(e.sesion)
    e.sesion.tia.Projects[0].modificado = False
    proyecto.exigir_sin_cambios_pendientes(e.sesion)
    e.sesion.pid_propio, e.sesion.tia.Projects[0].modificado = None, True       # el TIA del usuario no se cierra
    proyecto.exigir_sin_cambios_pendientes(e.sesion)


# --------------------------------------------------------------------------- por las herramientas
def _texto(respuesta) -> str:
    contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
    return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)


def test_la_bitacora_anota_los_cambios_y_no_las_lecturas(e):
    servidor, ctx = crear_servidor()
    ctx.sesion = e.sesion

    def cambio():
        ctx.exigir_escritura()
        return "Importado: FB_X\nerrores: 0"

    def rechazado():
        ctx.exigir_escritura()
        raise OperacionTiaFallida("TIA rechazó la importación")

    try:
        assert "Estado anterior" in asyncio.run(ctx.ejecutar(cambio, "tia_programar", "importar_scl"))
        assert asyncio.run(ctx.ejecutar(cambio, "tia_programar", "importar_scl")) == "Importado: FB_X\nerrores: 0"
        assert asyncio.run(ctx.ejecutar(lambda: "3 bloques", "tia_bloques", "listar")) == "3 bloques"
        with pytest.raises(ToolError, match="rechazó"):
            asyncio.run(ctx.ejecutar(rechazado, "tia_programar", "crear_kop"))
        ctx.programador.sobrescribir_sin_leer = True
        asyncio.run(ctx.ejecutar(lambda: "otra llamada"))
        assert ctx.programador.sobrescribir_sin_leer is False                  # el permiso no pasa a la siguiente
        informe = _texto(asyncio.run(servidor.call_tool("tia_proyecto", {"action": "bitacora", "limite": 2})))
    finally:
        ctx.ejecutor.cerrar()
    lineas = vigilancia.bitacora(e.ap17)
    assert [linea.split(" | ", 1)[1] for linea in lineas[1:]] == [
        "tia_programar importar_scl | Importado: FB_X errores: 0",
        "tia_programar importar_scl | Importado: FB_X errores: 0",
        "tia_programar crear_kop | ERROR: TIA rechazó la importación"]
    assert "últimas 2 de 4 líneas" in informe and "Respaldos automáticos: 1 en" in informe


def test_en_solo_lectura_ni_respaldo_ni_cambio(e):
    _, ctx = crear_servidor()
    ctx.sesion, ctx.solo_lectura = e.sesion, True
    try:
        with pytest.raises(ToolError, match="SOLO LECTURA"):
            asyncio.run(ctx.ejecutar(ctx.exigir_escritura, "tia_tags", "crear"))
    finally:
        ctx.ejecutor.cerrar()
    assert e.archivados == [] and vigilancia.bitacora(e.ap17) == []

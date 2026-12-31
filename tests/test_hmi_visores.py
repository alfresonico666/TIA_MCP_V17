"""Visores que Openness V17 no exporta en un panel Basic: detectarlos, no borrarlos y no generar sus funciones."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tia_mcp.catalogo import funciones_hmi
from tia_mcp.openness import hmi
from tia_mcp.simaticml.hmi import especificacion, funciones, generador, lector, revision
from tia_mcp.vigilancia import CambioAjeno

PANTALLA = {"nombre": "Avisos", "numero": 4, "ancho": 480, "alto": 272, "objetos": [
    {"tipo": "boton", "nombre": "Volver", "x": 0, "y": 0, "ancho": 80, "alto": 40, "texto": "Volver"}]}


def _exportada(orden_de_foco: list[int]) -> str:
    """Una pantalla como la exporta TIA, con un objeto que recibe el foco por cada número de la lista."""
    objetos = "".join(f"<Hmi.Screen.Button><TabIndex>{n}</TabIndex></Hmi.Screen.Button>" for n in orden_de_foco)
    return ("<Document><Engineering version=\"V17\" /><DocumentInfo><Created>x</Created></DocumentInfo>"
            f"<Hmi.Screen.Rectangle><TabIndex>-1</TabIndex></Hmi.Screen.Rectangle>{objetos}</Document>")


def _con_visor() -> str:
    """La pantalla generada, como saldría de TIA si el primero del orden de foco fuera un visor que no exporta."""
    generada = generador.generar_pantalla(PANTALLA).xml
    assert "<TabIndex>2</TabIndex>" in generada             # el botón del prototipo; el 1 es el que falta
    return generada.replace("<Hmi.Screen.Screen ", "<DocumentInfo><Created>x</Created></DocumentInfo>"
                                                   "<Hmi.Screen.Screen ", 1)


def test_un_hueco_en_el_orden_de_foco_delata_lo_que_tia_no_exporto():
    assert lector.sin_exportar(_exportada([1, 2, 3])) == 0
    assert lector.sin_exportar(_exportada([2, 3])) == 1                 # falta el 1: un visor
    assert lector.sin_exportar(_exportada([1, 4])) == 2
    assert lector.sin_exportar(_exportada([])) == 0
    assert lector.sin_exportar(_exportada([1, 2]).encode()) == 0
    assert lector.sin_exportar(generador.generar_pantalla(PANTALLA).xml) == 0   # sin pasar por TIA no cuenta


def test_leer_la_pantalla_avisa_de_lo_que_no_se_exporto():
    pantalla = lector.leer_pantalla(_con_visor())
    assert pantalla.sin_exportar == 1
    assert "ATENCIÓN: tiene 1 objeto(s) que Openness V17 no exporta" in lector.pantalla_como_texto(pantalla)
    leida = especificacion.de_xml(_con_visor())
    assert leida.sin_convertir and "cualquier importación encima de la pantalla los borra" in leida.sin_convertir[-1]
    notas = [h for h in revision.revisar_pantalla(pantalla) if h.gravedad == "nota"]
    assert any("Esta revisión no los ve" in h.linea() for h in notas)
    sin_visor = lector.leer_pantalla(generador.generar_pantalla(PANTALLA).xml)
    assert sin_visor.sin_exportar == 0 and "ATENCIÓN" not in lector.pantalla_como_texto(sin_visor)


# --------------------------------------------------------------------------- importar encima
class Pantalla:
    def __init__(self, nombre: str, xml: str) -> None:
        self.Name, self.xml = nombre, xml

    def Export(self, destino: str, _opciones: str) -> None:
        Path(destino).write_text(self.xml, encoding="utf-8")


@pytest.fixture
def panel(tmp_path, monkeypatch):
    """Un panel con la pantalla 'Avisos', que tiene un visor, y lo mínimo de la sesión para importar encima."""
    anterior = Pantalla("Avisos", _con_visor())
    importadas: list[str] = []
    bitacora: list[str] = []
    sesion = SimpleNamespace(sis=SimpleNamespace(FileInfo=str), proyecto=object(), eng=SimpleNamespace(
        ExportOptions=SimpleNamespace(WithDefaults="todo"), ImportOptions=SimpleNamespace(Override="reemplazar")))

    def importar(_origen: str, _opcion: str) -> list[Pantalla]:
        importadas.append("Avisos")
        return [anterior]

    tia = SimpleNamespace(Name="HMI_1", ScreenFolder=SimpleNamespace(Screens=SimpleNamespace(Import=importar)))
    monkeypatch.setattr(hmi.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(hmi, "existente", lambda _hmi, _tipo, nombre: anterior if nombre == "Avisos" else None)
    monkeypatch.setattr(hmi, "_validar_numero_pantalla", lambda *_: None)
    monkeypatch.setattr(hmi, "_guardar_antes", lambda _sesion: None)
    monkeypatch.setattr(hmi, "ruta_proyecto", lambda _proyecto: tmp_path / "P.ap17")
    monkeypatch.setattr(hmi, "anotar", lambda _ruta, texto: bitacora.append(texto))
    monkeypatch.setattr(hmi.vigilar, "exigir_hmi_leido", lambda *_: None)       # ya se leyó: no es ese el freno
    monkeypatch.setattr(hmi.vigilar, "visto_hmi", lambda *_: None)
    return SimpleNamespace(sesion=sesion, tia=tia, anterior=anterior, importadas=importadas, bitacora=bitacora)


def test_no_se_importa_encima_de_una_pantalla_con_visores_aunque_se_haya_leido(panel):
    nueva = generador.generar_pantalla(PANTALLA).xml
    assert hmi.no_exportados(panel.sesion, panel.anterior) == 1
    with pytest.raises(CambioAjeno, match="importar encima los borra"):
        hmi.importar(panel.sesion, panel.tia, "pantalla", nueva)
    assert panel.importadas == [] and panel.bitacora == []
    assert hmi.importar(panel.sesion, panel.tia, "pantalla", nueva, sin_leer=True) == ["Avisos"]   # lo pidió el usuario
    assert panel.importadas == ["Avisos"] and "se perdieron" in panel.bitacora[0]


def test_una_pantalla_sin_visores_se_importa_encima_como_siempre(panel):
    panel.anterior.xml = _exportada([1, 2])
    assert hmi.importar(panel.sesion, panel.tia, "pantalla", generador.generar_pantalla(PANTALLA).xml) == ["Avisos"]
    assert panel.bitacora == []


# --------------------------------------------------------------------------- funciones de sistema
def test_las_funciones_de_un_visor_se_rechazan_antes_de_importar():
    catalogo = {"TrendViewScrollBack": ("Screen object",), "RecipeViewBack": ("Screen object",),
                "HTMLBrowserHome": ("Screen object",), "SimulateSystemKey": ("System key",),
                "ScreenObjectCursorLeft": ("Screen object",), "Logon": ("Password", "User name")}
    for nombre in ("TrendViewScrollBack", "RecipeViewBack", "HTMLBrowserHome"):
        with pytest.raises(funciones.FuncionInvalida, match="no exporta ni importa esos visores"):
            funciones.entrada([nombre, {"objeto": "Visor"}], catalogo, [])
    with pytest.raises(funciones.FuncionInvalida, match=r"System\.Int32"):
        funciones.entrada(["SimulateSystemKey", 1], catalogo, [])
    with pytest.raises(funciones.FuncionInvalida, match="Se configura en TIA"):
        funciones.entrada(["ScreenObjectCursorLeft", {"objeto": "Usuarios"}], catalogo, [])
    assert funciones.solo_en_tia("SetBit") == "" and funciones.solo_en_tia("ScreenObjectCursorDown") == ""
    assert "planificador" in funciones.donde_vale("TraceUserChange")
    avisos: list[str] = []
    entrada = funciones.entrada(["Logon", "Clave", "Usuario"], catalogo, avisos)    # la ayuda: dos variables
    assert [n.text for n in entrada.findall(".//LinkList/Value/Name")] == ["Clave", "Usuario"]
    assert avisos == []          # importada y compilada en TIA real (v22)


def _ficha(uso: str, apartado: str) -> str:
    return (f"<html><head><title>Ejemplo (Basic Panels, Comfort Panels)</title></head><body>"
            f"<p class='Blocktitle'>Description</p><p>Hace algo.</p>"
            f"<p class='Blocktitle'>Use in the function list</p><p>Ejemplo ({uso})</p>"
            f"<p class='Blocktitle'>Parameter</p><p class='subheading'>{apartado}</p><p>0 = no, 1 = sí</p>"
            f"</body></html>")


def test_el_nombre_del_parametro_es_el_de_su_apartado_cuando_la_ficha_no_coincide():
    distinta = funciones_hmi.de_html(_ficha("Layout", "Display mode"))
    assert distinta is not None and distinta.parametros == (("Display mode", "0 = no, 1 = sí"),)
    igual = funciones_hmi.de_html(_ficha("Display mode", "Display mode"))
    assert igual is not None and igual.parametros == (("Display mode", "0 = no, 1 = sí"),)
    sin_apartado = funciones_hmi.de_html(_ficha("Tag, Value", "Tag"))               # no se puede emparejar: se deja
    assert sin_apartado is not None and sin_apartado.nombres == ("Tag", "Value")

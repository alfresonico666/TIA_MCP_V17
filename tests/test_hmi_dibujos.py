"""Dibujos como imagen, contornos con líneas y barras (v22), sin TIA."""
from __future__ import annotations

import pytest
from PIL import Image

from tia_mcp.simaticml.hmi import dibujos, generador
from tia_mcp.simaticml.hmi.lector import leer_pantalla
from tia_mcp.simaticml.hmi.vista_previa import png_de_xml

VERDE = "0, 130, 50"


def _pantalla(*objetos: dict) -> dict:
    return {"nombre": "P", "ancho": 480, "alto": 272, "fondo": "224, 224, 224", "objetos": list(objetos)}


@pytest.mark.parametrize("simbolo", sorted(dibujos.SIMBOLOS))
def test_cada_simbolo_se_dibuja_a_su_tamano(simbolo, tmp_path):
    with Image.open(dibujos.png({"simbolo": simbolo, "ancho": 60, "alto": 40}, tmp_path / "s.png")) as imagen:
        assert imagen.size == (60, 40)
        assert imagen.getchannel("A").getbbox() is not None


def test_poligono_relleno_y_fondo(tmp_path):
    spec = {"ancho": 40, "alto": 40, "color": VERDE, "figuras": [
        {"figura": "poligono", "puntos": [[5, 5], [35, 5], [35, 35], [5, 35]]}]}
    with Image.open(dibujos.png(spec, tmp_path / "a.png")) as imagen:
        assert imagen.getpixel((20, 20)) == (0, 130, 50, 255)
        assert imagen.getpixel((0, 0))[3] == 0
    with Image.open(dibujos.png({**spec, "fondo": "224, 224, 224"}, tmp_path / "b.png")) as imagen:
        assert imagen.getpixel((0, 0)) == (224, 224, 224, 255)


def test_una_version_por_estado():
    hechas = dibujos.versiones("Bomba", {"simbolo": "bomba", "estados": [[0, "1, 1, 1"], [2, {"simbolo": "alerta"}]]})
    assert [(valor, nombre) for valor, nombre, _ in hechas] == [(0, "Bomba_0"), (2, "Bomba_2")]
    assert hechas[0][2] == {"simbolo": "bomba", "color": "1, 1, 1"}
    assert hechas[1][2] == {"simbolo": "alerta"}


@pytest.mark.parametrize(("spec", "mensaje"), [
    ({"ancho": 40, "alto": 40}, "simbolo` o `figuras"),
    ({"ancho": 40, "alto": 40, "simbolo": "dragon"}, "No hay un símbolo"),
    ({"ancho": 0, "alto": 40, "simbolo": "bomba"}, "ancho"),
    ({"ancho": 40, "alto": 40, "simbolo": "bomba", "color": "verde"}, "Color 'verde'"),
    ({"ancho": 40, "alto": 40, "figuras": [{"figura": "poligono"}]}, "Figura 1"),
])
def test_errores_que_dicen_que_cambiar(spec, mensaje, tmp_path):
    with pytest.raises(dibujos.DibujoInvalido, match=mensaje):
        dibujos.png(spec, tmp_path / "x.png")


def test_poligono_y_polilinea_salen_como_lineas():
    xml = generador.pantalla_xml(_pantalla(
        {"tipo": "poligono", "nombre": "T", "puntos": [[0, 0], [10, 0], [5, 9]], "color": VERDE, "grosor": 3},
        {"tipo": "polilinea", "nombre": "U", "puntos": [[0, 0], [10, 0], [5, 9]]}))
    objetos = leer_pantalla(xml).objetos
    assert [(o.tipo, o.nombre) for o in objetos] == [("Line", n) for n in ("T_L1", "T_L2", "T_L3", "U_L1", "U_L2")]
    assert objetos[2].crudos["EndLeft"] == "0"


def test_poligono_con_fondo_remite_al_dibujo():
    with pytest.raises(generador.EspecificacionHmiInvalida, match="dibujar"):
        generador.pantalla_xml(_pantalla({"tipo": "poligono", "puntos": [[0, 0], [9, 0], [5, 9]], "fondo": VERDE}))


def test_barra_con_claves_en_espanol():
    barra = {"tipo": "barra", "tag": "Nivel", "x": 0, "y": 0, "ancho": 100, "alto": 30}
    pedida = {**barra, "orientacion": "derecha", "escala": False, "paso_escala": 20, "fondo_barra": VERDE}
    crudos = leer_pantalla(generador.pantalla_xml(_pantalla(pedida))).objetos[0].crudos
    assert (crudos["BarOrientation"], crudos["ShowScale"], crudos["ScaleGradation"], crudos["BarBackColor"]) == (
        "Right", "false", "20", VERDE)
    with pytest.raises(generador.EspecificacionHmiInvalida, match="orientacion"):
        generador.pantalla_xml(_pantalla({**barra, "orientacion": "norte"}))


def test_la_vista_previa_pinta_la_imagen_si_esta_en_la_carpeta(tmp_path):
    dibujo = {"ancho": 40, "alto": 40, "grosor": 0, "estados": [[0, "9, 9, 9"], [1, VERDE]],
              "figuras": [{"figura": "rectangulo", "x": 0, "y": 0, "ancho": 40, "alto": 40}]}
    for _, nombre, spec in dibujos.versiones("B", dibujo):
        dibujos.png(spec, tmp_path / f"{nombre}.png")
    xml = generador.pantalla_xml(_pantalla(
        {"tipo": "campo_grafico", "tag": "V", "lista": "B", "x": 0, "y": 0, "ancho": 40, "alto": 40}))
    with Image.open(png_de_xml(xml, tmp_path / "p.png", escala=1, estado=1, imagenes=tmp_path)) as imagen:
        assert imagen.getpixel((20, 20)) == (0, 130, 50)

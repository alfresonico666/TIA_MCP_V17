"""HMI completo (v13), sin TIA: especificación de ida y vuelta, funciones, componentes, avisos y revisión."""
from __future__ import annotations

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from PIL import Image

from tia_mcp.openness.proyecto import detalle_error
from tia_mcp.simaticml.hmi import (
    avisos,
    componentes,
    desde_plc,
    especificacion,
    extraccion,
    funciones,
    generador,
    graficos,
    revision,
)
from tia_mcp.simaticml.hmi.lector import leer_lista_graficos, leer_pantalla
from tia_mcp.simaticml.hmi.vista_previa import png_de_xml
from tia_mcp.simaticml.modelo import Miembro

CATALOGO = {"IncreaseTag": ("Tag", "Value"), "FuncionNueva": ("Tag",), "SetPLCMode": ("Connection", "Mode"),
            "PageUp": (), "RecipeViewBack": ("Screen object",)}
COMPLETA = {
    "nombre": "Completa", "numero": 7, "fondo": "224, 224, 224", "ancho": 480, "alto": 272,
    "al_abrir": [["SetBit", "Abierta"]], "al_cerrar": [["ResetBit", "Abierta"]],
    "teclas": [{"tecla": "F1", "al_pulsar": [["ActivateScreen", "Inicio", 0]]}],
    "objetos": [
        {"tipo": "rectangulo", "nombre": "R", "x": 4, "y": 4, "ancho": 200, "alto": 90, "fondo": "235, 235, 235",
         "borde": "90, 90, 90", "grosor_borde": 2, "radio_esquina": 6},
        {"tipo": "texto", "nombre": "T", "x": 10, "y": 8, "ancho": 180, "alto": 24, "alineacion": "centro",
         "texto": {"es-MX": "Marcha", "en-US": "Start"}, "fuente": {"tamano": 14, "estilo": "Bold"}},
        {"tipo": "texto", "nombre": "T2", "x": 10, "y": 36, "ancho": 180, "alto": 40, "texto": "Uno\nDos"},
        {"tipo": "circulo", "nombre": "C", "x": 240, "y": 8, "ancho": 32, "alto": 32, "parpadeo_en": 2,
         "apariencia": {"tag": "Modo", "rangos": [[0, "150, 150, 150"], [1, "0, 130, 50"], [[2, 9], "200, 30, 30"]]}},
        {"tipo": "linea", "nombre": "L", "x1": 4, "y1": 104, "x2": 470, "y2": 104, "color": "0, 90, 160", "grosor": 2},
        {"tipo": "campo_es", "nombre": "E", "x": 4, "y": 112, "ancho": 80, "alto": 28, "tag": "Nivel",
         "formato": "9999", "modo": "entrada_salida"},
        {"tipo": "campo_simbolico", "nombre": "S", "x": 176, "y": 112, "ancho": 120, "alto": 28, "tag": "Modo",
         "lista": "Modos", "modo": "entrada_salida", "al_cambiar": [["SetBit", "Cambio"]]},
        {"tipo": "fecha_hora", "nombre": "F", "x": 304, "y": 112, "ancho": 160, "alto": 28, "fecha": True,
         "hora": True},
        {"tipo": "barra", "nombre": "B", "x": 304, "y": 4, "ancho": 60, "alto": 96, "tag": "Nivel", "minimo": 0,
         "maximo": 100},
        {"tipo": "boton", "nombre": "M", "x": 4, "y": 150, "ancho": 110, "alto": 44, "texto": "MARCHA",
         "fondo": "0, 130, 50", "color": "255, 255, 255", "al_pulsar": [["SetBit", "Cmd"]],
         "al_soltar": [["ResetBit", "Cmd"]]},
        {"tipo": "boton", "nombre": "V", "x": 120, "y": 150, "ancho": 110, "alto": 44, "texto": "PONER",
         "al_click": [["SetTag", "Nivel", 55], ["InvertBit", "Cmd"]]},
        {"tipo": "boton", "nombre": "I", "x": 240, "y": 150, "ancho": 60, "alto": 44, "modo": "invisible",
         "al_click": [["InvertBit", "Cmd"]]},
        {"tipo": "texto", "nombre": "Falla", "x": 310, "y": 150, "ancho": 110, "alto": 40, "texto": "FALLA",
         "fondo": "200, 30, 30", "color": "255, 255, 255",
         "visible_si": {"tag": "Falla", "desde": 1, "hasta": 1, "visible": True}},
        {"tipo": "rectangulo", "nombre": "Carro", "x": 10, "y": 210, "ancho": 40, "alto": 30, "capa": 2,
         "mover_x": {"tag": "Pos", "desde": 0, "hasta": 100, "destino": 300}},
        {"tipo": "rectangulo", "nombre": "Sube", "x": 430, "y": 210, "ancho": 40, "alto": 30,
         "mover_y": {"tag": "Pos", "desde": 0, "hasta": 100, "destino": 60}},
    ]}
PLANTILLA = {"nombre": "Base", "ancho": 480, "alto": 272, "objetos": [
    {"tipo": "texto", "nombre": "Pie", "x": 4, "y": 248, "ancho": 200, "alto": 20, "texto": "Pie"}]}


# --------------------------------------------------------------------------- leer → generar
@pytest.mark.parametrize(("generar", "spec"), [(generador.generar_pantalla, COMPLETA),
                                               (generador.generar_plantilla, PLANTILLA)])
def test_leer_y_volver_a_generar_da_el_mismo_xml(generar, spec):
    primero = generar(spec, generador.CULTURAS_POR_DEFECTO, CATALOGO)
    leida = especificacion.de_xml(primero.xml)
    assert leida.sin_convertir == []
    assert generar(leida.especificacion, leida.culturas, CATALOGO).xml == primero.xml


def test_la_especificacion_leida_usa_los_nombres_en_espanol():
    leida = especificacion.de_xml(generador.generar_pantalla(COMPLETA).xml).especificacion
    por_nombre = {o["nombre"]: o for o in leida["objetos"]}
    assert leida["numero"] == 7 and leida["teclas"][0]["tecla"] == "F1"
    assert por_nombre["B"]["tipo"] == "barra" and por_nombre["B"]["tag"] == "Nivel"
    assert por_nombre["M"]["al_pulsar"] == [["SetBit", "Cmd"]]
    assert por_nombre["Carro"]["mover_x"]["destino"] == 300


NUEVOS = {
    "nombre": "Nuevos", "numero": 8, "fondo": "224, 224, 224", "ancho": 800, "alto": 480,
    "objetos": [
        {"tipo": "elipse", "nombre": "El", "x": 300, "y": 40, "ancho": 160, "alto": 80, "fondo": "0, 112, 192"},
        {"tipo": "interruptor", "nombre": "Sw", "x": 20, "y": 40, "ancho": 160, "alto": 60, "tag": "Auto"},
        {"tipo": "interruptor", "nombre": "SwT", "x": 20, "y": 110, "ancho": 160, "alto": 60, "tag": "Auto",
         "texto_on": "AUTO", "texto_off": "MANUAL", "al_cambiar": [["SetBit", "Cambio"]],
         "al_encender": [["SetBit", "Cmd"]], "al_apagar": [["ResetBit", "Cmd"]]},
        {"tipo": "interruptor", "nombre": "SwG", "x": 20, "y": 180, "ancho": 80, "alto": 80, "tag": "Auto",
         "imagen_on": "Abierto", "imagen_off": "Cerrado"},
        {"tipo": "campo_grafico", "nombre": "Cg", "x": 200, "y": 180, "ancho": 80, "alto": 80, "tag": "Estado",
         "lista": "Iconos"},
        {"tipo": "campo_grafico", "nombre": "Cg2", "x": 300, "y": 180, "ancho": 80, "alto": 80, "tag": "Falla",
         "modo": "dos_estados", "imagen_on": "Alerta", "imagen_off": "Ok"},
        {"tipo": "visor_usuarios", "nombre": "Us", "x": 400, "y": 180, "ancho": 380, "alto": 200},
    ]}


def test_objetos_nuevos_con_el_formato_que_acepto_tia():
    """Importados y compilados en TIA V17 (KTP700 Basic): elipse, interruptor, campo gráfico y visor de usuarios."""
    generada = generador.generar_pantalla(NUEVOS)
    assert generada.avisos == ()
    objetos = {o.findtext("AttributeList/ObjectName"): o for o in etree.fromstring(generada.xml.encode()).iter()
               if o.get("CompositionName") == "ScreenItems"}
    atributo = lambda nombre, cual: objetos[nombre].findtext(f"AttributeList/{cual}")      # noqa: E731
    enlaces = lambda nombre: {e.tag: e.findtext("Name") for e in objetos[nombre].find("LinkList")}   # noqa: E731
    textos = lambda nombre: {mt.get("CompositionName"): "".join(mt.find(".//Text").itertext())     # noqa: E731
                             for mt in objetos[nombre].find("ObjectList").findall("MultilingualText")}
    assert (atributo("El", "RadiusWidth"), atributo("El", "RadiusHeight")) == ("80", "40")
    assert [atributo(n, "Mode") for n in ("Sw", "SwT", "SwG")] == ["Switch", "TextSwitchButton",
                                                                 "GraphicSwitchButton"]
    assert (textos("Sw")["TextOn"], textos("Sw")["TextOff"]) == ("ON", "OFF")      # sin textos TIA avisa al compilar
    assert (textos("SwT")["TextOn"], textos("SwT")["TextOff"]) == ("AUTO", "MANUAL")
    assert enlaces("SwG") == {"PictureOff": "Cerrado", "PictureOn": "Abierto"}
    assert [e.findtext("AttributeList/Name") for e in objetos["SwT"].iter("Hmi.Event.Event")] == [
        "Change", "SwitchOff", "SwitchOn"]
    assert (atributo("Cg", "Mode"), enlaces("Cg")) == ("Output", {"PictureList": "Iconos"})
    assert (atributo("Cg2", "Mode"), enlaces("Cg2")) == ("TwoState", {"PictureOff": "Ok", "PictureOn": "Alerta"})
    assert objetos["Sw"].findtext(".//Hmi.Screen.Property/AttributeList/Name") == "ProcessValue"
    leida = especificacion.de_xml(generada.xml)
    assert leida.sin_convertir == []
    assert generador.generar_pantalla(leida.especificacion, leida.culturas).xml == generada.xml
    por_nombre = {o["nombre"]: o for o in leida.especificacion["objetos"]}
    assert por_nombre["Cg"]["lista"] == "Iconos" and por_nombre["SwT"]["al_encender"] == [["SetBit", "Cmd"]]


def test_la_vista_previa_dibuja_los_objetos_nuevos(tmp_path):
    destino = png_de_xml(generador.generar_pantalla(NUEVOS).xml, tmp_path / "nuevos.png")
    imagen = Image.open(destino).convert("RGB")
    assert imagen.size[0] >= 800
    escala = imagen.size[0] / 800
    assert imagen.getpixel((int(380 * escala), int(80 * escala))) == (0, 112, 192)       # centro de la elipse


def test_la_revision_ve_el_campo_grafico_sin_lista_y_la_lista_que_no_existe():
    pantalla = leer_pantalla(generador.generar_pantalla(NUEVOS).xml.encode())
    limpio = revision.revisar([pantalla], revision.Panel(listas_graficos=("Iconos",)))
    assert not [h for h in limpio if "gráfico" in h.texto]
    falta = revision.revisar([pantalla], revision.Panel(listas_graficos=("Otra",)))
    assert any(h.objeto == "Cg" and "lista de gráficos 'Iconos', que no existe" in h.texto for h in falta)


def test_otras_fuentes_del_objeto():
    """Un interruptor tiene la fuente del texto y la del título: `fuentes` cambia la segunda."""
    spec = {"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [
        {"tipo": "interruptor", "nombre": "Sw", "x": 0, "y": 0, "ancho": 160, "alto": 60, "tag": "A",
         "fuente": {"tamano": 18, "estilo": "Bold"}, "fuentes": {"CaptionFont": {"tamano": 12}}}]}
    generada = generador.generar_pantalla(spec)
    fuentes = {f.get("CompositionName"): f.findtext(".//FontSize")
               for f in etree.fromstring(generada.xml.encode()).iter("Hmi.Globalization.MultiLingualFont")}
    assert fuentes == {"CaptionFont": "12", "Font": "18"}
    leida = especificacion.de_xml(generada.xml).especificacion["objetos"][0]
    assert leida["fuente"]["tamano"] == 18 and leida["fuentes"] == {"CaptionFont": {
        "familia": generador.FUENTE_POR_DEFECTO, "tamano": 12, "estilo": "Regular"}}
    spec["objetos"][0]["fuentes"] = {"NoEsta": {"tamano": 9}}
    with pytest.raises(generador.EspecificacionHmiInvalida, match="no tiene la fuente NoEsta"):
        generador.generar_pantalla(spec)


@pytest.mark.parametrize(("objeto", "mensaje"), [
    ({"tipo": "interruptor", "x": 0, "y": 0, "ancho": 80, "alto": 40}, "tag"),
    ({"tipo": "campo_grafico", "tag": "E", "x": 0, "y": 0, "ancho": 80, "alto": 40}, "necesita `lista`"),
    ({"tipo": "campo_grafico", "tag": "E", "modo": "dos_estados", "imagen_on": "A", "x": 0, "y": 0, "ancho": 80,
      "alto": 40}, "lleva `imagen_on` e `imagen_off`"),
    ({"tipo": "visor_curvas", "x": 0, "y": 0, "ancho": 80, "alto": 40}, "no entran por XML"),
])
def test_objetos_nuevos_mal_pedidos(objeto, mensaje):
    with pytest.raises(generador.EspecificacionHmiInvalida, match=mensaje):
        generador.generar_pantalla({"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [objeto]})


def test_lista_de_graficos():
    """Formato importado en TIA V17 y leído de vuelta: una imagen del proyecto por valor o por rango."""
    lista = etree.fromstring(generador.generar_lista_graficos(
        "Iconos", [[0, "Cerrada"], [1, "Abierta"], [2, 9, "Falla"]], por_defecto=0).xml.encode())
    entradas = [({a.tag: a.text for a in e.find("AttributeList")}, e.findtext("LinkList/Picture/Name"))
                for e in lista.iter("Hmi.TextGraphicList.GraphicListEntry")]
    assert lista.findtext("Hmi.TextGraphicList.GraphicList/AttributeList/Name") == "Iconos"
    assert [(a["EntryType"], a["From"], a["To"], a["DefaultEntry"], imagen) for a, imagen in entradas] == [
        ("SingleValue", "0", "0", "true", "Cerrada"), ("SingleValue", "1", "1", "false", "Abierta"),
        ("Range", "2", "9", "false", "Falla")]
    xml = generador.generar_lista_graficos("Iconos", [[0, "Cerrada"], [2, 9, "Falla"]]).xml
    assert leer_lista_graficos(xml) == ("Iconos", [("0", "0", "Cerrada"), ("2", "9", "Falla")])
    with pytest.raises(generador.EspecificacionHmiInvalida, match="al menos una entrada"):
        generador.generar_lista_graficos("Iconos", [])
    with pytest.raises(generador.EspecificacionHmiInvalida, match="falta el nombre de la imagen"):
        generador.generar_lista_graficos("Iconos", [[0, ""]])


def test_cada_objeto_generado_sirve_de_prototipo():
    hallados = extraccion.de_pantalla(generador.generar_pantalla(COMPLETA).xml)
    assert {"Rectangle", "TextField", "Button", "Circle", "IOField", "Bar", "Line"} <= set(hallados)


# --------------------------------------------------------------------------- funciones de sistema
def test_funcion_vista_ida_y_vuelta():
    avisos_generador: list[str] = []
    for accion in (["SetBit", "Cmd"], ["SetTag", "Nivel", 55], ["ActivateScreen", "Inicio", 0], ["Logoff"]):
        assert funciones.leer(funciones.entrada(accion, None, avisos_generador)) == accion
    assert avisos_generador == []


def test_funcion_del_catalogo_avisa_si_falta_comprobarla_en_tia():
    notas: list[str] = []
    entrada = funciones.entrada(["IncreaseTag", "Nivel", 5], CATALOGO, notas)
    assert entrada.findtext("AttributeList/Name") == "IncreaseTag" and notas == []      # comprobada en TIA V17
    funciones.entrada(["IncreaseTag", "Nivel", "OtroTag"], CATALOGO, notas)
    assert any("solo se ha visto como System.Int32" in nota for nota in notas)
    funciones.entrada(["FuncionNueva", "Nivel"], CATALOGO, notas)
    assert any("FuncionNueva: aún sin comprobar" in nota for nota in notas)


def test_las_formas_comprobadas_son_validas_y_no_pisan_a_las_vistas():
    formas = {forma for lista in funciones.COMPROBADAS.values() for forma in lista}
    assert formas <= {funciones.ENLACE, funciones.ENTERO, funciones.DECIMAL, "System.String"}
    assert not set(funciones.COMPROBADAS) & (set(funciones.VISTAS) | set(funciones.NO_EN_BASIC))
    assert {*funciones.NO_EN_BOTON, *funciones.NO_EN_KTP} <= set(funciones.COMPROBADAS)


def test_funcion_que_no_existe_en_un_panel_basic_se_rechaza_antes_de_importar():
    with pytest.raises(funciones.FuncionInvalida, match="no existe en un panel Basic"):
        funciones.entrada(["SetPLCMode", "C", 1], CATALOGO, [])


def test_null_enlaza_la_propia_pantalla_y_solo_vale_para_una_pantalla():
    entrada = funciones.entrada(["ActivateScreen", None, 0], None, [])
    assert entrada.find("ObjectList/*/LinkList/Value").get("TargetID") == "#0"
    assert funciones.leer(entrada) == ["ActivateScreen", None, 0]
    with pytest.raises(funciones.FuncionInvalida, match="solo vale en Screen name"):
        funciones.entrada(["IncreaseTag", None, 1], CATALOGO, [])


def test_enlace_a_un_objeto_de_la_misma_pantalla_se_lee_y_no_se_regenera_mal():
    pantalla = etree.fromstring(generador.generar_pantalla({
        "nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [
            {"tipo": "boton", "nombre": "B", "x": 0, "y": 0, "ancho": 80, "alto": 40, "texto": "B",
             "al_click": [["ActivateScreen", None, 0]]},
            {"tipo": "texto", "nombre": "Visor", "x": 0, "y": 50, "ancho": 80, "alto": 20, "texto": "V"},
        ]}).xml.encode())
    visor = next(n for n in pantalla.iter() if n.findtext("AttributeList/ObjectName") == "Visor")
    parametro = pantalla.find(".//Hmi.Event.FunctionListEntryParameter")
    assert funciones.referido(parametro) == "P"                     # `#0`: la propia pantalla
    parametro.find("LinkList/Value").set("TargetID", "#" + visor.get("ID"))
    accion = funciones.leer(pantalla.find(".//Hmi.Event.FunctionListEntry"))
    assert accion == ["ActivateScreen", {"objeto": "Visor"}, 0]


def test_funcion_que_apunta_a_un_objeto_de_la_pantalla():
    """Comprobado en TIA V17: el parámetro lleva `#<ID del objeto>` del mismo documento."""
    catalogo = {"ScreenObjectCursorDown": ("Screen object",), "PressButton": ("Screen object",)}
    spec = {"nombre": "P", "numero": 3, "ancho": 800, "alto": 480,
            "teclas": [{"tecla": "F1", "al_pulsar": [["PressButton", "B"]]}],
            "objetos": [
                {"tipo": "visor_usuarios", "nombre": "Usuarios", "x": 0, "y": 60, "ancho": 400, "alto": 200},
                {"tipo": "boton", "nombre": "B", "x": 0, "y": 0, "ancho": 80, "alto": 40, "texto": "v",
                 "al_click": [["ScreenObjectCursorDown", {"objeto": "Usuarios"}]]}]}
    generada = generador.generar_pantalla(spec, generador.CULTURAS_POR_DEFECTO, catalogo)
    pantalla = etree.fromstring(generada.xml.encode())
    ids = {n.findtext("AttributeList/ObjectName"): n.get("ID") for n in pantalla.iter()
           if n.get("CompositionName") == "ScreenItems"}
    destinos = {p.getparent().getparent().findtext("AttributeList/Name"): p.find("LinkList/Value").get("TargetID")
                for p in pantalla.iter("Hmi.Event.FunctionListEntryParameter")}
    assert destinos == {"ScreenObjectCursorDown": f"#{ids['Usuarios']}", "PressButton": f"#{ids['B']}"}
    assert generada.avisos == ()                                    # las dos están comprobadas en TIA
    leida = especificacion.de_xml(generada.xml)
    assert leida.sin_convertir == []
    assert generador.generar_pantalla(leida.especificacion, leida.culturas, catalogo).xml == generada.xml
    spec["objetos"][1]["al_click"] = [["ScreenObjectCursorDown", {"objeto": "NoEsta"}]]
    with pytest.raises(generador.EspecificacionHmiInvalida, match="'NoEsta', que no está en esta pantalla"):
        generador.generar_pantalla(spec, generador.CULTURAS_POR_DEFECTO, catalogo)


def test_un_boton_que_abre_su_propia_pantalla_no_es_un_enlace_roto():
    xml = generador.generar_pantalla({"nombre": "Ajustes", "numero": 2, "ancho": 480, "alto": 272, "objetos": [
        {"tipo": "boton", "nombre": "Nav", "x": 0, "y": 0, "ancho": 80, "alto": 40, "texto": "Ajustes",
         "al_click": [["ActivateScreen", None, 0]]}]}).xml
    leida = leer_pantalla(xml.encode("utf-8"))
    assert revision.navegacion([leida]) == {"Ajustes": ["Ajustes"]}
    assert not [h for h in revision.revisar([leida]) if "sin asignar" in h.texto]


def test_un_campo_de_entrada_no_admite_eventos():
    campo = {"tipo": "campo_es", "nombre": "E", "x": 0, "y": 0, "ancho": 80, "alto": 28, "tag": "Nivel",
             "al_cambiar": [["SetBit", "Cambio"]]}
    with pytest.raises(generador.EspecificacionHmiInvalida, match="IOField no admite eventos"):
        generador.generar_pantalla({"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [campo]})


def test_funcion_que_tia_no_compila_en_un_boton_se_avisa():
    boton = {"tipo": "boton", "nombre": "B", "x": 0, "y": 0, "ancho": 80, "alto": 40, "texto": "B",
             "al_click": [["PageUp"]]}
    generada = generador.generar_pantalla({"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [boton]},
                                          generador.CULTURAS_POR_DEFECTO, CATALOGO)
    assert any("no compila PageUp en un objeto de la pantalla" in aviso and "tecla de función" in aviso
               for aviso in generada.avisos)
    en_tecla = generador.generar_pantalla({"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [],
                                           "teclas": [{"tecla": "F1", "al_pulsar": [["PageUp"]]}]},
                                          generador.CULTURAS_POR_DEFECTO, CATALOGO)
    assert en_tecla.avisos == ()
    assert "al_abrir" in funciones.donde_vale("SimulateTag")


def test_el_paso_de_una_tecla_va_como_decimal_igual_que_lo_exporta_tia():
    """Comprobado en TIA V17: IncreaseFocusedValue importado con un entero se exporta como System.Double."""
    catalogo = {"IncreaseFocusedValue": ("Value",)}
    spec = {"nombre": "P", "numero": 3, "ancho": 480, "alto": 272, "objetos": [],
            "teclas": [{"tecla": "F1", "al_pulsar": [["IncreaseFocusedValue", 1]]}]}
    generada = generador.generar_pantalla(spec, generador.CULTURAS_POR_DEFECTO, catalogo)
    assert generada.avisos == () and '<Value Type="System.Double">1</Value>' in generada.xml
    assert especificacion.de_xml(generada.xml).especificacion["teclas"][0]["al_pulsar"] == [
        ["IncreaseFocusedValue", 1]]


def test_la_imagen_se_importa_sin_tener_otra_en_el_proyecto():
    nuevo = graficos.generar("Logo", ".jpg")
    assert nuevo.archivos == ("grafico files\\DefaultImageStream.jpg",)
    assert "<Name>Logo</Name>" in nuevo.xml and "DefaultImageStream.jpg<" in nuevo.xml and "{" not in nuevo.xml
    with pytest.raises(graficos.FormatoDesconocido, match="no es un formato de imagen"):
        graficos.generar("Logo", ".docx")


def test_funcion_desconocida_o_mal_llamada():
    with pytest.raises(funciones.FuncionInvalida, match="SetBit"):
        funciones.entrada(["SetBitt", "Cmd"], None, [])
    with pytest.raises(funciones.FuncionInvalida, match="faltan o le sobran"):
        funciones.entrada(["SetTag", "Nivel"], None, [])
    with pytest.raises(funciones.FuncionInvalida, match="0 o 1"):
        funciones.entrada(["SetTag", "Nivel", True], None, [])


def test_activate_screen_admite_omitir_el_numero_de_objeto():
    completa = funciones.leer(funciones.entrada(["ActivateScreen", "Inicio"], None, []))
    assert completa == ["ActivateScreen", "Inicio", 0]


# --------------------------------------------------------------------------- juego base y bloques de equipo
def test_juego_base_comparte_cabecera_y_navegacion():
    juego = componentes.juego_base([{"nombre": "Inicio"}, {"nombre": "Ajustes", "boton": "AJUSTES"}], 800, 480,
                                   "Falla")
    assert [p["nombre"] for p in juego] == ["Inicio", "Ajustes"]
    for pantalla in juego:
        destinos = [o["al_click"][0][1] for o in pantalla["objetos"] if o["nombre"].startswith("Nav_")]
        assert destinos == ["Inicio", "Ajustes"]
        x, y, ancho, alto = pantalla["zona"]
        assert x + ancho <= 800 and y + alto <= 480
        assert generador.generar_pantalla(pantalla).xml.startswith("<?xml")


def test_juego_base_rechaza_lo_que_no_cabe():
    with pytest.raises(componentes.ComponenteInvalido, match="caben"):
        componentes.juego_base([{"nombre": f"P{i}"} for i in range(30)])
    with pytest.raises(componentes.ComponenteInvalido, match="rejilla"):
        componentes.juego_base([{"nombre": "A"}], 320, 240)


@pytest.mark.parametrize(("equipo", "variables", "extra"), [
    ("motor", {"en_marcha": "M_On", "marcha": "M_Cmd", "paro": "M_Paro", "falla": "M_Falla"}, {}),
    ("valvula", {"abierta": "V_Ab", "abrir": "V_Abrir", "cerrar": "V_Cerrar", "cerrada": "V_Ce"}, {}),
    ("analogica", {"valor": "Nivel"}, {"minimo": 0, "maximo": 100, "unidad": "%"}),
    ("pid", {"consigna": "Sp", "valor": "Pv", "salida": "Out", "auto": "A", "manual": "Ma", "en_auto": "EnA"}, {}),
])
def test_bloque_de_equipo_genera_una_pantalla_valida(equipo, variables, extra):
    objetos = componentes.bloque(equipo, "Eq1", 140, 60, variables, **extra)
    pantalla = {"nombre": "Equipo", "numero": 3, "ancho": 480, "alto": 272, "objetos": objetos}
    leida = leer_pantalla(generador.generar_pantalla(pantalla).xml.encode("utf-8"))
    assert len(leida.objetos) == len(objetos)
    assert not [h for h in revision.revisar_pantalla(leida) if "fuera" in h.texto.lower()]


def test_bloque_de_equipo_dice_que_variables_faltan():
    with pytest.raises(componentes.ComponenteInvalido, match="Faltan: marcha, paro"):
        componentes.bloque("motor", "M1", 0, 0, {"en_marcha": "X"})
    with pytest.raises(componentes.ComponenteInvalido, match="no existe"):
        componentes.bloque("cinta", "C1", 0, 0, {})


# --------------------------------------------------------------------------- revisión de diseño
def test_la_revision_ve_lo_que_queda_fuera_y_el_boton_sin_funcion():
    mala = {"nombre": "Mala", "numero": 9, "ancho": 480, "alto": 272, "objetos": [
        {"tipo": "boton", "nombre": "Fuera", "x": 460, "y": 10, "ancho": 100, "alto": 40, "texto": "SIN FUNCION"}]}
    hallazgos = revision.revisar([leer_pantalla(generador.generar_pantalla(mala).xml.encode("utf-8"))])
    textos = " ".join(h.linea().lower() for h in hallazgos)
    assert "fuera" in textos and "Fuera" in {h.objeto for h in hallazgos}


def test_mapa_de_navegacion():
    juego = componentes.juego_base([{"nombre": "Inicio"}, {"nombre": "Ajustes"}])
    leidas = [leer_pantalla(generador.generar_pantalla(p).xml.encode("utf-8")) for p in juego]
    assert revision.navegacion(leidas) == {"Inicio": ["Inicio", "Ajustes"], "Ajustes": ["Inicio", "Ajustes"]}
    assert "Ajustes" in revision.mapa_como_texto(leidas, "Inicio")


# --------------------------------------------------------------------------- variables desde un DB
def test_variables_hmi_de_un_bloque_de_datos():
    miembros = [Miembro("Marcha", "Bool", "Orden de marcha"), Miembro("Tabla", "Array[0..9] of Int"),
                Miembro("Ajustes", "Struct", hijos=(Miembro("Tiempo", "Time"), Miembro("Nombre", "String[20]"))),
                Miembro("Motor", '"UDT_Motor"'), Miembro("Raro", "Variant")]
    tags, omitidos = desde_plc.tags_de_db("DB_HMI", miembros, "HMI_Connection_1",
                                          {"UDT_Motor": [Miembro("Velocidad", "Real")]})
    por_nombre = {t["nombre"]: t for t in tags}
    assert set(por_nombre) == {"DB_HMI_Marcha", "DB_HMI_Ajustes_Tiempo", "DB_HMI_Ajustes_Nombre",
                               "DB_HMI_Motor_Velocidad"}
    assert por_nombre["DB_HMI_Motor_Velocidad"]["tag_plc"] == "DB_HMI.Motor.Velocidad"
    assert por_nombre["DB_HMI_Ajustes_Nombre"]["longitud"] == 20
    assert por_nombre["DB_HMI_Marcha"]["comentario"] == "Orden de marcha"
    assert any("arreglo" in o for o in omitidos) and any("Variant" in o for o in omitidos)
    assert generador.generar_tags("Tabla", tags).xml.count("Hmi.Tag.Tag ") == len(tags)


def test_variables_de_un_db_con_filtro_y_prefijo():
    miembros = [Miembro("A", "Bool"), Miembro("Ajustes", "Struct", hijos=(Miembro("Tiempo", "Time"),))]
    tags, _ = desde_plc.tags_de_db("DB_HMI", miembros, "C", None, ["Ajustes"], prefijo="P")
    assert [t["nombre"] for t in tags] == ["P_Ajustes_Tiempo"]


def _enlaces_del_tag(xml: str) -> dict[str, str]:
    tag = etree.fromstring(xml.encode("utf-8")).find(".//Hmi.Tag.Tag")
    enlaces = {e.tag: e.findtext("Name") for e in tag.find("LinkList")}
    return {**enlaces, "Length": tag.findtext("AttributeList/Length")}


def test_variable_interna_lleva_el_tipo_del_panel():
    """Visto en TIA V17: una interna con tipo de PLC ("Word") hace que TIA rechace la tabla y se cierre."""
    interna = _enlaces_del_tag(generador.generar_tags("T", [{"nombre": "A", "tipo": "Word"}]).xml)
    assert (interna["DataType"], interna["HmiDataType"], interna["Length"]) == ("UInt", "UInt", "2")
    fecha = _enlaces_del_tag(generador.generar_tags("T", [{"nombre": "A", "tipo": "DTL"}]).xml)
    assert (fecha["DataType"], fecha["Length"]) == ("DateTime", "8")
    externa = _enlaces_del_tag(generador.generar_tags(
        "T", [{"nombre": "A", "tipo": "Word", "conexion": "C", "tag_plc": "DB.A"}]).xml)
    assert (externa["DataType"], externa["HmiDataType"], externa["Connection"]) == ("Word", "UInt", "C")


def test_tipos_que_el_panel_no_tiene_y_codificacion_de_los_reales():
    """Comprobado en TIA V17: un panel Basic no tiene Time, Char ni String, y un real no admite "Binary"."""
    def tag(tipo, **mas):
        xml = generador.generar_tags("T", [{"nombre": "A", "tipo": tipo, **mas}]).xml
        return _enlaces_del_tag(xml) | {"Coding": etree.fromstring(xml.encode()).findtext(".//Coding")}

    externa = {"conexion": "C", "tag_plc": "DB.A"}
    tiempo, texto, letra = tag("Time", **externa), tag("String", longitud=20, **externa), tag("Char", **externa)
    assert (tiempo["DataType"], tiempo["HmiDataType"], tiempo["Length"]) == ("Time", "DInt", "4")
    assert (texto["DataType"], texto["HmiDataType"], texto["Length"]) == ("String", "WString", "20")
    assert (letra["DataType"], letra["HmiDataType"], letra["Length"]) == ("Char", "WString", "1")
    fecha, hora, ancha = tag("Date", **externa), tag("Time_Of_Day", **externa), tag("WChar", **externa)
    assert (fecha["DataType"], fecha["HmiDataType"], fecha["Length"]) == ("Date", "DateTime", "2")
    assert (hora["DataType"], hora["HmiDataType"], hora["Length"]) == ("Time_Of_Day", "DateTime", "4")
    assert (ancha["DataType"], ancha["HmiDataType"], ancha["Length"]) == ("WChar", "WString", "1")
    elemento = tag("Int", conexion="C", tag_plc="DB.Lista[2]")
    assert (elemento["ControllerTag"], elemento["HmiDataType"]) == ("DB.Lista[2]", "Int")
    interno = tag("Time")
    assert (interno["DataType"], interno["HmiDataType"], interno["Coding"]) == ("DInt", "DInt", "Binary")
    assert [tag(tipo)["Coding"] for tipo in ("Real", "LReal", "Int")] == ["IEEE754Float", "IEEE754Float", "Binary"]
    assert tag("Real", **externa)["Coding"] == "IEEE754Float"
    with pytest.raises(generador.EspecificacionHmiInvalida, match="no soportado"):
        generador.generar_tags("T", [{"nombre": "A", "tipo": "LInt"}])


def test_el_detalle_de_un_error_de_tia_trae_la_causa_y_no_la_pila():
    class Interna:
        Message, InnerException = "The data type Word was not found.", None

    class ErrorDeTia(Exception):
        InnerException = Interna()

        def __str__(self) -> str:
            return ("Error when calling method 'Import'.\r\n\r\nCannot create the object.\r\n"
                    "   en Siemens.Engineering.Private.Session.Import()\r\n   at System.Foo()")

    detalle = detalle_error(ErrorDeTia())
    assert detalle == ("Error when calling method 'Import'. | Cannot create the object. | "
                       "The data type Word was not found.")


# --------------------------------------------------------------------------- avisos
def test_plan_de_avisos_reparte_un_bit_por_aviso():
    lista = [{"texto": f"Aviso {i}", "condicion": f'"Falla_{i}"'} for i in range(17)]
    lista[3] = {"texto": {"es-MX": "Paro", "en-US": "Stop"}, "clase": "Warnings"}
    plan = avisos.planear(lista, "HMI_Connection_1")
    assert len(plan.tags) == 2 and plan.tags[1]["tag_plc"] == "DB_Avisos.Palabra_1"
    assert plan.avisos[16].direccion == '"DB_Avisos".Palabra_1.%X0'
    assert [a.numero for a in plan.sin_condicion] == [4]
    assert 'DATA_BLOCK "DB_Avisos"' in plan.scl and '"DB_Avisos".Palabra_0.%X0 := "Falla_0";' in plan.scl
    with pytest.raises(avisos.AvisosInvalidos):
        avisos.planear([], "C")


def test_excel_de_avisos_copia_la_plantilla_sin_tocarla(tmp_path):
    plantilla, destino = tmp_path / "plantilla.xlsx", tmp_path / "salida" / "Avisos_HMI.xlsx"
    libro = Workbook()
    hoja = libro.active
    hoja.append(["ID", "Name", "Alarm text [es-MX]", "Alarm text [en-US]", "Class", "Trigger tag", "Trigger bit"])
    hoja.append([1, "Ejemplo", "Texto", "Text", "Errors", "Tag", 0])
    libro.save(plantilla)
    plan = avisos.planear([{"texto": {"es-MX": "Paro", "en-US": "Stop"}}, {"texto": "Térmico"}], "C")
    donde = avisos.escribir_excel(plan, plantilla, destino)
    filas = list(load_workbook(destino).active.iter_rows(values_only=True))
    assert filas[1] == (1, "Aviso_1", "Paro", "Stop", "Errors", "Avisos_0", 0)
    assert filas[2] == (2, "Aviso_2", "Térmico", "Térmico", "Errors", "Avisos_0", 1)
    assert len(list(load_workbook(plantilla).active.iter_rows())) == 2 and any("texto" in d for d in donde)
    with pytest.raises(avisos.AvisosInvalidos, match="mismo archivo"):
        avisos.escribir_excel(plan, plantilla, plantilla)

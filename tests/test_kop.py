"""Generador KOP: XML válido contra XSD V17 y lectura de ida y vuelta (generar → leer)."""
import pytest
from lxml import etree

from tia_mcp.errores import EntradaInvalida
from tia_mcp.simaticml.kop import instrucciones as cat
from tia_mcp.simaticml.kop.desde_json import bloque_desde_json, nodo
from tia_mcp.simaticml.kop.generador import documento, flgnet
from tia_mcp.simaticml.lector import leer_bloque
from tia_mcp.simaticml.modelo import Acceso


def _red_json(logica, **extra) -> dict:
    datos = {"tipo": "FB", "nombre": "FB_Prueba", "numero": 5, "redes": [{"titulo": "R1", "logica": logica}]}
    datos.update(extra)
    return datos


def _generar_y_leer(datos, validador=None):
    xml = documento(bloque_desde_json(datos))
    if validador is not None:
        assert validador.errores(xml) == []
    return leer_bloque(xml)


def test_arranque_paro_valida_y_se_lee_como_logica(validador, arranque_paro_json):
    bloque = _generar_y_leer(arranque_paro_json, validador)
    assert bloque.nombre == "FB_ArranqueParo" and bloque.tipo == "FB" and bloque.lenguaje == "LAD"
    assert bloque.redes[0].sentencias == ["#Motor := (#Marcha OR #Motor) AND #Paro_NC AND #Termico_NC"]
    escritos = {u.operando for u in bloque.usos if u.acceso == Acceso.ESCRITURA}
    assert escritos == {"#Motor"}
    static = bloque.interfaz["Static"][0]
    assert (static.tipo, static.nombre) == ("TON_TIME", "T_Arranque")


def test_temporizador_multiinstancia(validador):
    logica = [{"contacto": "#Marcha"},
              {"caja": "TON", "instancia": "#T_Arranque", "entradas": {"PT": "T#5s"}, "salidas": {"ET": "#Tiempo"}},
              {"bobina": "#Motor"}]
    bloque = _generar_y_leer(_red_json(logica, interfaz={"Static": [{"nombre": "T_Arranque", "tipo": "TON_TIME"}]}),
                             validador)
    sentencias = bloque.redes[0].sentencias
    assert "#Motor := #T_Arranque.Q" in sentencias
    assert any(s.startswith("#T_Arranque TON(") and "IN:=#Marcha" in s and "PT:=T#5s" in s for s in sentencias)
    assert any(u.operando == "#T_Arranque" and u.acceso == Acceso.INSTANCIA for u in bloque.usos)


def test_pines_libres_de_cajas_van_a_opencon(validador):
    """TIA rechaza la importación si un pin de caja queda sin cablear (p. ej. ET de un TON)."""
    xml = flgnet(nodo([{"contacto": "#A"}, {"caja": "TON", "instancia": "#T", "entradas": {"PT": "T#1s"}}]))
    cables = etree.fromstring(xml.encode()).iter("{*}Wire")
    pines_abiertos = {w[0].get("Name") for w in cables if any(c.tag.endswith("OpenCon") for c in w)}
    assert pines_abiertos == {"ET", "Q"}  # ET sin usar y Q al final del escalón
    assert validador.errores(f"<Document>{xml}</Document>") == []


def test_comparador_contador_move_y_flanco(validador):
    logica = [
        {"flanco": "P", "operando": "#Sensor", "memoria": "#Sensor_Flanco"},
        {"caja": "CTU", "instancia": "#Contador", "entradas": {"R": "#Reset", "PV": "10"},
         "salidas": {"CV": "#Cuenta"}},
        {"comparar": ["#Cuenta", ">=", "10"], "tipo": "Int"},
        {"caja": "MOVE", "entradas": {"in": "0"}, "salidas": {"out1": "#Cuenta"}},
        {"set": "#Lleno"},
    ]
    bloque = _generar_y_leer(_red_json(logica), validador)
    texto = "\n".join(bloque.redes[0].sentencias)
    assert "P(#Sensor)" in texto and "#Cuenta >= 10" in texto and "S #Lleno" in texto
    escritos = {u.operando for u in bloque.usos if u.acceso == Acceso.ESCRITURA}
    assert {"#Sensor_Flanco", "#Cuenta", "#Lleno"} <= escritos


def test_llamada_a_fb_con_tipos_resueltos_por_interfaz(validador):
    def interfaz_de(bloque):
        assert bloque == "FB_ArranqueParo"
        return {"Marcha": ("Input", "Bool"), "Motor": ("Output", "Bool")}

    datos = {"tipo": "OB", "nombre": "Main", "numero": 1, "redes": [{"titulo": "Motor 1", "logica": {
        "llamar": "FB_ArranqueParo", "instancia": "DB_ArranqueParo",
        "parametros": {"Marcha": "\"Marcha\"", "Motor": "\"Motor\""}}}]}
    xml = documento(bloque_desde_json(datos, interfaz_de))
    assert validador.errores(xml) == []
    bloque = leer_bloque(xml)
    assert bloque.llamadas[0].bloque == "FB_ArranqueParo" and bloque.llamadas[0].instancia == '"DB_ArranqueParo"'
    assert any(u.operando == '"Motor"' and u.acceso == Acceso.ESCRITURA for u in bloque.usos)


def test_fc_lleva_ret_val(validador):
    bloque = _generar_y_leer(_red_json([{"contacto": "#A"}, {"bobina": "#B"}], tipo="FC",
                                       interfaz={"Input": [{"nombre": "A"}], "Output": [{"nombre": "B"}]}),
                             validador)
    assert bloque.interfaz["Return"][0].nombre == "Ret_Val"


@pytest.mark.parametrize("logica, mensaje", [
    ({"caja": "TON", "entradas": {"PT": "T#1s"}}, "necesita `instancia`"),
    ({"caja": "TON", "instancia": "#T", "entradas": {"XX": "1"}}, "desconocidas"),
    ({"paralelo": [{"bobina": "#A"}, {"contacto": "#B"}]}, "no pueden terminar en bobina"),
    ([{"derivar": [{"bobina": "#A"}, {"bobina": "#B"}]}, {"contacto": "#C"}], "deben ir al final"),
    ({"caja": "NO_EXISTE"}, "no está en el catálogo"),
    ({"caja": "JMP_LIST"}, "usar CASE en SCL"),
    ({"contacto": "#Vec[1"}, "mal formado"),
    ({"caja": "CALCULATE", "entradas": {"in1": "#A", "in2": "#B"}}, "falta `ecuacion`"),
    ({"caja": "ADD", "ecuacion": "IN1", "entradas": {"in1": "#A"}}, "no lleva `ecuacion`"),
    ({"bobina_flanco": "P", "operando": "#A"}, "incompleto"),
    ({"caja_libre": {"version": "1.0"}}, "caja_libre"),
])
def test_errores_claros(logica, mensaje):
    with pytest.raises(EntradaInvalida, match=mensaje):
        flgnet(nodo(logica))


# --------------------------------------------------------------------------- v5: catálogo ampliado
def _partes(xml: str):
    raiz = etree.fromstring(xml.encode())
    return {p.get("Name"): p for p in raiz.iter("{*}Part")}, list(raiz.iter("{*}Wire")), raiz


def test_bobinas_en_serie_negada_y_de_flanco(validador):
    logica = [{"contacto": "#A"}, {"bobina": "#B", "negada": True},
              {"bobina_flanco": "P", "operando": "#C", "memoria": "#C_Mem"}, {"reset_temporizador": "#T1"}]
    xml = flgnet(nodo(logica))
    partes, cables, _ = _partes(xml)
    assert validador.errores(f"<Document>{xml}</Document>") == []
    assert partes["Coil"][0].tag.endswith("Negated") and partes["Coil"][0].get("Name") == "operand"
    assert {"PCoil", "ResetIECTimerCoil"} <= set(partes)
    # la salida de cada bobina alimenta a la siguiente
    encadenados = [(w[0].get("Name"), w[1].get("Name")) for w in cables
                   if w[0].tag.endswith("NameCon") and w[1].tag.endswith("NameCon")]
    assert encadenados.count(("out", "in")) == 3
    bloque = _generar_y_leer(_red_json(logica))
    assert "#B := NOT (#A)" in bloque.redes[0].sentencias


def test_derivar_reparte_el_mismo_flujo(validador):
    logica = [{"contacto": "#A"}, {"derivar": [{"bobina": "#M1"}, [{"contacto": "#B"}, {"set": "#M2"}]]}]
    bloque = _generar_y_leer(_red_json(logica), validador)
    assert set(bloque.redes[0].sentencias) == {"#M1 := #A", "S #M2  SI #A AND #B"}


def test_operandos_arreglo_bit_y_constantes(validador):
    datos = _red_json([{"contacto": "#Lista[#i].%X0"}, {"comparar": ["#Tabla[2,3]", ">", "#MAXIMO"]},
                       {"caja": "MOVE", "entradas": {"in": "16#FF"}, "salidas": {"out1": '"DB".Datos[1].Valor'}}],
                      interfaz={"Constant": [{"nombre": "MAXIMO", "tipo": "Int", "valor_inicial": "100"}]})
    xml = documento(bloque_desde_json(datos), constantes_globales=frozenset())
    assert validador.errores(xml) == []
    assert ('<Component Name="Lista" SliceAccessModifier="x0" AccessModifier="Array">'
            '<Access Scope="LocalVariable">') in xml
    assert xml.count("<ConstantType>DInt</ConstantType>") == 3            # índices 2, 3 y 1
    assert '<Access Scope="LocalConstant" UId="' in xml and '<Constant Name="MAXIMO" />' in xml
    assert "<ConstantType>Byte</ConstantType><ConstantValue>16#FF</ConstantValue>" in xml
    leido = leer_bloque(xml)
    assert any("#Tabla[2,3] > " in s for s in leido.redes[0].sentencias)


def test_constante_global_de_usuario():
    datos = _red_json([{"comparar": ["#Nivel", ">", '"LIMITE"']}, {"bobina": "#Alto"}])
    xml = documento(bloque_desde_json(datos), constantes_globales=frozenset({"LIMITE"}))
    assert '<Access Scope="GlobalConstant"' in xml and '<Constant Name="LIMITE" />' in xml
    assert '<Access Scope="GlobalVariable"' not in xml


def test_aritmetica_como_la_inserta_tia(validador):
    """Tipo automático, ENO sin evaluar y cardinalidad según los pines usados; nada de OpenCon."""
    xml = flgnet(nodo([{"contacto": "#Hab"},
                       {"caja": "ADD", "entradas": {"in1": "#A", "in2": "#B", "in3": "5"}, "salidas": {"out": "#S"}},
                       {"caja": "MOVE", "entradas": {"in": "0"}, "salidas": {"out1": "#X", "out2": "#Y"}}]))
    partes, _, raiz = _partes(xml)
    assert validador.errores(f"<Document>{xml}</Document>") == []
    suma, mover = partes["Add"], partes["Move"]
    assert suma.get("DisabledENO") == "true" and suma.get("Version") is None
    assert [(h.tag.split("}")[1], h.get("Name"), h.text) for h in suma] == [
        ("TemplateValue", "Card", "3"), ("AutomaticTyped", "SrcType", None)]
    assert mover[0].text == "2"
    assert not list(raiz.iter("{*}OpenCon"))
    con_eno = flgnet(nodo([{"caja": "ADD", "eno": True, "plantillas": {"SrcType": "Real"},
                            "entradas": {"in1": "#A", "in2": "2"}, "salidas": {"out": "#S"}}]))
    assert "DisabledENO" not in con_eno and "<ConstantValue>2.0</ConstantValue>" in con_eno


def test_cajas_con_formato_propio(validador):
    """Formatos que solo se conocen por la respuesta de TIA al importar (ver banco_instrucciones.py)."""
    xml = flgnet(nodo([{"contacto": "#A"}, {"derivar": [
        {"caja": "SET_BF", "entradas": {"operand": "#Bits[0]", "n": "4"}},
        {"caja": "ROL", "entradas": {"in": "#W", "n": "#N"}, "salidas": {"out": "#W"}},
        {"caja": "SEL", "entradas": {"g": "#G", "in0": "#I0", "in1": "#I1"}, "salidas": {"out": "#R"}},
        {"caja": "DECO", "entradas": {"in": "#N"}, "salidas": {"out": "#W"}},
        {"caja": "CALCULATE", "ecuacion": "IN1 * IN2", "entradas": {"in1": "#I0", "in2": "#I1"},
         "salidas": {"out": "#R"}}]}]))
    partes, cables, _ = _partes(xml)
    assert validador.errores(f"<Document>{xml}</Document>") == []
    assert {"SBitfield", "Rl", "Sel", "Deco", "Calc"} <= set(partes)
    assert partes["Sel"].get("DisabledENO") is None and partes["Rl"].get("DisabledENO") == "true"
    assert {h.get("Name") for h in partes["Deco"]} == {"value_type", "return_type"}
    assert partes["Calc"][0].tag.endswith("Equation") and partes["Calc"][0].text == "IN1 * IN2"
    uid = partes["SBitfield"].get("UId")
    assert any(c.get("UId") == uid and c.get("Name") == "en" for w in cables for c in w)


def test_caja_libre_para_instrucciones_de_libreria(validador):
    xml = flgnet(nodo([{"caja_libre": {"parte": "RD_SYS_T", "version": "1.0", "plantillas": {"date_type": "DTL"}},
                        "salidas": {"OUT": "#Ahora"}}]))
    partes, _, raiz = _partes(xml)
    assert validador.errores(f"<Document>{xml}</Document>") == []
    assert partes["RD_SYS_T"].get("Version") == "1.0" and partes["RD_SYS_T"][0].text == "DTL"
    assert len(list(raiz.iter("{*}OpenCon"))) == 0  # solo se cablean los pines que se indican


def test_lector_entiende_rangos(validador):
    bloque = _generar_y_leer(_red_json([{"caja": "IN_RANGE", "entradas": {"min": "0", "in": "#T", "max": "100"}},
                                        {"bobina": "#Ok"}]), validador)
    assert bloque.redes[0].sentencias == ["#Ok := 0 <= #T <= 100"]


def test_saltos_etiquetas_y_retornos(validador):
    datos = _red_json([{"contacto": "#A"}, {"saltar": "FIN"}])
    datos["redes"] += [{"titulo": "", "logica": [{"contacto": "#B"}, {"saltar_si_no": "FIN"}]},
                       {"titulo": "", "logica": [{"contacto": "#C"}, {"retornar": True}]},
                       {"titulo": "", "logica": [{"contacto": "#C"}, {"retornar": "#Ok"}]},
                       {"titulo": "", "etiqueta": "FIN", "logica": [{"contacto": "#D"}, {"bobina": "#M"}]}]
    xml = documento(bloque_desde_json(datos))
    assert validador.errores(xml) == []
    assert xml.count('<Access Scope="Label" UId="23"><Label Name="FIN" /></Access>') == 2
    assert '<Labels><LabelDeclaration UId="21"><Label Name="FIN" /></LabelDeclaration></Labels><Parts>' in xml
    assert xml.count('Name="label" />') == 2 and '<Part Name="ReturnValue"' in xml
    sentencias = [r.sentencias for r in leer_bloque(xml).redes]
    assert sentencias == [["JMP FIN  SI #A"], ["JMPN FIN  SI #B"], ["RET  SI #C"], ["RET #Ok  SI #C"],
                          ["ETIQUETA FIN:", "#M := #D"]]


@pytest.mark.parametrize("redes, mensaje", [
    ([{"logica": [{"saltar": "NO_EXISTE"}]}], "ninguna red declara"),
    ([{"logica": [{"saltar": "A"}]}, {"etiqueta": "A", "logica": [{"bobina": "#X"}]},
      {"etiqueta": "A", "logica": [{"bobina": "#Y"}]}], "repetidas"),
    ([{"etiqueta": "con espacio", "logica": [{"bobina": "#X"}]}], "no válida"),
    ([{"logica": [{"retornar": True}, {"bobina": "#X"}]}], "deben ir al final"),
])
def test_saltos_mal_escritos(redes, mensaje):
    datos = {"tipo": "FC", "nombre": "FC_X", "numero": 1, "redes": redes}
    with pytest.raises(EntradaInvalida, match=mensaje):
        documento(bloque_desde_json(datos))


def test_bobinas_de_temporizador(validador):
    logica = [{"contacto": "#A"}, {"bobina_temporizador": "TON", "instancia": "#T1", "tiempo": "T#3s"},
              {"bobina_temporizador": "pt", "instancia": "#T1", "tiempo": "#Consigna"}]
    xml = flgnet(nodo(logica))
    partes, cables, _ = _partes(xml)
    assert validador.errores(f"<Document>{xml}</Document>") == []
    assert partes["CoilTON"][0].get("Name") == "time_type" and len(partes["PtCoil"]) == 0
    pines = {(c.get("UId"), c.get("Name")) for w in cables for c in w if c.tag.endswith("NameCon")}
    assert (partes["CoilTON"].get("UId"), "value") in pines and (partes["PtCoil"].get("UId"), "pt") in pines
    bloque = _generar_y_leer(_red_json(logica))
    assert bloque.redes[0].sentencias == ["TON #T1 (T#3s)  SI #A", "PT #T1 (#Consigna)  SI #A"]
    with pytest.raises(EntradaInvalida, match="no válida"):
        nodo({"bobina_temporizador": "CTU", "instancia": "#C", "tiempo": "T#1s"})


def test_catalogo_coherente_con_la_verificacion():
    for clave, d in cat.CATALOGO.items():
        assert d.familia and d.descripcion, clave
        assert clave == clave.upper()
        assert cat.ayuda_instruccion(clave).startswith(clave)
    verificadas = cat._verificacion()
    assert set(verificadas) <= set(cat.CATALOGO), "el JSON de verificación tiene instrucciones que ya no existen"
    assert cat.estado_verificacion("TON") == "ok" and cat.estado_verificacion("conv") == "ok"
    assert "usar CASE" in cat.ayuda_instruccion("SWITCH")

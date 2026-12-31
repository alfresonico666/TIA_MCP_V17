"""Bloques aprendidos como plantillas propias: índice, plan de traída y adaptación del XML (sin TIA)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tia_mcp.errores import EntradaInvalida, NoEncontrado
from tia_mcp.openness import conocimiento
from tia_mcp.simaticml import reutilizar
from tia_mcp.simaticml.kop.desde_json import bloque_desde_json
from tia_mcp.simaticml.kop.generador import documento
from tia_mcp.simaticml.lector import leer_bloque

NS = "http://www.siemens.com/automation/Openness/SW/Interface/v5"
CABECERA = '<?xml version="1.0" encoding="utf-8"?>\n<Document><Engineering version="V17" />'


def _miembros(miembros: dict[str, str]) -> str:
    filas = "".join(f'<Member Name="{n}" Datatype="{t.replace(chr(34), "&quot;")}" />' for n, t in miembros.items())
    return f'<Interface><Sections xmlns="{NS}"><Section Name="Static">{filas}</Section></Sections></Interface>'


def _udt(nombre: str, miembros: dict[str, str]) -> str:
    return (f'{CABECERA}<SW.Types.PlcStruct ID="0"><AttributeList>{_miembros(miembros)}<Name>{nombre}</Name>'
            f"</AttributeList></SW.Types.PlcStruct></Document>")


def _db(nombre: str, numero: int, miembros: dict[str, str], instancia_de: str = "") -> str:
    clase = "InstanceDB" if instancia_de else "GlobalDB"
    de = f"<InstanceOfName>{instancia_de}</InstanceOfName><InstanceOfType>FB</InstanceOfType>" if instancia_de else ""
    return (f'{CABECERA}<SW.Blocks.{clase} ID="0"><AttributeList><AutoNumber>true</AutoNumber>{de}'
            f"{_miembros(miembros)}<Name>{nombre}</Name><Number>{numero}</Number>"
            f"<ProgrammingLanguage>DB</ProgrammingLanguage></AttributeList></SW.Blocks.{clase}></Document>")


def _kop(datos: dict, llamados: dict[str, dict] | None = None) -> str:
    definicion = bloque_desde_json(datos, (llamados or {}).__getitem__)
    return documento(definicion, constantes_globales=frozenset({"VEL_MAX"}))


FB_MOTOR = {"tipo": "FB", "nombre": "FB_Motor", "numero": 12, "interfaz": {
    "Input": [{"nombre": "Marcha", "tipo": "Bool"}], "Output": [{"nombre": "Motor", "tipo": "Bool"}],
    "InOut": [{"nombre": "Datos", "tipo": '"UDT_Motor"'}]}, "redes": [
    {"titulo": "Marcha", "logica": [{"contacto": "#Marcha"}, {"contacto": '"Paro_Emergencia"', "negado": True},
                                    {"comparar": ['"DB_Datos".Velocidad', "<", '"VEL_MAX"'], "tipo": "Int"},
                                    {"bobina": "#Motor"}]},
    {"titulo": "Escala", "logica": {"llamar": "FC_Escala", "parametros": {"A": "#Marcha"}}}]}
FC_ESCALA = {"tipo": "FC", "nombre": "FC_Escala", "numero": 7, "interfaz": {"Input": [{"nombre": "A", "tipo": "Bool"}]},
             "redes": [{"titulo": "Nada", "logica": [{"contacto": "#A"}, {"bobina": '"Piloto"'}]}]}
MAIN = {"tipo": "OB", "nombre": "Main", "numero": 1, "redes": [{"titulo": "Motor 1", "logica": {
    "llamar": "FB_Motor", "instancia": "DB_Motor1", "parametros": {"Marcha": '"Marcha"', "Motor": '"Motor"'}}}]}
CON_FALTA = {"tipo": "FC", "nombre": "FC_Con_Falta", "numero": 9, "interfaz": {}, "redes": [
    {"titulo": "Llama", "logica": {"llamar": "FC_No_Exportado", "parametros": {"A": "TRUE"}}}]}
INTERFACES = {"FC_Escala": {"A": ("Input", "Bool")}, "FC_No_Exportado": {"A": ("Input", "Bool")},
              "FB_Motor": {"Marcha": ("Input", "Bool"), "Motor": ("Output", "Bool")}}


def _circular(nombre: str, llama_a: str, numero: int) -> str:
    return _kop({"tipo": "FC", "nombre": nombre, "numero": numero, "interfaz": {}, "redes": [
        {"titulo": "Llama", "logica": {"llamar": llama_a, "parametros": {}}}]}, {llama_a: {}})


@pytest.fixture
def aprendido(tmp_path: Path) -> Path:
    """Lo que deja `tia_conocimiento(aprender)` de un PLC: bloques y UDT en XML, con sus carpetas."""
    archivos = {
        "udt/UDT_Base.xml": _udt("UDT_Base", {"Activo": "Bool"}),
        "udt/Equipos/UDT_Motor.xml": _udt("UDT_Motor", {"Base": '"UDT_Base"', "Lista": 'Array[0..3] of "UDT_Base"'}),
        "bloques/Equipos/FB_Motor.xml": _kop(FB_MOTOR, INTERFACES),
        "bloques/FC_Escala.xml": _kop(FC_ESCALA),
        "bloques/Main.xml": _kop(MAIN, INTERFACES),
        "bloques/Datos/DB_Datos.xml": _db("DB_Datos", 3, {"Velocidad": "Int", "Motor1": '"UDT_Motor"'}),
        "bloques/Datos/DB_Motor1.xml": _db("DB_Motor1", 4, {"Marcha": "Bool"}, instancia_de="FB_Motor"),
        "bloques/FC_Con_Falta.xml": _kop(CON_FALTA, INTERFACES),
        "bloques/FC_Ida.xml": _circular("FC_Ida", "FC_Vuelta", 20),
        "bloques/FC_Vuelta.xml": _circular("FC_Vuelta", "FC_Ida", 21),
        "tags/Tabla.xml": "<Document><SW.Tags.PlcTagTable ID='0'><AttributeList><Name>Tabla</Name></AttributeList>"
                          "</SW.Tags.PlcTagTable></Document>",
    }
    plc = tmp_path / "Linea_3" / "PLC_1"
    for ruta, contenido in archivos.items():
        (plc / ruta).parent.mkdir(parents=True, exist_ok=True)
        (plc / ruta).write_text(contenido, encoding="utf-8")
    (tmp_path / "Linea_3" / conocimiento.ARCHIVO_PERFIL).write_text("# Perfil", encoding="utf-8")
    return plc


def _orden(plan: reutilizar.Plan) -> list[str]:
    return [a.nombre for a in plan.traer]


def test_indice_lee_la_cabecera_de_cada_bloque_y_udt(aprendido):
    indice = reutilizar.indice(aprendido)
    assert set(indice) == {"UDT_Base", "UDT_Motor", "FB_Motor", "FC_Escala", "Main", "DB_Datos", "DB_Motor1",
                           "FC_Con_Falta", "FC_Ida", "FC_Vuelta"}
    motor, udt, db = indice["FB_Motor"], indice["UDT_Motor"], indice["DB_Motor1"]
    assert (motor.clase, motor.lenguaje, motor.numero, motor.carpeta) == ("FB", "LAD", 12, "Equipos")
    assert (udt.clase, udt.lenguaje, udt.numero, udt.carpeta) == ("UDT", "", None, "Equipos")
    assert (db.clase, db.lenguaje, db.numero, db.carpeta) == ("InstanceDB", "DB", 4, "Datos")
    assert indice["FC_Escala"].carpeta == ""
    assert reutilizar.indice(aprendido / "no_existe") == {}


def test_el_plan_trae_cada_cosa_despues_de_lo_que_necesita(aprendido):
    indice = reutilizar.indice(aprendido)
    plan = reutilizar.planear(indice, "FB_Motor", set(), {})
    orden = _orden(plan)
    assert set(orden) == {"UDT_Base", "UDT_Motor", "DB_Datos", "FC_Escala", "FB_Motor"} and orden[-1] == "FB_Motor"
    assert orden.index("UDT_Base") < orden.index("UDT_Motor") < orden.index("DB_Datos")
    # Variables de las tablas y constantes de usuario no se traen: se avisa de que deben existir.
    assert plan.globales == ("Paro_Emergencia", "VEL_MAX", "Piloto")
    assert plan.ya_estan == () and plan.faltan == ()
    principal = _orden(reutilizar.planear(indice, "Main", set(), {}))
    assert principal[-1] == "Main" and principal.index("FB_Motor") < principal.index("DB_Motor1")


def test_lo_que_el_plc_ya_tiene_no_se_trae_ni_se_recorre(aprendido):
    indice = reutilizar.indice(aprendido)
    plan = reutilizar.planear(indice, "FB_Motor", {"UDT_Motor", "FC_Escala", "DB_Datos"}, {})
    assert _orden(plan) == ["FB_Motor"] and set(plan.ya_estan) == {"UDT_Motor", "FC_Escala", "DB_Datos"}
    assert plan.globales == ("Paro_Emergencia", "VEL_MAX")            # "Piloto" era de FC_Escala, que no se trae
    # Con otro nombre de destino ya no choca con el que existe: se trae.
    renombrado = reutilizar.planear(indice, "FB_Motor", {"UDT_Motor", "FC_Escala", "DB_Datos"},
                                    {"FC_Escala": "FC_Escala_2"})
    assert _orden(renombrado) == ["FC_Escala", "FB_Motor"]
    assert renombrado.lineas({"FC_Escala": "FC_Escala_2"})[:2] == ["  1. FC FC_Escala -> FC_Escala_2",
                                                                  "  2. FB FB_Motor  [Equipos]"]


def test_dependencias_que_no_se_aprendieron_y_llamadas_circulares(aprendido):
    indice = reutilizar.indice(aprendido)
    plan = reutilizar.planear(indice, "FC_Con_Falta", set(), {})
    assert plan.faltan == ("FC_No_Exportado",) and _orden(plan) == ["FC_Con_Falta"]
    assert any(linea.startswith("FALTAN") and "FC_No_Exportado" in linea for linea in plan.lineas({}))
    assert _orden(reutilizar.planear(indice, "FC_Ida", set(), {})) == ["FC_Vuelta", "FC_Ida"]
    with pytest.raises(NoEncontrado, match="FB_Motor"):
        reutilizar.planear(indice, "FB_Motro", set(), {})


def test_adaptar_cambia_el_nombre_propio_los_que_usa_y_el_numero(aprendido, validador):
    indice = reutilizar.indice(aprendido)
    cambios = {"FB_Motor": "FB_Bomba", "UDT_Motor": "UDT_Bomba", "FC_Escala": "FC_Escalar", "DB_Datos": "DB_Proceso",
               "Paro_Emergencia": "Paro_General", "VEL_MAX": "VEL_BOMBA", "Marcha": "NO_ES_GLOBAL"}
    xml = reutilizar.adaptar(indice["FB_Motor"].archivo.read_text(encoding="utf-8"), cambios, 40)
    assert validador.errores(xml) == []
    bloque = leer_bloque(xml)
    assert (bloque.nombre, bloque.numero) == ("FB_Bomba", 40)
    assert bloque.interfaz["InOut"][0].tipo == '"UDT_Bomba"'
    assert bloque.interfaz["Input"][0].nombre == "Marcha"                # una variable local no es un nombre global
    assert bloque.llamadas[0].bloque == "FC_Escalar"
    assert bloque.redes[0].sentencias == [
        '#Motor := #Marcha AND NOT "Paro_General" AND "DB_Proceso".Velocidad < "VEL_BOMBA"']
    udt = reutilizar.adaptar(indice["UDT_Motor"].archivo.read_bytes(), {"UDT_Motor": "UDT_Bomba", "UDT_Base": "UDT_B"})
    assert "<Name>UDT_Bomba</Name>" in udt and udt.count("&quot;UDT_B&quot;") == 2 and "UDT_Base" not in udt
    instancia = reutilizar.adaptar(indice["DB_Motor1"].archivo.read_bytes(), cambios, 8)
    assert "<InstanceOfName>FB_Bomba</InstanceOfName>" in instancia and "<Number>8</Number>" in instancia
    assert "<Name>DB_Motor1</Name>" in instancia


def test_sin_cambios_el_bloque_dice_lo_mismo(aprendido):
    original = reutilizar.indice(aprendido)["FB_Motor"].archivo.read_text(encoding="utf-8")
    antes, despues = leer_bloque(original), leer_bloque(reutilizar.adaptar(original, {}))
    assert (antes.nombre, antes.numero, antes.interfaz) == (despues.nombre, despues.numero, despues.interfaz)
    assert [r.sentencias for r in antes.redes] == [r.sentencias for r in despues.redes]


# --------------------------------------------------------------------------- traer al PLC (TIA simulado)
class PlcSimulado:
    """Lo que `conocimiento.traer` consulta del PLC de destino y lo que importa en él, en orden."""
    def __init__(self, monkeypatch, bloques=(), udt=(), variables=()) -> None:
        self.bloques = [SimpleNamespace(nombre=n, tipo=t, numero=num) for n, t, num in bloques]
        self.udt, self.importado, self.compilados = list(udt), [], []
        tabla = SimpleNamespace(Tags=[SimpleNamespace(Name=v) for v in variables], UserConstants=[])
        mod = conocimiento
        monkeypatch.setattr(mod.bloques, "recorrer",
                            lambda _: [(SimpleNamespace(Name=b.nombre), "") for b in self.bloques])
        monkeypatch.setattr(mod.bloques, "listar", lambda _: self.bloques)
        monkeypatch.setattr(mod.tipos, "recorrer", lambda _: [(SimpleNamespace(Name=n), "") for n in self.udt])
        monkeypatch.setattr(mod.tipos, "importar_xml", lambda _s, _p, xml: self._importar(xml, None, False))
        monkeypatch.setattr(mod.tags, "recorrer_tablas", lambda _: [(tabla, "")])
        monkeypatch.setattr(mod.vigilar, "exigir_sobrescribibles", lambda *_: None)
        monkeypatch.setattr(mod.vigilar, "vistos", lambda *_: None)

    def importar_xml(self, _plc, xml, carpeta, compilar_despues=True):
        return self._importar(xml, carpeta, compilar_despues)

    def _importar(self, xml: str, carpeta, compilar: bool) -> str:
        leido = leer_bloque(xml)
        self.importado.append((leido.tipo, leido.nombre, leido.numero, carpeta))
        if leido.tipo == "UDT":
            self.udt.append(leido.nombre)
        else:
            self.bloques.append(SimpleNamespace(nombre=leido.nombre, tipo=leido.tipo, numero=leido.numero))
        if compilar:
            self.compilados.append(leido.nombre)
        return f"Importado: {leido.nombre}\nCompilación: correcta | errores: 0"


def _sesion(aprendido: Path):
    return SimpleNamespace(config=SimpleNamespace(dir_conocimiento=aprendido.parent.parent))


def test_sin_aplicar_solo_se_muestra_el_plan(aprendido, monkeypatch):
    plc = PlcSimulado(monkeypatch, udt=["UDT_Base"], variables=["Paro_Emergencia"])
    texto = conocimiento.traer(_sesion(aprendido), plc, plc, "Linea_3", "FB_Motor", {"FB_Motor": "FB_Bomba"})
    assert texto.startswith("Plan para traer FB_Motor de Linea_3 (SIMULACIÓN")
    assert "FB FB_Motor -> FB_Bomba  [Equipos]" in texto and "Ya están en el PLC y no se tocan: UDT_Base" in texto
    assert "deben existir en el PLC: VEL_MAX, Piloto" in texto          # Paro_Emergencia ya está en las tablas
    assert plc.importado == []


def test_traer_importa_en_orden_conserva_numeros_libres_y_compila_al_final(aprendido, monkeypatch):
    plc = PlcSimulado(monkeypatch, bloques=[("FB_Otro", "FB", 12), ("DB_Viejo", "GlobalDB", 3)])
    texto = conocimiento.traer(_sesion(aprendido), plc, plc, "Linea_3/PLC_1", "Main", {"FB_Motor": "FB_Bomba"},
                               aplicar=True)
    nombres = [nombre for _, nombre, _, _ in plc.importado]
    assert nombres[-1] == "Main" and nombres.index("FB_Bomba") < nombres.index("DB_Motor1")
    por_nombre = {nombre: (tipo, numero, carpeta) for tipo, nombre, numero, carpeta in plc.importado}
    assert por_nombre["FB_Bomba"] == ("FB", 13, "Equipos")              # el 12 lo usa otro FB: el siguiente libre
    assert por_nombre["FC_Escala"] == ("FC", 7, None)                   # libre: conserva el del equipo
    assert por_nombre["DB_Datos"] == ("GlobalDB", 4, "Datos")           # los DB comparten numeración entre sí
    assert por_nombre["DB_Motor1"] == ("InstanceDB", 5, "Datos")
    assert por_nombre["Main"] == ("OB", 1, None)                        # un OB conserva su número
    assert plc.compilados == ["Main"] and texto.startswith("Traído de Linea_3/PLC_1:") and "errores: 0" in texto
    plc.importado.clear()
    conocimiento.traer(_sesion(aprendido), plc, plc, "Linea_3", "FC_Escala", {"FC_Escala": "FC_Copia"}, "Reusados",
                       aplicar=True)
    assert plc.importado == [("FC", "FC_Copia", 8, "Reusados")]         # carpeta pedida; el 7 ya lo usa FC_Escala


def test_no_se_trae_nada_si_falta_una_dependencia_y_se_dice_cual(aprendido, monkeypatch):
    plc = PlcSimulado(monkeypatch)
    with pytest.raises(EntradaInvalida, match=r"(?s)no se aprendió.*FALTAN.*FC_No_Exportado"):
        conocimiento.traer(_sesion(aprendido), plc, plc, "Linea_3", "FC_Con_Falta", {}, aplicar=True)
    assert plc.importado == []
    solo_udt = conocimiento.traer(_sesion(aprendido), plc, plc, "Linea_3", "UDT_Motor", {}, aplicar=True)
    assert [n for _, n, _, _ in plc.importado] == ["UDT_Base", "UDT_Motor"] and "Es un UDT" in solo_udt


def test_el_origen_es_un_proyecto_aprendido_y_un_solo_plc(aprendido, monkeypatch):
    plc, sesion = PlcSimulado(monkeypatch), _sesion(aprendido)
    assert {a.nombre for a in conocimiento.aprendidos(sesion, "Linea_3")} >= {"FB_Motor", "UDT_Motor"}
    with pytest.raises(NoEncontrado, match="Linea_3"):
        conocimiento.aprendidos(sesion, "Linea_9")
    with pytest.raises(NoEncontrado, match="PLC_1"):
        conocimiento.aprendidos(sesion, "Linea_3/PLC_7")
    (aprendido.parent / "PLC_2" / "bloques").mkdir(parents=True)
    with pytest.raises(EntradaInvalida, match=r"2 PLC aprendidos \(PLC_1, PLC_2\)"):
        conocimiento.traer(sesion, plc, plc, "Linea_3", "FB_Motor", {})

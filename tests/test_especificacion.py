"""Proyecto desde una especificación YAML: validación, lista de E/S en Excel, plan y generación por etapas."""
from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from tia_mcp.errores import EntradaInvalida, OperacionTiaFallida
from tia_mcp.especificacion import excel, modelo
from tia_mcp.especificacion.plan import ETAPAS, como_texto, planear
from tia_mcp.openness import generacion
from tia_mcp.openness.compilacion import MensajeCompilacion, ResultadoCompilacion

EJEMPLO = Path(__file__).parents[1] / "ejemplos" / "estacion" / "especificacion.yaml"
MINIMA = """
plc: {nombre: PLC_1}
senales:
  - {nombre: PB_Marcha, direccion: "%I0.0"}
  - {nombre: AI_Nivel, direccion: "%IW64", tipo: Int, tabla: Analogicas}
  - {nombre: M_Paso, direccion: "%MB10"}
"""


def _leer(texto: str, carpeta: Path = EJEMPLO.parent) -> modelo.Especificacion:
    return modelo.leer(texto, carpeta)


def _errores(texto: str) -> str:
    with pytest.raises(modelo.EspecificacionInvalida) as fallo:
        _leer(texto)
    return str(fallo.value)


# --------------------------------------------------------------------------- validar y planear
def test_el_ejemplo_del_repo_es_valido_y_su_plan_va_por_etapas():
    e = _leer(EJEMPLO.read_text(encoding="utf-8"))
    assert e.avisos == []
    assert [b.nombres for b in e.bloques][:3] == [("UDT_Estacion",), ("DB_HMI",), ("FB_Banda",)]
    pasos = planear(e)
    assert [sum(p.etapa == etapa for p in pasos) for etapa in ETAPAS] == [4, 4, 9, 2]
    assert [p.accion for p in pasos if p.etapa == "hardware"] == ["plc", "interfaz", "panel", "interfaz"]
    texto = como_texto(pasos)
    assert "Etapa programa (9 pasos; al terminar compila el software del PLC)" in texto
    assert "9. bloque KOP: Main" in texto and "fuente SCL: FB_Vigilancia en la carpeta 'Sujecion'" in texto
    assert como_texto(pasos, "hmi").startswith("Etapa hmi (2 pasos")


def test_una_senal_toma_tipo_y_tabla_de_su_direccion():
    e = _leer(MINIMA)
    assert [(s.tipo, s.tabla) for s in e.senales] == [("Bool", "Entradas"), ("Int", "Analogicas"), ("Byte", "Marcas")]
    assert como_texto(planear(e), "hardware") == "Etapa hardware: nada que hacer."     # el PLC ya está en el proyecto
    assert "comparten memoria" in _leer(MINIMA + '  - {nombre: M_Bit, direccion: "%M10.3"}\n').avisos[0]


def test_validar_devuelve_todos_los_errores_de_una_vez():
    texto = _errores("""
plc: {nombre: PLC_1, referencia: "6ES7 214-1BG40-0XB0", ip: 300.1.1.1}
velocidad: 3
senales:
  - {nombre: A, direccion: "%I0.0"}
  - {nombre: A, direccion: "%X9"}
  - {nombre: A, direccion: "%I0.1", color: rojo}
  - {nombre: A, direccion: "%I0.2"}
bloques:
  - scl: "FUNCTION_BLOCK \\"FB_Roto\\"\\nBEGIN\\n   IF #A THEN\\nEND_FUNCTION_BLOCK\\n"
  - archivo: no_existe.scl
  - {kop: {tipo: FB, nombre: FB_X, redes: []}, scl: "x"}
  - db_instancia: {nombre: IDB_X}
observacion:
  - {tabla: Prueba, senales: [A, Fantasma]}
hmi:
  tablas: [{db: DB_HMI, tabla: Tags}]
""")
    for esperado in ("clave desconocida 'velocidad'", "plc.ip: '300.1.1.1' no es una dirección IPv4",
                     "plc.referencia: falta la versión", "'%X9' no es una dirección", "no se conoce color",
                     "bloques[0] (scl)", "no existe el archivo", "bloques[2]: se espera una sola",
                     "bloques[3] (db_instancia)", "no están en las señales: Fantasma",
                     "hace falta `conexion`", "señal o constante repetido: 'A'"):
        assert esperado in texto, esperado


def test_un_bloque_kop_se_convierte_al_validar_como_al_crearlo():
    fb = ("  - kop: {tipo: FB, nombre: FB_Motor, interfaz: {Input: [{nombre: Marcha}], Output: [{nombre: Motor}]}, "
          "redes: [{logica: [{contacto: '#Marcha'}, {bobina: '#Motor'}]}]}\n")
    llamada = ("  - kop: {tipo: OB, nombre: Main, redes: [{logica: {llamar: FB_Motor, instancia: IDB_Motor, "
               "parametros: {%s: '\"PB_Marcha\"'}}}]}\n")
    base = MINIMA + "bloques:\n"
    assert len(_leer(base + fb + llamada % "Marcha").bloques) == 2
    assert "No conozco la sección/tipo del parámetro 'Arranque' de FB_Motor" in _errores(
        base + fb + llamada % "Arranque")
    # la interfaz de un bloque que no define la especificación en KOP solo se puede leer en TIA: se acepta aquí
    assert len(_leer(base + llamada % "Arranque").bloques) == 1
    assert "bloque 'FB_Raro' (kop)" in _errores(base + "  - kop: {tipo: FB, nombre: FB_Raro, redes: "
                                                       "[{logica: [{teletransportar: '#A'}]}]}\n")
    assert "el DB de instancia 'IDB_Y' usa 'FB_Y'" in _leer(
        base + "  - db_instancia: {nombre: IDB_Y, fb: FB_Y}\n").avisos[0]


# --------------------------------------------------------------------------- lista de E/S en Excel
@pytest.fixture
def lista_es(tmp_path) -> Path:
    libro = Workbook()
    libro.active.title = "Portada"
    libro.active.append(["Lista de entradas y salidas"])
    hoja = libro.create_sheet("ES")
    for fila in (["Máquina de ejemplo"], [], ["N.º", "Símbolo", "Dirección", "Tipo de datos", "Descripción"],
                 [1, "PB_Marcha", "I0.0", "Bool", "Pulsador de marcha"], [2, "KM1_Banda", "A 0.0", None, "Contactor"],
                 [3, "AI_Nivel", "%IW64", "Int", None], [], [4, "Reserva", "libre", None, None],
                 [5, None, "E 0.7", None, None]):
        hoja.append(fila)
    ruta = tmp_path / "Lista_ES.xlsx"
    libro.save(ruta)
    return ruta


def test_la_lista_de_es_se_lee_del_excel_sin_tocarlo(lista_es):
    antes = lista_es.read_bytes()
    senales, omitidas = excel.leer_senales(lista_es)
    assert [(s["nombre"], s["direccion"]) for s in senales] == [
        ("PB_Marcha", "%I0.0"), ("KM1_Banda", "%Q0.0"), ("AI_Nivel", "%IW64")]
    assert senales[0]["comentario"] == "Pulsador de marcha" and senales[2]["fila"] == "hoja 'ES', fila 6"
    assert len(omitidas) == 2 and "fila 8" in omitidas[0] and "fila 9" in omitidas[1]
    assert "- {nombre: KM1_Banda, direccion: '%Q0.0', comentario: Contactor}" in excel.como_yaml(senales)
    assert lista_es.read_bytes() == antes
    with pytest.raises(excel.ExcelInvalido, match="Hojas: Portada, ES"):
        excel.leer_senales(lista_es, "Lista")
    with pytest.raises(excel.ExcelInvalido, match="cabecera"):
        excel.leer_senales(lista_es, "Portada")


def test_la_especificacion_toma_las_senales_del_excel(lista_es):
    e = modelo.leer("plc: {nombre: PLC_1}\nexcel: {archivo: Lista_ES.xlsx}\n"
                    'senales:\n  - {nombre: H1_Falla, direccion: "%Q0.1"}\n', lista_es.parent)
    assert [s.nombre for s in e.senales] == ["PB_Marcha", "KM1_Banda", "AI_Nivel", "H1_Falla"]
    assert [s.tipo for s in e.senales] == ["Bool", "Bool", "Int", "Bool"]
    assert len(e.avisos) == 2 and e.avisos[0].startswith("excel, hoja 'ES', fila 8")
    with pytest.raises(modelo.EspecificacionInvalida, match="excel: No existe el archivo"):
        modelo.leer("plc: {nombre: PLC_1}\nexcel: {archivo: otra.xlsx}\n", lista_es.parent)


# --------------------------------------------------------------------------- generar por etapas (TIA simulado)
@pytest.fixture
def tia(monkeypatch):
    """Los servicios de TIA cambiados por anotadores: qué se llamó y en qué orden."""
    hechos: list[str] = []
    estado = SimpleNamespace(hechos=hechos, compilacion=ResultadoCompilacion("Success", 0, 0), falla_en="")

    def servicio(nombre: str, devuelve: object = "hecho", detalle: int | None = None):
        def llamar(*argumentos, **_):
            hecho = nombre if detalle is None else f"{nombre} {_nombre_de(argumentos[detalle])}"
            if hecho == estado.falla_en:
                raise EntradaInvalida("TIA lo rechazó")
            hechos.append(hecho)
            return devuelve
        return llamar

    def compilar(_sesion, _objeto):
        hechos.append("compilar")
        return estado.compilacion

    programador = SimpleNamespace(sobrescribir_sin_leer=False, importar_scl=servicio("scl", "Importado: x", 1),
                                  crear_kop=servicio("kop", "Importado: x", 1), crear_fup=servicio("fup"))
    monkeypatch.setattr(generacion.hardware, "plc", lambda _sesion, _nombre=None: "sw")
    monkeypatch.setattr(generacion.hardware, "plcs", lambda _sesion: [])
    monkeypatch.setattr(generacion.hardware, "agregar_plc", servicio("plc"))
    monkeypatch.setattr(generacion.hardware, "dispositivo_del_plc", lambda *_: "estacion")
    monkeypatch.setattr(generacion.hardware, "buscar_dispositivo", lambda *_: "panel")
    monkeypatch.setattr(generacion.red, "_primer_nodo", lambda *_: SimpleNamespace(ConnectedSubnet="PN/IE_1"))
    monkeypatch.setattr(generacion.red, "configurar_interfaz", servicio("interfaz", ["IP puesta"]))
    monkeypatch.setattr(generacion.tags, "crear_o_actualizar", servicio("tags", ["+ A Bool %I0.0", "= B Bool %I0.1"]))
    monkeypatch.setattr(generacion.tags, "crear_o_actualizar_constantes", servicio("constantes", ["+ T"]))
    monkeypatch.setattr(generacion.observacion, "crear", servicio("observacion"))
    monkeypatch.setattr(generacion.bloques, "buscar_o_nada", lambda *_: None)
    monkeypatch.setattr(generacion.bloques, "buscar", lambda _sw, nombre: nombre)
    monkeypatch.setattr(generacion.vigilar, "compilar_si_hace_falta", servicio("consistente", None, 1))
    monkeypatch.setattr(generacion.vigilar, "cambio_propio", lambda _sesion: nullcontext())
    monkeypatch.setattr(generacion.bloques, "crear_db_instancia", servicio("instancia", "DB creado", 1))
    monkeypatch.setattr(generacion, "compilar", compilar)
    estado.generar = lambda etapa, **opciones: generacion.generar(
        object(), programador, _leer(EJEMPLO.read_text(encoding="utf-8")), etapa, **opciones)
    estado.programador = programador
    return estado


def _nombre_de(argumento: object) -> str:
    if isinstance(argumento, dict):
        return str(argumento["nombre"])
    texto = str(argumento)
    return texto.split('"')[1] if '"' in texto else texto


def test_la_etapa_de_programa_importa_en_orden_y_compila_una_vez(tia):
    informe = tia.generar("programa")
    assert tia.hechos == ["scl UDT_Estacion", "scl DB_HMI", "kop FB_Banda", "kop FB_Sujecion", "scl FB_Vigilancia",
                          "consistente FB_Banda", "instancia IDB_Banda", "consistente FB_Sujecion",
                          "instancia IDB_Sujecion", "consistente FB_Vigilancia", "instancia IDB_Vigilancia",
                          "kop Main", "compilar"]
    assert "✔ 9. bloque KOP: Main" in informe and informe.endswith("ETAPA TERMINADA: programa.")
    assert tia.programador.sobrescribir_sin_leer is False


def test_un_paso_que_falla_detiene_la_etapa_y_dice_que_quedo_hecho(tia):
    tia.falla_en = "kop FB_Sujecion"
    with pytest.raises(OperacionTiaFallida) as fallo:
        tia.generar("programa", sobrescribir=True)
    informe = str(fallo.value)
    assert "✔ 3. bloque KOP: FB_Banda" in informe and "✖ 4. máquina de estados: FB_Sujecion" in informe
    assert "TIA lo rechazó" in informe and "ETAPA DETENIDA en el paso 4 de 9" in informe
    assert tia.hechos == ["scl UDT_Estacion", "scl DB_HMI", "kop FB_Banda"]      # ni lo siguiente ni la compilación
    assert tia.programador.sobrescribir_sin_leer is False                       # el permiso no sobrevive al fallo


def test_si_la_etapa_no_compila_lo_dice_y_no_da_por_terminada(tia):
    tia.compilacion = ResultadoCompilacion("Error", 1, 0, [MensajeCompilacion("Error", "FB_Banda", "tag no definido")])
    informe = tia.generar("variables")
    assert tia.hechos == ["tags", "tags", "constantes", "observacion", "compilar"]
    assert "1 nuevas y 1 actualizadas." in informe and "tag no definido" in informe
    assert "ETAPA CON ERRORES DE COMPILACIÓN: variables" in informe and "TERMINADA" not in informe


def test_el_hardware_que_ya_esta_no_se_duplica(tia, monkeypatch):
    monkeypatch.setattr(generacion.hardware, "plcs", lambda _sesion: [(None, SimpleNamespace(Name="PLC_1"))])
    informe = tia.generar("hardware")
    assert tia.hechos == ["interfaz", "interfaz", "compilar"]           # ni otro PLC ni otro panel
    assert informe.count("Ya estaba en el proyecto.") == 2


def test_las_variables_hmi_no_se_importan_sin_confirmar_la_conexion(tia):
    with pytest.raises(EntradaInvalida, match=r"HMI_Connection_1.*conexion_confirmada=true"):
        tia.generar("hmi")
    assert tia.hechos == []
    with pytest.raises(EntradaInvalida, match="hardware, variables, programa, hmi"):
        tia.generar("todo")

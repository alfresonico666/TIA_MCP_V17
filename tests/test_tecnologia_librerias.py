"""Objetos tecnológicos y librerías: la lógica que rodea a Openness, con objetos simulados (sin TIA)."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from tia_mcp.configuracion import Configuracion
from tia_mcp.errores import EntradaInvalida, NoEncontrado, OperacionTiaFallida
from tia_mcp.openness import atributos, librerias, tecnologia
from tia_mcp.servidor import crear_servidor

HAY_TIA = (Configuracion.desde_entorno().dir_tia / "lib" / "Spec").is_dir()


# --------------------------------------------------------------------------- simulados
class Coleccion(list):
    """Una composición de Openness: se recorre, busca por nombre y crea."""
    def __init__(self, elementos=(), al_crear=None) -> None:
        super().__init__(elementos)
        self.al_crear = al_crear or (lambda *argumentos: SimpleNamespace(Name=_nombre_de(argumentos[0])))

    def Find(self, nombre):
        return next((e for e in self if str(getattr(e, "Name", getattr(e, "VersionNumber", ""))) == str(nombre)), None)

    def Create(self, *argumentos):
        creado = self.al_crear(*argumentos)
        self.append(creado)
        return creado

    CreateFrom = Create


def _nombre_de(origen) -> str:
    if isinstance(origen, str):
        return origen
    descripciones = getattr(origen, "ContentDescriptions", None)
    if descripciones:
        return descripciones[0].ContentName
    return getattr(getattr(origen, "TypeObject", origen), "Name", "?")


class Clase:
    """Objeto con el nombre de clase de Openness que el código consulta con GetType().Name."""
    def __init__(self, clase: str, **datos) -> None:
        self._clase = clase
        self.__dict__.update(datos)

    def GetType(self):
        return SimpleNamespace(Name=self._clase)


def _copia(nombre: str, *contenido: tuple[str, str]):
    return SimpleNamespace(Name=nombre, ContentDescriptions=[
        SimpleNamespace(ContentName=n, ContentType=SimpleNamespace(Name=clase)) for n, clase in contenido])


def _tipo(nombre: str, clase: str, *versiones: tuple[str, bool]):
    tipo = Clase(clase, Name=nombre)
    tipo.Versions = Coleccion([Clase("Version", VersionNumber=numero, IsDefault=defecto, State="Committed",
                                     TypeObject=tipo) for numero, defecto in versiones])
    return tipo


def _carpeta(nombre: str, copias=(), tipos=(), sub=()):
    return SimpleNamespace(Name=nombre, MasterCopies=Coleccion(copias), Types=Coleccion(tipos), Folders=Coleccion(sub))


def _libreria():
    """Una librería como la LGF: funciones como tipos versionados y alguna copia maestra."""
    return SimpleNamespace(
        MasterCopyFolder=_carpeta("Copias maestras", [_copia("FB_Motor", ("FB_Motor", "FB"))], sub=[
            _carpeta("Estacion", [_copia("Grupo_Valvulas", ("FB_Valvula", "FB"), ("UDT_Valvula", "PlcStruct")),
                                  _copia("UDT_Motor", ("UDT_Motor", "PlcStruct")),
                                  _copia("Pantalla_Inicio", ("Inicio", "Screen")),
                                  _copia("Bombas", ("Bombas", "PlcBlockUserGroup"))])]),
        TypeFolder=_carpeta("Tipos", sub=[
            _carpeta("Conversiones", tipos=[_tipo("LGF_IntToString", "CodeBlockLibraryType",
                                                  ("1.0.0", False), ("1.1.2", True))]),
            _carpeta("Tipos de datos", tipos=[_tipo("LGF_typeFIFO", "PlcTypeLibraryType", ("1.0.0", True))]),
            _carpeta("Otra", tipos=[_tipo("LGF_IntToString", "CodeBlockLibraryType", ("3.0.0", True))])]))


def _grupo_de_bloques(origen="", bloques=()):
    return SimpleNamespace(Name=_nombre_de(origen), Blocks=Coleccion([SimpleNamespace(Name=n) for n in bloques]),
                           Groups=Coleccion(al_crear=_grupo_de_bloques))


def _plc(bloques=(), udt=()):
    grupo = _grupo_de_bloques(bloques=bloques)
    tipos = SimpleNamespace(Types=Coleccion([SimpleNamespace(Name=n) for n in udt]), Groups=Coleccion())
    tablas = SimpleNamespace(TagTables=Coleccion(), Groups=Coleccion())
    return SimpleNamespace(BlockGroup=grupo, TypeGroup=tipos, TagTableGroup=tablas)


SESION = SimpleNamespace(sis=SimpleNamespace(Version=str, enteros={"System.Int32": int, "System.UInt32": int},
                                             reales={"System.Single": float, "System.Double": float}))


# --------------------------------------------------------------------------- librerías: leer
def test_contenido_de_una_libreria_con_carpetas():
    elementos = librerias.elementos(_libreria())
    rutas = [e.ruta for e in elementos]
    assert rutas == ["FB_Motor", "Estacion/Grupo_Valvulas", "Estacion/UDT_Motor", "Estacion/Pantalla_Inicio",
                     "Estacion/Bombas", "Conversiones/LGF_IntToString", "Tipos de datos/LGF_typeFIFO",
                     "Otra/LGF_IntToString"]
    por_ruta = {e.ruta: e.linea() for e in elementos}
    assert por_ruta["Estacion/Grupo_Valvulas"] == ("copia maestra  Estacion/Grupo_Valvulas  "
                                                   "[FB_Valvula: FB; UDT_Valvula: PlcStruct]")
    assert por_ruta["Conversiones/LGF_IntToString"] == ("tipo  Conversiones/LGF_IntToString  "
                                                        "[CodeBlock; versiones: 1.0.0, 1.1.2 (por defecto)]")


def test_buscar_un_elemento_por_nombre_o_por_ruta():
    libreria = _libreria()
    assert librerias.buscar_elemento(libreria, "LGF_typeFIFO").ruta == "Tipos de datos/LGF_typeFIFO"
    assert librerias.buscar_elemento(libreria, "/Otra/LGF_IntToString/").ruta == "Otra/LGF_IntToString"
    with pytest.raises(EntradaInvalida, match="ruta completa"):
        librerias.buscar_elemento(libreria, "LGF_IntToString")
    with pytest.raises(NoEncontrado, match="LGF_typeFIFO"):
        librerias.buscar_elemento(libreria, "LGF_typFIFO")


# --------------------------------------------------------------------------- librerías: copiar al PLC
def test_copia_maestra_va_a_su_sitio_segun_lo_que_contiene():
    libreria, plc = _libreria(), _plc()
    elemento = lambda nombre: librerias.buscar_elemento(libreria, nombre)  # noqa: E731
    assert "Bloque 'FB_Motor' copiado" in librerias._copiar_maestra(plc, elemento("FB_Motor"), "Motores/Bombas")
    destino = plc.BlockGroup.Groups.Find("Motores").Groups.Find("Bombas")
    assert [b.Name for b in destino.Blocks] == ["FB_Motor"]
    assert "UDT 'UDT_Motor' copiado" in librerias._copiar_maestra(plc, elemento("UDT_Motor"), None)
    assert [t.Name for t in plc.TypeGroup.Types] == ["UDT_Motor"]
    assert "Carpeta de bloques 'Bombas' copiada" in librerias._copiar_maestra(plc, elemento("Estacion/Bombas"), None)


def test_copia_maestra_que_no_se_debe_copiar():
    libreria = _libreria()
    elemento = lambda nombre: librerias.buscar_elemento(libreria, nombre)  # noqa: E731
    with pytest.raises(EntradaInvalida, match="agrupa 2 objetos"):
        librerias._copiar_maestra(_plc(), elemento("Grupo_Valvulas"), None)
    with pytest.raises(EntradaInvalida, match="no es un objeto del programa del PLC"):
        librerias._copiar_maestra(_plc(), elemento("Pantalla_Inicio"), None)
    with pytest.raises(EntradaInvalida, match="ya tiene el bloque 'FB_Motor'"):
        librerias._copiar_maestra(_plc(bloques=["FB_Motor"]), elemento("FB_Motor"), None)


def test_tipo_de_libreria_entra_con_su_version_por_defecto_o_la_pedida():
    libreria, plc = _libreria(), _plc()
    funcion = librerias.buscar_elemento(libreria, "Conversiones/LGF_IntToString")
    assert "V1.1.2" in librerias._instanciar_tipo(SESION, plc, funcion, "LGF", None)
    assert [b.Name for b in plc.BlockGroup.Groups.Find("LGF").Blocks] == ["LGF_IntToString"]
    with pytest.raises(EntradaInvalida, match="ya tiene el bloque"):
        librerias._instanciar_tipo(SESION, plc, funcion, None, None)
    assert "V1.0.0" in librerias._instanciar_tipo(SESION, _plc(), funcion, None, "V1.0.0")
    with pytest.raises(NoEncontrado, match=r"1\.1\.2"):
        librerias._instanciar_tipo(SESION, _plc(), funcion, None, "9.9.9")
    udt = librerias.buscar_elemento(libreria, "LGF_typeFIFO")
    assert "'LGF_typeFIFO' creado" in librerias._instanciar_tipo(SESION, plc, udt, None, None)
    assert [t.Name for t in plc.TypeGroup.Types] == ["LGF_typeFIFO"]


def test_una_libreria_global_solo_se_abre_desde_su_archivo_al17(tmp_path):
    sesion = SimpleNamespace(tia=SimpleNamespace(GlobalLibraries=Coleccion()))
    sesion.tia.GlobalLibraries.GetGlobalLibraryInfos = lambda: []
    comprimida = tmp_path / "LGF.zal17"
    comprimida.write_bytes(b"")
    with pytest.raises(EntradaInvalida, match="se abre primero en TIA"):
        librerias.abrir(sesion, str(comprimida))
    with pytest.raises(EntradaInvalida, match="No existe"):
        librerias.abrir(sesion, str(tmp_path / "Falta.al17"))
    with pytest.raises(NoEncontrado, match="la librería global"):
        librerias.abrir(sesion, "LGF")
    with pytest.raises(NoEncontrado, match="action='abrir'"):
        librerias.buscar_libreria(sesion, "LGF")


def test_el_modulo_nunca_abre_una_libreria_para_escribir_ni_la_guarda():
    codigo = Path(librerias.__file__).read_text(encoding="utf-8")
    for prohibido in ("OpenMode.ReadWrite", "OpenWithUpgrade", "RetrieveWithUpgrade", ".Save()", ".SaveAs(",
                      "UpdateLibrary", "CleanUpLibrary", ".Archive("):
        assert prohibido not in codigo, prohibido


# --------------------------------------------------------------------------- objetos tecnológicos
def _plc_con_objetos(*objetos, acepta=("7.0",)):
    def crear(nombre, tipo, version):
        if version not in acepta:
            raise RuntimeError(f"The version {version} is not supported by the CPU")
        return SimpleNamespace(Name=nombre, Parameters=Coleccion())
    return SimpleNamespace(TechnologicalObjectGroup=SimpleNamespace(
        TechnologicalObjects=Coleccion(objetos, al_crear=crear), Groups=[]))


def test_crear_se_queda_con_la_primera_version_que_acepta_la_cpu():
    plc = _plc_con_objetos()
    texto = tecnologia.crear(SESION, plc, "Eje_X", "TO_PositioningAxis", ["V8.0", "V7.0", "V6.0"])
    assert "'Eje_X' creado (V7.0)" in texto and "no aceptó antes: V8.0." in texto
    assert "antes" not in tecnologia.crear(SESION, plc, "Eje_Y", "TO_PositioningAxis", ["7.0"])
    assert "(V7.0)" in tecnologia.crear(SESION, plc, "Eje_W", "TO_PositioningAxis", "7.0")   # una sola, como texto
    with pytest.raises(EntradaInvalida, match="Ya existe"):
        tecnologia.crear(SESION, plc, "Eje_X", "TO_PositioningAxis", ["V7.0"])
    with pytest.raises(OperacionTiaFallida, match=r"V8\.0: .*not supported.*V5\.0"):
        tecnologia.crear(SESION, plc, "Eje_Z", "TO_PositioningAxis", ["V8.0", "V5.0"])
    with pytest.raises(EntradaInvalida, match="indica `version`"):
        tecnologia.crear(SESION, plc, "Eje_Z", "TO_Desconocido", [])


def test_escribir_parametros_convierte_cada_valor_al_tipo_del_parametro(monkeypatch):
    tipos = {"Actor.Type": "System.Int32", "Units.LengthUnit": "System.UInt32", "PositionLimitsSW.Active":
             "System.Boolean", "DynamicLimits.MaxVelocity": "System.Single"}
    parametros = Coleccion([SimpleNamespace(Name=nombre, Value=None) for nombre in tipos])
    plc = _plc_con_objetos(SimpleNamespace(Name="Eje_X", Parameters=parametros))
    monkeypatch.setattr(atributos, "tipo_net", lambda _sesion, parametro, _nombre: tipos[parametro.Name])
    lineas = tecnologia.escribir_parametros(SESION, plc, "Eje_X", {
        "Actor.Type": 2.0, "PositionLimitsSW.Active": "sí", "DynamicLimits.MaxVelocity": "250,5",
        "Units.LengthUnit": "mm", "DynamicLimits.MaxVelocidad": 1})
    assert lineas[0] == "Eje_X.Actor.Type: None -> 2"
    assert lineas[1] == "Eje_X.PositionLimitsSW.Active: None -> True"
    assert lineas[2] == "Eje_X.DynamicLimits.MaxVelocity: None -> 250.5"
    assert lineas[3].startswith("NO CAMBIADO Eje_X.Units.LengthUnit: Se esperaba un número entero")
    assert lineas[4].startswith("NO CAMBIADO") and "DynamicLimits.MaxVelocity" in lineas[4]     # sugiere el parecido
    assert lineas[5].startswith("2 de 5 parámetros no se cambiaron")
    assert type(parametros.Find("Actor.Type").Value) is int                 # nunca llega un 2.0 a un entero
    with pytest.raises(EntradaInvalida, match="No hay parámetros"):
        tecnologia.escribir_parametros(SESION, plc, "Eje_X", {})


def test_generador_de_pulsos_deja_el_eje_por_pto_con_enteros_exactos():
    # El parámetro del generador está vacío en un eje nuevo: no hay tipo que leer, así que va como Int32 fijo.
    parametros = Coleccion([SimpleNamespace(Name="Actor.Type", Value=None),
                            SimpleNamespace(Name="_Actor.Interface.PTO", Value=None)])
    plc = _plc_con_objetos(SimpleNamespace(Name="Eje_X", Parameters=parametros),
                           SimpleNamespace(Name="PID_Nivel", Parameters=Coleccion()))
    lineas = tecnologia.conectar_pulsos(SESION, plc, "Eje_X", 3)
    assert lineas[:2] == ["Eje_X.Actor.Type: None -> 2", "Eje_X._Actor.Interface.PTO: None -> 2"]
    assert "Pulse_3" in lineas[2]
    assert [type(p.Value) for p in parametros] == [int, int]
    for fuera in (0, 5):
        with pytest.raises(EntradaInvalida, match="va de 1 a 4"):
            tecnologia.conectar_pulsos(SESION, plc, "Eje_X", fuera)
    with pytest.raises(EntradaInvalida, match="no es un eje de posicionamiento"):
        tecnologia.conectar_pulsos(SESION, plc, "PID_Nivel", 1)


def test_crear_un_eje_avisa_de_que_le_falta_el_accionamiento():
    plc = _plc_con_objetos()
    assert "generador_pulsos" in tecnologia.crear(SESION, plc, "Eje_X", "TO_PositioningAxis", "7.0")
    assert "generador_pulsos" not in tecnologia.crear(SESION, plc, "PID_1", "PID_Compact", "7.0")


def test_valor_net_por_tipo():
    assert atributos.valor_net(SESION, "System.Boolean", "no") is False
    assert atributos.valor_net(SESION, "System.Int32", "12") == 12
    assert atributos.valor_net(SESION, "System.Double", 3) == 3.0
    assert atributos.valor_net(SESION, None, 5) == "5"
    for tipo, malo in (("System.Int32", 2.5), ("System.Int32", True), ("System.Single", "rápido"),
                       ("System.Single", False), ("System.DateTime", "hoy")):
        with pytest.raises(EntradaInvalida):
            atributos.valor_net(SESION, tipo, malo)


# --------------------------------------------------------------------------- herramientas sin TIA
def _texto(respuesta) -> str:
    contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
    return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)


@pytest.mark.skipif(not HAY_TIA, reason="TIA Portal V17 no instalado")
def test_tipos_dice_las_versiones_de_esta_instalacion():
    servidor, ctx = crear_servidor()
    try:
        texto = _texto(asyncio.run(servidor.call_tool("tia_tecnologia", {"action": "tipos"})))
    finally:
        ctx.ejecutor.cerrar()
    assert "TO_PositioningAxis: Eje de posicionamiento" in texto and "V7.0" in texto
    assert "PID_Compact" in texto and "V2.3" in texto and "CTRL_HSC_EXT" in texto


def test_herramientas_piden_lo_que_falta_y_respetan_solo_lectura():
    servidor, ctx = crear_servidor()
    try:
        with pytest.raises(Exception, match="necesita `ruta`"):
            asyncio.run(servidor.call_tool("tia_libreria", {"action": "abrir"}))
        with pytest.raises(Exception, match=r"No hay conexión|conect"):
            asyncio.run(servidor.call_tool("tia_libreria", {"action": "globales"}))
    finally:
        ctx.ejecutor.cerrar()

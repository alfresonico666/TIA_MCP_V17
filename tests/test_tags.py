"""Constantes de usuario del PLC (`openness.tags`) sobre tablas de variables simuladas."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tia_mcp.errores import EntradaInvalida, NoEncontrado, OperacionTiaFallida
from tia_mcp.openness import tags

IDIOMA = SimpleNamespace(Culture=SimpleNamespace(Name="es-ES"))
SESION = SimpleNamespace(proyecto=SimpleNamespace(LanguageSettings=SimpleNamespace(EditingLanguage=IDIOMA)))


class Textos(list):
    def Find(self, idioma):
        return next((t for t in self if t.Language is idioma), None)


class Constante:
    """Como en TIA: el valor se comprueba contra el tipo al escribirlo."""
    def __init__(self, coleccion: Constantes, nombre: str, tipo: str, valor: str) -> None:
        self._coleccion, self.Name, self.DataTypeName = coleccion, nombre, tipo
        self.Comment = SimpleNamespace(Items=Textos([SimpleNamespace(Language=IDIOMA, Text="")]))
        self.Value = valor

    @property
    def Value(self) -> str:
        return self._valor

    @Value.setter
    def Value(self, valor: str) -> None:
        if self.DataTypeName == "Time" and not valor.upper().startswith("T#"):
            raise RuntimeError(f"The value '{valor}' is not valid for Time")
        self._valor = valor

    def Delete(self) -> None:
        self._coleccion.remove(self)


class Constantes(list):
    def Find(self, nombre):
        return next((c for c in self if c.Name == nombre), None)

    def Create(self, nombre, tipo, valor):
        self.append(Constante(self, nombre, tipo, valor))
        return self[-1]


class Tablas(list):
    def Find(self, nombre):
        return next((t for t in self if t.Name == nombre), None)

    def Create(self, nombre):
        self.append(SimpleNamespace(Name=nombre, Tags=[], UserConstants=Constantes()))
        return self[-1]


def _plc(*tablas: str):
    plc = SimpleNamespace(TagTableGroup=SimpleNamespace(TagTables=Tablas(), Groups=[]))
    for nombre in tablas:
        plc.TagTableGroup.TagTables.Create(nombre)
    return plc


def test_crear_actualizar_listar_y_borrar_constantes():
    plc = _plc("Constantes")
    informe = tags.crear_o_actualizar_constantes(SESION, plc, "Constantes", [
        {"nombre": "VEL_MAX", "tipo": "Int", "valor": 1500, "comentario": "Velocidad máxima, rpm"},
        {"nombre": "MODO_PRUEBA", "tipo": "Bool", "valor": False},
        {"nombre": "T_ESPERA", "tipo": "Time", "valor": " T#5s "}])
    assert informe == ["+ VEL_MAX Int := 1500", "+ MODO_PRUEBA Bool := FALSE", "+ T_ESPERA Time := T#5s"]
    leidas = tags.constantes_usuario(SESION, plc)
    assert [(c.nombre, c.tipo, c.valor, c.tabla) for c in leidas] == [
        ("VEL_MAX", "Int", "1500", "Constantes"), ("MODO_PRUEBA", "Bool", "FALSE", "Constantes"),
        ("T_ESPERA", "Time", "T#5s", "Constantes")]
    assert leidas[0].comentario == "Velocidad máxima, rpm"
    # Los nombres son únicos en el PLC: la que ya existe se actualiza en su tabla, aunque se pida otra.
    informe = tags.crear_o_actualizar_constantes(SESION, plc, "Otra", [
        {"nombre": "VEL_MAX", "tipo": "Real", "valor": "1500.5"}])
    assert informe == ["= VEL_MAX Real := 1500.5 (actualizada en 'Constantes')"]
    assert len(plc.TagTableGroup.TagTables.Find("Otra").UserConstants) == 0
    assert tags.borrar_constante(plc, "T_ESPERA") == "Constante T_ESPERA borrada de 'Constantes'."
    assert [c.nombre for c in tags.constantes_usuario(SESION, plc)] == ["VEL_MAX", "MODO_PRUEBA"]
    with pytest.raises(NoEncontrado, match="VEL_MAX"):
        tags.borrar_constante(plc, "VEL_MIN")


def test_un_valor_que_tia_rechaza_dice_cual_y_que_quedo_hecho():
    plc = _plc()
    with pytest.raises(OperacionTiaFallida, match=r"LIMITE \(Time := alto\).*not valid.*quedaron hechas: \+ PIEZAS"):
        tags.crear_o_actualizar_constantes(SESION, plc, "Constantes", [
            {"nombre": "PIEZAS", "tipo": "Int", "valor": 10}, {"nombre": "LIMITE", "tipo": "Time", "valor": "alto"}])
    assert [c.nombre for c in tags.constantes_usuario(SESION, plc)] == ["PIEZAS"]


@pytest.mark.parametrize(("definicion", "mensaje"), [
    ({"nombre": "A", "tipo": "Int"}, "necesita 'nombre', 'tipo' y 'valor'"),
    ({"nombre": "A", "valor": 1}, "necesita 'nombre', 'tipo' y 'valor'"),
    ({"nombre": '"A"', "tipo": "Int", "valor": 1}, "sin comillas"),
])
def test_definiciones_incompletas_se_rechazan_antes_de_tocar_el_proyecto(definicion, mensaje):
    plc = _plc()
    with pytest.raises(EntradaInvalida, match=mensaje):
        tags.crear_o_actualizar_constantes(SESION, plc, "Constantes", [definicion])
    assert len(plc.TagTableGroup.TagTables) == 0


def test_un_valor_cero_o_falso_es_un_valor():
    plc = _plc()
    tags.crear_o_actualizar_constantes(SESION, plc, "Constantes", [
        {"nombre": "CERO", "tipo": "Int", "valor": 0}, {"nombre": "NO", "tipo": "Bool", "valor": False}])
    assert [c.valor for c in tags.constantes_usuario(SESION, plc)] == ["0", "FALSE"]


@pytest.mark.parametrize(("tipo", "valor", "vale"), [
    ("Int", 80, True), ("Int", "16#FF", True), ("Int", "INT#5", True), ("Int", "alto", False), ("Int", "1.5", False),
    ("Real", 2.5, True), ("Real", "1e-3", True), ("Real", "mucho", False), ("Time", "T#5s", True)])
def test_el_valor_de_una_constante_es_de_su_tipo(tipo, valor, vale):
    definicion = [{"nombre": "K", "tipo": tipo, "valor": valor}]
    if vale:
        tags._validar_constantes(definicion)
    else:
        with pytest.raises(EntradaInvalida, match="no es un valor"):
            tags._validar_constantes(definicion)

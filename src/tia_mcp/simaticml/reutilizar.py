"""Bloques aprendidos como plantillas propias.

Lo aprendido de un proyecto anterior queda en la carpeta de conocimiento como SimaticML exportado por TIA
(`<proyecto>/<PLC>/bloques/**.xml` y `udt/**.xml`). Aquí se averigua de qué depende un bloque (UDT de su interfaz,
bloques que llama, DB que usa), en qué orden hay que llevarlo todo a otro PLC, y se adapta cada XML: nombres
cambiados y número de bloque.
"""
from __future__ import annotations

import difflib
import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from html import unescape
from pathlib import Path

from lxml import etree

from ..errores import NoEncontrado
from .xml_util import hijo, local

CARPETAS = ("bloques", "udt")
_RAIZ = re.compile(r"<SW\.(?:Blocks\.(\w+)|Types\.PlcStruct)[\s>]")
_NOMBRE = re.compile(r"<Name>([^<]*)</Name>")
_NUMERO = re.compile(r"<Number>(\d+)</Number>")
_LENGUAJE = re.compile(r"<ProgrammingLanguage>(\w+)</ProgrammingLanguage>")
_ENTRE_COMILLAS = re.compile(r'"([^"]+)"')


@dataclass(frozen=True)
class Aprendido:
    nombre: str
    clase: str            # FB, FC, OB, GlobalDB, InstanceDB... o UDT
    lenguaje: str         # LAD, FBD, SCL, DB; vacío en un UDT
    numero: int | None
    carpeta: str          # grupo donde estaba en el proyecto aprendido ("" = raíz)
    archivo: Path


@dataclass(frozen=True)
class Plan:
    traer: tuple[Aprendido, ...]      # en orden: cada uno después de lo que necesita; el pedido es el último
    ya_estan: tuple[str, ...]         # bloques y UDT que el PLC de destino ya tiene: no se tocan
    faltan: tuple[str, ...]           # bloques y UDT que no están ni en el PLC ni en lo aprendido
    globales: tuple[str, ...]         # variables y constantes globales que usa: deben existir en el PLC

    def lineas(self, reemplazos: Mapping[str, str]) -> list[str]:
        pasos = [f"  {n}. {a.clase} {a.nombre}" + (f" -> {reemplazos[a.nombre]}" if a.nombre in reemplazos else "")
                 + (f"  [{a.carpeta}]" if a.carpeta else "") for n, a in enumerate(self.traer, start=1)]
        extras = [(self.ya_estan, "Ya están en el PLC y no se tocan"),
                  (self.faltan, "FALTAN (no están en el PLC ni en lo aprendido; sin ellos no se puede traer)"),
                  (self.globales, "Usa estas variables o constantes globales, que deben existir en el PLC")]
        return [*pasos, *(f"{titulo}: {', '.join(nombres)}" for nombres, titulo in extras if nombres)]


def indice(carpeta_plc: Path) -> dict[str, Aprendido]:
    """Bloques y UDT aprendidos de un PLC, por nombre."""
    hallados: dict[str, Aprendido] = {}
    for clase in CARPETAS:
        base = carpeta_plc / clase
        for archivo in sorted(base.rglob("*.xml")) if base.is_dir() else ():
            aprendido = _cabecera(archivo, archivo.parent.relative_to(base).as_posix().strip("."))
            if aprendido is not None:
                hallados[aprendido.nombre] = aprendido
    return hallados


def planear(aprendidos: Mapping[str, Aprendido], nombre: str, existentes: Collection[str],
            reemplazos: Mapping[str, str]) -> Plan:
    """Qué hay que traer, y en qué orden, para que `nombre` funcione en un PLC que ya tiene `existentes`."""
    if nombre not in aprendidos:
        raise NoEncontrado("el bloque aprendido", nombre, difflib.get_close_matches(nombre, list(aprendidos)))
    plan = _Planificador(aprendidos, existentes, reemplazos)
    plan.visitar(nombre)
    return Plan(tuple(plan.traer.values()), tuple(plan.ya_estan), tuple(plan.faltan), tuple(plan.globales))


def adaptar(xml: str | bytes, reemplazos: Mapping[str, str], numero: int | None = None) -> str:
    """El XML con los nombres de `reemplazos` cambiados (el suyo y los que usa) y, si se indica, otro número."""
    raiz = etree.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    atributos = hijo(_objeto(raiz), "AttributeList")
    for referencia in (_Referencia(hijo(atributos, "Name"), None, True), *_referencias(raiz)):
        referencia.renombrar(reemplazos)
    propio = hijo(atributos, "Number")
    if numero is not None and propio is not None:
        propio.text = str(numero)
    return etree.tostring(raiz, xml_declaration=True, encoding="utf-8").decode("utf-8")


# --------------------------------------------------------------------------- internos
class _Planificador:
    def __init__(self, aprendidos: Mapping[str, Aprendido], existentes: Collection[str],
                 reemplazos: Mapping[str, str]) -> None:
        self._aprendidos, self._existentes, self._reemplazos = aprendidos, existentes, reemplazos
        self.traer: dict[str, Aprendido] = {}
        self.ya_estan: dict[str, None] = {}
        self.faltan: dict[str, None] = {}
        self.globales: dict[str, None] = {}
        self._en_curso: set[str] = set()

    def visitar(self, nombre: str) -> None:
        self._en_curso.add(nombre)
        for referencia in _referencias(etree.fromstring(self._aprendidos[nombre].archivo.read_bytes())):
            for dependencia in referencia.nombres():
                self._resolver(dependencia, referencia.es_objeto)
        self.traer[nombre] = self._aprendidos[nombre]

    def _resolver(self, dependencia: str, es_objeto: bool) -> None:
        if dependencia in self._en_curso:
            return
        if self._reemplazos.get(dependencia, dependencia) in self._existentes:
            self.ya_estan[dependencia] = None
        elif dependencia in self._aprendidos:
            self.visitar(dependencia)
        elif es_objeto:
            self.faltan[dependencia] = None
        else:
            self.globales[dependencia] = None


@dataclass(frozen=True)
class _Referencia:
    """Un sitio del XML que nombra algo de fuera del bloque (o su propio nombre)."""
    elemento: etree._Element | None
    atributo: str | None      # None: el nombre es el texto del elemento
    es_objeto: bool           # bloque, UDT o DB de instancia; si no, la raíz de un operando global

    def nombres(self) -> list[str]:
        valor = self._valor()
        if self.atributo == "Datatype":
            return _ENTRE_COMILLAS.findall(valor)
        return [valor] if valor else []

    def renombrar(self, reemplazos: Mapping[str, str]) -> None:
        if self.elemento is None:
            return
        valor = self._valor()
        if self.atributo == "Datatype":
            nuevo = _ENTRE_COMILLAS.sub(lambda m: f'"{reemplazos.get(m.group(1), m.group(1))}"', valor)
        else:
            nuevo = reemplazos.get(valor, valor)
        if nuevo == valor:
            return
        if self.atributo is None:
            self.elemento.text = nuevo
        else:
            self.elemento.set(self.atributo, nuevo)

    def _valor(self) -> str:
        if self.elemento is None:
            return ""
        return (self.elemento.text or "").strip() if self.atributo is None else self.elemento.get(self.atributo, "")


def _referencias(raiz: etree._Element) -> Iterator[_Referencia]:
    for e in raiz.iter():
        if not isinstance(e.tag, str):
            continue
        etiqueta, alcance = local(e), e.get("Scope")
        if etiqueta == "Member":                                      # "UDT_X", Array[..] of "UDT_X", "FB_X"
            yield _Referencia(e, "Datatype", True)
        elif etiqueta == "InstanceOfName":                            # DB de instancia: su FB
            yield _Referencia(e, None, True)
        elif etiqueta == "CallInfo":
            yield _Referencia(e, "Name", True)
        elif etiqueta == "Instance" and alcance == "GlobalVariable":  # DB de instancia de una llamada
            yield _Referencia(hijo(e, "Component"), "Name", True)
        elif etiqueta == "Access" and alcance == "GlobalVariable":    # "Motor" o "DB_Datos".campo: la raíz
            yield _Referencia(hijo(hijo(e, "Symbol"), "Component"), "Name", False)
        elif etiqueta == "Access" and alcance == "GlobalConstant":
            yield _Referencia(hijo(e, "Constant"), "Name", False)


def _objeto(raiz: etree._Element) -> etree._Element:
    objeto = next((e for e in raiz if isinstance(e.tag, str) and str(e.tag).startswith("SW.")), None)
    if objeto is None:
        raise ValueError("El XML no contiene un bloque ni un UDT de SimaticML.")
    return objeto


def _cabecera(archivo: Path, carpeta: str) -> Aprendido | None:
    """Los datos del bloque sin recorrer sus redes: basta el principio del archivo."""
    texto = archivo.read_text(encoding="utf-8-sig")
    raiz, nombre = _RAIZ.search(texto), _NOMBRE.search(texto)
    if raiz is None or nombre is None:
        return None
    numero, lenguaje = _NUMERO.search(texto), _LENGUAJE.search(texto)
    es_udt = raiz.group(1) is None
    return Aprendido(nombre=unescape(nombre.group(1)), clase="UDT" if es_udt else raiz.group(1),
                     lenguaje="" if es_udt or lenguaje is None else lenguaje.group(1),
                     numero=None if es_udt or numero is None else int(numero.group(1)),
                     carpeta=carpeta, archivo=archivo)

"""Funciones de sistema de WinCC, leídas de la ayuda que instala TIA Portal (`Help\\en-US\\FuncReferenceWCCA*.zip`).

Cada función tiene una página: el título dice en qué equipos existe ("SetBit (Basic Panels, Panels, Comfort Panels,
RT Advanced)"), el apartado "Use in the function list" da el orden de los parámetros ("SetTag (Tag, Value)") y el
apartado "Parameters" explica cada uno con sus valores. Esos nombres de parámetro son los que TIA escribe en el XML
de un evento. No se copia nada de Siemens al repositorio: se consulta en la PC, en inglés.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from lxml import html as lxml_html

BASIC = "Basic Panels"
_ARCHIVO = "FuncReferenceWCCA"
_TITULO = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)$")
_USO = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:\((.*)\))?$")
_APARTADOS = {"description": "descripcion", "use in the function list": "uso", "parameters": "parametros",
              "parameter": "parametros"}
_BLOQUES = ("p", "table", "div", "ul", "ol")


@dataclass(frozen=True)
class FuncionSistema:
    nombre: str
    equipos: tuple[str, ...]
    descripcion: str
    parametros: tuple[tuple[str, str], ...]     # (nombre, explicación con sus valores)
    referencia: str = ""

    @property
    def nombres(self) -> tuple[str, ...]:
        return tuple(nombre for nombre, _ in self.parametros)

    def firma(self) -> str:
        return f"{self.nombre}({', '.join(self.nombres)})"


def funciones(dir_tia: Path, equipo: str = BASIC) -> dict[str, FuncionSistema]:
    """Funciones de sistema que existen en `equipo`, por nombre. Vacío si la ayuda no está instalada."""
    return {f.nombre: f for f in _leer(str(Path(dir_tia) / "Help" / "en-US")) if not equipo or equipo in f.equipos}


def firmas(dir_tia: Path, equipo: str = BASIC) -> dict[str, tuple[str, ...]]:
    """{función: nombres de sus parámetros en orden}: lo que necesita el generador de pantallas."""
    return {nombre: f.nombres for nombre, f in funciones(dir_tia, equipo).items()}


@lru_cache(maxsize=2)
def _leer(carpeta: str) -> tuple[FuncionSistema, ...]:
    halladas = []
    for archivo in sorted(Path(carpeta).glob(f"{_ARCHIVO}*.zip")):
        with zipfile.ZipFile(archivo) as comprimido:
            for pagina in comprimido.namelist():
                if pagina.lower().endswith((".htm", ".html")):
                    funcion = de_html(comprimido.read(pagina), f"{archivo.name}#{pagina}")
                    if funcion is not None:
                        halladas.append(funcion)
    return tuple(halladas)


def de_html(contenido: bytes | str, referencia: str = "") -> FuncionSistema | None:
    """La función que describe una página de la ayuda, o None si la página no es la ficha de una función."""
    documento = lxml_html.fromstring(contenido)
    titulo = _TITULO.match(" ".join((documento.findtext(".//title") or "").split()))
    if titulo is None:
        return None
    apartados: dict[str, list[tuple[str, str]]] = {}
    actual = None
    for parrafo in documento.iter("p"):
        clase, texto = parrafo.get("class") or "", _texto_propio(parrafo)
        if clase.startswith("Blocktitle"):
            actual = _APARTADOS.get(texto.lower())
        elif actual is not None and texto:
            apartados.setdefault(actual, []).append((clase, texto))
    uso = _USO.match(apartados["uso"][0][1]) if apartados.get("uso") else None
    if uso is None or uso.group(1) != titulo.group(1):
        return None
    nombres = [n.strip() for n in (uso.group(2) or "").split(",") if n.strip()]
    explicaciones = _explicaciones(apartados.get("parametros", []))
    if len(nombres) == len(explicaciones) and any(n.lower() not in explicaciones for n in nombres):
        # La ficha llama distinto al parámetro en el uso y en su apartado (ShowOperatorNotes: "Layout" y "Display
        # mode"): vale el del apartado, que es el nombre con que el editor de TIA lo muestra.
        nombres = [titulo_parametro for titulo_parametro, _ in explicaciones.values()]
    return FuncionSistema(
        nombre=titulo.group(1), equipos=tuple(e.strip() for e in titulo.group(2).split(",")),
        descripcion=" ".join(texto for _, texto in apartados.get("descripcion", [])),
        parametros=tuple((n, explicaciones.get(n.lower(), (n, ""))[1]) for n in nombres), referencia=referencia)


def _explicaciones(parrafos: list[tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """{nombre en minúsculas: (nombre como lo escribe la ayuda, explicación)}, en el orden de la ficha."""
    resultado: dict[str, tuple[str, list[str]]] = {}
    actual = None
    for clase, texto in parrafos:
        if clase == "subheading":
            actual = texto.lower()
            resultado[actual] = (texto, [])
        elif actual is not None:
            resultado[actual][1].append(texto)
    return {clave: (nombre, " ".join(textos)) for clave, (nombre, textos) in resultado.items()}


def _texto_propio(parrafo: lxml_html.HtmlElement) -> str:
    """El texto del párrafo sin el de los párrafos o tablas que lleve dentro (las notas van anidadas)."""
    partes = [parrafo.text or ""]
    for hijo in parrafo:
        if isinstance(hijo.tag, str) and hijo.tag not in _BLOQUES:
            partes.append(hijo.text_content())
        partes.append(hijo.tail or "")
    return " ".join("".join(partes).split())

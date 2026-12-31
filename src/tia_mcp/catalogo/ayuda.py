"""Parámetros de cada instrucción, leídos de la ayuda que instala TIA Portal (`Help\\en-US\\Prog*.zip`).

Cada instrucción tiene una o varias páginas HTML con su tabla de parámetros (nombre, declaración, tipo de dato
para S7-1200 y descripción). No se copia nada de Siemens al repositorio: se consulta en la PC, en inglés, que es
el idioma en que TIA instala esta ayuda.

Títulos de página que se reconocen (siempre con S7-1200 en el paréntesis final):
    "RDREC: Read data record (S7-1200, S7-1500)"                    página principal
    "Description of MB_CLIENT (S7-1200)"                            descripción con la tabla
    "Input parameters of PID_Compact V2 (S7-1200, S7-1500)"         entradas y salidas en páginas separadas
    "Input interface of the SinaPos"                                bloques para drives SINAMICS (sin paréntesis)
"""
from __future__ import annotations

import html
import re
import zipfile
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from lxml import etree
from lxml import html as lxml_html

_TITULO = re.compile(rb"<title>(.*?)</title>", re.S | re.I)
_ALCANCE = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_ID = r"([A-Za-z_][A-Za-z0-9_]*)"
_FORMAS = (            # (clase de página, patrón sobre el título sin el paréntesis final)
    ("principal", re.compile(rf"^{_ID}\s*:\s*\S")),
    ("descripcion", re.compile(rf"^Description (?:of )?{_ID}\b", re.I)),
    ("descripcion", re.compile(rf"^{_ID} description\b", re.I)),
    ("entradas", re.compile(rf"^Input parameters? (?:of )?{_ID}\b", re.I)),
    ("entradas", re.compile(rf"^{_ID}(?: V\d+)? input parameters?\b", re.I)),
    ("salidas", re.compile(rf"^Output parameters? (?:of )?{_ID}\b", re.I)),
    ("salidas", re.compile(rf"^{_ID}(?: V\d+)? output parameters?\b", re.I)),
    ("entradas", re.compile(rf"^Input interface of (?:the )?{_ID}\b", re.I)),          # bloques SINAMICS (SinaPos...)
    ("salidas", re.compile(rf"^Output interface of (?:the )?{_ID}\b", re.I)),
)
_ARCHIVOS = ("Prog", "CTProg", "TIAPortalSINA")     # ayuda de programación y de los bloques para drives SINAMICS
_SIN_ALCANCE = ("TIAPortalSINA",)                   # sus títulos no llevan "(S7-1200, S7-1500)"
_PERFILES = (                                       # rótulos de las columnas (nombre, tipo, descripción)
    ("parameter", "data type", "description"),
    ("input signal", "type", "meaning"), ("output signal", "type", "meaning"),
)
_DE_LA_CLASE = {"entradas": "Input", "salidas": "Output"}
_ORDEN_CLASE = ("principal", "descripcion", "entradas", "salidas")
_ORDEN_LENGUAJE = ("SCL", "KOP", "FUP")              # página preferida cuando hay una por lenguaje
_NOMBRE_PARAMETRO = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class Parametro:
    nombre: str
    declaracion: str        # Input | Output | InOut | Return | "" (la ayuda no lo dice)
    tipo: str               # tipo(s) de dato para S7-1200, como los escribe la ayuda
    descripcion: str


@dataclass(frozen=True)
class PaginaAyuda:
    instruccion: str
    titulo: str             # título completo de la página
    archivo: str            # ProgExtInstr2MenUS.zip
    pagina: str             # ruta del .htm dentro del zip
    clase: str = "principal"
    parametros: tuple[Parametro, ...] = ()

    @property
    def referencia(self) -> str:
        return f"{self.archivo} › {self.pagina}"

    @property
    def version(self) -> int:
        """Versión de la instrucción que describe la página ("V4...5", "as of V6"); 0 si no lo dice."""
        return max((int(n) for n in re.findall(r"\bV(\d+)", self.titulo)), default=0)


def carpeta_ayuda(dir_tia: Path) -> Path:
    return Path(dir_tia) / "Help" / "en-US"


def paginas(dir_tia: Path, nombre: str) -> list[PaginaAyuda]:
    """Páginas de la instrucción, con sus parámetros, de la más útil a la menos."""
    carpeta, clave = str(carpeta_ayuda(dir_tia)), nombre.strip().upper()
    return sorted((_leer_pagina(carpeta, clave, *entrada) for entrada in _indice(carpeta).get(clave, ())),
                  key=_utilidad)


def candidatas(dir_tia: Path, nombre: str) -> list[PaginaAyuda]:
    """Descripciones distintas de los parámetros, de la más probable a la menos.

    La ayuda documenta varias versiones de algunas instrucciones (MC_Power, MB_CLIENT, PID_Compact...) y no
    siempre dice cuál: el banco SCL compila cada una y anota la que acepta TIA.
    """
    con_tabla = [p for p in paginas(dir_tia, nombre) if p.parametros]
    completas = [p for p in con_tabla if p.clase in ("principal", "descripcion")]
    parciales = [p for p in con_tabla if p.clase in ("entradas", "salidas")]
    resultado: list[PaginaAyuda] = []
    firmas: set[tuple[str, ...]] = set()
    for pagina in [*completas, *_unidas(parciales)]:
        firma = tuple(p.nombre for p in pagina.parametros)
        if firma not in firmas:
            firmas.add(firma)
            resultado.append(pagina)
    return resultado


def parametros(dir_tia: Path, nombre: str, referencia: str = "") -> PaginaAyuda | None:
    """Los parámetros de la instrucción: la descripción con esa `referencia` o, si no, la más probable.

    None si la ayuda instalada no trae su tabla.
    """
    opciones = candidatas(dir_tia, nombre)
    return next((p for p in opciones if p.referencia == referencia), opciones[0] if opciones else None)


def _unidas(parciales: list[PaginaAyuda]) -> list[PaginaAyuda]:
    """Entradas y salidas documentadas en páginas separadas (PID...): una descripción por versión."""
    por_version: dict[int, list[PaginaAyuda]] = {}
    for pagina in parciales:
        por_version.setdefault(pagina.version, []).append(pagina)
    unidas = []
    for version in sorted(por_version, reverse=True):
        partes = por_version[version]
        juntos: dict[str, Parametro] = {}
        for parte in partes:
            for parametro in parte.parametros:
                juntos.setdefault(parametro.nombre, parametro)
        unidas.append(replace(partes[0], parametros=tuple(juntos.values()),
                              pagina=" + ".join(dict.fromkeys(p.pagina for p in partes))))
    return unidas


def instrucciones_con_ayuda(dir_tia: Path) -> list[str]:
    return sorted(_indice(str(carpeta_ayuda(dir_tia))))


def _utilidad(pagina: PaginaAyuda) -> tuple[bool, int, int, bool, int, str]:
    """Primero las que traen parámetros; la página principal antes que las parciales; la versión más nueva
    (o, sin número, la que comparte con S7-1500, que suele ser la vigente); SCL."""
    lenguaje = next((i for i, clave in enumerate(_ORDEN_LENGUAJE) if clave in pagina.archivo.upper()), 9)
    return (not pagina.parametros, _ORDEN_CLASE.index(pagina.clase), -pagina.version, "S7-1500" not in pagina.titulo,
            lenguaje, pagina.pagina)


def clasificar(titulo: str, exige_alcance: bool = True) -> tuple[str, str] | None:
    """(INSTRUCCION, clase de página) si el título es de una instrucción de S7-1200.

    Con `exige_alcance` el título debe terminar en un paréntesis que nombre S7-1200.
    """
    partes = _ALCANCE.match(titulo.strip())
    if partes and "S7-1200" in partes.group(2):
        cuerpo = partes.group(1)
    elif exige_alcance:
        return None
    else:
        cuerpo = titulo.strip()
    for clase, forma in _FORMAS:
        encontrado = forma.match(cuerpo)
        if encontrado:
            return encontrado.group(1).upper(), clase
    return None


@lru_cache(maxsize=2)
def _indice(carpeta: str) -> dict[str, tuple[tuple[str, str, str, str], ...]]:
    """INSTRUCCION -> ((archivo zip, página, título, clase), ...)."""
    indice: dict[str, list[tuple[str, str, str, str]]] = {}
    for archivo in sorted(Path(carpeta).glob("*.zip")):
        if not archivo.name.startswith(_ARCHIVOS):
            continue
        try:
            with zipfile.ZipFile(archivo) as comprimido:
                for pagina in comprimido.namelist():
                    if not pagina.endswith(".htm"):
                        continue
                    crudo = _TITULO.search(comprimido.read(pagina))
                    if not crudo:
                        continue
                    titulo = html.unescape(crudo.group(1).decode("utf-8", "replace").strip())
                    clasificado = clasificar(titulo, not archivo.name.startswith(_SIN_ALCANCE))
                    if clasificado:
                        indice.setdefault(clasificado[0], []).append((archivo.name, pagina, titulo, clasificado[1]))
        except (zipfile.BadZipFile, OSError):
            continue
    return {nombre: tuple(lista) for nombre, lista in indice.items()}


@lru_cache(maxsize=1024)
def _leer_pagina(carpeta: str, instruccion: str, archivo: str, pagina: str, titulo: str, clase: str) -> PaginaAyuda:
    try:
        with zipfile.ZipFile(Path(carpeta) / archivo) as comprimido:
            contenido = comprimido.read(pagina)
    except (zipfile.BadZipFile, OSError, KeyError):
        return PaginaAyuda(instruccion, titulo, archivo, pagina, clase)
    return PaginaAyuda(instruccion, titulo, archivo, pagina, clase,
                       tuple(parametros_de_html(contenido, _DE_LA_CLASE.get(clase, ""))))


def parametros_de_html(contenido: bytes | str, declaracion_por_defecto: str = "") -> list[Parametro]:
    """Filas de las tablas de parámetros de una página (cabecera con "Parameter" y "Data type").

    Si alguna tabla trae la columna "Declaration", solo cuenta la primera que la trae: es la interfaz de la
    instrucción; las demás describen variantes o estructuras de datos.
    """
    try:
        documento = lxml_html.fromstring(contenido)
    except (ValueError, TypeError, etree.ParserError):
        return []
    tablas = []
    for tabla in documento.iter("table"):
        columnas = _columnas(tabla)
        perfil = next((p for p in _PERFILES if _columna(columnas, p[0]) is not None
                       and _columna(columnas, p[1]) is not None), None)
        if perfil:
            tablas.append((tabla, columnas, perfil))
    con_declaracion = [t for t in tablas if _columna(t[1], "declaration") is not None]
    if con_declaracion:
        tablas = con_declaracion[:1]
    resultado: dict[str, Parametro] = {}
    for tabla, columnas, (rotulo_nombre, rotulo_tipo, rotulo_descripcion) in tablas:
        nombre, tipo = _columna(columnas, rotulo_nombre), _columna(columnas, rotulo_tipo, prefiere="1200")
        declaracion = _columna(columnas, "declaration")
        if nombre is None or tipo is None:
            continue
        descripciones = [i for i, c in enumerate(columnas) if c.startswith(rotulo_descripcion)]
        for fila in tabla.iter("tr"):
            celdas = _celdas(fila)
            if len(celdas) != len(columnas) or not _NOMBRE_PARAMETRO.fullmatch(celdas[nombre]):
                continue                             # notas al pie, filas combinadas, subtítulos
            if "1200" in columnas[tipo] and not re.search("[A-Za-z]", celdas[tipo]):
                continue                             # "---" en la columna de S7-1200: ahí ese parámetro no existe
            cruda = celdas[declaracion] if declaracion is not None else ""
            texto = " ".join(dict.fromkeys(celdas[i] for i in descripciones if celdas[i]))
            resultado.setdefault(celdas[nombre], Parametro(
                celdas[nombre], _declaracion(cruda) or declaracion_por_defecto, celdas[tipo], texto))
    return list(resultado.values())


def _declaracion(cruda: str) -> str:
    """Input, Output, InOut, Return o Static, la escriba como la escriba la ayuda: "In", "Out", "Output 1)"..."""
    letras = re.sub("[^a-z]", "", cruda.lower())
    if letras.startswith("inout"):
        return "InOut"
    if letras == "in":
        return "Input"
    return next((d for d in ("Input", "Output", "Return", "Static") if letras.startswith(d[:3].lower())), "")


def _celdas(fila: lxml_html.HtmlElement) -> list[str]:
    """Texto de cada columna de una fila de datos; una celda combinada (colspan) se repite."""
    celdas: list[str] = []
    for celda in fila:
        if celda.tag == "td":
            celdas += [_texto(celda)] * int(celda.get("colspan") or 1)
    return celdas


def _columnas(tabla: lxml_html.HtmlElement) -> list[str]:
    """Rótulo de cada columna; una cabecera partida ("Data type" → S7-1200 | S7-1500) se despliega."""
    cabeceras = [fila for fila in tabla.iter("tr") if any(c.tag == "th" for c in fila)]
    if not cabeceras:
        return []
    inferiores = [_texto(c) for c in cabeceras[1] if c.tag == "th"] if len(cabeceras) > 1 else []
    columnas: list[str] = []
    for celda in (c for c in cabeceras[0] if c.tag == "th"):
        ancho = int(celda.get("colspan") or 1)
        rotulo = _texto(celda).lower()
        if ancho > 1 and len(inferiores) >= ancho:
            columnas += [f"{rotulo} {inferiores.pop(0).lower()}" for _ in range(ancho)]
        else:
            columnas += [rotulo] * ancho
    return columnas


def _columna(columnas: list[str], rotulo: str, prefiere: str = "") -> int | None:
    candidatas = [i for i, c in enumerate(columnas) if c.startswith(rotulo)]
    if not candidatas:
        return None
    return next((i for i in candidatas if prefiere and prefiere in columnas[i]), candidatas[0])


def _texto(celda: lxml_html.HtmlElement) -> str:
    return " ".join(celda.text_content().split())

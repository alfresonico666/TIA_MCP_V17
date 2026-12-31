"""Avisos de un panel Basic: la palabra de avisos en el PLC, sus variables HMI y el Excel del editor de TIA.

Openness V17 no tiene API para los avisos HMI. El camino es el del propio WinCC: en el PLC, un bit por aviso dentro
de palabras de 16 bits; en el panel, una variable Word por palabra y un aviso de bit por cada bit. Los avisos se
escriben en el editor "Avisos HMI" importando un Excel, y ese Excel tiene que ser exactamente como el que exporta
TIA: nombres de hoja y de columna cambian con el idioma de TIA. Por eso no se inventa: se parte de un Excel que el
usuario exportó una vez de ese editor (`plantilla`), se vacía y se llena con los avisos nuevos.

El bit `n` del aviso es el bit `n` del valor de la palabra (`.%Xn` en SCL), que es como lo cuenta el panel.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from openpyxl import Workbook
    from openpyxl.worksheet.worksheet import Worksheet

BITS = 16
CLASE_POR_DEFECTO = "Errors"
_NOMBRE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CULTURA = re.compile(r"\[([a-z]{2,3}-[A-Za-z]{2,4})\]")
# campo -> cómo se llama la columna en el Excel de TIA (inglés y español; se compara en minúsculas)
COLUMNAS = {
    "id": r"^id$",
    "nombre": r"^(name|nombre)$",
    "clase": r"^(class|alarm class|clase|clase de aviso)$",
    "tag": r"^(trigger tag|variable de disparo|variable de trigger)$",
    "bit": r"^(trigger bit|bit de disparo|bit de trigger)$",
}
OBLIGATORIAS = ("id", "nombre", "clase", "tag", "bit", "texto")


class AvisosInvalidos(ValueError):
    """La lista de avisos o el Excel de plantilla no sirven; el mensaje dice qué corregir."""


@dataclass(frozen=True)
class Aviso:
    numero: int                 # ID del aviso en el panel
    nombre: str
    textos: dict[str, str]      # {cultura | '': texto}; '' vale para todos los idiomas
    clase: str
    variable: str               # variable HMI de disparo
    bit: int                    # 0..15
    direccion: str              # el bit en el PLC: "DB_Avisos".Palabra_0.%X3
    condicion: str = ""         # expresión SCL que lo activa; '' = lo escribe otro bloque
    ayuda: str = ""

    def texto(self, cultura: str = "") -> str:
        return self.textos.get(cultura) or self.textos.get("") or next(iter(self.textos.values()), "")


@dataclass(frozen=True)
class Plan:
    avisos: tuple[Aviso, ...]
    scl: str                    # fuente SCL: el DB y, si hay condiciones, la función que escribe los bits
    tags: tuple[dict[str, Any], ...]      # variables HMI para `generador.generar_tags`
    sin_condicion: tuple[Aviso, ...] = field(default=())

    def como_texto(self) -> str:
        lineas = [f"{len(self.avisos)} avisos en {len(self.tags)} palabra(s):"]
        lineas += [f"  {a.numero:>3}  {a.direccion}  [{a.clase}]  {a.texto()}" for a in self.avisos]
        if self.sin_condicion:
            lineas.append(f"Sin `condicion` ({len(self.sin_condicion)}): el bit lo tiene que escribir el bloque del "
                          f"equipo, una sola vez por ciclo, en la dirección indicada.")
        return "\n".join(lineas)


def planear(avisos: list[dict[str, Any]], conexion: str, db: str = "DB_Avisos", funcion: str = "FC_Avisos",
            variable: str = "Avisos", primer_numero: int = 1) -> Plan:
    """Reparte los avisos en palabras de 16 bits y prepara lo que va al PLC y al panel.

    Cada aviso: {"texto": str | {cultura: str}, "condicion": "expresión SCL" (opcional), "clase": "Errors"
    (por defecto) | "Warnings" | ..., "nombre": opcional, "ayuda": opcional}. El orden de la lista fija el bit:
    añadir avisos al final no mueve los que ya estaban.
    """
    if not avisos:
        raise AvisosInvalidos("La lista de avisos está vacía.")
    for nombre in (db, funcion, variable):
        if not _NOMBRE.match(nombre):
            raise AvisosInvalidos(f"'{nombre}' no vale como nombre: solo letras, números y guion bajo.")
    planeados = []
    for indice, crudo in enumerate(avisos):
        if not isinstance(crudo, dict) or not crudo.get("texto"):
            raise AvisosInvalidos(f"Aviso {indice + 1}: falta `texto` (lo que leerá el operador).")
        textos = crudo["texto"] if isinstance(crudo["texto"], dict) else {"": str(crudo["texto"])}
        palabra, bit = divmod(indice, BITS)
        planeados.append(Aviso(
            numero=primer_numero + indice, nombre=str(crudo.get("nombre") or f"Aviso_{primer_numero + indice}"),
            textos={str(c): str(t) for c, t in textos.items()}, clase=str(crudo.get("clase") or CLASE_POR_DEFECTO),
            variable=f"{variable}_{palabra}", bit=bit, direccion=f'"{db}".Palabra_{palabra}.%X{bit}',
            condicion=str(crudo.get("condicion") or "").strip().rstrip(";"), ayuda=str(crudo.get("ayuda") or "")))
    palabras = (len(planeados) + BITS - 1) // BITS
    tags = tuple({"nombre": f"{variable}_{p}", "tipo": "Word", "conexion": conexion, "tag_plc": f"{db}.Palabra_{p}",
                  "ciclo": "100 ms", "adquisicion": "continua",
                  "comentario": f"Avisos {primer_numero + p * BITS} a {primer_numero + p * BITS + BITS - 1}"}
                 for p in range(palabras))
    return Plan(tuple(planeados), _scl(planeados, palabras, db, funcion, primer_numero), tags,
                tuple(a for a in planeados if not a.condicion))


def _scl(avisos: list[Aviso], palabras: int, db: str, funcion: str, primer_numero: int) -> str:
    lineas = [f'DATA_BLOCK "{db}"', "{ S7_Optimized_Access := 'TRUE' }", "VERSION : 0.1", "NON_RETAIN", "   VAR"]
    lineas += [f"      Palabra_{p} : Word;   // avisos {primer_numero + p * BITS} a "
               f"{primer_numero + p * BITS + BITS - 1}: un bit por aviso" for p in range(palabras)]
    lineas += ["   END_VAR", "", "BEGIN", "", "END_DATA_BLOCK", ""]
    con_condicion = [a for a in avisos if a.condicion]
    if con_condicion:
        lineas += [f'FUNCTION "{funcion}" : Void', "{ S7_Optimized_Access := 'TRUE' }", "VERSION : 0.1", "", "BEGIN"]
        for aviso in con_condicion:
            lineas += [f"   // {aviso.numero}: {_una_linea(aviso.texto())}",
                       f"   {aviso.direccion} := {aviso.condicion};"]
        lineas += ["END_FUNCTION", ""]
    return "\n".join(lineas)


def _una_linea(texto: str) -> str:
    return " ".join(texto.split())


# --------------------------------------------------------------------------- Excel del editor de avisos
def leer_cabecera(plantilla: Path) -> tuple[str, list[str]]:
    """(nombre de la hoja de avisos de bit, títulos de sus columnas) del Excel exportado por TIA."""
    hoja = _hoja_de_bit(_abrir(plantilla))
    return hoja.title, [str(c.value or "") for c in hoja[1]]


def escribir_excel(plan: Plan, plantilla: Path, destino: Path, columnas: dict[str, str] | None = None) -> list[str]:
    """Escribe en `destino` un Excel igual al de `plantilla` pero con los avisos del plan. Devuelve qué columna
    recibió cada dato. La plantilla no se toca: se copia y se trabaja sobre la copia.

    `columnas`: {campo: título exacto} para decir a mano cuál es cada columna cuando no se reconoce sola
    (campos: id, nombre, clase, tag, bit, texto, ayuda).
    """
    if destino.resolve() == plantilla.resolve():
        raise AvisosInvalidos("`destino` no puede ser el mismo archivo que la plantilla: la plantilla no se modifica.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(plantilla, destino)
    libro = _abrir(destino)
    hoja = _hoja_de_bit(libro)
    titulos = [str(c.value or "").strip() for c in hoja[1]]
    donde = _ubicar(titulos, columnas or {})
    hay_filas = hoja.max_row > 1
    relleno = [c.value for c in hoja[2]] if hay_filas else [None] * len(titulos)
    if hay_filas:
        hoja.delete_rows(2, hoja.max_row - 1)
    for aviso in plan.avisos:
        fila = list(relleno)
        for campo, valor in (("id", aviso.numero), ("nombre", aviso.nombre), ("clase", aviso.clase),
                             ("tag", aviso.variable), ("bit", aviso.bit)):
            fila[donde[campo][0]] = valor
        for columna in donde["texto"]:
            fila[columna] = aviso.texto(_cultura(titulos[columna]))
        for columna in donde.get("ayuda", []):
            if aviso.ayuda:
                fila[columna] = aviso.ayuda
        hoja.append(fila)
    libro.save(destino)
    return [f"hoja '{hoja.title}'", *(f"{campo} → columna '{titulos[c]}'" for campo, cs in donde.items() for c in cs)]


def _ubicar(titulos: list[str], dichas: dict[str, str]) -> dict[str, list[int]]:
    donde: dict[str, list[int]] = {}
    for campo, titulo in dichas.items():
        if titulo not in titulos:
            raise AvisosInvalidos(f"La plantilla no tiene ninguna columna '{titulo}'. Las que tiene: {titulos}.")
        donde[campo] = [titulos.index(titulo)]
    con_idioma = [i for i, t in enumerate(titulos) if _CULTURA.search(t)]
    for campo, patron in COLUMNAS.items():
        if campo not in donde:
            hallada = next((i for i, t in enumerate(titulos) if re.match(patron, t.lower())), None)
            if hallada is not None:
                donde[campo] = [hallada]
    if "texto" not in donde and con_idioma:
        de_ayuda = [i for i in con_idioma if re.search(r"info|ayuda|tooltip", titulos[i].lower())]
        donde["texto"] = [i for i in con_idioma if i not in de_ayuda]
        if de_ayuda and "ayuda" not in donde:
            donde["ayuda"] = de_ayuda
    faltan = [campo for campo in OBLIGATORIAS if not donde.get(campo)]
    if faltan:
        raise AvisosInvalidos(
            f"En la plantilla no se reconocen las columnas de: {', '.join(faltan)}. Sus títulos son: {titulos}. "
            f"Dilo a mano con `columnas`, p. ej. {{\"clase\": \"<título exacto de la columna de la clase>\"}}.")
    return donde


def _cultura(titulo: str) -> str:
    hallada = _CULTURA.search(titulo)
    return hallada.group(1) if hallada else ""


def _hoja_de_bit(libro: Workbook) -> Worksheet:
    """La hoja de avisos de bit: la que tiene columna de bit de disparo; si no se reconoce, la primera."""
    for hoja in libro.worksheets:
        if any(re.match(COLUMNAS["bit"], str(c.value or "").strip().lower()) for c in hoja[1]):
            return hoja
    return libro.worksheets[0]


def _abrir(archivo: Path) -> Workbook:
    from openpyxl import load_workbook  # noqa: PLC0415 - solo hace falta para los avisos

    if not archivo.is_file():
        raise AvisosInvalidos(
            f"No existe el Excel '{archivo}'. Hace falta uno exportado por TIA: en el panel, 'Avisos HMI' › pestaña "
            f"'Avisos de bit' › botón 'Exportar' (basta con que haya un aviso de ejemplo).")
    try:
        return load_workbook(archivo)
    except Exception as e:
        raise AvisosInvalidos(f"'{archivo}' no se pudo leer como Excel (.xlsx): {e}") from e

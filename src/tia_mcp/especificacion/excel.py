"""Lista de E/S en Excel → señales. El archivo solo se lee (se abre en modo de solo lectura)."""
from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

import yaml
from openpyxl import load_workbook

from ..analisis.direcciones import rango

_COLUMNAS = {
    "nombre": ("nombre", "simbolo", "tag", "name", "symbol", "variable", "senal"),
    "direccion": ("direccion", "address", "dir"),
    "tipo": ("tipo", "tipo de dato", "tipo de datos", "type", "data type"),
    "comentario": ("comentario", "descripcion", "comment", "description"),
}
_FILAS_DE_CABECERA = 30
_AREAS_EN_ALEMAN = {"E": "I", "A": "Q"}


class ExcelInvalido(ValueError):
    """El Excel no se puede leer como lista de E/S (mensaje en español)."""


def leer_senales(ruta: Path, hoja: str | None = None) -> tuple[list[dict[str, str]], list[str]]:
    """(señales [{"nombre", "direccion", "tipo"?, "comentario"?, "fila"}], avisos de las filas que no se leyeron)."""
    if not ruta.is_file():
        raise ExcelInvalido(f"No existe el archivo de Excel '{ruta}'.")
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        if hoja is not None and hoja not in libro.sheetnames:
            raise ExcelInvalido(f"El Excel no tiene la hoja '{hoja}'. Hojas: {', '.join(libro.sheetnames)}.")
        for nombre_hoja in ([hoja] if hoja else libro.sheetnames):
            filas = [list(fila) for fila in libro[nombre_hoja].iter_rows(values_only=True)]
            cabecera = _cabecera(filas)
            if cabecera is not None:
                return _senales(filas, *cabecera, nombre_hoja)
    finally:
        libro.close()
    raise ExcelInvalido("No se encontró una fila de cabecera con una columna de nombre (Nombre, Símbolo, Tag...) y "
                        "otra de dirección (Dirección, Address...) en " + (f"la hoja '{hoja}'." if hoja else
                                                                         "ninguna hoja."))


def como_yaml(senales: list[dict[str, str]]) -> str:
    """Las señales leídas, como el bloque `senales:` de una especificación."""
    filas = [{campo: valor for campo, valor in senal.items() if campo != "fila"} for senal in senales]
    return yaml.safe_dump({"senales": filas}, allow_unicode=True, sort_keys=False, default_flow_style=None, width=118)


def _cabecera(filas: list[list[Any]]) -> tuple[int, dict[str, int]] | None:
    for numero, fila in enumerate(filas[:_FILAS_DE_CABECERA]):
        columnas: dict[str, int] = {}
        for indice, celda in enumerate(fila):
            titulo = _normal(celda)
            for campo, sinonimos in _COLUMNAS.items():
                if titulo in sinonimos and campo not in columnas:
                    columnas[campo] = indice
        if "nombre" in columnas and "direccion" in columnas:
            return numero, columnas
    return None


def _senales(filas: list[list[Any]], cabecera: int, columnas: dict[str, int],
             hoja: str) -> tuple[list[dict[str, str]], list[str]]:
    senales, avisos = [], []
    for numero, fila in enumerate(filas[cabecera + 1:], start=cabecera + 2):
        valores = {campo: _texto(fila[indice]) if indice < len(fila) else "" for campo, indice in columnas.items()}
        if not valores["nombre"] and not valores["direccion"]:
            continue
        direccion = _direccion(valores["direccion"])
        if not valores["nombre"] or rango(direccion) is None:
            avisos.append(f"hoja '{hoja}', fila {numero}: no se lee (nombre '{valores['nombre']}', dirección "
                          f"'{valores['direccion']}')")
            continue
        senal = {campo: valor for campo, valor in valores.items() if valor}
        senales.append({**senal, "direccion": direccion, "fila": f"hoja '{hoja}', fila {numero}"})
    return senales, avisos


def _direccion(texto: str) -> str:
    """'I0.0', 'E 0.0' o '%I0.0' → '%I0.0' (E y A son las entradas y salidas con los mnemónicos alemanes)."""
    compacta = texto.replace(" ", "").upper().lstrip("%")
    if compacta[:1] in _AREAS_EN_ALEMAN:
        compacta = _AREAS_EN_ALEMAN[compacta[0]] + compacta[1:]
    return "%" + compacta


def _texto(celda: Any) -> str:
    return "" if celda is None else str(celda).strip()


def _normal(celda: Any) -> str:
    sin_acentos = unicodedata.normalize("NFKD", _texto(celda).lower())
    return "".join(c for c in sin_acentos if not unicodedata.combining(c))

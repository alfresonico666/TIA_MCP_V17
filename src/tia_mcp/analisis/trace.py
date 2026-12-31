"""Análisis de una medición de Trace exportada a CSV. Python puro, solo biblioteca estándar.

Openness V17 no da acceso a los Trace: el usuario registra y exporta la medición en TIA, y aquí se calcula lo que
pedía la pregunta (tiempos entre señales, pulsos, respuesta a un escalón). El formato del CSV no se da por
supuesto: se detecta, y `cabecera` enseña la interpretación para comprobarla antes de creer ningún número.
"""
from __future__ import annotations

import itertools
import re
import statistics
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from ..errores import EntradaInvalida

PALABRAS_TIEMPO = ("time", "tiempo", "zeit", "temps", "timestamp")
PALABRAS_INDICE = ("sample", "muestra", "index", "abtast")
FACTOR = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9}
MAX_BYTES = 50 * 1024 * 1024
_CODIFICACIONES = ("utf-8-sig", "utf-16", "cp1252")
_UNIDAD = re.compile(r"[\[(]\s*(ns|us|µs|ms|s)\s*[\])]")
_HORA = re.compile(r"(\d{1,2}):(\d{2}):(\d{2}(?:[.,]\d+)?)$")
Puntos = list[tuple[float, float]]


@dataclass(frozen=True)
class Opciones:
    """Para corregir la detección automática cuando `cabecera` muestra que falló."""
    delimitador: str | None = None      # ";", ",", "TAB"
    decimal: str | None = None          # "," o "."
    fila_cabecera: int | None = None    # fila de los nombres, contando desde 1
    columna_tiempo: str | None = None   # nombre de la columna, o "ninguna" si la detección tomó una señal
    unidad: str | None = None           # s, ms, us, ns
    periodo: float | None = None        # segundos entre muestras, si el archivo no trae tiempo

    @classmethod
    def desde_json(cls, datos: dict[str, Any] | None) -> Opciones:
        datos = dict(datos or {})
        validas = {f.name for f in fields(cls)}
        sobran = sorted(set(datos) - validas)
        if sobran:
            raise EntradaInvalida(f"Opciones desconocidas: {', '.join(sobran)}. Válidas: {', '.join(sorted(validas))}.")
        if datos.get("delimitador") == "TAB":
            datos["delimitador"] = "\t"
        if datos.get("decimal") not in (None, ",", "."):
            raise EntradaInvalida("`decimal` es ',' o '.'.")
        if datos.get("unidad") not in (None, *FACTOR):
            raise EntradaInvalida(f"`unidad` es una de: {', '.join(FACTOR)}.")
        return cls(**datos)


@dataclass(frozen=True)
class Medicion:
    primeras_lineas: tuple[str, ...]
    info: dict[str, str]
    columnas: dict[str, list[float | None]]
    columna_tiempo: str | None
    tiempos: list[float | None]
    unidad_tiempo: str                  # "s", o "muestras" si el archivo no trae tiempo ni se dio el periodo
    columna_indice: str | None = None   # la del número de muestra, si la hay

    @property
    def senales(self) -> list[str]:
        return [n for n in self.columnas if n not in (self.columna_tiempo, self.columna_indice)]

    @property
    def paso(self) -> float:
        """Tiempo entre muestras (la mediana): es la resolución de cualquier tiempo medido."""
        pasos = [b - a for a, b in zip(self.tiempos, self.tiempos[1:], strict=False) if a is not None and b is not None]
        return statistics.median(pasos) if pasos else 0.0

    def serie(self, nombre: str) -> tuple[str, list[tuple[float, float]]]:
        columna = self.columna(nombre)
        puntos = [(t, v) for t, v in zip(self.tiempos, self.columnas[columna], strict=False)
                  if t is not None and v is not None]
        if len(puntos) < 2:
            raise EntradaInvalida(f"La señal '{columna}' no tiene datos numéricos.")
        return columna, puntos

    def columna(self, nombre: str) -> str:
        """Nombre exacto de una señal a partir de lo que escribió el usuario (sin comillas, sin mayúsculas...)."""
        limpio = _limpio(nombre)
        exactas = [n for n in self.senales if _limpio(n) == limpio]
        parciales = exactas or [n for n in self.senales if limpio and limpio in _limpio(n)]
        if len(parciales) == 1:
            return parciales[0]
        motivo = "coincide con varias" if parciales else "no existe"
        raise EntradaInvalida(f"La señal '{nombre}' {motivo}. Señales de la medición: {', '.join(self.senales)}.")


# --------------------------------------------------------------------------- lectura
def cargar(ruta: Path, opciones: Opciones | None = None) -> Medicion:
    if not ruta.is_file():
        raise EntradaInvalida(f"No existe el archivo {ruta}.")
    if ruta.stat().st_size > MAX_BYTES:
        raise EntradaInvalida(f"{ruta.name} pesa más de {MAX_BYTES // 1024 // 1024} MB: exporta un tramo más corto.")
    datos = ruta.read_bytes()
    for codificacion in _CODIFICACIONES:
        try:
            return interpretar(datos.decode(codificacion), opciones, codificacion)
        except UnicodeError:
            continue
    raise EntradaInvalida(f"{ruta.name} no se pudo leer como texto: ¿es un CSV? (el formato .ttrecx no sirve).")


def interpretar(texto: str, opciones: Opciones | None = None, codificacion: str = "") -> Medicion:
    op = opciones or Opciones()
    lineas = texto.splitlines()
    delimitador = op.delimitador or _delimitador(lineas)
    filas = [[celda.strip().strip('"').strip() for celda in linea.split(delimitador)] for linea in lineas]
    decimal = op.decimal or _decimal(filas, delimitador)
    primera = _primera_fila_de_datos(filas, decimal)
    if primera is None:
        raise EntradaInvalida("No se encontraron filas de datos. Mira la cabecera del archivo y corrige con "
                              "`opciones` (delimitador, decimal, fila_cabecera).")
    cabecera = (op.fila_cabecera - 1) if op.fila_cabecera else primera - 1
    nombres = _nombres(filas[cabecera] if 0 <= cabecera < primera else [], len(filas[primera]))
    datos = filas[primera:]
    columnas = {nombre: [_numero(fila[k], decimal) if k < len(fila) else None for fila in datos]
                for k, nombre in enumerate(nombres)}
    columna_tiempo, tiempos, unidad = _eje_tiempo(columnas, datos, nombres, op)
    indice = nombres[0] if nombres[0] != columna_tiempo and _contiene(nombres[0], PALABRAS_INDICE) else None
    info = {"codificación": codificacion, "delimitador": repr(delimitador), "decimal": decimal,
            "fila de nombres": str(cabecera + 1) if cabecera >= 0 else "no hay",
            "primera fila de datos": str(primera + 1), "muestras": str(len(datos)),
            "columna de tiempo": columna_tiempo or "ninguna", "unidad de los tiempos": unidad}
    return Medicion(tuple(lineas[:12]), info, columnas, columna_tiempo, tiempos, unidad, indice)


# --------------------------------------------------------------------------- informes
def cabecera(m: Medicion) -> list[str]:
    lineas = ["Primeras líneas del archivo, tal cual:", *(f"  | {linea[:160]}" for linea in m.primeras_lineas),
              "Interpretación (compruébala antes de creer ningún número):",
              *(f"  {clave}: {valor}" for clave, valor in m.info.items()),
              f"  señales: {', '.join(m.senales)}"]
    if m.paso:
        lineas.append(f"  paso entre muestras: {_n(m.paso)} {m.unidad_tiempo} (debe coincidir con el OB del Trace)")
    if m.unidad_tiempo != "s":
        lineas.append("  AVISO: el archivo no trae tiempo. Indica `opciones={\"periodo\": segundos}` (el ciclo del OB "
                      "por la reducción) para tener los tiempos en segundos.")
    return lineas


def resumen(m: Medicion) -> list[str]:
    u = m.unidad_tiempo
    validos = [t for t in m.tiempos if t is not None]
    lineas = [f"Duración: {_n(validos[-1] - validos[0])} {u} (de t={_n(validos[0])} a t={_n(validos[-1])}), "
              f"{len(validos)} muestras, paso {_n(m.paso)} {u}. Todo tiempo medido tiene esa resolución."]
    for nombre in m.senales:
        try:
            _, puntos = m.serie(nombre)
        except EntradaInvalida:
            lineas.append(f"[{nombre}] sin datos numéricos")
            continue
        lineas.append(f"[{nombre}]")
        lineas.extend(_resumen_binaria(puntos, u) if _es_binaria(puntos) else _resumen_analogica(puntos, u))
    return lineas


def flancos(m: Medicion, senal: str, tipo: str = "subida", umbral: float | None = None) -> list[str]:
    nombre, puntos = m.serie(senal)
    instantes = _flancos(puntos, tipo, umbral)
    paso = f"±{_n(m.paso)} {m.unidad_tiempo}"
    return [f"{nombre}: {len(instantes)} flancos de {tipo} (resolución {paso})",
            *(f"  t={_n(t)} {m.unidad_tiempo}" for t in instantes)]


def entre(m: Medicion, desde: str, hasta: str, tipo_desde: str = "subida", tipo_hasta: str = "subida",
          umbral_desde: float | None = None, umbral_hasta: float | None = None) -> list[str]:
    """Tiempo desde cada flanco de `desde` hasta el siguiente flanco de `hasta`."""
    u = m.unidad_tiempo
    nombre_a, puntos_a = m.serie(desde)
    nombre_b, puntos_b = m.serie(hasta)
    inicio = _flancos(puntos_a, tipo_desde, umbral_desde)
    fin = _flancos(puntos_b, tipo_hasta, umbral_hasta)
    parejas = [(a, b) for a in inicio for b in [next((x for x in fin if x >= a), None)] if b is not None]
    titulo = f"De {nombre_a} ({tipo_desde}) a {nombre_b} ({tipo_hasta}): {len(parejas)} parejas"
    if not parejas:
        return [titulo, f"  {nombre_a}: {len(inicio)} flancos; {nombre_b}: {len(fin)} flancos. Ningún flanco de "
                        f"{nombre_b} llega después de uno de {nombre_a}: la medición no contiene el evento."]
    retardos = [b - a for a, b in parejas]
    sin_respuesta = len(inicio) - len(parejas)
    lineas = [titulo, f"  retardo: {_min_med_max(retardos, u)}  (resolución ±{_n(m.paso)} {u})"]
    if sin_respuesta:
        lineas.append(f"  {sin_respuesta} flancos de {nombre_a} sin respuesta de {nombre_b} dentro de la medición")
    lineas.extend(f"  t={_n(a)} → t={_n(b)}: {_n(b - a)} {u}" for a, b in parejas)
    return lineas


def escalon(m: Medicion, medida: str, consigna: str | None = None, salida: str | None = None,
            banda_pct: float = 2.0) -> list[str]:
    """Respuesta de `medida` a un escalón de la consigna (lazo cerrado) o de la salida (regulador en manual)."""
    u = m.unidad_tiempo
    nombre, puntos = m.serie(medida)
    nombre_origen = consigna or salida
    origen = m.serie(nombre_origen)[1] if nombre_origen else None
    t0 = _inicio_escalon(origen) if origen else puntos[0][0]
    antes = [v for t, v in puntos if t <= t0] or [puntos[0][1]]
    inicial = statistics.fmean(antes[-max(1, len(antes) // 2):])
    final = statistics.fmean([v for _, v in puntos[-max(3, len(puntos) // 10):]])
    cambio = final - inicial
    if abs(cambio) < 1e-12:
        return [f"{nombre}: sin cambio entre el inicio y el final; no hay escalón que analizar."]
    signo = 1.0 if cambio > 0 else -1.0
    despues = [(t, v) for t, v in puntos if t >= t0]

    def cruza(fraccion: float) -> float | None:
        return next((t - t0 for t, v in despues if signo * (v - inicial) >= fraccion * abs(cambio)), None)

    t_pico, pico = max(despues, key=lambda punto: signo * punto[1])
    sobreimpulso = max(0.0, signo * (pico - final) / abs(cambio) * 100.0)
    banda = abs(cambio) * banda_pct / 100.0
    fuera = [t for t, v in despues if abs(v - final) > banda]
    t10, t28, t63, t90 = cruza(0.10), cruza(0.283), cruza(0.632), cruza(0.90)
    lineas = [f"Escalón en {nombre}: empieza en t={_n(t0)} {u} (resolución ±{_n(m.paso)} {u})",
              f"  valor inicial {_n(inicial)}, valor final {_n(final)}, cambio {_n(cambio)}",
              f"  pico {_n(pico)} en t={_n(t_pico)} {u}: sobreimpulso {sobreimpulso:.1f} %",
              f"  tiempo muerto aparente (5 % del cambio): {_desde_t0(cruza(0.05), u)}",
              f"  63,2 % del cambio: {_desde_t0(t63, u)}",
              f"  tiempo de subida (10 % a 90 %): "
              f"{_n(t90 - t10) + ' ' + u if t10 is not None and t90 is not None else 'no se alcanza'}"]
    if fuera and fuera[-1] >= despues[-1][0]:
        lineas.append(f"  no se establece dentro de ±{_n(banda_pct)} % en la medición: registra más tiempo")
    else:
        lineas.append(f"  tiempo de establecimiento (±{_n(banda_pct)} % del cambio): "
                      f"{_n((fuera[-1] if fuera else t0) - t0)} {u} desde el escalón")
    lineas.extend(_oscilacion(despues, final, banda, u))
    if consigna and origen:
        final_consigna = statistics.fmean([v for _, v in origen[-max(3, len(origen) // 10):]])
        lineas.append(f"  error al final (consigna − medida): {_n(final_consigna - final)}")
    if salida and not consigna and origen:
        lineas.extend(_modelo(origen, t0, cambio, t28, t63, u))
    return lineas


# --------------------------------------------------------------------------- cálculo
def _flancos(puntos: list[tuple[float, float]], tipo: str, umbral: float | None = None) -> list[float]:
    """Instantes en que la señal cruza el umbral hacia arriba (subida) o hacia abajo (bajada)."""
    if tipo not in ("subida", "bajada"):
        raise EntradaInvalida("El tipo de flanco es 'subida' o 'bajada'.")
    if umbral is None:
        valores = [v for _, v in puntos]
        umbral = 0.5 if _es_binaria(puntos) else (min(valores) + max(valores)) / 2
    instantes = []
    for (_, v0), (t1, v1) in itertools.pairwise(puntos):
        if (tipo == "subida" and v0 < umbral <= v1) or (tipo == "bajada" and v0 >= umbral > v1):
            instantes.append(t1)
    return instantes


def _es_binaria(puntos: list[tuple[float, float]]) -> bool:
    return all(v in (0.0, 1.0) for _, v in puntos)


def _resumen_binaria(puntos: Puntos, u: str) -> list[str]:
    subidas, bajadas = _flancos(puntos, "subida"), _flancos(puntos, "bajada")
    en_uno = [b - s for s in subidas for b in [next((x for x in bajadas if x > s), None)] if b is not None]
    en_cero = [s - b for b in bajadas for s in [next((x for x in subidas if x > b), None)] if s is not None]
    lineas = [f"  binaria: empieza en {int(puntos[0][1])}, {len(subidas)} flancos de subida y {len(bajadas)} de bajada"]
    if en_uno:
        lineas.append(f"  tiempo en 1: {_min_med_max(en_uno, u)}")
    if en_cero:
        lineas.append(f"  tiempo en 0: {_min_med_max(en_cero, u)}")
    if len(subidas) > 1:
        lineas.append(f"  entre subidas: {_min_med_max([b - a for a, b in itertools.pairwise(subidas)], u)}")
    if subidas:
        lineas.append(f"  primeras subidas en t = {', '.join(_n(t) for t in subidas[:8])} {u}")
    return lineas


def _resumen_analogica(puntos: Puntos, u: str) -> list[str]:
    valores = [v for _, v in puntos]
    i_min, i_max = valores.index(min(valores)), valores.index(max(valores))
    return [f"  mínimo {_n(valores[i_min])} (t={_n(puntos[i_min][0])} {u}), máximo {_n(valores[i_max])} "
            f"(t={_n(puntos[i_max][0])} {u}), pico a pico {_n(max(valores) - min(valores))}",
            f"  media {_n(statistics.fmean(valores))}, desviación típica {_n(statistics.pstdev(valores))}, "
            f"primer valor {_n(valores[0])}, último {_n(valores[-1])}"]


def _inicio_escalon(origen: list[tuple[float, float]]) -> float:
    """Primer instante en que la señal que da el escalón deja su valor inicial (más del 1 % de su recorrido)."""
    valores = [v for _, v in origen]
    recorrido = (max(valores) - min(valores)) or 1.0
    return next((t for t, v in origen if abs(v - valores[0]) > 0.01 * recorrido), origen[0][0])


def _oscilacion(despues: Puntos, final: float, banda: float, u: str) -> list[str]:
    """Ciclos completos alrededor del valor final cuya amplitud sale de la banda (lo demás es ruido)."""
    cruces = [t1 for (_, v0), (t1, v1) in itertools.pairwise(despues) if v0 < final <= v1]
    ciclos = [(b - a, max(abs(v - final) for t, v in despues if a <= t < b)) for a, b in itertools.pairwise(cruces)]
    apreciables = [(periodo, amplitud) for periodo, amplitud in ciclos if amplitud > banda]
    if not apreciables:
        return ["  sin oscilación alrededor del valor final"]
    primera, ultima = apreciables[0][1], apreciables[-1][1]
    if len(apreciables) == 1:
        tendencia = "un solo ciclo fuera de la banda"
    else:
        tendencia = "se amortigua" if ultima < 0.7 * primera else "NO se amortigua: el lazo está al límite"
    return [f"  oscilación: {len(apreciables)} ciclos fuera de la banda, periodo "
            f"{_min_med_max([periodo for periodo, _ in apreciables], u)}",
            f"  amplitud del primer ciclo {_n(primera)} y del último {_n(ultima)}: {tendencia}"]


def _modelo(salida: Puntos, t0: float, cambio_medida: float, t28: float | None, t63: float | None, u: str) -> list[str]:
    """Primer orden con tiempo muerto por el método de dos puntos (28,3 % y 63,2 %)."""
    antes = [v for t, v in salida if t <= t0] or [salida[0][1]]
    cambio_salida = statistics.fmean([v for _, v in salida[-max(3, len(salida) // 10):]]) - antes[0]
    if abs(cambio_salida) < 1e-12 or t28 is None or t63 is None:
        return ["  modelo del proceso: no se puede calcular (la salida no cambió o la medida no llegó al 63 %)"]
    constante = 1.5 * (t63 - t28)
    muerto = max(0.0, t63 - constante)
    return [f"  modelo del proceso (primer orden con tiempo muerto, método de dos puntos): ganancia "
            f"K = {_n(cambio_medida / cambio_salida)} (unidades de medida por unidad de salida), constante de "
            f"tiempo T = {_n(constante)} {u}, tiempo muerto L = {_n(muerto)} {u}",
            "  Solo vale si el escalón se dio con el regulador en manual y sin perturbaciones durante el registro."]


# --------------------------------------------------------------------------- detección del formato
def _delimitador(lineas: list[str]) -> str:
    """El separador que más columnas da de forma constante; ';' y tabulador antes que la coma (puede ser decimal)."""
    for candidato in (";", "\t", ","):
        cuentas = [linea.count(candidato) for linea in lineas[:200] if linea.strip()]
        if cuentas and statistics.mode(cuentas) > 0:
            return candidato
    return ";"


def _decimal(filas: list[list[str]], delimitador: str) -> str:
    con_coma = any(re.fullmatch(r"-?\d+,\d+(E[+-]?\d+)?", celda, re.I) for fila in filas[:200] for celda in fila)
    return "," if delimitador != "," and con_coma else "."


def _primera_fila_de_datos(filas: list[list[str]], decimal: str) -> int | None:
    for indice, fila in enumerate(filas):
        celdas = [c for c in fila if c != ""]
        numericas = sum(_numero(c, decimal) is not None or _segundos(c) is not None for c in celdas)
        if len(celdas) >= 2 and numericas >= 0.8 * len(celdas):
            return indice
    return None


def _nombres(fila: list[str], cantidad: int) -> list[str]:
    """Nombres de columna únicos; las que no traen nombre se llaman colN."""
    nombres: list[str] = []
    for k in range(cantidad):
        base = (fila[k] if k < len(fila) else "") or f"col{k + 1}"
        nombre, repeticion = base, 2
        while nombre in nombres:
            nombre, repeticion = f"{base} #{repeticion}", repeticion + 1
        nombres.append(nombre)
    return nombres


def _eje_tiempo(columnas: dict[str, list[float | None]], datos: list[list[str]], nombres: list[str],
                op: Opciones) -> tuple[str | None, list[float | None], str]:
    """(columna de tiempo, tiempos, unidad). Sin columna ni periodo, el tiempo es el número de muestra."""
    sin_columna = (op.columna_tiempo or "").strip().lower() == "ninguna"
    columna = None if sin_columna else (op.columna_tiempo or _columna_tiempo(nombres))
    if columna is None:
        if op.periodo:
            return None, [k * op.periodo for k in range(len(datos))], "s"
        return None, [float(k) for k in range(len(datos))], "muestras"
    if columna not in columnas:
        raise EntradaInvalida(f"No existe la columna de tiempo '{columna}'. Columnas: {', '.join(nombres)}.")
    valores = columnas[columna]
    if sum(v is not None for v in valores) < 0.8 * len(valores):       # viene como hora o como fecha y hora
        k = nombres.index(columna)
        horas = [_segundos(fila[k]) if k < len(fila) else None for fila in datos]
        inicio = next((h for h in horas if h is not None), 0.0)
        return columna, [None if h is None else h - inicio for h in horas], "s"
    encontrada = _UNIDAD.search(columna)
    unidad = op.unidad or (encontrada.group(1).replace("µs", "us") if encontrada else "s")
    return columna, [None if v is None else v * FACTOR[unidad] for v in valores], "s"


def _numero(texto: str, decimal: str) -> float | None:
    t = texto.strip()
    if t.upper() in ("TRUE", "FALSE"):
        return 1.0 if t.upper() == "TRUE" else 0.0
    if decimal == "," and "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _segundos(texto: str) -> float | None:
    """Una hora (`10:15:02,250`) o una fecha y hora ISO, en segundos."""
    hora = _HORA.search(texto.strip())
    if hora is None:
        return None
    segundos = int(hora.group(1)) * 3600 + int(hora.group(2)) * 60 + float(hora.group(3).replace(",", "."))
    fecha = texto.strip()[:hora.start()].strip(" T")
    try:
        return segundos + (datetime.fromisoformat(fecha).toordinal() * 86400 if fecha else 0)
    except ValueError:
        return segundos


def _columna_tiempo(nombres: list[str]) -> str | None:
    """La columna de tiempo está al principio o trae la unidad entre corchetes: una señal llamada
    `Tiempo_Avance` en cualquier otra columna es una señal, no el eje de tiempo."""
    al_principio = next((n for n in nombres[:2] if _contiene(n, PALABRAS_TIEMPO)), None)
    return al_principio or next((n for n in nombres if _contiene(n, PALABRAS_TIEMPO) and _UNIDAD.search(n)), None)


def _contiene(nombre: str, palabras: tuple[str, ...]) -> bool:
    return any(p in nombre.lower() for p in palabras)


def _limpio(nombre: str) -> str:
    return nombre.replace('"', "").strip().lower()


# --------------------------------------------------------------------------- texto
def _n(valor: float) -> str:
    return f"{valor:.6g}"


def _min_med_max(valores: list[float], u: str) -> str:
    return (f"mín {_n(min(valores))}, media {_n(statistics.fmean(valores))}, máx {_n(max(valores))} {u} "
            f"(n={len(valores)})")


def _desde_t0(valor: float | None, u: str) -> str:
    return "no se alcanza" if valor is None else f"{_n(valor)} {u} desde el escalón"

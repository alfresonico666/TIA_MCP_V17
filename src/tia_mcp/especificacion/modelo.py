"""Un proyecto de TIA descrito en un archivo YAML: `tia_especificacion` lo valida, enseña el plan y lo genera.

El archivo dice QUÉ hay que crear. El contenido de cada bloque y de cada pantalla va en el mismo formato que usan
`tia_programar` y `tia_hmi`, así que todo se revisa en un solo documento antes de tocar TIA. Solo `plc` es
obligatorio.

    especificacion: 1
    plc:
      nombre: PLC_1
      referencia: "6ES7 214-1AG40-0XB0/V4.5"    # sin `referencia`, el PLC ya está en el proyecto (proyecto base)
      ip: 192.168.0.1                            # opcionales: mascara, nombre_profinet
      modulos:
        - {nombre: DI16, identificador: "OrderNumber:6ES7 221-1BH32-0XB0/V2.0", posicion: 2}
    panel:                                       # con `referencia` se agrega y se une a la subred del PLC
      nombre: HMI_1
      referencia: "6AV2 123-2DB03-0AX0/17.0.0.0"
      ip: 192.168.0.2
    excel: {archivo: Lista_ES.xlsx, hoja: ES}    # señales de la lista de E/S; el Excel solo se lee
    senales:                                     # además de las del Excel, o en su lugar
      - {nombre: PB_Marcha, direccion: "%I0.0", comentario: Pulsador de marcha (NA)}
    constantes:
      - {nombre: T_MAX_AVANCE, tipo: Time, valor: "T#4s", comentario: Tiempo máximo de avance}
    bloques:                                     # en orden de creación: lo llamado, antes que quien lo llama
      - scl: |                                   # fuente SCL: TYPE, DATA_BLOCK, FUNCTION, FUNCTION_BLOCK
          TYPE "UDT_Motor" ... END_TYPE
      - archivo: fuentes/FB_Motor.scl            # lo mismo, en un archivo junto al YAML
      - kop: {tipo: FB, nombre: FB_Bomba, redes: [...]}      # el JSON de tia_programar(crear_kop); `fup`, igual
        carpeta: Bombas
      - maquina_estados: {nombre: FB_Secuencia, ...}         # el JSON de tia_programar(crear_maquina_estados)
      - db_instancia: {nombre: IDB_Bomba1, fb: FB_Bomba}
      - reutilizar: {origen: Proyecto, bloque: FB_Motor, nuevo_nombre: FB_Bomba}   # de un proyecto aprendido
    observacion:
      - {tabla: Prueba_Marcha, senales: [PB_Marcha, Q_Bomba]}
    hmi:
      panel: HMI_1
      conexion: HMI_Connection_1                 # tiene que existir ya en el panel (proyecto base o paso manual)
      tablas: [{db: DB_HMI, tabla: Tags_PLC}]    # variables HMI de un bloque de datos del PLC
      pantallas: [{nombre: Inicio, numero: 1, ...}]          # el JSON de tia_hmi(crear_pantalla)

Una señal sin `tipo` toma el de su dirección (bit → Bool, B → Byte, W → Word, D → DWord) y sin `tabla` va a
Entradas, Salidas o Marcas según su área. Las rutas de `excel` y `archivo` son relativas a la carpeta del YAML.

Al validar se revisa todo lo que se puede sin TIA: direcciones, fuentes SCL, máquinas de estados, pantallas y
bloques KOP y FUP (nodos, instrucciones y los parámetros de las llamadas a bloques que la propia especificación
define antes en KOP, FUP o como máquina de estados; los de un bloque en SCL se leen de TIA al generar).

Etapas, en este orden: hardware → variables → programa → hmi. Cada una se genera con una llamada, compila al
terminar y se detiene en el primer fallo. El proyecto se crea o se desarchiva antes con tia_proyecto.
"""
from __future__ import annotations

import ipaddress
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..analisis.direcciones import rango, solapamientos
from ..errores import EntradaInvalida
from ..scl.verificacion import verificar
from ..simaticml.estilos import maquina_estados
from ..simaticml.hmi import generador as generador_hmi
from ..simaticml.kop.desde_json import bloque_desde_json
from ..simaticml.kop.fup import documento_fup
from ..simaticml.kop.generador import documento
from . import excel

VERSION = 1
_CLAVES = {"especificacion", "plc", "panel", "excel", "senales", "constantes", "bloques", "observacion", "hmi"}
_TIPO_POR_BITS = {1: "Bool", 8: "Byte", 16: "Word", 32: "DWord"}
_TABLA_POR_AREA = {"I": "Entradas", "Q": "Salidas", "M": "Marcas"}
_CLASES = ("scl", "archivo", "kop", "fup", "maquina_estados", "db_instancia", "reutilizar")
_SECCIONES_DE_LLAMADA = ("Input", "Output", "InOut")
Catalogo = Mapping[str, tuple[str, ...]]
Interfaz = dict[str, tuple[str, str]]       # parámetro → (sección, tipo)


class EspecificacionInvalida(ValueError):
    """La especificación no se puede usar: lleva todos los errores encontrados, no solo el primero."""

    def __init__(self, errores: list[str]) -> None:
        super().__init__("La especificación tiene errores:\n" + "\n".join(f"  - {e}" for e in errores))
        self.errores = errores


@dataclass(frozen=True)
class Modulo:
    nombre: str
    identificador: str
    posicion: int


@dataclass(frozen=True)
class Equipo:
    """El PLC o el panel. Sin `referencia` no se crea: ya está en el proyecto."""
    nombre: str
    referencia: str = ""
    ip: str = ""
    mascara: str = ""
    nombre_profinet: str = ""
    modulos: tuple[Modulo, ...] = ()


@dataclass(frozen=True)
class Senal:
    nombre: str
    direccion: str
    tipo: str
    comentario: str
    tabla: str


@dataclass(frozen=True)
class Constante:
    nombre: str
    tipo: str
    valor: str
    comentario: str
    tabla: str


@dataclass(frozen=True)
class Bloque:
    clase: str                      # scl | kop | fup | maquina_estados | db_instancia | reutilizar
    nombres: tuple[str, ...]        # los bloques o tipos que deja en el PLC
    datos: Any                      # la fuente SCL o el JSON de su herramienta
    carpeta: str | None = None


@dataclass(frozen=True)
class Observacion:
    tabla: str
    senales: tuple[str, ...]


@dataclass(frozen=True)
class TablaHmi:
    db: str
    tabla: str
    prefijo: str | None = None


@dataclass(frozen=True)
class Hmi:
    panel: str = ""
    conexion: str = ""
    tablas: tuple[TablaHmi, ...] = ()
    pantallas: tuple[dict[str, Any], ...] = ()


@dataclass
class Especificacion:
    plc: Equipo
    panel: Equipo | None = None
    senales: list[Senal] = field(default_factory=list)
    constantes: list[Constante] = field(default_factory=list)
    bloques: list[Bloque] = field(default_factory=list)
    observacion: list[Observacion] = field(default_factory=list)
    hmi: Hmi = field(default_factory=Hmi)
    avisos: list[str] = field(default_factory=list)

    def resumen(self) -> str:
        nombres = sum(len(b.nombres) for b in self.bloques)
        return (f"PLC '{self.plc.nombre}'" + (f", panel '{self.panel.nombre}'" if self.panel else "")
                + f"; {len(self.senales)} señales, {len(self.constantes)} constantes, {nombres} bloques y tipos, "
                  f"{len(self.observacion)} tablas de observación, {len(self.hmi.tablas)} tablas de variables HMI "
                  f"y {len(self.hmi.pantallas)} pantallas.")


# --------------------------------------------------------------------------- leer y validar
def leer(texto: str, carpeta: Path, catalogo_hmi: Catalogo | None = None) -> Especificacion:
    """La especificación del YAML `texto`, que está en `carpeta`. `catalogo_hmi`: funciones de sistema de la ayuda
    de WinCC instalada, para validar las pantallas igual que al crearlas."""
    try:
        datos = yaml.safe_load(texto)
    except yaml.YAMLError as e:
        raise EspecificacionInvalida([f"el archivo no es YAML válido: {e}"]) from e
    if not isinstance(datos, dict):
        raise EspecificacionInvalida(["el archivo tiene que ser un mapa de claves (plc, senales, bloques...)"])
    errores: list[str] = [f"clave desconocida '{clave}' (valen: {', '.join(sorted(_CLAVES))})"
                          for clave in sorted(set(datos) - _CLAVES)]
    if datos.get("especificacion", VERSION) != VERSION:
        errores.append(f"especificacion: {datos['especificacion']} no es una versión conocida (vale {VERSION})")
    plc = _equipo(datos.get("plc"), "plc", errores, con_modulos=True)
    resultado = Especificacion(plc or Equipo(""))
    if "panel" in datos:
        resultado.panel = _equipo(datos["panel"], "panel", errores)
    resultado.senales = _senales(datos, carpeta, errores, resultado.avisos)
    resultado.constantes = _lista(datos, "constantes", _constante, errores)
    resultado.bloques = _bloques(datos, carpeta, errores, resultado.avisos)
    _revisar_graficos(resultado.bloques, frozenset(c.nombre for c in resultado.constantes), errores)
    resultado.observacion = _observaciones(datos, {s.nombre for s in resultado.senales}, errores)
    resultado.hmi = _hmi(datos.get("hmi"), resultado.panel, catalogo_hmi, errores)
    _repetidos([s.nombre for s in resultado.senales] + [c.nombre for c in resultado.constantes],
               "señal o constante", errores)
    _repetidos([n for b in resultado.bloques for n in b.nombres], "bloque", errores)
    if errores:
        raise EspecificacionInvalida(errores)
    return resultado


def _mapa(valor: Any, donde: str, requeridas: tuple[str, ...], opcionales: tuple[str, ...],
          errores: list[str]) -> dict[str, Any] | None:
    """`valor` si es un mapa con sus claves requeridas y ninguna de más; si no, anota el error y devuelve None."""
    if not isinstance(valor, dict):
        errores.append(f"{donde}: se espera un mapa con {', '.join(requeridas)}")
        return None
    faltan = [c for c in requeridas if valor.get(c) in (None, "")]
    sobran = sorted(set(valor) - {*requeridas, *opcionales})
    if faltan or sobran:
        errores.append(f"{donde}: " + "; ".join(filter(None, [
            f"falta {', '.join(faltan)}" if faltan else "",
            f"no se conoce {', '.join(map(str, sobran))}" if sobran else ""])))
        return None
    return valor


def _lista(datos: dict[str, Any], clave: str, leer_uno: Callable[[Any, str, list[str]], Any],
           errores: list[str]) -> list[Any]:
    valor = datos.get(clave) or []
    if not isinstance(valor, list):
        errores.append(f"{clave}: se espera una lista")
        return []
    leidos = (leer_uno(item, f"{clave}[{indice}]", errores) for indice, item in enumerate(valor))
    return [leido for leido in leidos if leido is not None]


def _repetidos(nombres: list[str], que: str, errores: list[str]) -> None:
    vistos: set[str] = set()
    for nombre in nombres:
        if nombre in vistos:
            errores.append(f"{que} repetido: '{nombre}'")
        vistos.add(nombre)


def _equipo(valor: Any, donde: str, errores: list[str], con_modulos: bool = False) -> Equipo | None:
    opcionales = ("referencia", "ip", "mascara", "nombre_profinet", *(("modulos",) if con_modulos else ()))
    mapa = _mapa(valor, donde, ("nombre",), opcionales, errores)
    if mapa is None:
        return None
    for clave in ("ip", "mascara"):
        if mapa.get(clave) and not _es_ip(str(mapa[clave])):
            errores.append(f"{donde}.{clave}: '{mapa[clave]}' no es una dirección IPv4")
    if mapa.get("referencia") and "/" not in str(mapa["referencia"]):
        errores.append(f"{donde}.referencia: falta la versión tras la barra, por ejemplo "
                       f"'6ES7 214-1AG40-0XB0/V4.5'")
    modulos = _lista(mapa, "modulos", _modulo, errores) if con_modulos else []
    return Equipo(str(mapa["nombre"]), str(mapa.get("referencia") or ""), str(mapa.get("ip") or ""),
                  str(mapa.get("mascara") or ""), str(mapa.get("nombre_profinet") or ""), tuple(modulos))


def _modulo(valor: Any, donde: str, errores: list[str]) -> Modulo | None:
    mapa = _mapa(valor, f"plc.{donde}", ("nombre", "identificador", "posicion"), (), errores)
    if mapa is None:
        return None
    if not isinstance(mapa["posicion"], int):
        errores.append(f"plc.{donde}.posicion: se espera un número entero")
        return None
    return Modulo(str(mapa["nombre"]), str(mapa["identificador"]), mapa["posicion"])


def _es_ip(texto: str) -> bool:
    try:
        ipaddress.IPv4Address(texto)
    except ValueError:
        return False
    return True


# --------------------------------------------------------------------------- señales y constantes
def _senales(datos: dict[str, Any], carpeta: Path, errores: list[str], avisos: list[str]) -> list[Senal]:
    senales = _lista(datos, "senales", _senal, errores)
    if "excel" in datos:
        origen = _mapa(datos["excel"], "excel", ("archivo",), ("hoja",), errores)
        if origen is not None:
            senales = _del_excel(carpeta / str(origen["archivo"]), origen.get("hoja"), errores, avisos) + senales
    for a, direccion_a, b, direccion_b in solapamientos([(s.nombre, s.direccion) for s in senales]):
        avisos.append(f"las señales '{a}' ({direccion_a}) y '{b}' ({direccion_b}) comparten memoria")
    return senales


def _del_excel(ruta: Path, hoja: Any, errores: list[str], avisos: list[str]) -> list[Senal]:
    try:
        filas, omitidas = excel.leer_senales(ruta, None if hoja is None else str(hoja))
    except excel.ExcelInvalido as e:
        errores.append(f"excel: {e}")
        return []
    avisos.extend(f"excel, {omitida}" for omitida in omitidas)
    leidas = (_senal({c: v for c, v in fila.items() if c != "fila"}, f"excel, {fila['fila']}", errores)
              for fila in filas)
    return [senal for senal in leidas if senal is not None]


def _senal(valor: Any, donde: str, errores: list[str]) -> Senal | None:
    mapa = _mapa(valor, donde, ("nombre", "direccion"), ("tipo", "comentario", "tabla"), errores)
    if mapa is None:
        return None
    ocupa = rango(str(mapa["direccion"]))
    if ocupa is None:
        errores.append(f"{donde}: '{mapa['direccion']}' no es una dirección de %I, %Q o %M (por ejemplo %I0.0, "
                       f"%QW64, %MD20)")
        return None
    return Senal(str(mapa["nombre"]), ocupa.texto, str(mapa.get("tipo") or _TIPO_POR_BITS[ocupa.fin - ocupa.inicio]),
                 str(mapa.get("comentario") or ""), str(mapa.get("tabla") or _TABLA_POR_AREA[ocupa.area]))


def _constante(valor: Any, donde: str, errores: list[str]) -> Constante | None:
    mapa = _mapa(valor, donde, ("nombre", "tipo", "valor"), ("comentario", "tabla"), errores)
    if mapa is None:
        return None
    return Constante(str(mapa["nombre"]), str(mapa["tipo"]), str(mapa["valor"]), str(mapa.get("comentario") or ""),
                     str(mapa.get("tabla") or "Constantes"))


def _observaciones(datos: dict[str, Any], senales: set[str], errores: list[str]) -> list[Observacion]:
    def una(valor: Any, donde: str, errores: list[str]) -> Observacion | None:
        mapa = _mapa(valor, donde, ("tabla", "senales"), (), errores)
        if mapa is None:
            return None
        nombres = tuple(str(n) for n in mapa["senales"]) if isinstance(mapa["senales"], list) else ()
        desconocidas = [n for n in nombres if n not in senales]
        if not nombres or desconocidas:
            errores.append(f"{donde}: " + (f"no están en las señales: {', '.join(desconocidas)}" if nombres
                                           else "`senales` es una lista de nombres de señal"))
            return None
        return Observacion(str(mapa["tabla"]), nombres)
    return _lista(datos, "observacion", una, errores)


# --------------------------------------------------------------------------- bloques
def _bloques(datos: dict[str, Any], carpeta: Path, errores: list[str], avisos: list[str]) -> list[Bloque]:
    def uno(valor: Any, donde: str, errores: list[str]) -> Bloque | None:
        clases = [c for c in _CLASES if isinstance(valor, dict) and c in valor]
        if len(clases) != 1 or set(valor) - {clases[0], "carpeta"}:
            errores.append(f"{donde}: se espera una sola de {', '.join(_CLASES)} y, si acaso, `carpeta`")
            return None
        try:
            clase, nombres, contenido = _LECTORES[clases[0]](valor[clases[0]], carpeta)
        except (ValueError, OSError) as e:
            errores.append(f"{donde} ({clases[0]}): {e}")
            return None
        return Bloque(clase, nombres, contenido, None if valor.get("carpeta") is None else str(valor["carpeta"]))

    bloques: list[Bloque] = _lista(datos, "bloques", uno, errores)
    declarados: set[str] = set()
    for bloque in bloques:
        if bloque.clase == "db_instancia" and bloque.datos["fb"] not in declarados:
            avisos.append(f"el DB de instancia '{bloque.nombres[0]}' usa '{bloque.datos['fb']}', que no se crea "
                          f"antes en `bloques`: tiene que estar ya en el proyecto")
        declarados.update(bloque.nombres)
    return bloques


class _InterfazSinLeer(Interfaz):
    """La de un bloque que solo se puede leer en TIA (está en SCL o ya en el proyecto): admite cualquier parámetro."""

    def get(self, _parametro: str, _defecto: Any = None) -> Any:
        return "Input", "Bool"


def _revisar_graficos(bloques: list[Bloque], constantes: frozenset[str], errores: list[str]) -> None:
    """Convierte cada bloque KOP o FUP como al crearlo: nodos, instrucciones, operandos y los parámetros de las
    llamadas a bloques que la propia especificación define antes en KOP, FUP o como máquina de estados."""
    interfaces: dict[str, Interfaz] = {}
    for bloque in bloques:
        if bloque.clase not in ("kop", "fup", "maquina_estados"):
            continue
        if bloque.clase == "maquina_estados":
            datos = maquina_estados.a_kop(maquina_estados.leer_maquina(bloque.datos))
        else:
            datos = bloque.datos
            try:
                definicion = bloque_desde_json({"numero": 1, **datos}, lambda nombre: interfaces.get(
                    nombre, _InterfazSinLeer()))
                (documento if bloque.clase == "kop" else documento_fup)(definicion, constantes_globales=constantes)
            except EntradaInvalida as e:
                errores.append(f"bloque '{bloque.nombres[0]}' ({bloque.clase}): {e}")
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                errores.append(f"bloque '{bloque.nombres[0]}' ({bloque.clase}): no tiene la forma de crear_kop "
                               f"({type(e).__name__}: {e})")
        interfaces[bloque.nombres[0]] = {
            str(v["nombre"]): (seccion, str(v.get("tipo", "Bool")))
            for seccion in _SECCIONES_DE_LLAMADA for v in (datos.get("interfaz") or {}).get(seccion, [])}


def _de_scl(codigo: Any, _carpeta: Path) -> tuple[str, tuple[str, ...], str]:
    if not isinstance(codigo, str) or not codigo.strip():
        raise ValueError("se espera el texto de la fuente SCL")
    revisado = verificar(codigo)
    if revisado.errores:
        raise ValueError("; ".join(revisado.errores))
    return "scl", tuple(declarado.split(" ", 1)[1].strip('"') for declarado in revisado.bloques), codigo


def _de_archivo(ruta: Any, carpeta: Path) -> tuple[str, tuple[str, ...], str]:
    archivo = carpeta / str(ruta)
    if not archivo.is_file():
        raise ValueError(f"no existe el archivo '{archivo}'")
    return _de_scl(archivo.read_text(encoding="utf-8-sig"), carpeta)


def _de_grafico(clase: str) -> Callable[[Any, Path], tuple[str, tuple[str, ...], Any]]:
    def leer_grafico(datos: Any, _carpeta: Path) -> tuple[str, tuple[str, ...], Any]:
        if not isinstance(datos, dict) or not datos.get("nombre") or str(datos.get("tipo", "")).upper() not in (
                "FB", "FC", "OB"):
            raise ValueError("se espera el JSON de crear_kop, con `nombre` y `tipo` (FB, FC u OB)")
        return clase, (str(datos["nombre"]),), datos
    return leer_grafico


def _de_maquina(datos: Any, _carpeta: Path) -> tuple[str, tuple[str, ...], Any]:
    if not isinstance(datos, dict):
        raise ValueError("se espera el JSON de crear_maquina_estados")
    try:
        return "maquina_estados", (maquina_estados.leer_maquina(datos).nombre,), datos
    except maquina_estados.MaquinaInvalida as e:
        raise ValueError(str(e)) from e


def _de_instancia(datos: Any, _carpeta: Path) -> tuple[str, tuple[str, ...], Any]:
    if not isinstance(datos, dict) or not datos.get("nombre") or not datos.get("fb") or set(datos) - {
            "nombre", "fb", "numero"}:
        raise ValueError("se espera {nombre, fb} y, si acaso, numero")
    return "db_instancia", (str(datos["nombre"]),), datos


def _de_reutilizar(datos: Any, _carpeta: Path) -> tuple[str, tuple[str, ...], Any]:
    if not isinstance(datos, dict) or not datos.get("origen") or not datos.get("bloque") or set(datos) - {
            "origen", "bloque", "nuevo_nombre", "reemplazos"}:
        raise ValueError("se espera {origen, bloque} y, si acaso, nuevo_nombre y reemplazos")
    return "reutilizar", (str(datos.get("nuevo_nombre") or datos["bloque"]),), datos


_LECTORES: dict[str, Callable[[Any, Path], tuple[str, tuple[str, ...], Any]]] = {
    "scl": _de_scl, "archivo": _de_archivo, "kop": _de_grafico("kop"), "fup": _de_grafico("fup"),
    "maquina_estados": _de_maquina, "db_instancia": _de_instancia, "reutilizar": _de_reutilizar}


# --------------------------------------------------------------------------- HMI
def _hmi(valor: Any, panel: Equipo | None, catalogo: Catalogo | None, errores: list[str]) -> Hmi:
    if valor is None:
        return Hmi()
    mapa = _mapa(valor, "hmi", (), ("panel", "conexion", "tablas", "pantallas"), errores)
    if mapa is None:
        return Hmi()
    tablas = _lista(mapa, "tablas", _tabla_hmi, errores)
    pantallas = _lista(mapa, "pantallas", lambda v, d, e: _pantalla(v, d, catalogo, e), errores)
    if tablas and not mapa.get("conexion"):
        errores.append("hmi: con `tablas` hace falta `conexion`, el nombre de la conexión HMI que ya tiene el panel")
    _repetidos([str(p["nombre"]) for p in pantallas], "pantalla", errores)
    return Hmi(str(mapa.get("panel") or (panel.nombre if panel else "")), str(mapa.get("conexion") or ""),
               tuple(tablas), tuple(pantallas))


def _tabla_hmi(valor: Any, donde: str, errores: list[str]) -> TablaHmi | None:
    mapa = _mapa(valor, f"hmi.{donde}", ("db", "tabla"), ("prefijo",), errores)
    if mapa is None:
        return None
    return TablaHmi(str(mapa["db"]), str(mapa["tabla"]), None if mapa.get("prefijo") is None else str(mapa["prefijo"]))


def _pantalla(valor: Any, donde: str, catalogo: Catalogo | None, errores: list[str]) -> dict[str, Any] | None:
    if not isinstance(valor, dict) or not valor.get("nombre"):
        errores.append(f"hmi.{donde}: se espera el JSON de tia_hmi(crear_pantalla), con `nombre`")
        return None
    try:
        generador_hmi.generar_pantalla(valor, generador_hmi.CULTURAS_POR_DEFECTO, catalogo)
    except generador_hmi.EspecificacionHmiInvalida as e:
        errores.append(f"hmi.{donde} ('{valor['nombre']}'): {e}")
        return None
    except (KeyError, TypeError, AttributeError) as e:
        errores.append(f"hmi.{donde} ('{valor['nombre']}'): no tiene la forma esperada ({type(e).__name__}: {e})")
        return None
    return valor

"""Paneles HMI (WinCC Basic/Comfort, p. ej. KTP400 Basic): agregar, red, exportar, importar y compilar.

Límites de Openness V17 (documentación oficial, comprobados en vivo):
  - NO puede crear la **conexión HMI integrada** (HMI_Connection_1, acceso simbólico al PLC). Se crea una vez
    a mano en "Dispositivos y redes" y se reutiliza desde un proyecto/plantilla base o una copia maestra.
  - NO expone la **pantalla de inicio** del runtime: se elige una vez a mano.
  - Visor de avisos, de curvas, de recetas y de diagnóstico, popups y avisos HMI no entran por XML: una pantalla
    que los lleve se trae de una librería como copia maestra (`hmi_proyecto.desde_libreria`).
  - Un import fallido puede dejar inválidos (disposed) los objetos del proyecto: se detecta y se avisa.
"""
from __future__ import annotations

import difflib
import logging
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..errores import EntradaInvalida, ErrorTia, NoEncontrado, OperacionTiaFallida
from ..simaticml.hmi import desde_plc, especificacion, extraccion, revision
from ..simaticml.hmi.lector import (
    leer_lista_graficos,
    leer_lista_textos,
    leer_pantalla,
    leer_tabla_tags,
    lista_textos_como_texto,
    nombres_de_documento,
    pantalla_como_texto,
    sin_exportar,
    tabla_tags_como_texto,
)
from ..simaticml.lector import leer_bloque
from ..vigilancia import CambioAjeno, anotar
from . import bloques, red, tipos, vigilar
from .cargador import implementacion, tipo_hmi_target
from .compilacion import MensajeCompilacion, ResultadoCompilacion, compilar
from .hardware import items_recursivos, todos_los_dispositivos
from .proyecto import detalle_error, modificado
from .sesion import SesionTia, ruta_proyecto

log = logging.getLogger(__name__)
TIPOS_IMPORTABLES = ("pantalla", "plantilla", "tags", "lista_textos", "lista_graficos", "conexion", "ciclo",
                     "global", "vista_general")
TIPOS_LEGIBLES = (*TIPOS_IMPORTABLES, "grafico")
_SIN_NOMBRE = {"global": "ScreenGlobalElements", "vista_general": "ScreenOverview"}
_COLECCIONES = {"lista_textos": ("TextLists", "la lista de textos"), "lista_graficos": ("GraphicLists",
                "la lista de gráficos"), "ciclo": ("Cycles", "el ciclo"), "conexion": ("Connections", "la conexión")}
_SEGURO = re.compile(r'[<>:"/\\|?*]')
INSTRUCCIONES_CONEXION = (
    "Openness V17 no puede crear la conexión HMI integrada. Hazlo UNA vez en TIA: 'Dispositivos y redes' → "
    "vista de redes → botón 'Conexiones' → tipo 'Conexión HMI' → arrastra del puerto PROFINET del panel al del "
    "PLC (se crea 'HMI_Connection_1'). Después, en el panel: 'Configuración de runtime' → 'General' → "
    "'Pantalla inicial'. Guarda y vuelve a ejecutar. Consejo: guarda ese proyecto como plantilla base (.zap17).")


@dataclass(frozen=True)
class ContenidoHmi:
    panel: str
    pantallas: list[str]
    plantillas: list[str]
    tablas_tags: list[str]
    listas_textos: list[str]
    conexiones: list[str]
    listas_graficos: list[str]
    ciclos: list[str]


# --------------------------------------------------------------------------- localizar
def paneles(sesion: SesionTia) -> list[tuple[object, object]]:
    """[(dispositivo, HmiTarget)] de todo el proyecto."""
    HmiTarget = tipo_hmi_target(sesion.config)
    resultado = []
    for dispositivo in todos_los_dispositivos(sesion.proyecto):
        for item in items_recursivos(dispositivo.DeviceItems):
            contenedor = item.GetService[sesion.eng.SoftwareContainer]()
            if contenedor is None:
                continue
            software = implementacion(contenedor.Software)
            if isinstance(software, HmiTarget):
                resultado.append((dispositivo, software))
    return resultado


def panel(sesion: SesionTia, nombre: str | None = None):
    """HmiTarget por nombre del dispositivo (HMI_1) o del software (HMI_RT_1); opcional si hay uno solo."""
    encontrados = paneles(sesion)
    if not encontrados:
        raise NoEncontrado("ningún panel HMI en el proyecto", "", None)
    if nombre is None:
        if len(encontrados) > 1:
            nombres = ", ".join(str(d.Name) for d, _ in encontrados)
            raise EntradaInvalida(f"Hay varios paneles; indica `panel` ({nombres}).")
        return encontrados[0][1]
    for dispositivo, hmi in encontrados:
        if nombre in (str(dispositivo.Name), str(hmi.Name)):
            return hmi
    nombres = [str(d.Name) for d, _ in encontrados]
    raise NoEncontrado("el panel", nombre, difflib.get_close_matches(nombre, nombres))


def contenido(hmi) -> ContenidoHmi:
    return ContenidoHmi(
        panel=str(hmi.Name),
        pantallas=["/".join(r) for _, r in _recorrer(hmi.ScreenFolder, "Screens")],
        plantillas=["/".join(r) for _, r in _recorrer(hmi.ScreenTemplateFolder, "ScreenTemplates")],
        tablas_tags=["/".join(r) for _, r in _recorrer(hmi.TagFolder, "TagTables")],
        listas_textos=[str(t.Name) for t in hmi.TextLists],
        conexiones=[str(c.Name) for c in hmi.Connections] or ["(ninguna visible: las integradas no se listan)"],
        listas_graficos=[str(g.Name) for g in hmi.GraphicLists],
        ciclos=[str(c.Name) for c in hmi.Cycles],
    )


def culturas_proyecto(sesion: SesionTia) -> tuple[str, ...]:
    """Idiomas activos del proyecto, el de edición primero. Los textos HMI se generan en todos: si el runtime
    arranca en un idioma sin texto, el panel mostraría campos vacíos."""
    ajustes = sesion.proyecto.LanguageSettings
    edicion = str(ajustes.EditingLanguage.Culture.Name)
    activos = [str(idioma.Culture.Name) for idioma in ajustes.ActiveLanguages]
    return tuple(dict.fromkeys([edicion, *activos]))


# --------------------------------------------------------------------------- hardware
def agregar_panel(sesion: SesionTia, nombre: str, referencia: str) -> str:
    """referencia: '6AV2 123-2DB03-0AX0/17.0.0.0' (KTP400 Basic PN, imagen V17)."""
    if "/" not in referencia:
        raise EntradaInvalida("La referencia debe incluir la versión, p. ej. '6AV2 123-2DB03-0AX0/17.0.0.0'.")
    return red.agregar_dispositivo(sesion, nombre, referencia)


def conectar_a_plc(sesion: SesionTia, nombre_panel: str, nombre_plc: str, subred: str | None = None) -> str:
    """Panel y PLC a la misma subred: la que ya tenga el PLC (no se le cambia la red) o, si no tiene, la de siempre."""
    actual = red._primer_nodo(sesion, nombre_plc).ConnectedSubnet
    subred = subred or (str(actual.Name) if actual is not None else red.SUBRED_POR_DEFECTO)
    lineas = [red.conectar_subred(sesion, nombre_plc, subred), red.conectar_subred(sesion, nombre_panel, subred),
              f"Un panel copiado de la librería base ya trae su conexión HMI y su pantalla inicial: compila con "
              f"tia_hmi(compilar). Si el panel es nuevo (agregar_panel), falta un paso MANUAL (una vez): "
              f"{INSTRUCCIONES_CONEXION}"]
    return "\n".join(lineas)


# --------------------------------------------------------------------------- exportar / leer
def exportar(sesion: SesionTia, hmi, carpeta: Path) -> list[str]:
    """Pantallas, plantillas, tablas de tags, listas de textos y de gráficos, ciclos, conexiones (no integradas),
    pantalla global y vista general a XML."""
    informe, errores = [], []
    grupos = (("pantallas", hmi.ScreenFolder, "Screens"), ("plantillas", hmi.ScreenTemplateFolder, "ScreenTemplates"),
              ("tags", hmi.TagFolder, "TagTables"))
    cuentas = {}
    for subcarpeta, raiz, coleccion in grupos:
        cuentas[subcarpeta] = 0
        for objeto, partes in _recorrer(raiz, coleccion):
            destino = carpeta.joinpath(subcarpeta, *[_seguro(p) for p in partes[:-1]], f"{_seguro(partes[-1])}.xml")
            if _exportar_objeto(sesion, objeto, destino, errores):
                cuentas[subcarpeta] += 1
    for subcarpeta, coleccion in (("listas_texto", hmi.TextLists), ("listas_graficos", hmi.GraphicLists),
                                  ("conexiones", hmi.Connections), ("ciclos", hmi.Cycles)):
        cuentas[subcarpeta] = sum(_exportar_objeto(sesion, o, carpeta / subcarpeta / f"{_seguro(str(o.Name))}.xml",
                                                   errores) for o in coleccion)
    for tipo, propiedad in _SIN_NOMBRE.items():
        objeto = getattr(hmi, propiedad, None)
        if objeto is not None:
            cuentas[tipo] = int(_exportar_objeto(sesion, objeto, carpeta / f"{tipo}.xml", errores))
    informe.append(f"  HMI {hmi.Name}: " + ", ".join(f"{k} {v}" for k, v in cuentas.items()))
    informe += [f"    no exportado: {e}" for e in errores]
    return informe


def leer(sesion: SesionTia, hmi, tipo: str, nombre: str) -> str:
    xml = xml_de(sesion, hmi, tipo, nombre).encode("utf-8")
    if tipo == "tags":
        return tabla_tags_como_texto(*leer_tabla_tags(xml))
    if tipo == "lista_textos":
        return lista_textos_como_texto(*leer_lista_textos(xml))
    if tipo == "lista_graficos":
        return lista_textos_como_texto(*leer_lista_graficos(xml), de="gráficos")
    if tipo not in ("pantalla", "plantilla"):
        return xml.decode("utf-8")
    return pantalla_como_texto(leer_pantalla(xml))


def especificacion_de(sesion: SesionTia, hmi, tipo: str, nombre: str) -> especificacion.Leida:
    """La pantalla o plantilla `nombre` como especificación JSON que el generador vuelve a escribir igual."""
    if tipo not in ("pantalla", "plantilla"):
        raise EntradaInvalida("Solo una pantalla o una plantilla se convierte en especificación (tipo='pantalla').")
    return especificacion.de_xml(xml_de(sesion, hmi, tipo, nombre))


def aprender_objetos(sesion: SesionTia, hmi, destino: Path, nombre: str | None = None) -> list[str]:
    """Saca un prototipo neutro de cada tipo de objeto que aún no lo tiene, mirando la pantalla `nombre` (o todas
    las pantallas y plantillas del panel). Los guarda en `destino`, fuera del repositorio del servidor."""
    if nombre:
        origenes = [xml_de(sesion, hmi, "pantalla", nombre)]
    else:
        origenes = []
        for raiz, coleccion in ((hmi.ScreenFolder, "Screens"), (hmi.ScreenTemplateFolder, "ScreenTemplates")):
            for objeto, partes in _recorrer(raiz, coleccion):
                temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"aprender_{_seguro('_'.join(partes))}.xml"
                if _exportar_objeto(sesion, objeto, temporal, []):
                    origenes.append(temporal.read_text(encoding="utf-8-sig"))
    hallados: dict = {}
    for xml in origenes:
        for tipo, prototipo in extraccion.de_pantalla(xml).items():
            hallados.setdefault(tipo, prototipo)
    return extraccion.guardar(hallados, destino, solo_nuevos=True)


def para_revisar(sesion: SesionTia, hmi, inicial: str | None = None) -> tuple[list, revision.Panel]:
    """Todo lo que la revisión de diseño necesita del panel: pantallas, plantillas, variables, listas e imágenes."""
    pantallas, variables = [], []
    for raiz, coleccion in ((hmi.ScreenFolder, "Screens"), (hmi.ScreenTemplateFolder, "ScreenTemplates")):
        for objeto, partes in _recorrer(raiz, coleccion):
            temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"revisar_{_seguro('_'.join(partes))}.xml"
            if _exportar_objeto(sesion, objeto, temporal, []):
                pantallas.append(leer_pantalla(temporal.read_bytes()))
    for tabla, partes in _recorrer(hmi.TagFolder, "TagTables"):
        temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"revisar_tags_{_seguro('_'.join(partes))}.xml"
        if _exportar_objeto(sesion, tabla, temporal, []):
            variables += leer_tabla_tags(temporal.read_bytes())[1]
    return pantallas, revision.Panel(
        variables=variables, listas_textos=tuple(str(t.Name) for t in hmi.TextLists),
        imagenes=tuple(str(g.Name) for g in sesion.proyecto.Graphics), inicial=inicial,
        listas_graficos=tuple(str(g.Name) for g in hmi.GraphicLists))


def tags_de_db(sesion: SesionTia, plc, nombre_db: str, conexion: str, filtro: list[str] | None = None,
               ciclo: str = "100 ms", prefijo: str | None = None) -> tuple[list[dict], list[str]]:
    """Variables HMI (para `generador.generar_tags`) de los datos elementales del bloque de datos `nombre_db`."""
    leido = leer_bloque(bloques.xml_de(sesion, bloques.buscar(plc, nombre_db)))
    if "DB" not in leido.tipo:
        raise EntradaInvalida(f"'{nombre_db}' es un {leido.tipo}: las variables HMI salen de un bloque de datos.")
    miembros = [m for seccion in desde_plc.SECCIONES for m in leido.interfaz.get(seccion, [])]
    udts: dict[str, list] = {}

    def cargar(lista) -> None:
        for miembro in lista:
            nombre = miembro.tipo.strip().strip('"')
            if miembro.tipo.strip().startswith('"') and not miembro.hijos and nombre not in udts:
                try:
                    interfaz = leer_bloque(tipos.xml_de(sesion, tipos.buscar(plc, nombre))).interfaz
                except ErrorTia:
                    continue
                udts[nombre] = [m for seccion in interfaz.values() for m in seccion]
                cargar(udts[nombre])
            cargar(miembro.hijos)

    cargar(miembros)
    return desde_plc.tags_de_db(nombre_db, miembros, conexion, udts, filtro, ciclo, prefijo)


def xml_de(sesion: SesionTia, hmi, tipo: str, nombre: str) -> str:
    """SimaticML del objeto, tal como lo exporta TIA. Leerlo cuenta como "visto" para poder escribir encima."""
    objeto = _buscar(hmi, tipo, nombre)
    temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"hmi_{_seguro(nombre)}.xml"
    errores: list[str] = []
    if not _exportar_objeto(sesion, objeto, temporal, errores):
        raise OperacionTiaFallida(f"No se pudo exportar {tipo} '{nombre}': {errores[0]}")
    if tipo not in _SIN_NOMBRE:
        vigilar.visto_hmi(sesion, hmi, tipo, objeto)
    return temporal.read_text(encoding="utf-8-sig")


def existente(hmi, tipo: str, nombre: str):
    """El objeto `nombre` del panel, o None si no existe todavía."""
    try:
        return _buscar(hmi, tipo, nombre)
    except NoEncontrado:
        return None


# --------------------------------------------------------------------------- importar
def importar(sesion: SesionTia, hmi, tipo: str, xml: str, sin_leer: bool = False) -> list[str]:
    """Importa (reemplazando si existe) una pantalla, plantilla, tabla de tags, lista, ciclo o conexión.

    Lo que ya estaba en el panel solo se reemplaza si se leyó antes en esta sesión, o con `sin_leer` (cuando el
    usuario pidió reemplazarlo sin más). Una pantalla con objetos que Openness no exporta (un visor), solo con
    `sin_leer`: la importación los borra."""
    if tipo not in TIPOS_IMPORTABLES:
        raise EntradaInvalida(f"tipo '{tipo}' no válido. Usa: {', '.join(TIPOS_IMPORTABLES)}.")
    if tipo not in _SIN_NOMBRE:
        for nombre in nombres_de_documento(xml):
            anterior = existente(hmi, tipo, nombre)
            if anterior is None:
                continue
            if not sin_leer:
                vigilar.exigir_hmi_leido(sesion, hmi, tipo, anterior)
            if tipo in ("pantalla", "plantilla"):
                _cuidar_lo_no_exportado(sesion, anterior, tipo, sin_leer)
    if tipo == "pantalla":
        _validar_numero_pantalla(sesion, hmi, xml)
    _guardar_antes(sesion)
    archivo = Path(tempfile.gettempdir()) / "tia_mcp" / f"importar_hmi_{tipo}.xml"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(xml, encoding="utf-8")
    origen, reemplazar = sesion.sis.FileInfo(str(archivo)), sesion.eng.ImportOptions.Override
    try:
        if tipo == "global":
            hmi.ImportScreenGlobalElements(origen, reemplazar)
            return ["pantalla global"]
        if tipo == "vista_general":
            hmi.ImportScreenOverview(origen, reemplazar)
            return ["vista general"]
        composicion = (hmi.ScreenFolder.Screens if tipo == "pantalla"
                       else hmi.ScreenTemplateFolder.ScreenTemplates if tipo == "plantilla"
                       else hmi.TagFolder.TagTables if tipo == "tags" else getattr(hmi, _COLECCIONES[tipo][0]))
        importados = list(composicion.Import(origen, reemplazar))
    except Exception as e:
        raise _error_importacion(sesion, tipo, e) from e
    for objeto in importados:
        vigilar.visto_hmi(sesion, hmi, tipo, objeto)
    return [str(o.Name) for o in importados]


def no_exportados(sesion: SesionTia, objeto) -> int:
    """Cuántos objetos de la pantalla o plantilla no salen en su exportación (visores). No la da por leída."""
    temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"hmi_previo_{_seguro(str(objeto.Name))}.xml"
    errores: list[str] = []
    if not _exportar_objeto(sesion, objeto, temporal, errores):
        raise OperacionTiaFallida(f"No se pudo exportar '{objeto.Name}' para ver qué tiene: {errores[0]}")
    return sin_exportar(temporal.read_bytes())


def _cuidar_lo_no_exportado(sesion: SesionTia, anterior, tipo: str, aceptado: bool) -> None:
    ocultos = no_exportados(sesion, anterior)
    if not ocultos:
        return
    if not aceptado:
        raise CambioAjeno(
            f"La {tipo} '{anterior.Name}' tiene {ocultos} objeto(s) que Openness V17 no exporta ni puede volver a "
            f"crear (visor de avisos, de curvas, de recetas o navegador): importar encima los borra. Cámbiala en "
            f"TIA, o crea la pantalla nueva con otro nombre. Solo si el usuario acepta perderlos: "
            f"sobrescribir=true.")
    anotar(ruta_proyecto(sesion.proyecto), f"{tipo.capitalize()} '{anterior.Name}' reemplazada a petición del "
           f"usuario: tenía {ocultos} objeto(s) que Openness no exporta (visores) y se perdieron")


def _guardar_antes(sesion: SesionTia) -> None:
    """Un rechazo de importación HMI puede cerrar TIA y llevarse lo que no esté guardado. En el TIA que inició el
    servidor se guarda antes; en el del usuario no se guarda nada por él."""
    proyecto = sesion.proyecto
    if sesion.pid_propio is not None and modificado(proyecto):
        proyecto.Save()
        anotar(ruta_proyecto(proyecto), "Proyecto guardado antes de una importación HMI")


def numeros_de_pantalla(sesion: SesionTia, hmi) -> dict[str, int]:
    """{nombre: número} de las pantallas. Openness no expone `Number` como atributo: se lee del export."""
    resultado = {}
    for pantalla, partes in _recorrer(hmi.ScreenFolder, "Screens"):
        temporal = Path(tempfile.gettempdir()) / "tia_mcp" / f"num_{_seguro('_'.join(partes))}.xml"
        if _exportar_objeto(sesion, pantalla, temporal, []):
            numero = re.search(r"<Number>(\d+)</Number>", temporal.read_text(encoding="utf-8-sig"))
            if numero:
                resultado[str(pantalla.Name)] = int(numero.group(1))
    return resultado


def _validar_numero_pantalla(sesion: SesionTia, hmi, xml: str) -> None:
    """TIA exige números de pantalla únicos y, si no, rechaza el import E INVALIDA el proyecto en la sesión:
    se comprueba antes de importar."""
    nombre = re.search(r"<Name>([^<]+)</Name>", xml)
    numero = re.search(r"<Number>(\d+)</Number>", xml)
    if not nombre or not numero:
        return
    existentes = numeros_de_pantalla(sesion, hmi)
    ocupado_por = [n for n, num in existentes.items() if num == int(numero.group(1)) and n != nombre.group(1)]
    if ocupado_por:
        libre = next(i for i in range(1, 1000) if i not in existentes.values())
        raise EntradaInvalida(
            f"El número de pantalla {numero.group(1)} ya lo usa '{ocupado_por[0]}'. Los números deben ser únicos "
            f"en el panel: usa por ejemplo {libre}. Pantallas actuales: "
            + ", ".join(f"{n}={v}" for n, v in sorted(existentes.items(), key=lambda x: x[1])))


def _error_importacion(sesion: SesionTia, tipo: str, error: Exception) -> ErrorTia:
    detalle = detalle_error(error)
    texto = str(error)
    proyecto_invalido = False
    try:
        _ = sesion.proyecto.Name
    except Exception:
        proyecto_invalido = True
        sesion.olvidar_proyecto(cerrado=False)
    # Si lo que pasó es que TIA se cerró, el aviso lo da quien lo inicia de nuevo (`proyecto.reanudar`).
    aviso = (" AVISO: tras el error TIA invalidó el proyecto en esta sesión; vuelve a abrirlo con "
             "tia_proyecto action='abrir'." if proyecto_invalido and sesion.conectado else "")
    conexion = re.search(r"Connection (\S+) of the (\S+) tag was not found", texto)
    if conexion:
        return OperacionTiaFallida(f"La conexión '{conexion.group(1)}' no existe en el panel (tag "
                                   f"{conexion.group(2)}). {INSTRUCCIONES_CONEXION}{aviso}")
    if "already exists" in texto:
        return OperacionTiaFallida(
            f"TIA rechazó la importación de {tipo}: ya existe un objeto con ese nombre. Los tags HMI deben tener "
            f"nombre ÚNICO en todas las tablas del panel (reemplazar solo funciona dentro de la misma tabla): usa "
            f"otro nombre o importa en la tabla donde ya está.{aviso}")
    return OperacionTiaFallida(f"TIA rechazó la importación de {tipo}: {_mensaje_tia(texto) or detalle}{aviso}")


def _mensaje_tia(texto: str) -> str:
    """Las líneas útiles del mensaje de TIA (la causa real suele venir en las líneas 2..n), sin la pila .NET."""
    lineas = [linea.strip() for linea in texto.splitlines()]
    utiles = [linea for linea in lineas if linea and not linea.startswith(("en ", "at ", "---"))
              and "Error when calling method" not in linea]
    return " | ".join(dict.fromkeys(utiles))[:1500]


# --------------------------------------------------------------------------- compilar
def compilar_panel(sesion: SesionTia, hmi) -> ResultadoCompilacion:
    resultado = compilar(sesion, hmi)
    if any("start screen" in m.texto.lower() for m in resultado.mensajes):
        resultado.mensajes.append(MensajeCompilacion(
            gravedad="Info", ubicacion=str(hmi.Name),
            texto="Falta la pantalla inicial: Openness no la expone; elígela en 'Configuración de runtime'."))
    return resultado


# --------------------------------------------------------------------------- internos
def _recorrer(carpeta, coleccion: str, ruta: tuple[str, ...] = ()):
    """(objeto, (carpeta, ..., nombre)): tupla porque un nombre puede contener '/' (p. ej. pantalla 'E/S')."""
    for objeto in getattr(carpeta, coleccion):
        yield objeto, (*ruta, str(objeto.Name))
    for sub in carpeta.Folders:
        yield from _recorrer(sub, coleccion, (*ruta, str(sub.Name)))


def _buscar(hmi, tipo: str, nombre: str):
    origen = {"pantalla": (hmi.ScreenFolder, "Screens"), "plantilla": (hmi.ScreenTemplateFolder, "ScreenTemplates"),
              "tags": (hmi.TagFolder, "TagTables")}
    if tipo in _SIN_NOMBRE:
        objeto = getattr(hmi, _SIN_NOMBRE[tipo], None)
        if objeto is None:
            raise NoEncontrado(f"en este panel {tipo.replace('_', ' ')}", "", None)
        return objeto
    if tipo in _COLECCIONES:
        coleccion, que = getattr(hmi, _COLECCIONES[tipo][0]), _COLECCIONES[tipo][1]
        objeto = coleccion.Find(nombre)
        if objeto is None:
            raise NoEncontrado(que, nombre, [str(o.Name) for o in coleccion])
        return objeto
    if tipo not in origen:
        raise EntradaInvalida(f"tipo '{tipo}' no válido para leer. Usa: {', '.join(TIPOS_LEGIBLES)}.")
    todos = list(_recorrer(*origen[tipo]))
    for objeto, partes in todos:
        if nombre in (str(objeto.Name), "/".join(partes)):
            return objeto
    raise NoEncontrado(f"{tipo} del panel", nombre,
                       difflib.get_close_matches(nombre, [str(o.Name) for o, _ in todos]))


def _exportar_objeto(sesion: SesionTia, objeto, destino: Path, errores: list[str]) -> bool:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.unlink(missing_ok=True)  # Export no sobrescribe
    try:
        objeto.Export(sesion.sis.FileInfo(str(destino)), sesion.eng.ExportOptions.WithDefaults)
        return True
    except Exception as e:
        errores.append(f"{destino.name}: {detalle_error(e)}")
        log.warning("No se exportó %s: %s", destino, e)
        return False


def _seguro(nombre: str) -> str:
    return _SEGURO.sub("_", nombre)

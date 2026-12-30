"""Lo del HMI que vive en el proyecto y no en un panel: arranque desde una librería, idiomas, textos del
proyecto, imágenes y la captura del simulador.

Lo que Openness V17 no deja crear (conexión HMI integrada, pantalla inicial, clases de aviso, usuarios, visores de
avisos, curvas y recetas) se resuelve con una **librería base**: el usuario prepara una vez un panel ya configurado
y lo guarda como copia maestra; aquí se instancia. Las librerías globales se abren siempre en solo lectura
(`librerias`). Las contraseñas de usuarios no pasan por el servidor: las pone el usuario en TIA.
"""
from __future__ import annotations

import shutil
import tempfile
import time
import uuid
from pathlib import Path

from ..errores import EntradaInvalida, NoEncontrado, OperacionTiaFallida
from ..simaticml.hmi import graficos
from . import hmi, librerias, ventana, vigilar
from .hardware import todos_los_dispositivos
from .proyecto import detalle_error
from .sesion import SesionTia

SIMULADOR = "HmiRTm"             # proceso del simulador de paneles de WinCC (lo arranca el usuario desde TIA)
PLANTILLA_GRAFICO = "_grafico.xml"
_DE_PANEL = {"Screen": ("pantalla", "ScreenFolder", "Screens"),
             "ScreenTemplate": ("plantilla", "ScreenTemplateFolder", "ScreenTemplates"),
             "TagTable": ("tags", "TagFolder", "TagTables")}


# --------------------------------------------------------------------------- librería base
def desde_libreria(sesion: SesionTia, nombre_libreria: str, nombre_elemento: str, panel: str | None = None) -> str:
    """Crea en el proyecto lo que lleva una copia maestra: un panel o un PLC ya configurados, un grupo de
    dispositivos (PLC + panel con su conexión HMI), o una pantalla, plantilla o tabla de variables HMI en `panel`."""
    elemento = librerias.buscar_elemento(librerias.buscar_libreria(sesion, nombre_libreria), nombre_elemento)
    if elemento.es_tipo:
        raise EntradaInvalida(f"'{elemento.ruta}' es un tipo de librería, no una copia maestra: los paneles Basic no "
                              f"usan tipos (faceplates). Guarda el panel o la pantalla como copia maestra.")
    descripciones = list(elemento.objeto.ContentDescriptions)
    if len(descripciones) != 1:
        raise EntradaInvalida(
            f"La copia maestra '{elemento.ruta}' agrupa {len(descripciones)} objetos ({elemento.detalle}). Openness "
            f"solo copia las de un objeto: para llevar PLC y panel juntos, mételos en un grupo de dispositivos y "
            f"guarda el grupo como una sola copia maestra.")
    contenido, clase = str(descripciones[0].ContentName), librerias.clase_de(descripciones[0].ContentType)
    proyecto = sesion.proyecto
    try:
        if clase == "Device":
            _exigir_sin_dispositivo(proyecto, contenido)
            creado = proyecto.Devices.CreateFrom(elemento.objeto)
            return (f"Dispositivo '{creado.Name}' creado desde la copia maestra '{elemento.ruta}'. Si es un panel: "
                    f"trae sus pantallas, variables, conexión HMI y pantalla inicial, pero no la subred; únelo al "
                    f"PLC con tia_hmi(conectar_plc) y compila con tia_hmi(compilar).")
        if clase == "DeviceUserGroup":
            if any(str(g.Name) == contenido for g in proyecto.DeviceGroups):
                raise EntradaInvalida(f"El proyecto ya tiene un grupo de dispositivos '{contenido}'.")
            creado = proyecto.DeviceGroups.CreateFrom(elemento.objeto)
            dentro = ", ".join(str(d.Name) for d in creado.Devices) or "sin dispositivos"
            return (f"Grupo '{creado.Name}' creado desde la copia maestra '{elemento.ruta}' con: {dentro}. La conexión "
                    f"HMI entre ellos viaja en la copia: compruébalo compilando el panel con tia_hmi(compilar).")
        if clase in _DE_PANEL:
            tipo, carpeta, coleccion = _DE_PANEL[clase]
            destino = hmi.panel(sesion, panel)
            if hmi.existente(destino, tipo, contenido) is not None:
                raise EntradaInvalida(f"El panel ya tiene {tipo} '{contenido}'. Si es lo mismo de la librería, no "
                                      f"hace falta copiarlo; si es otra cosa, renómbralo antes en TIA.")
            creado = getattr(getattr(destino, carpeta), coleccion).CreateFrom(elemento.objeto)
            vigilar.visto_hmi(sesion, destino, tipo, creado)
            return (f"{tipo.capitalize()} '{creado.Name}' copiada de la librería al panel {destino.Name}. Sus "
                    f"variables e imágenes llegan con ella si la librería las tenía. Compila con tia_hmi(compilar).")
    except EntradaInvalida:
        raise
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no pudo crear '{elemento.ruta}' desde la librería: {detalle_error(e)}") from e
    raise EntradaInvalida(
        f"'{elemento.ruta}' contiene un {clase}: aquí entran dispositivos, grupos de dispositivos, pantallas, "
        f"plantillas y tablas de variables HMI. Lo del programa del PLC se copia con tia_libreria(copiar).")


def _exigir_sin_dispositivo(proyecto, nombre: str) -> None:
    if any(str(d.Name) == nombre for d in todos_los_dispositivos(proyecto)):
        raise EntradaInvalida(f"El proyecto ya tiene un dispositivo '{nombre}': renómbralo antes, o no hace falta "
                              f"copiarlo.")


# --------------------------------------------------------------------------- idiomas y textos del proyecto
def idiomas(sesion: SesionTia) -> list[str]:
    ajustes = sesion.proyecto.LanguageSettings
    activos = [str(i.Culture.Name) for i in ajustes.ActiveLanguages]
    return [f"Idioma de edición: {ajustes.EditingLanguage.Culture.Name}",
            f"Idioma de referencia: {ajustes.ReferenceLanguage.Culture.Name}",
            f"Idiomas activos del proyecto ({len(activos)}): {', '.join(activos)}",
            "Los textos de las pantallas se generan en todos los activos. Qué idiomas lleva el panel al runtime se "
            "elige en TIA (panel › Configuración de runtime › Idioma y fuente)."]


def activar_idioma(sesion: SesionTia, cultura: str) -> str:
    """Añade un idioma (p. ej. 'en-US') a los idiomas activos del proyecto."""
    ajustes = sesion.proyecto.LanguageSettings
    if any(str(i.Culture.Name).lower() == cultura.lower() for i in ajustes.ActiveLanguages):
        return f"El idioma {cultura} ya estaba activo en el proyecto."
    idioma = next((i for i in ajustes.Languages if str(i.Culture.Name).lower() == cultura.lower()), None)
    if idioma is None:
        raise NoEncontrado("el idioma", cultura, ["es-MX", "es-ES", "en-US", "de-DE"])
    ajustes.ActiveLanguages.Add(idioma)
    return (f"Idioma {idioma.Culture.Name} activado en el proyecto. Los textos que ya existían quedan vacíos en ese "
            f"idioma: tradúcelos con action='exportar_textos' e 'importar_textos'.")


def exportar_textos(sesion: SesionTia, archivo: Path, origen: str, destino: str) -> str:
    """Excel con los textos del proyecto en `origen` y una columna para traducirlos a `destino`."""
    if archivo.suffix.lower() != ".xlsx":
        raise EntradaInvalida("El archivo de textos tiene que terminar en .xlsx.")
    if archivo.exists():
        raise EntradaInvalida(f"Ya existe '{archivo}' y TIA no lo sobrescribe: da otro nombre.")
    archivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        sesion.proyecto.ExportProjectTexts(sesion.sis.FileInfo(str(archivo)), _cultura(sesion, origen),
                                           _cultura(sesion, destino))
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no exportó los textos del proyecto: {detalle_error(e)}. Los dos idiomas "
                                  f"tienen que estar activos en el proyecto (action='idiomas').") from e
    return (f"Textos del proyecto exportados a {archivo} ({origen} → {destino}). Rellena la columna de {destino} y "
            f"devuélvelos con action='importar_textos'.")


def importar_textos(sesion: SesionTia, archivo: Path, actualizar_origen: bool = False) -> str:
    """Trae al proyecto las traducciones de un Excel exportado antes con `exportar_textos`."""
    if not archivo.is_file():
        raise EntradaInvalida(f"No existe el archivo '{archivo}'.")
    try:
        resultado = sesion.proyecto.ImportProjectTexts(sesion.sis.FileInfo(str(archivo)), actualizar_origen)
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no importó los textos: {detalle_error(e)}") from e
    informe = str(resultado.Path.FullName) if resultado.Path is not None else "sin informe"
    return f"Textos importados de {archivo}: {resultado.State}. Informe de TIA: {informe}"


def _cultura(sesion: SesionTia, nombre: str):
    try:
        return sesion.sis.CultureInfo.GetCultureInfo(nombre)
    except Exception as e:
        raise EntradaInvalida(f"'{nombre}' no es un idioma válido (ejemplos: es-MX, en-US).") from e


# --------------------------------------------------------------------------- imágenes del proyecto
def imagenes(sesion: SesionTia) -> list[str]:
    return [str(g.Name) for g in sesion.proyecto.Graphics]


def xml_de_imagen(sesion: SesionTia, nombre: str) -> str:
    """El XML con el que TIA exporta la imagen `nombre` (para ver su formato)."""
    carpeta = _carpeta_temporal("grafico")
    try:
        return _exportar_grafico(sesion, _grafico(sesion, nombre), carpeta).read_text(encoding="utf-8-sig")
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def importar_imagen(sesion: SesionTia, archivo: Path, nombre: str | None, conocimiento: Path) -> str:
    """Añade el archivo de imagen `archivo` a los gráficos del proyecto con el nombre `nombre`.

    El XML de importación se copia del que exporta TIA: la primera vez se aprende de una imagen cualquiera que ya
    esté en el proyecto y se guarda en `conocimiento` (fuera del repositorio) para los proyectos siguientes.
    """
    if not archivo.is_file():
        raise EntradaInvalida(f"No existe la imagen '{archivo}'.")
    nombre = nombre or archivo.stem
    plantilla = _plantilla_grafico(sesion, conocimiento)
    try:
        nuevo = graficos.generar(plantilla, nombre, archivo.suffix.lower())
    except graficos.FormatoDesconocido as e:
        raise EntradaInvalida(str(e)) from e
    carpeta = _carpeta_temporal("importar_grafico")
    try:
        for relativo in nuevo.archivos:
            copia = carpeta / relativo
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(archivo, copia)          # el archivo del usuario solo se lee
        xml = carpeta / f"{uuid.uuid4().hex[:8]}.xml"
        xml.write_text(nuevo.xml, encoding="utf-8")
        try:
            importados = sesion.proyecto.Graphics.Import(sesion.sis.FileInfo(str(xml)),
                                                         sesion.eng.ImportOptions.Override)
        except Exception as e:
            raise OperacionTiaFallida(f"TIA rechazó la imagen '{nombre}': {detalle_error(e)}") from e
        return (f"Imagen importada a los gráficos del proyecto: {', '.join(str(g.Name) for g in importados)}. Úsala "
                f"en una pantalla con \"imagen\": \"{nombre}\".")
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def _plantilla_grafico(sesion: SesionTia, conocimiento: Path) -> str:
    guardada = conocimiento / PLANTILLA_GRAFICO
    if guardada.is_file():
        return guardada.read_text(encoding="utf-8")
    existentes = list(sesion.proyecto.Graphics)
    if not existentes:
        raise EntradaInvalida(
            "Para importar una imagen hace falta ver primero cómo exporta TIA una: este proyecto todavía no tiene "
            "ninguna. Pon una imagen cualquiera en una pantalla en TIA (o usa un proyecto que ya tenga una) y repite; "
            "solo hace falta la primera vez.")
    carpeta = _carpeta_temporal("aprender_grafico")
    try:
        muestra = existentes[0]
        exportado = _exportar_grafico(sesion, muestra, carpeta).read_text(encoding="utf-8-sig")
        plantilla = graficos.aprender(exportado, str(muestra.Name))
    except graficos.FormatoDesconocido as e:
        raise OperacionTiaFallida(str(e)) from e
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    guardada.parent.mkdir(parents=True, exist_ok=True)
    guardada.write_text(plantilla, encoding="utf-8")
    return plantilla


def _grafico(sesion: SesionTia, nombre: str):
    grafico = sesion.proyecto.Graphics.Find(nombre)
    if grafico is None:
        raise NoEncontrado("la imagen del proyecto", nombre, imagenes(sesion)[:20])
    return grafico


def _exportar_grafico(sesion: SesionTia, grafico, carpeta: Path) -> Path:
    destino = carpeta / "grafico.xml"
    try:
        grafico.Export(sesion.sis.FileInfo(str(destino)), sesion.eng.ExportOptions.WithDefaults)
    except Exception as e:
        raise OperacionTiaFallida(f"TIA no exportó la imagen '{grafico.Name}': {detalle_error(e)}") from e
    return destino


def _carpeta_temporal(prefijo: str) -> Path:
    carpeta = Path(tempfile.gettempdir()) / "tia_mcp" / f"{prefijo}_{uuid.uuid4().hex[:8]}"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


# --------------------------------------------------------------------------- simulador del panel
def captura_simulador(sesion: SesionTia, carpeta: Path) -> str:
    """PNG de la ventana del simulador del panel. El simulador lo arranca el usuario en TIA (panel › Iniciar
    simulación); el servidor solo mira su ventana."""
    procesos = list(sesion.sis.Process.GetProcessesByName(SIMULADOR))
    if not procesos:
        raise EntradaInvalida(
            "El simulador del panel no está abierto. Pídele al usuario que lo arranque en TIA: selecciona el panel › "
            "menú 'Online' › 'Simulación' › 'Iniciar' (el panel tiene que compilar sin errores), y repite.")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"simulador_{time.strftime('%Y%m%d_%H%M%S')}.png"
    ventana.capturar(_ventana(int(procesos[0].Id)), destino)
    return (f"Captura del simulador: {destino}\nLéela como imagen: es la pantalla tal como la verá el operador. Para "
            f"ver otra pantalla, pídele al usuario que navegue en el simulador y repite.")


def _ventana(pid: int) -> int:
    identificador = ventana.ventana_principal(pid)
    if not identificador:
        raise EntradaInvalida("El simulador está arrancando o minimizado y aún no tiene ventana visible: repite en "
                              "unos segundos.")
    return identificador

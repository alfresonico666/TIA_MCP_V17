"""Operaciones de proyecto: abrir, crear, desarchivar, guardar, cerrar, archivar."""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..errores import EntradaInvalida, ErrorTia, OperacionTiaFallida
from ..vigilancia import NUEVO, CambioAjeno, anotar
from .sesion import ConexionPerdida, SesionTia, ruta_proyecto

_NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9_\-]+$")  # TIA falla con nombres no ASCII
_INTENTOS_ARCHIVAR = 3
_ESPERA_ENTRE_INTENTOS_S = 3
_ESPERA_A_QUE_TERMINE_MS = 15_000
EXTENSION_PROYECTO = ".ap17"
EXTENSION_ARCHIVO = ".zap17"


def abrir(sesion: SesionTia, ruta: str, solo_lectura: bool = False) -> str:
    archivo = sesion.guardia.exigir_permitida(ruta)
    if archivo.suffix.lower() != EXTENSION_PROYECTO:
        raise EntradaInvalida(f"Se esperaba un archivo {EXTENSION_PROYECTO}: {archivo}")
    if not archivo.exists():
        raise EntradaInvalida(f"No existe {archivo}")
    ya_abierto = _proyecto_abierto_en(sesion, archivo)
    if ya_abierto is not None:
        sesion.usar_proyecto(ya_abierto)
        return f"El proyecto ya estaba abierto en TIA: {archivo}"
    if not solo_lectura:
        _exigir_sin_proyecto_principal(sesion)
    modo = sesion.eng.ProjectOpenMode.Secondary if solo_lectura else sesion.eng.ProjectOpenMode.Primary
    proyecto = sesion.tia.Projects.Open(sesion.sis.FileInfo(str(archivo)), None, modo)
    sesion.usar_proyecto(proyecto, solo_lectura)
    return f"Proyecto abierto{' en SOLO LECTURA' if solo_lectura else ''}: {archivo}"


def crear(sesion: SesionTia, carpeta: str, nombre: str) -> str:
    _exigir_nombre_valido(nombre)
    destino = sesion.guardia.exigir_permitida(carpeta)
    if (destino / nombre).exists():
        raise EntradaInvalida(f"Ya existe {destino / nombre}. Ábrelo con action='abrir'.")
    _exigir_sin_proyecto_principal(sesion)
    destino.mkdir(parents=True, exist_ok=True)
    proyecto = sesion.tia.Projects.Create(sesion.sis.DirectoryInfo(str(destino)), nombre)
    sesion.usar_proyecto(proyecto)
    sesion.vigilancia.de(ruta_proyecto(proyecto)).origen = NUEVO
    return f"Proyecto creado: {ruta_proyecto(proyecto)}"


def desarchivar(sesion: SesionTia, archivo_zap: str, carpeta_destino: str) -> str:
    """El .zap17 puede estar en cualquier lado: desarchivar crea una COPIA en una ruta permitida."""
    zap = Path(archivo_zap)
    if zap.suffix.lower() != EXTENSION_ARCHIVO or not zap.exists():
        raise EntradaInvalida(f"No existe el archivo {EXTENSION_ARCHIVO}: {zap}")
    destino = sesion.guardia.exigir_permitida(Path(carpeta_destino) / zap.stem)
    if destino.exists() and any(destino.iterdir()):
        raise EntradaInvalida(f"La carpeta destino no está vacía: {destino}")
    _exigir_sin_proyecto_principal(sesion)
    proyecto = sesion.tia.Projects.Retrieve(sesion.sis.FileInfo(str(zap)),
                                            sesion.sis.DirectoryInfo(str(destino)))
    sesion.usar_proyecto(proyecto)
    sesion.vigilancia.de(ruta_proyecto(proyecto)).origen = f"el archivo del que se desarchivó en esta sesión: {zap}"
    return f"Desarchivado en {ruta_proyecto(proyecto)}"


def guardar(sesion: SesionTia) -> str:
    sesion.proyecto.Save()
    return f"Proyecto guardado: {ruta_proyecto(sesion.proyecto)}"


def reanudar(sesion: SesionTia) -> str | None:
    """Si TIA se cerró solo (un rechazo de importación HMI lo cierra), inicia otro igual y reabre el proyecto.

    Solo con un TIA que inició el servidor: el del usuario lo abre y lo cierra él. A veces TIA deja de responder
    y su proceso sigue abierto con el proyecto tomado: si no tenía ventana (nadie trabaja en él) se termina ese
    proceso; si la tenía, no se toca. Devuelve lo que pasó, para que el agente lo sepa, o None si la conexión
    sigue viva. Nunca lanza: se llama mientras se informa otro error.
    """
    perdida = sesion.perdida()
    if perdida is None:
        return None
    if not perdida.propia:
        return ("El TIA del usuario al que estaba conectado el servidor se cerró. Cuando vuelva a estar abierto: "
                "tia_sesion action='conectar'.")
    colgado = sesion.proceso_de_tia(perdida.pid) if perdida.pid is not None else None
    if colgado is not None and perdida.con_interfaz:
        return (f"El TIA con ventana que inició el servidor dejó de responder y su proceso sigue abierto (PID "
                f"{perdida.pid}): no se toca, por si tiene algo sin guardar. Pide al usuario que lo revise y lo "
                f"cierre; después, tia_sesion action='conectar' y tia_proyecto action='abrir'.")
    try:
        if colgado is not None:
            _terminar(colgado)
        sesion.conectar(perdida.con_interfaz, nueva_instancia=True)
    except Exception as e:
        return (f"TIA se cerró solo y el servidor no pudo iniciar otro ({detalle_error(e)}). Cuando se pueda: "
                f"tia_sesion action='conectar' y tia_proyecto action='abrir'.")
    if perdida.proyecto is None:
        return "TIA se cerró solo: el servidor ya inició otro igual. No había ningún proyecto abierto."
    try:
        abrir(sesion, str(perdida.proyecto), perdida.solo_lectura)
    except Exception as e:
        return (f"TIA se cerró solo: el servidor ya inició otro igual, pero no pudo reabrir {perdida.proyecto} "
                f"({detalle_error(e)}). Ábrelo con tia_proyecto action='abrir'.")
    anotar(perdida.proyecto, "=== TIA se cerró solo: el servidor inició otro y reabrió el proyecto como quedó en "
                             "su último guardado")
    return (f"TIA se cerró solo: el servidor ya inició otro igual y reabrió {perdida.proyecto} como quedó en su "
            f"último guardado. Lo que se hizo después de ese guardado se perdió: repítelo.")


def _terminar(proceso) -> None:
    """Termina un TIA sin ventana que dejó de responder. Si ya se estaba cerrando, Windows contesta "Acceso
    denegado" a Kill: no es un fallo, basta con esperar a que acabe y suelte el proyecto."""
    motivo: Exception | None = None
    try:
        proceso.Kill()
    except Exception as e:
        motivo = e
    if not proceso.WaitForExit(_ESPERA_A_QUE_TERMINE_MS):
        raise ErrorTia("el proceso anterior de TIA sigue abierto y no se dejó terminar") from motivo


def cerrar(sesion: SesionTia, guardar_cambios: bool = False) -> str:
    perdida = sesion.perdida()
    if perdida is not None:
        return _ya_cerrado(sesion, perdida, guardar_cambios)
    proyecto = sesion.proyecto
    ruta = ruta_proyecto(proyecto)
    if not guardar_cambios and sesion.pid_propio is None and modificado(proyecto):
        raise CambioAjeno(
            f"{ruta} está abierto en el TIA del usuario y tiene cambios sin guardar: cerrarlo así los descartaría. "
            f"Cierra con guardar_cambios=true si el usuario lo autoriza, o deja que lo cierre él en TIA.")
    if guardar_cambios:
        proyecto.Save()
    proyecto.Close()
    sesion.vigilancia.olvidar(ruta)
    sesion.olvidar_proyecto()
    return f"Proyecto cerrado {'(guardado)' if guardar_cambios else '(sin guardar)'}: {ruta}"


def _ya_cerrado(sesion: SesionTia, perdida: ConexionPerdida, guardar_cambios: bool) -> str:
    """TIA se cerró antes que el proyecto: no queda nada que cerrar, y lo que no estaba guardado ya no se guarda."""
    cual = f" {perdida.proyecto}" if perdida.proyecto else ""
    if perdida.proyecto is not None:
        sesion.vigilancia.olvidar(perdida.proyecto)
    if guardar_cambios:
        raise ErrorTia(f"No se pudo guardar{cual}: TIA ya se había cerrado. El proyecto queda como en su último "
                       f"guardado y lo hecho después se perdió.")
    return f"TIA ya se había cerrado, y con él el proyecto{cual}: no quedaba nada que cerrar."


def archivar(sesion: SesionTia, carpeta: str, nombre: str) -> str:
    _exigir_nombre_valido(nombre)
    destino = Path(carpeta).expanduser().absolute()
    destino.mkdir(parents=True, exist_ok=True)
    archivo = destino / f"{nombre}{EXTENSION_ARCHIVO}"
    if archivo.exists():
        raise EntradaInvalida(f"Ya existe {archivo}; usa otro nombre de versión.")
    for intento in range(1, _INTENTOS_ARCHIVAR + 1):
        try:
            sesion.proyecto.Archive(sesion.sis.DirectoryInfo(str(destino)), archivo.name,
                                    sesion.eng.ProjectArchivationMode.Compressed)
            return f"Proyecto archivado: {archivo}"
        except Exception as e:
            # TIA a veces sigue escribiendo tras guardar/compilar: se espera y se reintenta.
            if intento == _INTENTOS_ARCHIVAR:
                raise OperacionTiaFallida(f"TIA no pudo archivar: {detalle_error(e)}") from e
            time.sleep(_ESPERA_ENTRE_INTENTOS_S)
    return ""  # inalcanzable


def modificado(proyecto) -> bool:
    """¿Tiene el proyecto cambios sin guardar? (False si TIA no lo dice.)"""
    return _atributo(proyecto, "IsModified") == "True"


def exigir_sin_cambios_pendientes(sesion: SesionTia) -> None:
    """Antes de desconectar un TIA que inició el servidor (se cierra con él): que no se pierda nada sin guardar."""
    if sesion.pid_propio is None or not sesion.conectado:
        return
    pendientes = [str(ruta_proyecto(p)) for p in sesion.tia.Projects if modificado(p)]
    if pendientes:
        raise ErrorTia(
            f"Hay cambios sin guardar en {', '.join(pendientes)} y desconectar cierra TIA: se perderían. Guarda "
            f"(tia_proyecto action='guardar') o cierra el proyecto sin guardar (tia_proyecto action='cerrar') y "
            f"vuelve a desconectar.")


def detalle_error(error: Exception) -> str:
    """Mensaje de una excepción .NET con su causa: TIA la da en las líneas siguientes a la primera y en las
    excepciones internas. La pila de llamadas de .NET no se incluye."""
    partes = [linea.strip() for linea in str(error).splitlines()
              if linea.strip() and not linea.lstrip().startswith(("en ", "at ", "---"))] or [type(error).__name__]
    actual = error
    while getattr(actual, "InnerException", None) is not None:
        actual = actual.InnerException
        partes += [linea.strip() for linea in str(actual.Message).splitlines() if linea.strip()]
    return " | ".join(dict.fromkeys(partes))[:1500]


def informacion(sesion: SesionTia) -> dict:
    proyecto = sesion.proyecto
    return {
        "nombre": str(proyecto.Name),
        "ruta": str(ruta_proyecto(proyecto)),
        "idioma_edicion": cultura_edicion(proyecto),
        "modificado": _atributo(proyecto, "IsModified"),
        "autor": _atributo(proyecto, "Author"),
    }


def cultura_edicion(proyecto) -> str:
    try:
        return str(proyecto.LanguageSettings.EditingLanguage.Culture.Name)
    except Exception:
        return "es-ES"


def _proyecto_abierto_en(sesion: SesionTia, archivo: Path):
    return next((p for p in sesion.tia.Projects
                 if ruta_proyecto(p).resolve() == archivo.resolve()), None)


def _exigir_sin_proyecto_principal(sesion: SesionTia) -> None:
    abiertos = [ruta_proyecto(p) for p in sesion.tia.Projects]
    if abiertos:
        raise ErrorTia(
            f"TIA ya tiene un proyecto abierto ({abiertos[0]}). Ciérralo antes con "
            f"`tia_proyecto` action='cerrar' (o ábrelo en solo lectura)."
        )


def _exigir_nombre_valido(nombre: str) -> None:
    if not _NOMBRE_VALIDO.match(nombre):
        raise EntradaInvalida(f"Nombre no válido '{nombre}': usa solo letras sin acentos, números, '_' o '-'.")


def _atributo(objeto, nombre: str):
    try:
        return str(objeto.GetAttribute(nombre))
    except Exception:
        return None

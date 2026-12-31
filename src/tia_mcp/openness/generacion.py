"""Genera en el proyecto abierto lo que dice una especificación (`tia_mcp.especificacion`), etapa por etapa.

Cada paso llama al mismo servicio que su herramienta (hardware, variables, bloques, HMI), así que pasa por la misma
red de seguridad. Lo que ya está hecho se salta o se actualiza: una etapa se puede repetir tras corregir un fallo.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..errores import EntradaInvalida, ErrorTia, NoEncontrado, OperacionTiaFallida
from ..especificacion.modelo import Bloque, Catalogo, Equipo, Especificacion, Modulo, Observacion, TablaHmi
from ..especificacion.plan import ETAPAS, planear
from ..simaticml.estilos import maquina_estados
from ..simaticml.hmi import generador as generador_hmi
from . import bloques, conocimiento, hardware, hmi, observacion, red, tags, tipos, vigilar
from .compilacion import ResultadoCompilacion, compilar
from .programacion import Programador
from .proyecto import detalle_error
from .sesion import SesionTia

_SANGRIA = "\n     "


@dataclass
class _Generacion:
    sesion: SesionTia
    programador: Programador
    e: Especificacion
    catalogo_hmi: Catalogo | None
    sobrescribir: bool

    @property
    def sw(self):
        return hardware.plc(self.sesion, self.e.plc.nombre)

    @property
    def panel(self):
        return hmi.panel(self.sesion, self.e.hmi.panel or None)


def generar(sesion: SesionTia, programador: Programador, e: Especificacion, etapa: str,
            catalogo_hmi: Catalogo | None = None, sobrescribir: bool = False,
            conexion_confirmada: bool = False) -> str:
    """Ejecuta los pasos de `etapa` en orden y compila al terminar. Si un paso falla, la etapa se detiene ahí y el
    error lleva el informe de lo que quedó hecho."""
    if etapa not in ETAPAS:
        raise EntradaInvalida(f"etapa '{etapa}' no válida. Van en este orden: {', '.join(ETAPAS)}.")
    pasos = [p for p in planear(e) if p.etapa == etapa]
    if not pasos:
        return f"Etapa {etapa}: la especificación no pide nada."
    if etapa == "hmi" and e.hmi.tablas and not conexion_confirmada:
        raise EntradaInvalida(
            f"Las variables HMI van por la conexión '{e.hmi.conexion}'. Si la conexión no existe, TIA se CIERRA al "
            f"importarlas (comprobado en V17). Comprueba que está en tia_hmi(paneles) o pregunta al usuario si ya la "
            f"creó (Dispositivos y redes → Conexión HMI) y repite con conexion_confirmada=true.")
    g = _Generacion(sesion, programador, e, catalogo_hmi, sobrescribir)
    lineas = [f"Etapa {etapa}: {len(pasos)} pasos."]
    programador.sobrescribir_sin_leer = sobrescribir
    try:
        for numero, paso in enumerate(pasos, start=1):
            try:
                detalle = _HACER[paso.accion](g, paso.datos)
            except Exception as error:      # también las de .NET: el informe dice en qué paso y qué quedó hecho
                causa = str(error) if isinstance(error, ErrorTia) else detalle_error(error)
                raise OperacionTiaFallida("\n".join([
                    *lineas, f"✖ {numero}. {paso.texto}{_sangrado(causa)}",
                    f"ETAPA DETENIDA en el paso {numero} de {len(pasos)}. Lo anterior queda hecho: corrige y repite "
                    f"la etapa."])) from error
            lineas.append(f"✔ {numero}. {paso.texto}{_sangrado(detalle)}")
        with vigilar.cambio_propio(sesion):
            resultado = _CERRAR[etapa](g)
    finally:
        programador.sobrescribir_sin_leer = False      # el permiso vale para esta etapa
    lineas.append(resultado.resumen())
    lineas.append(f"ETAPA TERMINADA: {etapa}." if resultado.correcto else
                  f"ETAPA CON ERRORES DE COMPILACIÓN: {etapa}. Todo quedó creado; corrige lo que dice la "
                  f"compilación y repite la etapa antes de pasar a la siguiente.")
    return "\n".join(lineas)


def comprobar(sesion: SesionTia, e: Especificacion) -> str:
    """Informe con evidencia: qué de la especificación está en el proyecto y si el software compila. No cambia nada."""
    sw = hardware.plc(sesion, e.plc.nombre)
    variables = {t.nombre for t in tags.todos(sesion, sw)}
    constantes = {c.nombre for c in tags.constantes_usuario(sesion, sw)}
    del_programa = {b.nombre for b in bloques.listar(sw)} | {nombre for nombre, *_ in tipos.listar(sw)}
    lineas = [f"Informe del PLC '{e.plc.nombre}' frente a la especificación",
              _cuenta("Señales", [s.nombre for s in e.senales], variables),
              _cuenta("Constantes", [c.nombre for c in e.constantes], constantes),
              _cuenta("Bloques y tipos", [n for b in e.bloques for n in b.nombres], del_programa)]
    if e.hmi.pantallas or e.hmi.tablas:
        contenido = hmi.contenido(hmi.panel(sesion, e.hmi.panel or None))
        lineas += [_cuenta("Pantallas", [str(p["nombre"]) for p in e.hmi.pantallas],
                           {ruta.rsplit("/", 1)[-1] for ruta in contenido.pantallas}),
                   _cuenta("Tablas de variables HMI", [t.tabla for t in e.hmi.tablas],
                           {ruta.rsplit("/", 1)[-1] for ruta in contenido.tablas_tags})]
    with vigilar.cambio_propio(sesion):
        lineas.append(compilar(sesion, sw).resumen())
    return "\n".join(lineas)


def _cuenta(que: str, pedidos: list[str], presentes: set[str]) -> str:
    faltan = [n for n in pedidos if n not in presentes]
    return f"{que}: {len(pedidos) - len(faltan)} de {len(pedidos)}" + (f" (faltan: {', '.join(faltan)})" if faltan
                                                                        else "")


def _sangrado(texto: str) -> str:
    return _SANGRIA + texto.strip().replace("\n", _SANGRIA) if texto.strip() else ""


# --------------------------------------------------------------------------- hardware
def _plc(g: _Generacion, plc: Equipo) -> str:
    if any(str(software.Name) == plc.nombre for _, software in hardware.plcs(g.sesion)):
        return "Ya estaba en el proyecto."
    return hardware.agregar_plc(g.sesion, plc.nombre, plc.referencia)


def _modulo(g: _Generacion, modulo: Modulo) -> str:
    dispositivo = hardware.dispositivo_del_plc(g.sesion, g.e.plc.nombre)
    try:
        hardware.buscar_item(dispositivo, modulo.nombre)
    except NoEncontrado:
        return red.insertar_modulo(g.sesion, str(dispositivo.Name), modulo.identificador, modulo.nombre,
                                   modulo.posicion)
    return "Ya estaba en el equipo."


def _interfaz(g: _Generacion, equipo: Equipo) -> str:
    lineas = []
    if red._primer_nodo(g.sesion, equipo.nombre).ConnectedSubnet is None:       # la subred que ya tenga, no se toca
        lineas.append(red.conectar_subred(g.sesion, equipo.nombre))
    lineas += red.configurar_interfaz(g.sesion, equipo.nombre, equipo.ip or None, equipo.mascara or None,
                                      equipo.nombre_profinet or None)
    return "\n".join(lineas)


def _panel(g: _Generacion, panel: Equipo) -> str:
    try:
        hardware.buscar_dispositivo(g.sesion, panel.nombre)
    except NoEncontrado:
        return "\n".join([hmi.agregar_panel(g.sesion, panel.nombre, panel.referencia),
                          hmi.conectar_a_plc(g.sesion, panel.nombre, g.e.plc.nombre)])
    return "Ya estaba en el proyecto."


# --------------------------------------------------------------------------- variables
def _tags(g: _Generacion, datos: tuple[str, list[Any]]) -> str:
    tabla, senales = datos
    informe = tags.crear_o_actualizar(g.sesion, g.sw, tabla, [
        {"nombre": s.nombre, "tipo": s.tipo, "direccion": s.direccion, "comentario": s.comentario} for s in senales])
    nuevas = sum(linea.startswith("+") for linea in informe)
    return f"{nuevas} nuevas y {len(informe) - nuevas} actualizadas."


def _constantes(g: _Generacion, datos: tuple[str, list[Any]]) -> str:
    tabla, constantes = datos
    informe = tags.crear_o_actualizar_constantes(g.sesion, g.sw, tabla, [
        {"nombre": c.nombre, "tipo": c.tipo, "valor": c.valor, "comentario": c.comentario} for c in constantes])
    return "\n".join(informe)


def _observacion(g: _Generacion, tabla: Observacion) -> str:
    return observacion.crear(g.sesion, g.sw, tabla.tabla, [{"nombre": nombre} for nombre in tabla.senales])


# --------------------------------------------------------------------------- programa
def _bloque(g: _Generacion, b: Bloque) -> str:
    """Importa sin compilar: la compilación es una, al terminar la etapa, con todo el programa. Si un bloque KOP
    llama a otro recién importado, el generador lo compila al leer su interfaz (`bloques.asegurar_consistente`)."""
    return _IMPORTAR[b.clase](g, b).replace("Sin compilar (compilar_despues=false).", "").strip()


def _scl(g: _Generacion, b: Bloque) -> str:
    return g.programador.importar_scl(g.sw, b.datos, b.carpeta, False, False)


def _grafico(g: _Generacion, b: Bloque) -> str:
    crear = g.programador.crear_kop if b.clase == "kop" else g.programador.crear_fup
    return crear(g.sw, b.datos, b.carpeta, False, False)


def _maquina(g: _Generacion, b: Bloque) -> str:
    maquina = maquina_estados.leer_maquina(b.datos)
    if maquina.lenguaje == "scl":
        return g.programador.importar_scl(g.sw, maquina_estados.a_scl(maquina), b.carpeta, False, False)
    crear = g.programador.crear_kop if maquina.lenguaje == "kop" else g.programador.crear_fup
    return crear(g.sw, maquina_estados.a_kop(maquina), b.carpeta, False, False)


def _instancia(g: _Generacion, b: Bloque) -> str:
    if bloques.buscar_o_nada(g.sw, b.nombres[0]) is not None:
        return "Ya estaba en el PLC."
    fb = str(b.datos["fb"])
    vigilar.compilar_si_hace_falta(g.sesion, bloques.buscar(g.sw, fb))     # la instancia se crea de un FB compilado
    return bloques.crear_db_instancia(g.sw, b.nombres[0], fb, b.datos.get("numero"))


def _reutilizar(g: _Generacion, b: Bloque) -> str:
    reemplazos = dict(b.datos.get("reemplazos") or {})
    if b.datos.get("nuevo_nombre"):
        reemplazos[str(b.datos["bloque"])] = str(b.datos["nuevo_nombre"])
    return conocimiento.traer(g.sesion, g.programador, g.sw, str(b.datos["origen"]), str(b.datos["bloque"]),
                              reemplazos, b.carpeta, aplicar=True)


_IMPORTAR: dict[str, Callable[[_Generacion, Bloque], str]] = {
    "scl": _scl, "kop": _grafico, "fup": _grafico, "maquina_estados": _maquina, "db_instancia": _instancia,
    "reutilizar": _reutilizar}


# --------------------------------------------------------------------------- HMI
def _tabla_hmi(g: _Generacion, tabla: TablaHmi) -> str:
    lista, omitidos = hmi.tags_de_db(g.sesion, g.sw, tabla.db, g.e.hmi.conexion, None, prefijo=tabla.prefijo)
    generado = generador_hmi.generar_tags(tabla.tabla, lista, hmi.culturas_proyecto(g.sesion))
    creadas = hmi.importar(g.sesion, g.panel, "tags", generado.xml, g.sobrescribir)
    return (f"{', '.join(creadas)}: {len(lista)} variables."
            + (f" Sin variable HMI: {', '.join(omitidos)}." if omitidos else ""))


def _pantalla(g: _Generacion, especificacion: dict[str, Any]) -> str:
    generado = generador_hmi.generar_pantalla(especificacion, hmi.culturas_proyecto(g.sesion), g.catalogo_hmi)
    hmi.importar(g.sesion, g.panel, "pantalla", generado.xml, g.sobrescribir)
    return generado.nota().strip()


_HACER: dict[str, Callable[[_Generacion, Any], str]] = {
    "plc": _plc, "modulo": _modulo, "interfaz": _interfaz, "panel": _panel, "tags": _tags,
    "constantes": _constantes, "observacion": _observacion, "bloque": _bloque, "tabla_hmi": _tabla_hmi,
    "pantalla": _pantalla}


def _compilar_hardware(g: _Generacion) -> ResultadoCompilacion:
    return compilar(g.sesion, hardware.dispositivo_del_plc(g.sesion, g.e.plc.nombre))


def _compilar_software(g: _Generacion) -> ResultadoCompilacion:
    return compilar(g.sesion, g.sw)


def _compilar_panel(g: _Generacion) -> ResultadoCompilacion:
    return hmi.compilar_panel(g.sesion, g.panel)


_CERRAR: dict[str, Callable[[_Generacion], ResultadoCompilacion]] = {
    "hardware": _compilar_hardware, "variables": _compilar_software, "programa": _compilar_software,
    "hmi": _compilar_panel}

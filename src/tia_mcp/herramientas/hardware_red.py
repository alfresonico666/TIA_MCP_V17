"""Herramientas `tia_hardware` (equipos, catálogo, GSDML, atributos) y `tia_red` (PROFINET: IP, nombres, E/S)."""
from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..catalogo import gsdml
from ..errores import EntradaInvalida, NoEncontrado
from ..openness import atributos, hardware, proteccion, red, tags
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido

_ACCIONES_HARDWARE = ["dispositivos", "versiones", "agregar_plc", "gsdml", "posiciones", "atributos",
                      "cambiar_atributo", "proteccion", "identificadores", "borrar_dispositivo"]
_ACCIONES_RED = ["interfaces", "configurar", "subred", "asignar_plc", "agregar_dispositivo", "insertar_modulo",
                 "quitar_modulo", "direcciones_io", "cambiar_direccion_io"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_hardware(action: Literal["dispositivos", "versiones", "agregar_plc", "gsdml", "posiciones",
                                           "atributos", "cambiar_atributo", "proteccion", "identificadores",
                                           "borrar_dispositivo"],
                           nombre: str | None = None, referencia: str | None = None, modulo: str | None = None,
                           atributo: str | None = None, valor: str | None = None, filtro: str | None = None,
                           limite: int = 60) -> str:
        """Equipos del proyecto y su catálogo (configuración OFFLINE; no toca equipos reales).

        - dispositivos: cada equipo con sus módulos (referencia y versión, posición, IP) y su PLC.
        - versiones: `referencia` completa y sin versión ('6ES7 214-1BG40-0XB0') → versiones del catálogo de TIA.
        - agregar_plc: `nombre` + `referencia` con firmware ('6ES7 214-1BG40-0XB0/V4.5').
        - gsdml: equipos de otros fabricantes instalados en TIA. Sin `filtro`, la lista; con un `filtro` que deje
          uno solo (archivo, fabricante, modelo o referencia), sus cabeceras y módulos con el identificador listo
          para tia_red(agregar_dispositivo / insertar_modulo). `modulo` filtra los módulos por texto.
        - posiciones: `nombre` → posiciones libres del equipo; con `referencia` (un módulo), dónde lo acepta TIA.
        - atributos: `nombre` [+ `modulo`] → propiedades y su valor. Las marcadas con * se pueden cambiar aquí.
        - cambiar_atributo: `nombre` [+ `modulo`] + `atributo` ('Name', 'nodo.UseRouter', 'conector_io.PnUpdateTime')
          + `valor` → valor anterior -> nuevo. Tiempos PROFINET en nanosegundos (2 ms = 2000000).
        - proteccion: protección del CPU `nombre` (opcional si hay un PLC). valor='sin_proteccion' deja el CPU sin
          contraseñas: SOLO si el usuario lo decidió. Las contraseñas las pone él en TIA.
        - identificadores: constantes de sistema del PLC `nombre`: el identificador de hardware de cada módulo
          (parámetro ID/LADDR de RDREC, WRREC, contadores rápidos, DPRD_DAT...). `filtro` por texto.
        - borrar_dispositivo: quita el equipo `nombre` (nunca un PLC ni un panel).
        """
        def ejecutar():
            s = ctx.sesion
            if action == "gsdml":
                return _gsdml(filtro, modulo, limite)
            if action == "dispositivos":
                return _dispositivos(hardware.dispositivos(s))
            if action == "versiones":
                return formato.lineas(f"Versiones de {referencia} en el catálogo",
                                      hardware.versiones(s, requerido(referencia, "referencia", action)), limite=0)
            if action == "posiciones":
                libres = hardware.lugares(s, requerido(nombre, "nombre", action), referencia)
                titulo = (f"Posiciones de {nombre} donde TIA acepta {referencia}" if referencia
                          else f"Posiciones libres de {nombre}")
                return formato.lineas(titulo, [f"{c}: {formato.rangos(ps)}" for c, ps in libres.items()], limite=0)
            if action == "atributos":
                lista = atributos.leer(s, requerido(nombre, "nombre", action), modulo)
                return formato.lineas(
                    f"Atributos de {modulo or nombre} (* = se puede cambiar con cambiar_atributo)",
                    [f"{a.clave} = {a.valor}{' *' if a.comprobado and a.lo_permite_tia else ''}" for a in lista],
                    limite=0)
            if action == "identificadores":
                constantes = tags.constantes_sistema(hardware.plc(s, nombre))
                return formato.lineas("Constantes de sistema (nombre  [tipo, valor])", formato.filtrar(
                    [formato.fila(f'"{n}"', tipo=t, valor=v) for n, t, v in constantes], filtro), limite=limite)
            if action == "proteccion" and valor is None:
                return proteccion.estado(s, nombre)
            ctx.exigir_escritura()
            if action == "proteccion":
                if valor != "sin_proteccion":
                    raise EntradaInvalida("`valor` solo admite 'sin_proteccion'. Una contraseña la pone el usuario "
                                          "en TIA: Propiedades del CPU › Protección y seguridad.")
                return proteccion.sin_proteccion(s, nombre)
            if action == "agregar_plc":
                return hardware.agregar_plc(s, requerido(nombre, "nombre", action),
                                            requerido(referencia, "referencia", action))
            if action == "cambiar_atributo":
                return atributos.cambiar(s, requerido(nombre, "nombre", action), modulo,
                                         requerido(atributo, "atributo", action), requerido(valor, "valor", action))
            if action == "borrar_dispositivo":
                return hardware.borrar_dispositivo(s, requerido(nombre, "nombre", action))
            raise accion_desconocida(action, _ACCIONES_HARDWARE)
        return await ctx.ejecutar(ejecutar, "tia_hardware", action)

    @servidor.tool(annotations=ESCRITURA)
    async def tia_red(action: Literal["interfaces", "configurar", "subred", "asignar_plc", "agregar_dispositivo",
                                      "insertar_modulo", "quitar_modulo", "direcciones_io", "cambiar_direccion_io"],
                      dispositivo: str | None = None, ip: str | None = None, mascara: str | None = None,
                      nombre_profinet: str | None = None, router: str | None = None,
                      subred: str = red.SUBRED_POR_DEFECTO, plc_destino: str | None = None,
                      identificador: str | None = None, modulo: str | None = None, posicion: int | None = None,
                      contenedor: str | None = None, tipo_io: Literal["Input", "Output"] | None = None,
                      inicio: int | None = None) -> str:
        """Red PROFINET/Ethernet del proyecto (configuración OFFLINE; no toca equipos reales).

        - interfaces: IP, máscara, nombre PROFINET, subred, sistema IO y rol de cada equipo.
        - configurar: `dispositivo` + `ip` / `mascara` / `nombre_profinet` (minúsculas, p. ej. 'servo-eje-x') /
          `router` (dirección de la pasarela; 'no' la quita). En un dispositivo IO la máscara y el router los
          fija su PLC.
        - subred: conecta `dispositivo` a `subred` (la crea si no existe; por defecto PN/IE_1).
        - asignar_plc: conecta `dispositivo` (drive, lector DMC, ET 200...) al sistema IO de `plc_destino`.
        - agregar_dispositivo: `dispositivo` (nombre) + `identificador`: referencia de catálogo con versión
          ('6ES7 155-6AU01-0BN0/V4.1') o cabecera de un GSDML instalado ('GSD:<ARCHIVO.XML>/DAP/<id>', tal como
          lo da tia_hardware(gsdml)).
        - insertar_modulo: `dispositivo` + `identificador` + `modulo` (nombre) + `posicion` [+ `contenedor`]:
          módulo de señales (bastidor), Signal Board (`contenedor` = nombre de la CPU), módulo o telegrama de un
          equipo GSDML. Posiciones válidas: tia_hardware(posiciones).
        - quitar_modulo: `dispositivo` + `modulo` (p. ej. para cambiar el telegrama que viene puesto).
        - direcciones_io: rangos %I/%Q de cada módulo de `dispositivo`.
        - cambiar_direccion_io: `dispositivo` + `modulo` + `tipo_io` + `inicio` (byte).
        """
        def ejecutar():
            s = ctx.sesion
            if action == "interfaces":
                return formato.lineas("Interfaces de red", [
                    formato.fila(f"{i.dispositivo}/{i.interfaz}", ip=i.ip, mascara=i.mascara,
                                 profinet=i.nombre_profinet, subred=i.subred, sistema_io=i.sistema_io, rol=i.rol)
                    for i in red.interfaces(s)])
            if action == "direcciones_io":
                return formato.lineas(f"Direcciones E/S de {dispositivo}",
                                      [str(d) for d in red.direcciones_io(s, requerido(dispositivo, "dispositivo",
                                                                                         action))])
            ctx.exigir_escritura()
            disp = requerido(dispositivo, "dispositivo", action)
            if action == "configurar":
                return red.configurar_interfaz(s, disp, ip, mascara, nombre_profinet, router)
            if action == "subred":
                return red.conectar_subred(s, disp, subred)
            if action == "asignar_plc":
                return red.asignar_a_plc(s, disp, requerido(plc_destino, "plc_destino", action))
            if action == "agregar_dispositivo":
                return red.agregar_dispositivo(s, disp, requerido(identificador, "identificador", action))
            if action == "insertar_modulo":
                return red.insertar_modulo(s, disp, requerido(identificador, "identificador", action),
                                           requerido(modulo, "modulo", action),
                                           requerido(posicion, "posicion", action), contenedor)
            if action == "quitar_modulo":
                return red.quitar_modulo(s, disp, requerido(modulo, "modulo", action))
            if action == "cambiar_direccion_io":
                return red.cambiar_direccion_io(s, disp, requerido(modulo, "modulo", action),
                                                requerido(tipo_io, "tipo_io", action),
                                                requerido(inicio, "inicio", action))
            raise accion_desconocida(action, _ACCIONES_RED)
        return await ctx.ejecutar(ejecutar, "tia_red", action)


def _dispositivos(lista: list[hardware.Dispositivo]) -> str:
    lineas = []
    for d in lista:
        lineas.append(formato.fila(d.nombre, tipo=d.tipo, plc=d.plc, gsdml=d.gsdml))
        lineas += [f"    {formato.fila(m.nombre, ref=m.referencia, en=m.contenedor, pos=m.posicion, ip=m.ip)}"
                   for m in d.modulos]
    return formato.lineas("Dispositivos y módulos", lineas, limite=0)


def _gsdml(filtro: str | None, filtro_modulo: str | None, limite: int) -> str:
    """No necesita TIA abierto: lee los archivos que TIA dejó instalados en esta PC."""
    encontrados = gsdml.buscar(filtro or "")
    if not encontrados:
        raise NoEncontrado(
            "un GSDML instalado que contenga", filtro or "",
            ["Openness V17 no instala GSDML: el usuario lo instala una vez en TIA (Opciones › Administrar archivos "
             "de descripción de dispositivos) con el archivo del fabricante para el firmware del equipo"])
    if len(encontrados) == 1 and filtro:
        return "\n".join(gsdml.detalle(encontrados[0], filtro_modulo, limite))
    return formato.lineas("GSDML instalados (afina `filtro` hasta dejar uno para ver sus módulos)",
                          [gsdml.resumen(g) for g in encontrados], limite=0)

"""PROFINET DCP: ver qué equipos hay en la red, hacer parpadear uno y darle su nombre de dispositivo o su IP.

No usa TIA ni Openness: habla con los equipos por una tarjeta de red de la PC (librería libre `pnio-dcp`, sobre
Npcap). Es lo que hace TIA en "Dispositivos accesibles", "Asignar nombre de dispositivo" y "Asignar dirección IP".

Reglas de este módulo (no negociables):
- Solo existen cuatro operaciones: buscar, parpadear, asignar el nombre y asignar la dirección IP. No se
  restablece de fábrica y no se escribe nada más en ningún equipo.
- A un CPU nunca se le cambia ni el nombre ni la IP: los recibe del proyecto cuando el usuario carga.
- El nombre solo se escribe si el equipo responde en ese momento, el nombre es válido, ningún otro equipo de la
  red lo tiene ya, y quien llama repite la MAC como confirmación. Sin confirmación solo se muestra lo que haría.
- La IP, igual: el equipo responde, la dirección y la máscara son válidas, ningún otro equipo de la red ni esta PC
  la tienen ya, y quien llama repite la MAC. No se admite 0.0.0.0 (eso sería borrarla).
"""
from __future__ import annotations

import contextlib
import ipaddress
import re
from collections.abc import Iterator
from dataclasses import dataclass

from ..errores import EntradaInvalida, ErrorTia, NoEncontrado, OperacionTiaFallida

ESPERA_POR_DEFECTO = 5.0
_MAC = re.compile(r"[0-9a-f]{12}")
_ETIQUETA = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_ES_IP = re.compile(r"\d+\.\d+\.\d+\.\d+")
_ES_PUERTO = re.compile(r"port-\d{3}(-\d{5})?")
_ES_CPU = re.compile(r"S7-\d|CPU|PLC|LOGO", re.I)
_INSTALAR = "Instálala con: .venv\\Scripts\\python -m pip install pnio-dcp (y Npcap, de npcap.com, si falta)."


@dataclass(frozen=True)
class Equipo:
    nombre: str         # nombre de dispositivo PROFINET; vacío si no tiene
    mac: str
    ip: str
    mascara: str
    puerta: str
    familia: str        # tipo de equipo, como él mismo se presenta

    @property
    def es_cpu(self) -> bool:
        return bool(_ES_CPU.search(self.familia))


@dataclass(frozen=True)
class Esperado:
    """Un equipo del proyecto de TIA: cómo se llama ahí y qué nombre PROFINET e IP debe tener en la red."""
    dispositivo: str
    nombre: str
    ip: str


@dataclass(frozen=True)
class Adaptador:
    nombre: str
    ip: str
    mac: str
    activo: bool


# --------------------------------------------------------------------------- validación (Python puro)
def normalizar_mac(texto: str) -> str:
    """`00-1B-1B-AA-BB-CC`, `001b.1baa.bbcc` o `00:1b:1b:aa:bb:cc` → `00:1b:1b:aa:bb:cc`."""
    limpio = re.sub(r"[\s:.\-]", "", str(texto)).lower()
    if not _MAC.fullmatch(limpio):
        raise EntradaInvalida(f"'{texto}' no es una dirección MAC (12 dígitos hexadecimales, p. ej. "
                              f"00:1b:1b:aa:bb:cc). Está en la etiqueta del equipo y en `buscar`.")
    return ":".join(limpio[i:i + 2] for i in range(0, 12, 2))


def validar_nombre(nombre: str) -> str:
    """Nombre de dispositivo PROFINET tal como va al equipo. TIA lo llama "nombre convertido"."""
    if not nombre or len(nombre) > 240:
        raise EntradaInvalida("El nombre de dispositivo PROFINET tiene entre 1 y 240 caracteres.")
    if _ES_IP.fullmatch(nombre) or _ES_PUERTO.fullmatch(nombre):
        raise EntradaInvalida(f"'{nombre}' no vale como nombre: parece una IP o un nombre de puerto (port-xyz).")
    malas = [parte for parte in nombre.split(".") if not _ETIQUETA.fullmatch(parte)]
    if malas:
        raise EntradaInvalida(
            f"'{nombre}' no es un nombre PROFINET válido: solo minúsculas, cifras y guion; cada parte entre puntos "
            f"de 1 a 63 caracteres y sin guion al principio ni al final. Usa el nombre que muestra "
            f"tia_red(interfaces) para ese equipo; si en TIA lleva mayúsculas, guion bajo o acentos, cámbialo "
            f"primero en el proyecto (tia_red configurar) para que proyecto y equipo coincidan letra por letra.")
    return nombre


def plan_nombre(equipos: list[Equipo], mac: str, nombre: str) -> tuple[Equipo, list[str]]:
    """El equipo al que se le pondría el nombre y lo que hay que saber antes. Lanza si no se debe hacer."""
    mac, nombre = normalizar_mac(mac), validar_nombre(nombre)
    equipo = next((e for e in equipos if e.mac == mac), None)
    if equipo is None:
        raise NoEncontrado("en la red un equipo con MAC", mac, [e.mac for e in equipos][:8])
    if equipo.es_cpu:
        raise EntradaInvalida(
            f"{mac} es un CPU ({equipo.familia}): su nombre no se cambia desde aquí. Lo recibe del proyecto cuando "
            f"el usuario carga la configuración de hardware.")
    otro = next((e for e in equipos if e.nombre == nombre and e.mac != mac), None)
    if otro is not None:
        raise EntradaInvalida(
            f"El nombre '{nombre}' ya lo tiene otro equipo de la red (MAC {otro.mac}, {otro.familia}). Dos equipos "
            f"con el mismo nombre dejan la red sin funcionar: decide con el usuario cuál es cuál (parpadear).")
    avisos = [f"Equipo: {equipo.familia or 'tipo desconocido'}, MAC {equipo.mac}, IP {equipo.ip or '—'}.",
              f"Nombre actual: '{equipo.nombre}'." if equipo.nombre else "Nombre actual: no tiene.",
              f"Nombre nuevo: '{nombre}' (guardado de forma permanente en el equipo)."]
    if equipo.nombre and equipo.nombre != nombre:
        avisos.append("AVISO: el equipo ya tiene nombre. Si está funcionando con un controlador, al cambiarlo "
                      "deja de comunicarse hasta que el nombre coincida con el del proyecto cargado.")
    return equipo, avisos


def validar_ip(texto: str, que: str = "dirección IP") -> str:
    """Una dirección IPv4 que se puede dar a un equipo (ni 0.0.0.0, ni multidifusión, ni la de bucle)."""
    try:
        ip = ipaddress.IPv4Address(str(texto).strip())
    except ValueError as e:
        raise EntradaInvalida(f"'{texto}' no es una {que} IPv4 (cuatro números de 0 a 255, p. ej. "
                              f"192.168.0.2).") from e
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_reserved:
        raise EntradaInvalida(f"'{texto}' no vale como {que} de un equipo (0.0.0.0, multidifusión, bucle o "
                              f"reservada).")
    return str(ip)


def validar_mascara(texto: str) -> str:
    """Máscara de subred con los unos seguidos y sitio para equipos (hasta 255.255.255.252)."""
    try:
        bits = int(ipaddress.IPv4Address(str(texto).strip()))
    except ValueError as e:
        raise EntradaInvalida(f"'{texto}' no es una máscara de subred (p. ej. 255.255.255.0).") from e
    ceros = ~bits & 0xFFFFFFFF
    if bits == 0 or ceros & (ceros + 1) or ceros < 3:
        raise EntradaInvalida(f"'{texto}' no es una máscara de subred válida: los unos van seguidos y debe dejar "
                              f"sitio para equipos (p. ej. 255.255.255.0).")
    return str(ipaddress.IPv4Address(bits))


def plan_ip(equipos: list[Equipo], mac: str, ip: str, mascara: str, router: str | None = None,
            ip_local: str | None = None) -> tuple[Equipo, tuple[str, str, str], list[str]]:
    """El equipo al que se le pondría la IP, la terna (ip, máscara, router) tal como va al equipo y lo que hay
    que saber antes. Lanza si no se debe hacer. `router` vacío = sin pasarela (0.0.0.0)."""
    mac, ip, mascara = normalizar_mac(mac), validar_ip(ip), validar_mascara(mascara)
    red = ipaddress.IPv4Network(f"{ip}/{mascara}", strict=False)
    if ipaddress.IPv4Address(ip) in (red.network_address, red.broadcast_address):
        raise EntradaInvalida(f"{ip} es la dirección de red o la de difusión de {red}: no se puede dar a un equipo.")
    puerta = "0.0.0.0"
    if router and str(router).strip().lower() != "no":
        puerta = validar_ip(router, "dirección de router")
        if puerta == ip or ipaddress.IPv4Address(puerta) not in red or puerta == str(red.broadcast_address):
            raise EntradaInvalida(f"El router {puerta} debe ser otra dirección de la misma subred que {ip} ({red}).")
    equipo = next((e for e in equipos if e.mac == mac), None)
    if equipo is None:
        raise NoEncontrado("en la red un equipo con MAC", mac, [e.mac for e in equipos][:8])
    if equipo.es_cpu:
        raise EntradaInvalida(
            f"{mac} es un CPU ({equipo.familia}): su dirección IP no se cambia desde aquí. La recibe del proyecto "
            f"cuando el usuario carga la configuración de hardware.")
    otro = next((e for e in equipos if e.ip == ip and e.mac != mac), None)
    if otro is not None:
        raise EntradaInvalida(
            f"La IP {ip} ya la tiene otro equipo de la red (MAC {otro.mac}, {otro.familia}, "
            f"'{otro.nombre or 'sin nombre'}'). Dos equipos con la misma IP fallan los dos: elige otra.")
    if ip_local and ip == ip_local:
        raise EntradaInvalida(f"La IP {ip} es la de la tarjeta de red de esta PC: elige otra para el equipo.")
    actual = f"{equipo.ip} / {equipo.mascara or '—'}" if equipo.ip else "no tiene"
    avisos = [f"Equipo: {equipo.familia or 'tipo desconocido'}, MAC {equipo.mac}, "
              f"nombre '{equipo.nombre or 'sin nombre'}'.",
              f"IP actual: {actual}.",
              f"IP nueva: {ip} / {mascara}, " + (f"router {puerta}" if puerta != "0.0.0.0" else "sin router")
              + " (guardada de forma permanente en el equipo)."]
    if equipo.ip and equipo.ip != ip:
        avisos.append("AVISO: el equipo ya tiene IP. Lo que esté comunicando con él por esa dirección (un "
                      "controlador, un panel, TIA) deja de hacerlo hasta que use la nueva.")
    if ip_local and ipaddress.IPv4Address(ip_local) not in red:
        avisos.append(f"AVISO: la tarjeta de esta PC ({ip_local}) no está en la subred {red}: desde aquí no se "
                      f"podrá cargar ni hacer ping al equipo hasta que la PC tenga una IP de esa subred.")
    return equipo, (ip, mascara, puerta), avisos


def comparar(esperados: list[Esperado], encontrados: list[Equipo]) -> list[str]:
    """Qué equipos del proyecto están en la red con su nombre, cuáles faltan y qué hay de más."""
    lineas, usados = [], set()
    sin_nombre = [e for e in encontrados if not e.nombre]
    for esperado in esperados:
        iguales = [e for e in encontrados if e.nombre == esperado.nombre]
        usados.update(e.mac for e in iguales)
        if len(iguales) > 1:
            lineas.append(f"DUPLICADO {esperado.dispositivo}: {len(iguales)} equipos se llaman '{esperado.nombre}' "
                          f"(MAC {', '.join(e.mac for e in iguales)}). Hay que dejar solo uno.")
        elif iguales:
            equipo = iguales[0]
            ip = "" if equipo.ip == esperado.ip else (
                f"; IP en el equipo {equipo.ip or '—'}, en el proyecto {esperado.ip} (el controlador le pone la "
                f"suya al arrancar si el nombre coincide)")
            lineas.append(f"OK {esperado.dispositivo}: '{esperado.nombre}' en MAC {equipo.mac} ({equipo.familia}){ip}")
        else:
            misma_ip = next((e for e in encontrados if esperado.ip and e.ip == esperado.ip), None)
            pista = (f" El equipo con esa IP (MAC {misma_ip.mac}, {misma_ip.familia}) se llama "
                     f"'{misma_ip.nombre}'." if misma_ip else "")
            lineas.append(f"FALTA {esperado.dispositivo}: ningún equipo de la red se llama '{esperado.nombre}'.{pista}")
    if sin_nombre:
        lineas.append("Equipos SIN nombre en la red (candidatos para los que faltan; parpadear para saber cuál es):")
        lineas.extend(f"  MAC {e.mac}  {e.familia}  IP {e.ip or '—'}" for e in sin_nombre)
    de_mas = [e for e in encontrados if e.nombre and e.mac not in usados]
    if de_mas:
        lineas.append("Equipos de la red que no están en el proyecto con ese nombre:")
        lineas.extend(f"  '{e.nombre}'  MAC {e.mac}  {e.familia}  IP {e.ip or '—'}" for e in de_mas)
    faltan = sum(linea.startswith(("FALTA", "DUPLICADO")) for linea in lineas)
    resumen = (f"{len(esperados) - faltan} de {len(esperados)} equipos del proyecto están en la red con su nombre."
               if esperados else "El proyecto no tiene equipos con nombre PROFINET.")
    return [resumen, *lineas]


# --------------------------------------------------------------------------- red
def adaptadores() -> list[Adaptador]:
    """Tarjetas de red de esta PC con dirección IPv4: por una de ellas se habla con la máquina."""
    psutil = _importar("psutil")
    import socket  # noqa: PLC0415

    estado = psutil.net_if_stats()
    resultado = []
    for nombre, direcciones in psutil.net_if_addrs().items():
        ip = next((d.address for d in direcciones if d.family == socket.AF_INET), None)
        mac = next((d.address for d in direcciones if d.family == psutil.AF_LINK), "")
        if ip and not ip.startswith("127."):
            resultado.append(Adaptador(nombre, ip, mac.replace("-", ":").lower(),
                                       bool(estado.get(nombre) and estado[nombre].isup)))
    return resultado


def abrir(ip_local: str, espera: float = ESPERA_POR_DEFECTO):
    """Cliente DCP sobre la tarjeta de red de la PC que tiene la IP `ip_local`."""
    pnio = _importar("pnio_dcp")
    try:
        cliente = pnio.DCP(ip_local)
    except ValueError as e:
        tarjetas = ", ".join(f"{a.ip} ({a.nombre})" for a in adaptadores()) or "ninguna con IPv4"
        raise EntradaInvalida(f"Ninguna tarjeta de red de esta PC tiene la IP {ip_local}. Disponibles: "
                              f"{tarjetas}.") from e
    except Exception as e:
        raise ErrorTia(f"No se pudo abrir la tarjeta de red {ip_local} para PROFINET ({type(e).__name__}: {e}). "
                       f"Hace falta Npcap instalado; si el antivirus lo bloquea, avisa al usuario.") from e
    cliente.identify_all_timeout = cliente.default_timeout = max(1.0, float(espera))
    return cliente


@contextlib.contextmanager
def conexion(ip_local: str, espera: float = ESPERA_POR_DEFECTO) -> Iterator[object]:
    """Abre la tarjeta de red para una operación y la suelta al terminar."""
    cliente = abrir(ip_local, espera)
    try:
        yield cliente
    finally:
        enchufe = getattr(cliente, "_DCP__socket", None)      # la librería no ofrece un cierre público
        if enchufe is not None:
            with contextlib.suppress(Exception):
                enchufe.close()


def buscar(cliente) -> list[Equipo]:
    try:
        encontrados = cliente.identify_all()
    except Exception as e:
        raise ErrorTia(f"La búsqueda PROFINET falló ({type(e).__name__}: {e}).") from e
    equipos = [Equipo(nombre=str(d.name_of_station or ""), mac=normalizar_mac(d.MAC), ip=_ip(d.IP),
                      mascara=_ip(d.netmask), puerta=_ip(d.gateway), familia=str(d.family or ""))
               for d in encontrados]
    return sorted(equipos, key=lambda e: (e.nombre == "", e.nombre, e.mac))


def parpadear(cliente, mac: str) -> str:
    mac = normalizar_mac(mac)
    _exigir_exito(_pedir(lambda: cliente.blink(mac), mac), f"El equipo {mac} no aceptó parpadear")
    return f"El equipo {mac} parpadea unos segundos: pide al usuario que confirme cuál es."


def asignar_nombre(cliente, mac: str, nombre: str, confirmar_mac: str | None = None) -> list[str]:
    """Da el nombre de dispositivo al equipo `mac`. Sin `confirmar_mac` igual a `mac`, solo muestra el plan."""
    equipo, avisos = plan_nombre(buscar(cliente), mac, nombre)
    if equipo.nombre == nombre:
        return [f"El equipo {equipo.mac} ya se llama '{nombre}': no se cambia nada."]
    if confirmar_mac is None or normalizar_mac(confirmar_mac) != equipo.mac:
        return ["SIMULACIÓN: no se ha escrito nada.", *avisos,
                "Antes de ejecutarlo: máquina detenida, el usuario confirma que ese es el equipo (parpadear) y "
                f"autoriza el cambio. Entonces repite la llamada con confirmar_mac='{equipo.mac}'."]
    _exigir_exito(_pedir(lambda: cliente.set_name_of_station(equipo.mac, nombre), equipo.mac),
                  f"El equipo {equipo.mac} rechazó el nombre")
    leido = str(_pedir(lambda: cliente.get_name_of_station(equipo.mac), equipo.mac) or "")
    if leido != nombre:
        raise OperacionTiaFallida(f"Se envió el nombre '{nombre}' a {equipo.mac}, pero el equipo responde "
                                  f"'{leido}'. Repite la búsqueda y revisa el equipo.")
    return [f"Nombre de dispositivo de {equipo.mac} ({equipo.familia}): '{equipo.nombre}' → '{nombre}', "
            f"leído de vuelta del equipo.",
            "Cuando el controlador arranque con el proyecto cargado le dará su IP y empezará el intercambio."]


def asignar_ip(cliente, mac: str, ip: str, mascara: str, router: str | None = None,
               confirmar_mac: str | None = None, ip_local: str | None = None) -> list[str]:
    """Da la dirección IP al equipo `mac`. Sin `confirmar_mac` igual a `mac`, solo muestra el plan."""
    equipo, (ip, mascara, puerta), avisos = plan_ip(buscar(cliente), mac, ip, mascara, router, ip_local)
    sin_router = puerta == "0.0.0.0" and equipo.puerta in ("", equipo.ip)   # sin pasarela: 0.0.0.0 o la propia IP
    if (equipo.ip, equipo.mascara) == (ip, mascara) and (sin_router or equipo.puerta == puerta):
        return [f"El equipo {equipo.mac} ya tiene la IP {ip} / {mascara}: no se cambia nada."]
    if confirmar_mac is None or normalizar_mac(confirmar_mac) != equipo.mac:
        return ["SIMULACIÓN: no se ha escrito nada.", *avisos,
                "Antes de ejecutarlo: máquina detenida, el usuario confirma que ese es el equipo (parpadear, o su "
                f"MAC en la etiqueta) y autoriza el cambio. Entonces repite la llamada con "
                f"confirmar_mac='{equipo.mac}'."]
    _exigir_exito(_pedir(lambda: cliente.set_ip_address(equipo.mac, [ip, mascara, puerta]), equipo.mac),
                  f"El equipo {equipo.mac} rechazó la dirección IP",
                  "Un equipo en intercambio de datos con su controlador, o con la IP fijada por otro medio (DHCP o "
                  "ajuste local del equipo), suele rechazar el cambio.")
    leido = next((e for e in buscar(cliente) if e.mac == equipo.mac), None)
    if leido is None:
        raise OperacionTiaFallida(f"Se envió la IP {ip} a {equipo.mac} y el equipo la aceptó, pero ya no responde "
                                  f"a la búsqueda. Espera unos segundos y repite `buscar` para ver cómo quedó.")
    if (leido.ip, leido.mascara) != (ip, mascara):
        raise OperacionTiaFallida(f"Se envió la IP {ip} / {mascara} a {equipo.mac}, pero el equipo responde "
                                  f"{leido.ip or 'sin IP'} / {leido.mascara or '—'}. Revisa el equipo: puede tener "
                                  f"la dirección fijada por otro medio (DHCP o ajuste local).")
    return [f"Dirección IP de {equipo.mac} ({equipo.familia}): {equipo.ip or 'sin IP'} → {ip} / {mascara}, "
            + (f"router {puerta}, " if puerta != "0.0.0.0" else "") + "leída de vuelta del equipo.",
            "Queda guardada en el equipo. Si es un dispositivo IO, su controlador le pondrá la IP del proyecto al "
            "arrancar; un panel la conserva hasta que se le cargue un proyecto con otra."]


# --------------------------------------------------------------------------- internos
def _importar(modulo: str):
    try:
        return __import__(modulo)
    except ImportError as e:
        raise ErrorTia(f"Falta la librería para hablar PROFINET DCP ({modulo}). {_INSTALAR}") from e


def _pedir(operacion, mac: str):
    try:
        return operacion()
    except Exception as e:
        if type(e).__name__ == "DcpTimeoutError":
            raise ErrorTia(f"El equipo {mac} no respondió. ¿Sigue encendido y en esta red? Repite la búsqueda.") from e
        raise ErrorTia(f"Fallo de PROFINET DCP con {mac} ({type(e).__name__}: {e}).") from e


def _exigir_exito(respuesta, mensaje: str, pista: str = "Un equipo en intercambio de datos con su controlador "
                                                        "suele rechazar cambios.") -> None:
    if not respuesta:
        detalle = respuesta.get_message() if hasattr(respuesta, "get_message") else "sin detalle"
        raise OperacionTiaFallida(f"{mensaje}: {detalle}. {pista} Se hace con la máquina detenida.")


def _ip(valor) -> str:
    texto = str(valor or "")
    return "" if texto in ("0.0.0.0", "None") else texto

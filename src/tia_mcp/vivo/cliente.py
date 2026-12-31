"""Conexión con el servidor web de un CPU, sesión de solo lectura y las tres consultas: estado, explorar y leer.

El certificado de un CPU lo firma él mismo o el proyecto de TIA, así que Windows no lo reconoce. En vez de aceptar
cualquiera, se compara su huella SHA-256 con la que el usuario confirmó en su navegador: si no coincide no se envía
nada, tampoco el usuario ni la contraseña. Con un antivirus que inspecciona HTTPS, la huella que se ve aquí y en el
navegador es la del certificado que el antivirus pone en medio, no la del CPU: la comparación vale igual.

La contraseña del usuario web llega de la configuración del servidor (variable de entorno), solo viaja en el inicio
de sesión y no aparece en ninguna respuesta ni mensaje de error.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import ipaddress
import socket
import ssl
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

from .. import formato
from ..errores import EntradaInvalida, ErrorTia, OperacionTiaFallida
from . import protocolo
from .protocolo import Respuesta

# Envía un cuerpo con sus cabeceras al CPU y devuelve el cuerpo de la respuesta.
Transporte = Callable[[bytes, dict[str, str]], bytes]
Peticion = tuple[str, Mapping[str, object]]

ESPERA = 10.0
PUERTO = 443
_RUTA = "/api/jsonrpc"
_SIN_API = ("Ese servidor web no ofrece la API web: hace falta un S7-1200 con firmware V4.5 o posterior "
            "(o un S7-1500 desde V2.8).")


# --------------------------------------------------------------------------- conexión
def huella(certificado: bytes | None) -> str:
    """Huella SHA-256 de un certificado, escrita como en el navegador: AB:CD:EF…"""
    if not certificado:
        raise OperacionTiaFallida("El servidor web no presentó ningún certificado.")
    crudo = hashlib.sha256(certificado).hexdigest().upper()
    return ":".join(crudo[i:i + 2] for i in range(0, len(crudo), 2))


def misma_huella(una: str, otra: str) -> bool:
    return _solo_hex(una) == _solo_hex(otra)


def certificado(ip: str, espera: float = ESPERA, puerto: int = PUERTO) -> str:
    """Huella del certificado que presenta el servidor web de `ip`. Solo saluda: no envía ninguna petición."""
    direccion = _ip_local(ip)
    with _sin_respuesta(direccion), socket.create_connection((direccion, puerto), timeout=espera) as enlace, \
            _contexto().wrap_socket(enlace) as seguro:
        return huella(seguro.getpeercert(binary_form=True))


def presentar_certificado(ip: str) -> str:
    """Lo que se le enseña al usuario antes de la primera conexión: la huella que tiene que confirmar."""
    return (f"Certificado del servidor web de {ip}\n"
            f"  Huella SHA-256: {certificado(ip)}\n"
            f"Todavía no se envió ningún usuario ni contraseña. Pide al usuario que abra https://{ip} en su "
            "navegador, mire el certificado (candado o aviso de seguridad > detalles) y compare su huella SHA-256 "
            "con esta. Si coincide, repite la llamada con `huella`.")


@contextlib.contextmanager
def conexion(ip: str, esperada: str, espera: float = ESPERA, puerto: int = PUERTO) -> Iterator[Transporte]:
    """Abre la conexión con el servidor web de `ip` y entrega la función que envía una petición por ella."""
    direccion = _ip_local(ip)
    enlace = _Atada(direccion, puerto, esperada, espera)

    def enviar(cuerpo: bytes, cabeceras: dict[str, str]) -> bytes:
        with _sin_respuesta(direccion):
            enlace.request("POST", _RUTA, body=cuerpo, headers={"Content-Type": "application/json", **cabeceras})
            respuesta = enlace.getresponse()
            datos = respuesta.read()
        if respuesta.status == http.client.NOT_FOUND:
            raise OperacionTiaFallida(_SIN_API)
        if respuesta.status != http.client.OK:
            raise OperacionTiaFallida(f"El servidor web de {direccion} contestó {respuesta.status} "
                                      f"{respuesta.reason} en vez de atender la petición.")
        return datos

    try:
        yield enviar
    finally:
        enlace.close()


class _Atada(http.client.HTTPSConnection):
    """Conexión HTTPS que solo sigue si el certificado del otro lado tiene la huella esperada."""

    def __init__(self, direccion: str, puerto: int, esperada: str, espera: float) -> None:
        super().__init__(direccion, puerto, timeout=espera, context=_contexto())
        self._esperada = esperada

    def connect(self) -> None:
        super().connect()
        vista = huella(cast(ssl.SSLSocket, self.sock).getpeercert(binary_form=True))
        if not misma_huella(vista, self._esperada):
            self.close()
            raise ErrorTia(f"El certificado de {self.host} no es el confirmado: su huella es {vista}. No se envió "
                           "nada. Si el CPU se cargó de nuevo o se cambió por otro, o el antivirus de esta PC renovó "
                           "el certificado con el que inspecciona HTTPS, confirma la huella nueva con el usuario; si "
                           "no, puede no ser el equipo que crees.")


def _contexto() -> ssl.SSLContext:
    contexto = ssl.create_default_context()
    contexto.check_hostname = False
    contexto.verify_mode = ssl.CERT_NONE        # se comprueba por su huella, en `_Atada.connect`
    return contexto


def _ip_local(ip: str) -> str:
    """Solo una dirección IPv4 de red local: aquí viaja una contraseña y no debe salir a internet."""
    try:
        direccion = ipaddress.IPv4Address(ip.strip())
    except ValueError as error:
        raise EntradaInvalida(f"'{ip}' no es una dirección IP (ejemplo: 192.168.0.1).") from error
    if not direccion.is_private:
        raise EntradaInvalida(f"{direccion} no es de una red local. Solo se lee un CPU de la red de la máquina.")
    return str(direccion)


@contextlib.contextmanager
def _sin_respuesta(direccion: str) -> Iterator[None]:
    try:
        yield
    except ssl.SSLError as error:
        raise OperacionTiaFallida(f"El servidor web de {direccion} no completó la conexión segura "
                                  f"({error.reason or error}).") from error
    except (OSError, http.client.HTTPException) as error:
        raise OperacionTiaFallida(
            f"No responde el servidor web de {direccion} ({type(error).__name__}: {error}). Comprueba el cable y "
            "la IP, y que el CPU tenga marcado «Activar servidor web en este módulo» (propiedades del CPU > "
            "Servidor web) con el hardware cargado.") from error


def _solo_hex(texto: str) -> str:
    return "".join(c for c in texto.lower() if c in "0123456789abcdef")


# --------------------------------------------------------------------------- sesión
@dataclass(frozen=True)
class Sesion:
    """Una sesión abierta en el CPU con un usuario que solo puede leer."""
    enviar: Transporte = field(repr=False)
    token: str = field(repr=False)
    permisos: frozenset[str]

    def pedir(self, *peticiones: Peticion) -> list[Respuesta]:
        return pedir(self.enviar, peticiones, self.token)


def pedir(enviar: Transporte, peticiones: Sequence[Peticion], token: str = "") -> list[Respuesta]:
    """Envía las peticiones juntas y devuelve sus respuestas en el mismo orden."""
    llamadas = [protocolo.llamada(numero, metodo, **parametros)
                for numero, (metodo, parametros) in enumerate(peticiones, start=1)]
    recibidas = protocolo.respuestas(enviar(protocolo.cuerpo(llamadas), {"X-Auth-Token": token} if token else {}))
    return [recibidas.get(numero, protocolo.SIN_RESPUESTA) for numero in range(1, len(llamadas) + 1)]


@contextlib.contextmanager
def sesion(enviar: Transporte, usuario: str, clave: str) -> Iterator[Sesion]:
    """Inicia sesión, comprueba que ese usuario no puede cambiar nada en el CPU y cierra la sesión al salir."""
    entrada = pedir(enviar, [("Api.Login", {"user": usuario, "password": clave})])[0]
    if entrada.codigo == protocolo.USUARIO_NO_VALIDO:
        raise EntradaInvalida(
            f"El CPU no aceptó al usuario web '{usuario}': {entrada.explicacion()}. El usuario y su contraseña los "
            "pone el usuario en las variables de entorno TIA_MCP_WEB_USUARIO y TIA_MCP_WEB_CLAVE (después, una "
            "sesión nueva).")
    datos = entrada.valor()
    token = str(datos.get("token", "")) if isinstance(datos, dict) else ""
    if not token:
        raise OperacionTiaFallida("El CPU aceptó el inicio de sesión pero no entregó la sesión.")
    try:
        permisos = frozenset(protocolo.nombres(pedir(enviar, [("Api.GetPermissions", {})], token)[0].valor()))
        de_mas = sorted(permisos & protocolo.PERMISOS_QUE_CAMBIAN.keys())
        if de_mas:
            raise EntradaInvalida(
                f"El usuario web '{usuario}' puede cambiar cosas en el CPU: "
                f"{', '.join(f'{p} ({protocolo.PERMISOS_QUE_CAMBIAN[p]})' for p in de_mas)}. Este servidor solo "
                "trabaja con un usuario de solo lectura: quítale esos permisos, o crea otro que solo pueda leer "
                "variables y consultar el diagnóstico, y carga el hardware.")
        yield Sesion(enviar, token, permisos)
    finally:
        # La sesión caduca sola a los dos minutos: si el cierre falla (se cortó la red), que no tape el fallo real.
        with contextlib.suppress(ErrorTia):
            pedir(enviar, [("Api.Logout", {})], token)


# --------------------------------------------------------------------------- consultas
def estado(enviar: Transporte, usuario: str, clave: str) -> str:
    """Versión de la API, modo de operación, permisos del usuario web y si se puede explorar y leer."""
    version, ofrecidos = pedir(enviar, [("Api.Version", {}), ("Api.Browse", {})])
    metodos = set(protocolo.nombres(ofrecidos.valor()))
    with sesion(enviar, usuario, clave) as abierta:
        modo = (abierta.pedir(("Plc.ReadOperatingMode", {}))[0]
                if "Plc.ReadOperatingMode" in metodos else None)
    return "\n".join([
        f"Servidor web del CPU: API web versión {version.valor()}",
        f"  Modo de operación: {_modo(modo)}",
        f"  Usuario web: {usuario} (permisos: {', '.join(sorted(abierta.permisos)) or 'ninguno'})",
        f"  Leer variables (web_leer): {_disponible('PlcProgram.Read', metodos, abierta.permisos)}",
        f"  Explorar variables (web_explorar): {_disponible('PlcProgram.Browse', metodos, abierta.permisos)}",
        f"  Métodos que ofrece este CPU ({len(metodos)}): {', '.join(sorted(metodos))}",
    ])


def explorar(enviar: Transporte, usuario: str, clave: str, variable: str | None = None) -> str:
    """Bloques de datos y variables del CPU; con `variable` (un DB o una estructura), sus miembros."""
    padre = protocolo.operando(variable) if variable else ""
    parametros: dict[str, object] = {"mode": "children", **({"var": padre} if padre else {})}
    with sesion(enviar, usuario, clave) as abierta:
        hijos = abierta.pedir(("PlcProgram.Browse", parametros))[0].valor()
    titulo = f"Miembros de {padre}" if padre else "Bloques de datos y variables del CPU"
    return formato.lineas(titulo, [protocolo.nodo(padre, h) for h in hijos] if isinstance(hijos, list) else [])


def leer(enviar: Transporte, usuario: str, clave: str, variables: Sequence[str]) -> str:
    """Valor actual de cada variable. Una que no se pudo leer lleva su motivo y no impide leer las demás."""
    if not variables:
        raise EntradaInvalida("Falta `variables`: la lista de nombres que hay que leer.")
    if len(variables) > protocolo.MAX_VARIABLES:
        raise EntradaInvalida(f"Son {len(variables)} variables: el máximo por llamada es {protocolo.MAX_VARIABLES}.")
    operandos = [protocolo.operando(v) for v in variables]
    with sesion(enviar, usuario, clave) as abierta:
        leidas = abierta.pedir(*[("PlcProgram.Read", {"var": o}) for o in operandos])
    return formato.lineas("Valores leídos del CPU", [
        f"{o} = {protocolo.texto_valor(r.resultado)}" if r.correcta else f"{o}: NO LEÍDA, {r.explicacion()}"
        for o, r in zip(operandos, leidas, strict=True)], limite=0)


def _modo(respuesta: Respuesta | None) -> str:
    if respuesta is None:
        return "este CPU no lo ofrece por la API web"
    if respuesta.sin_permiso:
        return f"no disponible: al usuario web le falta el permiso {protocolo.PERMISO_DIAGNOSTICO}"
    return str(respuesta.valor()).upper()


def _disponible(metodo: str, metodos: set[str], permisos: frozenset[str]) -> str:
    if metodo not in metodos:
        return "no: este CPU no lo ofrece"
    if protocolo.PERMISO_LEER not in permisos:
        return f"no: al usuario web le falta el permiso {protocolo.PERMISO_LEER} (leer variables)"
    return "sí"

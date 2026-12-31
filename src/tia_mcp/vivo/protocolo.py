"""API web del CPU: qué se le pide y cómo se entiende lo que contesta. Sin red.

Es JSON-RPC 2.0 por POST a `https://<ip>/api/jsonrpc` (manual de funciones «Web server» de Siemens, capítulo API).

Reglas de este módulo (no negociables):
- Solo existen los métodos de `METODOS`: abrir y cerrar sesión, preguntar qué ofrece el CPU y qué puede el usuario,
  explorar, leer una variable y leer el modo de operación. Ninguno cambia nada en el CPU, y no se añade ninguno que
  escriba un valor, cambie el modo, toque archivos o administre usuarios (`tests/test_vivo.py`).
- Toda petición se arma en `llamada`, que rechaza cualquier otro método.
- No se trabaja con un usuario web que pueda cambiar algo en el CPU (`PERMISOS_QUE_CAMBIAN`).
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from .. import formato
from ..errores import EntradaInvalida, OperacionTiaFallida
from ..simaticml.observacion import como_operando

METODOS: Final = frozenset({
    "Api.Login", "Api.Logout", "Api.Version", "Api.Browse", "Api.GetPermissions",
    "PlcProgram.Browse", "PlcProgram.Read", "Plc.ReadOperatingMode",
})
MAX_VARIABLES: Final = 50
PERMISO_LEER: Final = "read_value"
PERMISO_DIAGNOSTICO: Final = "read_diagnostics"

# Permisos de un usuario web con los que se puede cambiar algo en el CPU, como los nombra la API.
PERMISOS_QUE_CAMBIAN: Final = {
    "write_value": "escribir variables",
    "change_operating_mode": "cambiar RUN/STOP",
    "write_file": "escribir archivos",
    "restore_plc": "restaurar una copia de seguridad",
    "update_firmware": "actualizar el firmware",
    "failsafe_admin": "cambios de seguridad",
    "manage_user_pages": "cambiar las páginas de usuario",
    "write_watch_table_value": "escribir desde tablas de observación",
    "change_time_settings": "cambiar la hora",
    "change_webserver_default_page": "cambiar la página inicial",
    "acknowledge_alarms": "acusar avisos",
}

_SIN_PERMISO: Final = 2
USUARIO_NO_VALIDO: Final = 100
_QUE_HACER: Final = {
    _SIN_PERMISO: "el usuario web no tiene ese permiso: dáselo en las propiedades del CPU (Servidor web > "
                  "Administración de usuarios) y carga el hardware",
    3: "el CPU está ocupado con otra petición: repite la llamada",
    4: "el CPU no tiene recursos para atenderla: pide menos variables de una vez o repite en unos segundos",
    USUARIO_NO_VALIDO: "usuario o contraseña no válidos (tras varios intentos fallidos el CPU bloquea un rato)",
    101: "esa sesión ya estaba abierta",
    200: "no existe o la API web no llega a ella: revisa el nombre con web_explorar y que tenga marcado "
         "«Accesible desde HMI/OPC UA/Web API» (y su DB, el acceso desde el servidor web)",
    201: 'el nombre está mal formado: va como en TIA, por ejemplo "DB_HMI".Estacion.Marcha o "PB_Marcha"',
    202: "no es una estructura: no tiene miembros que explorar",
    203: "el índice no cabe en las dimensiones del arreglo",
    204: "la API web no lee ese tipo de una sola vez: mira sus miembros con web_explorar y léelos uno a uno",
    -32601: "este firmware no ofrece ese método",
}
_NOMBRE_SIMPLE = re.compile(r"\w+")


@dataclass(frozen=True)
class Respuesta:
    """Lo que el CPU contestó a una llamada: su resultado, o el código y el texto de su error."""
    resultado: object = None
    codigo: int | None = None
    mensaje: str = ""

    @property
    def correcta(self) -> bool:
        return self.codigo is None

    @property
    def sin_permiso(self) -> bool:
        return self.codigo == _SIN_PERMISO

    def explicacion(self) -> str:
        consejo = _QUE_HACER.get(self.codigo or 0, "el CPU rechazó la petición")
        return f"{consejo} (error {self.codigo}: {self.mensaje})"

    def valor(self) -> object:
        if not self.correcta:
            raise OperacionTiaFallida(f"El CPU no lo permitió: {self.explicacion()}.")
        return self.resultado


SIN_RESPUESTA: Final = Respuesta(codigo=0, mensaje="el CPU no contestó a esta llamada")


def llamada(numero: int, metodo: str, **parametros: object) -> dict[str, object]:
    """Una llamada JSON-RPC. Es el único sitio donde se arma una petición para el CPU."""
    if metodo not in METODOS:
        raise ValueError(f"Método no permitido: {metodo}. Este servidor solo lee.")
    peticion: dict[str, object] = {"jsonrpc": "2.0", "id": numero, "method": metodo}
    if parametros:
        peticion["params"] = parametros
    return peticion


def cuerpo(llamadas: Sequence[Mapping[str, object]]) -> bytes:
    return json.dumps(list(llamadas)).encode("utf-8")


def respuestas(datos: bytes) -> dict[int, Respuesta]:
    """Las respuestas del CPU por número de llamada. Contesta una lista, o un solo objeto si rechazó todo el envío."""
    try:
        contenido = json.loads(datos)
    except ValueError as error:
        raise OperacionTiaFallida("El servidor web no contestó en el formato de la API web. ¿Es un S7-1200 con "
                                  "firmware V4.5 o posterior?") from error
    recibidas: dict[int, Respuesta] = {}
    for una in contenido if isinstance(contenido, list) else [contenido]:
        if not isinstance(una, dict):
            raise OperacionTiaFallida("El servidor web contestó algo que no es una respuesta de la API web.")
        fallo = una.get("error")
        if isinstance(fallo, dict):
            codigo = fallo.get("code")
            respuesta = Respuesta(codigo=codigo if isinstance(codigo, int) else 0,
                                  mensaje=str(fallo.get("message", "")))
        else:
            respuesta = Respuesta(resultado=una.get("result"))
        if not isinstance(una.get("id"), int):      # sin número: el CPU no entendió el envío entero
            raise OperacionTiaFallida(f"El CPU rechazó la petición: {respuesta.explicacion()}.")
        recibidas[una["id"]] = respuesta
    return recibidas


def nombres(resultado: object) -> list[str]:
    """Los `name` de una lista de la API (métodos que ofrece el CPU, permisos del usuario)."""
    if not isinstance(resultado, list):
        return []
    return [str(e["name"]) for e in resultado if isinstance(e, dict) and "name" in e]


def operando(nombre: str) -> str:
    """El nombre como lo espera la API: `"DB".miembro` o `"Variable"`. Solo lee por nombre, no por dirección."""
    limpio = nombre.strip()
    if not limpio:
        raise EntradaInvalida("Falta el nombre de la variable.")
    if limpio.startswith("%"):
        raise EntradaInvalida(f"'{limpio}': la API web lee por nombre, no por dirección. Usa el nombre de la "
                              "variable (web_explorar lista las que hay).")
    return como_operando(limpio)


def texto_valor(valor: object) -> str:
    if isinstance(valor, bool):
        return "TRUE" if valor else "FALSE"
    if valor is None:           # así entrega la API un Real infinito o un carácter fuera de rango
        return "(sin valor válido)"
    if isinstance(valor, str):
        return f"'{valor}'"
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False)
    return str(valor)


def nodo(padre: str, dato: object) -> str:
    """Una línea por variable o bloque de datos encontrado, con el nombre listo para `web_leer`."""
    if not isinstance(dato, dict):
        return str(dato)
    nombre = str(dato.get("name", "?"))
    if not padre:
        ruta = f'"{nombre}"'
    else:
        ruta = f"{padre}.{nombre}" if _NOMBRE_SIMPLE.fullmatch(nombre) else f'{padre}."{nombre}"'
    return formato.fila(ruta, tipo=dato.get("datatype"), db=dato.get("db_number"), direccion=dato.get("address"),
                        arreglo=_dimensiones(dato.get("array_dimensions")), largo=dato.get("max_length"),
                        miembros="sí" if dato.get("has_children") else None)


def _dimensiones(dimensiones: object) -> str | None:
    if not isinstance(dimensiones, list):
        return None
    return ", ".join(f"{d['start_index']}..{d['start_index'] + d['count'] - 1}" for d in dimensiones
                     if isinstance(d, dict) and "start_index" in d and "count" in d) or None

"""Mensajes del compilador de TIA cuya causa y arreglo ya se conocen (comprobados en TIA V17).

Python puro. Cada entrada: un fragmento del mensaje en inglés (así lo da Openness) y qué hacer.
"""
from __future__ import annotations

from collections.abc import Iterable

_PROTECCION = ("Falta decidir la protección del CPU. Pregunta al usuario: sin contraseñas → "
               "tia_hardware(action='proteccion', nombre=<PLC>, valor='sin_proteccion'); con contraseñas → las pone él "
               "en TIA (Propiedades del CPU › Protección y seguridad).")

CONOCIDOS: tuple[tuple[str, str], ...] = (
    ("Password for confidential PLC configuration data", _PROTECCION),
    ("PLC communication certificate cannot be configured without the password", _PROTECCION),
    ("Password must not be empty", _PROTECCION),
    ("does not contain a configured protection level",
     "Aviso normal cuando el CPU queda sin contraseña de acceso: no impide compilar ni cargar."),
    ("No start screen defined",
     "Al panel le falta la pantalla inicial: se elige una vez a mano en TIA (panel › Configuración de runtime › "
     "General › Pantalla inicial). Openness V17 no lo permite."),
    ("You have not yet defined triggers for the hardware interrupt",
     "El OB de alarma de proceso no está ligado a ningún evento: se asigna en TIA, en las propiedades de la entrada "
     "o del contador que lo dispara (Alarmas de proceso), o en el programa con ATTACH."),
    ("not allowed without MC-Servo",
     "MC-PreServo y MC-PostServo solo existen junto a MC-Servo, que TIA crea al añadir un eje: bórralos o crea "
     "el eje."),
)


def pistas(textos: Iterable[str]) -> list[str]:
    """Qué hacer con los mensajes reconocidos, sin repetir."""
    encontradas: list[str] = []
    for texto in textos:
        for fragmento, arreglo in CONOCIDOS:
            if fragmento in texto and arreglo not in encontradas:
                encontradas.append(arreglo)
    return encontradas

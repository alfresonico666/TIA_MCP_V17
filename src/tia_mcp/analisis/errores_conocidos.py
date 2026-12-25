"""Catálogo de mensajes de TIA con causa y arreglo conocidos.

Python puro. Cada entrada es un fragmento del mensaje en inglés (así lo da Openness) y qué hacer con él.
Solo entran mensajes que TIA Portal V17 devolvió de verdad al compilar o importar durante las pruebas de este
servidor: el catálogo no adivina. Si un mensaje no está, se lee tal cual y, cuando se resuelva, se añade aquí.
"""
from __future__ import annotations

from collections.abc import Iterable

_PROTECCION = ("Falta decidir la protección del CPU. Pregunta al usuario: sin contraseñas → "
               "tia_hardware(action='proteccion', nombre=<PLC>, valor='sin_proteccion'); con contraseñas → las pone él "
               "en TIA (Propiedades del CPU › Protección y seguridad).")
_INTERFAZ_LLAMADA = ("La llamada no coincide con la interfaz de lo que se llama. Lee sus parámetros "
                     "(tia_instrucciones ayuda para una instrucción; tia_bloques leer para un bloque propio) y copia "
                     "nombres y tipos. En una función (FC) se pasan todos; en un FB, al menos los InOut.")

CONOCIDOS: tuple[tuple[str, str], ...] = (
    # ------------------------------------------------------------------ hardware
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
    ("No hardware object found with the TypeIdentifer",
     "Esa referencia o versión no está en el catálogo de TIA: pide las que hay con tia_hardware(versiones) o, si es "
     "de otro fabricante, tia_hardware(gsdml), y copia el identificador tal cual."),
    # ------------------------------------------------------------------ llamadas y parámetros
    ("The formal parameter",
     "La llamada pasa un parámetro que esa instrucción o ese bloque no tiene (o no en esa versión): quítalo o "
     "corrige el nombre. " + _INTERFAZ_LLAMADA),
    ("do not match the transferred formal parameters", _INTERFAZ_LLAMADA),
    ("Number of parameters passed to the function or the function block does not match", _INTERFAZ_LLAMADA),
    ("has to be used",
     "Ese parámetro es obligatorio (un InOut o una instancia): conéctalo en la llamada."),
    ("Invalid function or invalid function block",
     "TIA no reconoce lo que se llama: nombre mal escrito, instrucción que esta CPU no tiene, o un FB llamado como "
     "si fuera función (necesita instancia: declárala en Static y llama a la instancia)."),
    ("Invalid function name",
     "Esa instrucción necesita instancia aunque parezca una función: declara la instancia en Static y llámala."),
    # ------------------------------------------------------------------ variables y tipos
    ("is not declared",
     "Variable local sin declarar: añádela a la interfaz del bloque, o revisa si le falta '#' (local) o comillas "
     "(global)."),
    ("not defined",
     "La variable o el DB global no existe todavía: créalo antes (tia_tags crear, o el DB) y revisa el nombre "
     "exacto con tia_tags(buscar). Orden de creación: UDT → DB → FC → FB → instancias → OB."),
    ("is not allowed here",
     "Ese tipo de datos solo vale como parámetro del bloque: decláralo en InOut y pásalo desde quien llama, no en "
     "Static ni en Temp."),
    ("is unknown",
     "El tipo de datos no existe: un UDT sin crear (créalo antes que quien lo usa), un nombre mal escrito o una "
     "instrucción de librería que esta CPU no tiene."),
    ("might not be initialized",
     "Una salida o una variable temporal se lee sin haberla escrito antes en todos los caminos: dale valor al "
     "principio del bloque, o guarda el estado en Static y asigna la salida una sola vez al final."),
    # ------------------------------------------------------------------ importación de bloques
    ("is not a valid OB number",
     "Número de OB no válido para su clase: quita 'numero' de la especificación y el servidor pone el que "
     "corresponde (el habitual de la clase o uno libre desde 123)."),
    ("Cannot create an organization block of type",
     "Esa clase de OB no existe en un S7-1200: mira las que hay con tia_programar(ayuda_ob)."),
    ("An instruction with the name",
     "Esa caja no existe con ese nombre en KOP/FUP: búscala con tia_instrucciones(listar) y mira su ficha con "
     "tia_instrucciones(ayuda). Si solo existe en SCL, llámala desde un FC en SCL."),
    ("connection named",
     "Ese pin no existe en la instrucción: los nombres exactos de los pines están en tia_instrucciones(ayuda)."),
    ("TemplateValue",
     "A la caja le falta o le sobra un tipo de datos (plantilla): la ficha de tia_instrucciones(ayuda) dice cuáles "
     "lleva y con qué valores."),
    ("not permitted in a read-only context",
     "El proyecto está abierto en solo lectura y así TIA no deja exportar ni cambiar: abre la copia en modo "
     "normal."),
)


def pistas(textos: Iterable[str]) -> list[str]:
    """Qué hacer con los mensajes reconocidos, sin repetir y en el orden en que aparecen."""
    encontradas: list[str] = []
    for texto in textos:
        for fragmento, arreglo in CONOCIDOS:
            if fragmento in texto and arreglo not in encontradas:
                encontradas.append(arreglo)
    return encontradas


def con_pistas(lineas: list[str], textos: Iterable[str]) -> list[str]:
    """Añade al informe el apartado 'Qué hacer' si algún mensaje tiene arreglo conocido."""
    arreglos = pistas(textos)
    return [*lineas, *(["Qué hacer:"] if arreglos else []), *(f"  - {a}" for a in arreglos)]

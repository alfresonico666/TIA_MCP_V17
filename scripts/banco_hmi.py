"""Banco de HMI: prueba contra TIA Portal V17 real lo que hacen `tia_hmi` y `tia_hmi_proyecto`.

    .venv\\Scripts\\python scripts\\banco_hmi.py [--base <carpeta de un proyecto con panel>] [--conexion nombre]
                                               [--pantalla 480x272] [--funciones-pendientes]
                                               [--sondear-funciones] [--interfaz]

Sin --base crea un proyecto con CPU + KTP400. Openness no crea la conexión HMI ni la pantalla inicial, así que ese
modo prueba lo que no depende de ellas. Con --base copia a .pruebas un proyecto que ya tiene un panel con su
conexión HMI y su pantalla inicial (hechas una vez en TIA) y prueba además variables del PLC, compilación sin
errores, una variable de cada tipo, no pisar lo que ya estaba y la copia maestra del panel. El proyecto base
solo se lee.

La corrida normal (unos 3 minutos) comprueba lo que el servidor ya da por bueno. --sondear-funciones es lento y
solo hace falta para descubrir algo nuevo: importa una a una las funciones de sistema de la ayuda (25 minutos: la
que TIA no admite deja el proyecto inservible y hay que reabrirlo) y deja .pruebas/banco_hmi_funciones.json. Lo
que salga se anota en `simaticml/hmi/funciones.py`.

Deja .pruebas/banco_hmi.json (pasos) y el proyecto guardado en .pruebas/BancoHmi para abrirlo y ver las pantallas.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from banco_comun import CPU, FIRMWARE, PRUEBAS, SIN_TIA, Banco, preparar_entorno, proyecto_limpio
from PIL import Image

preparar_entorno()

from tia_mcp import vigilancia  # noqa: E402
from tia_mcp.catalogo import funciones_hmi  # noqa: E402
from tia_mcp.openness import hardware, hmi, proyecto  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402
from tia_mcp.simaticml.hmi import funciones  # noqa: E402

PROYECTO = "BancoHmi"
KTP400 = "6AV2 123-2DB03-0AX0/17.0.0.0"
SALIDA = PRUEBAS / "banco_hmi"
_CABECERA_DB = "{ S7_Optimized_Access := 'TRUE' }\nVERSION : 0.1\nNON_RETAIN\n   STRUCT\n"
# Solo tipos ya vistos en exportaciones reales: un tipo que TIA no acepta en una variable HMI CIERRA TIA.
DB_SCL = ('DATA_BLOCK "DB_Bk_HMI"\n' + _CABECERA_DB + '      Marcha : Bool;\n      Nivel : Int;\n'
          '      Total : DInt;\n      Ajustes : Struct\n         Limite : Int;\n         Palabra : Word;\n'
          '      END_STRUCT;\n   END_STRUCT;\nBEGIN\nEND_DATA_BLOCK\n')
# Los tipos por comprobar van al final del banco, de uno en uno, por si alguno tumba TIA.
# Un dato de cada tipo que una variable HMI puede leer del PLC, y una variable interna de cada tipo del panel.
TIPOS_PLC = ("Bool", "Byte", "Word", "DWord", "SInt", "USInt", "Int", "UInt", "DInt", "UDInt", "Real", "LReal",
             "Time", "Char", "String", "String[20]", "WString", "DTL", "Date", "Time_Of_Day", "WChar")
DB_TIPOS_SCL = ('DATA_BLOCK "DB_Bk_Tipos"\n' + _CABECERA_DB
                + "".join(f"      M{i}_{tipo.split('[')[0]} : {tipo};\n" for i, tipo in enumerate(TIPOS_PLC))
                + "      Lista : Array[0..3] of Int;\n      Reales : Array[0..3] of Real;\n"
                + "   END_STRUCT;\nBEGIN\nEND_DATA_BLOCK\n")
TIPOS_INTERNOS = ("Bool", "SInt", "USInt", "Int", "UInt", "DInt", "UDInt", "Real", "LReal", "DateTime", "WString",
                  "Time")
TAGS = [{"nombre": "Bk_Marcha", "tipo": "Bool", "comentario": "Motor en marcha"},
        {"nombre": "Bk_Falla", "tipo": "Bool"}, {"nombre": "Bk_Cmd", "tipo": "Bool"},
        {"nombre": "Bk_Cmd2", "tipo": "Bool"}, {"nombre": "Bk_Modo", "tipo": "Int"},
        {"nombre": "Bk_Nivel", "tipo": "Int", "valor_inicial": 40, "adquisicion": "continua"},
        {"nombre": "Bk_Pos", "tipo": "Int"}, {"nombre": "Bk_Palabra", "tipo": "Word"},
        {"nombre": "Bk_Hora", "tipo": "DateTime"}, {"nombre": "Bk_Texto", "tipo": "WString"}]
LISTA = [[0, "Parado"], [1, "En marcha"], [2, 9, "Falla"]]
OBJETOS = [
    {"tipo": "rectangulo", "nombre": "R_Tarjeta", "x": 4, "y": 4, "ancho": 228, "alto": 96,
     "fondo": "235, 235, 235", "borde": "90, 90, 90", "grosor_borde": 2, "radio_esquina": 6, "capa": 0},
    {"tipo": "texto", "nombre": "T_Titulo", "x": 10, "y": 8, "ancho": 216, "alto": 24, "alineacion": "centro",
     "texto": {"es-MX": "Banco HMI", "es-ES": "Banco HMI", "en-US": "HMI bench"},
     "fuente": {"tamano": 14, "estilo": "Bold"}, "color": "20, 20, 20"},
    {"tipo": "texto", "nombre": "T_Lineas", "x": 10, "y": 36, "ancho": 216, "alto": 40,
     "texto": "Primera línea\nSegunda línea", "fondo": "255, 255, 255", "alineacion": "izquierda"},
    {"tipo": "circulo", "nombre": "C_Piloto", "x": 240, "y": 8, "ancho": 32, "alto": 32, "fondo": "120, 120, 120",
     "borde": "0, 0, 0"},
    {"tipo": "linea", "nombre": "L_Separador", "x1": 4, "y1": 104, "x2": 470, "y2": 104, "color": "0, 90, 160",
     "grosor": 2},
    {"tipo": "campo_es", "nombre": "E_Nivel", "x": 4, "y": 112, "ancho": 80, "alto": 28, "tag": "Bk_Nivel",
     "formato": "9999", "modo": "entrada_salida"},
    {"tipo": "campo_es", "nombre": "E_Salida", "x": 90, "y": 112, "ancho": 80, "alto": 28, "tag": "Bk_Pos",
     "formato": "999", "modo": "salida"},
    {"tipo": "campo_simbolico", "nombre": "S_Modo", "x": 176, "y": 112, "ancho": 120, "alto": 28, "tag": "Bk_Modo",
     "lista": "Bk_Modos", "modo": "entrada_salida"},
    {"tipo": "fecha_hora", "nombre": "F_Reloj", "x": 304, "y": 112, "ancho": 160, "alto": 28, "fecha": True,
     "hora": True},
    {"tipo": "barra", "nombre": "Ba_Nivel", "x": 304, "y": 4, "ancho": 60, "alto": 96, "tag": "Bk_Nivel",
     "minimo": 0, "maximo": 100},
    {"tipo": "boton", "nombre": "B_Momentaneo", "x": 4, "y": 150, "ancho": 110, "alto": 44, "texto": "MARCHA",
     "fondo": "0, 130, 50", "color": "255, 255, 255", "radio_esquina": 4,
     "al_pulsar": [["SetBit", "Bk_Cmd"]], "al_soltar": [["ResetBit", "Bk_Cmd"]]},
    {"tipo": "boton", "nombre": "B_Varias", "x": 120, "y": 150, "ancho": 110, "alto": 44, "texto": "PONER",
     "al_click": [["SetTag", "Bk_Nivel", 55], ["InvertBit", "Bk_Cmd2"]]},
]
ANIMADOS = [
    {"tipo": "circulo", "nombre": "A_Piloto", "x": 10, "y": 10, "ancho": 40, "alto": 40, "parpadeo_en": 2,
     "apariencia": {"tag": "Bk_Modo", "rangos": [[0, "150, 150, 150"], [1, "0, 130, 50"],
                                                 [[2, 9], "200, 30, 30"]]}},
    {"tipo": "texto", "nombre": "A_Estado", "x": 60, "y": 10, "ancho": 150, "alto": 40, "texto": "ESTADO",
     "fondo": "200, 200, 200", "alineacion": "centro",
     "apariencia": {"tag": "Bk_Marcha", "rangos": [[0, "150, 150, 150"], [1, "0, 130, 50", "255, 255, 255"]]}},
    {"tipo": "texto", "nombre": "A_Falla", "x": 220, "y": 10, "ancho": 110, "alto": 40, "texto": "FALLA",
     "fondo": "200, 30, 30", "color": "255, 255, 255", "alineacion": "centro",
     "visible_si": {"tag": "Bk_Falla", "desde": 1, "hasta": 1, "visible": True}},
    {"tipo": "rectangulo", "nombre": "A_Carro", "x": 10, "y": 70, "ancho": 40, "alto": 30, "fondo": "0, 90, 160",
     "mover_x": {"tag": "Bk_Pos", "desde": 0, "hasta": 100, "destino": 300}},
    {"tipo": "rectangulo", "nombre": "A_Elevador", "x": 380, "y": 150, "ancho": 40, "alto": 30,
     "fondo": "0, 90, 160", "capa": 2, "mover_y": {"tag": "Bk_Pos", "desde": 0, "hasta": 100, "destino": 60}},
]
CON_EVENTOS = {
    "al_abrir": [["SetBit", "Bk_Cmd2"]], "al_cerrar": [["ResetBit", "Bk_Cmd2"]],
    "teclas": [{"tecla": "F1", "al_pulsar": [["ActivateScreen", "Bk_Objetos", 0]]}],
    "objetos": [
        {"tipo": "boton", "nombre": "V_Invisible", "x": 10, "y": 10, "ancho": 100, "alto": 60, "modo": "invisible",
         "al_click": [["InvertBit", "Bk_Cmd"]]},
        {"tipo": "campo_es", "nombre": "V_Cambio", "x": 120, "y": 10, "ancho": 90, "alto": 30, "tag": "Bk_Nivel",
         "formato": "999", "modo": "entrada"},
        {"tipo": "campo_simbolico", "nombre": "V_Simbolico", "x": 220, "y": 10, "ancho": 120, "alto": 30,
         "tag": "Bk_Modo", "lista": "Bk_Modos", "modo": "entrada_salida", "al_cambiar": [["SetBit", "Bk_Cmd"]]},
        {"tipo": "boton", "nombre": "V_Libre", "x": 10, "y": 80, "ancho": 120, "alto": 44, "texto": "LIBRE",
         "atributos": {"BorderWidth": 3}, "textos": {"HelpText": "Texto de ayuda del botón"},
         "eventos": {"Click": [["SetBit", "Bk_Cmd"]]}},
        {"tipo": "boton", "nombre": "V_Estados", "x": 140, "y": 80, "ancho": 120, "alto": 44, "texto": "OFF",
         "texto_on": "ON", "al_click": [["InvertBit", "Bk_Marcha"]]},
    ]}


# Objetos comprobados en la versión 16: elipse, interruptor (tres modos), campo gráfico (lista y dos estados) y
# visor de usuarios, con las funciones que apuntan a un objeto de la misma pantalla.
NUEVOS = [
    {"tipo": "elipse", "nombre": "N_Elipse", "x": 344, "y": 4, "ancho": 120, "alto": 40, "fondo": "0, 112, 192"},
    {"tipo": "interruptor", "nombre": "N_Sw", "x": 4, "y": 4, "ancho": 120, "alto": 40, "tag": "Bk_Marcha"},
    {"tipo": "interruptor", "nombre": "N_SwTexto", "x": 4, "y": 48, "ancho": 120, "alto": 40, "tag": "Bk_Marcha",
     "texto_on": "AUTO", "texto_off": "MANUAL", "fuente": {"tamano": 14, "estilo": "Bold"},
     "al_cambiar": [["SetBit", "Bk_Cmd"]], "al_encender": [["SetBit", "Bk_Cmd2"]],
     "al_apagar": [["ResetBit", "Bk_Cmd2"]]},
    {"tipo": "interruptor", "nombre": "N_SwGrafico", "x": 130, "y": 4, "ancho": 64, "alto": 64, "tag": "Bk_Marcha",
     "imagen_on": "Bk_On", "imagen_off": "Bk_Off"},
    {"tipo": "campo_grafico", "nombre": "N_Lista", "x": 200, "y": 4, "ancho": 64, "alto": 64, "tag": "Bk_Modo",
     "lista": "Bk_Iconos"},
    {"tipo": "campo_grafico", "nombre": "N_DosEstados", "x": 270, "y": 4, "ancho": 64, "alto": 64,
     "tag": "Bk_Marcha", "modo": "dos_estados", "imagen_on": "Bk_On", "imagen_off": "Bk_Off"},
    {"tipo": "visor_usuarios", "nombre": "N_Usuarios", "x": 4, "y": 130, "ancho": 330, "alto": 136},
    {"tipo": "boton", "nombre": "N_Abajo", "x": 344, "y": 130, "ancho": 60, "alto": 40, "texto": "v",
     "al_click": [["ScreenObjectCursorDown", {"objeto": "N_Usuarios"}]]},
    {"tipo": "boton", "nombre": "N_Arriba", "x": 408, "y": 130, "ancho": 60, "alto": 40, "texto": "^",
     "al_click": [["ScreenObjectCursorUp", "N_Usuarios"]]},
    {"tipo": "boton", "nombre": "N_Pagina", "x": 344, "y": 176, "ancho": 124, "alto": 40, "texto": "PAG",
     "al_pulsar": [["ScreenObjectPageDown", {"objeto": "N_Usuarios"}]],
     "al_soltar": [["ScreenObjectPageUp", {"objeto": "N_Usuarios"}]]},
]
# Funciones que solo compilan en una tecla de función o al abrir la pantalla (KTP700 y KTP400).
DE_TECLA = {
    "al_abrir": [["SimulateTag", "Bk_Pos", 1, 100, 0, 1]],
    "teclas": [{"tecla": "F1", "al_pulsar": [["GoToHome"]]}, {"tecla": "F2", "al_pulsar": [["GoToEnd"]]},
               {"tecla": "F3", "al_pulsar": [["PageUp"]], "al_soltar": [["PageDown"]]},
               {"tecla": "F4", "al_pulsar": [["IncreaseFocusedValue", 1], ["DecreaseFocusedValue", 1],
                                             ["SetBitWhileKeyPressed", "Bk_Pos", 0], ["PressButton", "T_Boton"]],
                "al_soltar": [["ReleaseButton", {"objeto": "T_Boton"}]]}],
    "objetos": [
        {"tipo": "campo_es", "nombre": "T_Valor", "x": 4, "y": 4, "ancho": 100, "alto": 30, "tag": "Bk_Nivel",
         "formato": "999", "modo": "entrada_salida"},
        {"tipo": "boton", "nombre": "T_Boton", "x": 120, "y": 4, "ancho": 120, "alto": 44, "texto": "A",
         "al_click": [["InvertBit", "Bk_Cmd"]]}]}
EN_SU_PANTALLA = ("ScreenObjectCursorDown", "ScreenObjectCursorUp", "ScreenObjectPageDown", "ScreenObjectPageUp",
                  "SetConnectionMode")       # piden un objeto de la pantalla o la conexión: van en `objetos_nuevos`


# Para la pantalla de funciones comprobadas: argumentos que compilan y funciones que piden algo que el banco no monta.
ARGUMENTOS = {"SetBit": ["Bk_Cmd"], "ResetBit": ["Bk_Cmd"], "InvertBit": ["Bk_Cmd"], "GetUserName": ["Bk_Texto"],
              "ActivateCleanScreen": [30]}
# La ayuda de WinCC dice cómo se escriben, pero TIA aún no las ha importado así: una a una, al final.
POR_CONFIRMAR: dict[str, list] = {}
PIDEN_MAS = {"LogTag": "una variable con archivo de datos", "ImportDataRecords": "una ruta válida en el panel",
             "ExportDataRecords": "una ruta válida en el panel",
             "SafelyRemoveHardware": "una variable de resultado del tipo que pide",
             "ShowAlarmWindow": "una ventana de avisos, que Openness no crea en un panel Basic"}


def _jsons(texto: str) -> list:
    """Los objetos JSON que trae una respuesta de texto, en orden."""
    lector, hallados, posicion = json.JSONDecoder(), [], texto.find("{")
    while posicion != -1:
        try:
            objeto, fin = lector.raw_decode(texto, posicion)
            hallados.append(objeto)
            posicion = texto.find("{", fin)
        except json.JSONDecodeError:
            posicion = texto.find("{", posicion + 1)
    return hallados


def _argumento(parametro: str):
    """Un argumento razonable para un parámetro de función de sistema, según su nombre en la ayuda de WinCC."""
    nombre = parametro.lower()
    if nombre in ("tag", "source tag", "target tag", "result", "x", "y", "processing status"):
        return "Bk_Palabra"
    if nombre == "screen name":
        return "Bk_Objetos"
    if nombre == "screen number":
        return "Bk_Modo"
    if nombre == "screen object":
        return None                                  # visores: no se generan por XML; queda sin asignar
    if nombre == "connection":
        return None
    if nombre in ("password", "user name"):
        return "Bk_Texto"                            # la ayuda: la variable de la que se lee
    if nombre in ("file name", "path"):
        return {"valor": "banco", "tipo": "System.String"}
    return 1


class BancoHmi:
    def __init__(self, args) -> None:
        self.args = args
        self.servidor, self.ctx = crear_servidor()
        self.s, self.ej = self.ctx.sesion, self.ctx.ejecutor.ejecutar_sincrono
        self.banco = Banco(self.servidor)
        self.p = self.banco.paso
        self.conexion = args.conexion if args.base else None
        self.ancho, self.alto = (int(n) for n in (args.pantalla or ("800x480" if args.base else "480x272"))
                                 .lower().split("x"))
        self.ap17 = PRUEBAS / PROYECTO / f"{PROYECTO}.ap17"

    # ------------------------------------------------------------------ utilidades
    def llamar(self, herramienta: str, **argumentos) -> str:
        """Una herramienta sin anotarla como paso (para los bucles)."""
        try:
            respuesta = asyncio.run(self.servidor.call_tool(herramienta, argumentos))
            contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
            return "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)
        except Exception as e:
            return f"EXCEPCIÓN {type(e).__name__}: {e}"

    def revivir(self) -> None:
        """Lo que se probaba cerró TIA: se abre otro y el proyecto vuelve como quedó en el último guardado."""
        anterior = self.s._pid
        vivo = anterior is not None and str(anterior) in subprocess.run(
            ["tasklist", "/FI", f"PID eq {anterior}", "/NH"], capture_output=True, text=True, check=False).stdout
        print(f"TIA dejó de responder (su proceso {'seguía abierto: se cierra' if vivo else 'ya no existía'}); "
              f"se abre otro.", flush=True)
        if vivo:
            subprocess.run(["taskkill", "/PID", str(anterior), "/F"], capture_output=True, check=False)
            time.sleep(5)
        print(self.ej(self.s.conectar, self.args.interfaz, None, True), flush=True)
        print(self.llamar("tia_proyecto", action="abrir", ruta=str(self.ap17))[:200], flush=True)

    def arriesgada(self, herramienta: str, **argumentos) -> tuple[bool, str]:
        """Una importación que puede tumbar TIA: (aceptada, respuesta). Si lo tumba, lo vuelve a abrir."""
        respuesta = self.llamar(herramienta, **argumentos)
        if "TIA se cerró solo" in respuesta:        # el servidor ya inició otro y reabrió el proyecto
            return False, respuesta + " [TIA SE CERRÓ]"
        if "invalidó el proyecto" in respuesta or SIN_TIA in respuesta or not self.ej(lambda: self.s.conectado):
            self.revivir()
            return False, respuesta + " [TIA SE CERRÓ]"
        return respuesta.startswith(("Importado", "Tabla de variables")), respuesta

    def pantalla(self, nombre: str, numero: int, **resto) -> dict:
        return {"nombre": nombre, "numero": numero, "ancho": self.ancho, "alto": self.alto,
                "fondo": "224, 224, 224", **resto}

    def panel_tia(self):
        return hmi.panel(self.s)

    # ------------------------------------------------------------------ pasos
    def preparar(self) -> None:
        proyecto_limpio(PROYECTO)
        if self.args.base:
            shutil.copytree(self.args.base, PRUEBAS / PROYECTO)       # el proyecto base solo se lee
            self.ap17 = next((PRUEBAS / PROYECTO).glob("*.ap17"))
            shutil.rmtree(vigilancia.carpeta_de(self.ap17), ignore_errors=True)
        print(self.ej(self.s.conectar, self.args.interfaz, None, True), flush=True)
        if self.args.base:
            self.p("abrir la copia del proyecto base", "tia_proyecto", "abierto", action="abrir", ruta=str(self.ap17))
        else:
            self.ej(proyecto.crear, self.s, str(PRUEBAS), PROYECTO)
            self.p("CPU", "tia_hardware", "PLC_1", action="agregar_plc", nombre="PLC_1",
                   referencia=f"{CPU}/{FIRMWARE}")
            self.p("agregar panel", "tia_hmi", "agregado", action="agregar_panel", nombre="HMI_1", referencia=KTP400)
            self.p("panel y PLC en la misma subred", "tia_hmi", "MANUAL", action="conectar_plc", panel="HMI_1",
                   plc="PLC_1")

    def sin_tia(self) -> None:
        p = self.p
        p("ayuda", "tia_hmi", "PANTALLA", action="ayuda")
        p("lista de funciones", "tia_hmi", r"\* SetBit", action="funciones")
        p("ficha de una función", "tia_hmi", r"SetBit\(", action="funciones", nombre="SetBit")
        p("función que no existe", "tia_hmi", "No hay una función", falla=True, action="funciones", nombre="SetBitt")
        p("tipos de objeto", "tia_hmi", "barra", action="objetos")
        p("atributos de un objeto", "tia_hmi", "BarOrientation", action="objetos", nombre="barra")
        p("revisión de una especificación con defectos", "tia_hmi", r"(?i)fuera", action="revisar",
          especificacion=self.pantalla("Bk_Mala", 990, objetos=[
              {"tipo": "boton", "nombre": "Fuera", "x": self.ancho - 20, "y": 10, "ancho": 100, "alto": 20,
               "texto": "SIN FUNCION"}]))
        previa = p("vista previa con estado", "tia_hmi", "Vista previa", action="vista_previa", estado=1,
                   carpeta=str(SALIDA), especificacion=self.pantalla("Bk_Animaciones", 901, objetos=ANIMADOS))
        self.banco.anotar("la vista previa existe", (SALIDA / "Bk_Animaciones.png").is_file(), previa)
        p("plan de avisos", "tia_hmi_proyecto", r"DATA_BLOCK.*Variables HMI", action="avisos",
          conexion="HMI_Connection_1", avisos=[
              {"texto": "Paro de emergencia accionado", "condicion": 'NOT "E_Paro"', "clase": "Errors"},
              {"texto": "Térmico del motor", "condicion": '"Termico"', "clase": "Errors"}])
        p("captura sin simulador abierto", "tia_hmi_proyecto", "no está abierto", falla=True,
          action="captura_simulador")

    def variables_y_listas(self) -> None:
        p = self.p
        p("paneles", "tia_hmi", "Panel ", action="paneles")
        p("variables internas", "tia_hmi", "Importado", action="crear_tags", nombre="Bk_Internas", tags=TAGS)
        p("variable de un tipo que no se sabe generar", "tia_hmi", "no soportado", falla=True,
          action="crear_tags", nombre="Bk_Mal", tags=[{"nombre": "Bk_Largo", "tipo": "LInt"}])
        p("lista de textos con un rango", "tia_hmi", "Importado", action="crear_lista_textos", nombre="Bk_Modos",
          entradas=LISTA)
        p("leer la lista", "tia_hmi", "En marcha", action="leer", tipo="lista_textos", nombre="Bk_Modos")
        p("leer la tabla de variables", "tia_hmi", "Bk_Nivel", action="leer", tipo="tags", nombre="Bk_Internas")
        p("variables del PLC sin confirmar la conexión", "tia_hmi", "conexion_confirmada", falla=True,
          action="crear_tags", nombre="Bk_Ext", tags=[{"nombre": "Bk_X", "tipo": "Bool", "conexion": "HMI_Connection_1",
                                                       "tag_plc": "DB.X"}])
        if not self.conexion:
            self.banco.omitir("variables del PLC", "sin proyecto base no hay conexión HMI: repetir con --base")
            return
        p("bloque de datos para la HMI", "tia_programar", "Importado", action="importar_scl", codigo=DB_SCL)
        p("bloque de datos con un dato de cada tipo", "tia_programar", "Importado", action="importar_scl",
          codigo=DB_TIPOS_SCL)
        p("variables de un DB (lista)", "tia_hmi", r"\d+ variables HMI", action="tags_de_db", db="DB_Bk_HMI",
          conexion=self.conexion, prefijo="Bk_Db_")
        p("variables de un DB (tabla)", "tia_hmi", "creada en", action="tags_de_db", db="DB_Bk_HMI",
          conexion=self.conexion, prefijo="Bk_Db_", nombre="Bk_DB", conexion_confirmada=True)
        p("variables del PLC con escala y dirección absoluta", "tia_hmi", "Importado", action="crear_tags",
          nombre="Bk_Ext", conexion_confirmada=True, tags=[
              {"nombre": "Bk_Ext_Escala", "tipo": "Int", "conexion": self.conexion, "tag_plc": "DB_Bk_HMI.Nivel",
               "escala": {"plc": [0, 27648], "hmi": [0, 100]}},
              {"nombre": "Bk_Ext_Abs", "tipo": "Int", "conexion": self.conexion, "direccion": "%MW200",
               "ciclo": "1 s"}])

    def pantallas(self) -> None:
        p = self.p
        especificaciones = {"Bk_Objetos": self.pantalla("Bk_Objetos", 900, objetos=OBJETOS),
                            "Bk_Animaciones": self.pantalla("Bk_Animaciones", 901, objetos=ANIMADOS),
                            "Bk_Eventos": self.pantalla("Bk_Eventos", 902, **CON_EVENTOS)}
        for nombre, especificacion in especificaciones.items():
            p(f"pantalla {nombre}", "tia_hmi", "Importado", action="crear_pantalla", especificacion=especificacion)
        p("número de pantalla repetido", "tia_hmi", "ya lo usa", falla=True, action="crear_pantalla",
          especificacion=self.pantalla("Bk_Repetida", 900, objetos=[]))
        p("evento en un campo de E/S (TIA no lo admite)", "tia_hmi", "no admite eventos", falla=True,
          action="crear_pantalla", especificacion=self.pantalla("Bk_Mal", 991, objetos=[
              {"tipo": "campo_es", "nombre": "E", "x": 10, "y": 10, "ancho": 90, "alto": 30, "tag": "Bk_Nivel",
               "al_cambiar": [["SetBit", "Bk_Cmd"]]}]))
        p("función que no existe en un panel Basic", "tia_hmi", "no existe en un panel Basic", falla=True,
          action="crear_pantalla", especificacion=self.pantalla("Bk_Mal", 991, objetos=[
              {"tipo": "boton", "nombre": "B", "x": 10, "y": 10, "ancho": 90, "alto": 30, "texto": "B",
               "al_click": [["SetPLCMode", "HMI_Connection_1", 1]]}]))
        for nombre in especificaciones:
            self.ida_y_vuelta(nombre)
        leida = p("leer una pantalla", "tia_hmi", "B_Momentaneo", action="leer", tipo="pantalla",
                  nombre="Bk_Objetos")
        self.banco.anotar("una pantalla generada no da falsos objetos sin exportar", "no exporta" not in leida,
                          leida[:300])
        vista = p("vista previa de una pantalla del panel", "tia_hmi", "Vista previa", action="vista_previa",
                  nombre="Bk_Objetos", carpeta=str(SALIDA))
        self.banco.anotar("la vista previa del panel existe", (SALIDA / "Bk_Objetos.png").is_file(), vista)
        # ---------------------------------------------------------------- plantilla y juego base
        p("plantilla", "tia_hmi", "Importado", action="crear_plantilla", especificacion={
            "nombre": "Bk_Plantilla", "ancho": self.ancho, "alto": self.alto, "objetos": [
                {"tipo": "texto", "nombre": "P_Pie", "x": 4, "y": self.alto - 24, "ancho": 200, "alto": 20,
                 "texto": "Pie de la plantilla"}]})
        p("pantalla con plantilla", "tia_hmi", "Importado", action="crear_pantalla",
          especificacion=self.pantalla("Bk_ConPlantilla", 903, plantilla="Bk_Plantilla", objetos=[
              {"tipo": "texto", "nombre": "T_1", "x": 10, "y": 10, "ancho": 200, "alto": 30,
               "texto": "Con plantilla"}]))
        enlazada = self.llamar("tia_hmi", action="xml", tipo="pantalla", nombre="Bk_ConPlantilla")
        self.banco.anotar("la pantalla queda enlazada a su plantilla", "Bk_Plantilla" in enlazada, enlazada[:600])
        juego = _jsons(p("juego base", "tia_hmi", '"zona"', action="juego_base",
                         pantallas=[{"nombre": "Bk_Inicio", "titulo": "INICIO", "numero": 910},
                                    {"nombre": "Bk_Ajustes", "boton": "AJUSTES", "numero": 911}],
                         especificacion={"ancho": self.ancho, "alto": self.alto, "variable_falla": "Bk_Falla"}))
        zona = juego[0].get("zona", [140, 60, 300, 200]) if juego else [140, 60, 300, 200]
        equipo = p("bloque de equipo", "tia_hmi", "Bloque 'motor'", action="bloque_equipo", especificacion={
            "equipo": "motor", "nombre": "M1", "x": zona[0] + 8, "y": zona[1] + 8, "titulo": "MOTOR 1",
            "panel": [self.ancho, self.alto],
            "variables": {"en_marcha": "Bk_Marcha", "marcha": "Bk_Cmd", "paro": "Bk_Cmd2", "falla": "Bk_Falla"}})
        if juego:
            juego[0]["objetos"] += _jsons(equipo)
        for especificacion in juego:
            p(f"pantalla del juego base {especificacion['nombre']}", "tia_hmi", "Importado", action="crear_pantalla",
              especificacion=especificacion)

    def ida_y_vuelta(self, nombre: str) -> None:
        """Leer la pantalla a JSON y volver a crearla con ese JSON tiene que dejar el mismo XML en TIA."""
        antes = self.ej(lambda: hmi.xml_de(self.s, self.panel_tia(), "pantalla", nombre)).lstrip("\ufeff")
        leida = self.p(f"{nombre} como especificación", "tia_hmi", '"objetos"', action="especificacion",
                       tipo="pantalla", nombre=nombre)
        especificacion = next(iter(_jsons(leida)), None)
        if especificacion is None or "NO se pudo pasar" in leida:
            self.banco.anotar(f"{nombre}: todo pasa a la especificación", False, leida[-900:])
            return
        self.p(f"{nombre} regenerada desde su especificación", "tia_hmi", "Importado", action="crear_pantalla",
               especificacion=especificacion)
        despues = self.ej(lambda: hmi.xml_de(self.s, self.panel_tia(), "pantalla", nombre)).lstrip("\ufeff")
        antes, despues = (re.sub(r"<Created>[^<]*</Created>", "", xml) for xml in (antes, despues))
        distintas = [f"{a.strip()[:140]}  ≠  {d.strip()[:140]}"
                     for a, d in zip(antes.splitlines(), despues.splitlines(), strict=False) if a != d]
        self.banco.anotar(f"{nombre}: leer → generar deja el mismo XML", antes == despues and antes.startswith("<"),
                          "idéntico" if antes == despues else " | ".join(distintas[:6]) or antes[:300])

    def lo_que_ya_estaba(self, existentes: list[str]) -> None:
        if not existentes:
            self.banco.omitir("no pisar una pantalla que ya estaba", "el panel no traía pantallas: repetir con --base")
            return
        nombre, p = existentes[0], self.p
        p("no pisa una pantalla que ya estaba sin leerla", "tia_hmi", "no se ha leído", falla=True,
          action="crear_pantalla", especificacion=self.pantalla(nombre, 1, objetos=[]))
        con_visor = [n for n in existentes if "no exporta" in self.llamar("tia_hmi", action="leer",
                                                                        tipo="pantalla", nombre=n)]
        self.banco.anotar(f"pantallas del proyecto base con objetos que Openness no exporta: {len(con_visor)} "
                          f"de {len(existentes)}", True, ", ".join(con_visor) or "ninguna")
        if con_visor:                               # ya leída: aun así no se importa encima
            p("no pisa una pantalla con visores aunque se haya leído", "tia_hmi", "importar encima los borra",
              falla=True, action="crear_pantalla", especificacion=self.pantalla(con_visor[0], 1, objetos=[]))
        sin_visor = next((n for n in existentes if n not in con_visor), None)
        if sin_visor is None:
            self.banco.omitir("ida y vuelta de una pantalla del proyecto base", "todas tienen visores")
            return
        self.ida_y_vuelta(sin_visor)

    def proyecto_hmi(self) -> None:
        p = self.p
        idiomas = p("idiomas", "tia_hmi_proyecto", "Idioma de edición", action="idiomas")
        edicion = re.search(r"Idioma de edición: (\S+)", idiomas)
        origen = edicion.group(1) if edicion else "en-US"
        destino = "de-DE" if origen == "en-US" else "en-US"
        p("activar un idioma", "tia_hmi_proyecto", "activado|ya estaba", action="activar_idioma", idioma=destino)
        textos = SALIDA / "textos.xlsx"
        textos.unlink(missing_ok=True)
        p("exportar textos para traducir", "tia_hmi_proyecto", "exportados", action="exportar_textos",
          archivo=str(textos), idioma=origen, idioma_destino=destino)
        if textos.is_file():
            p("importar los textos", "tia_hmi_proyecto", "Textos importados", action="importar_textos",
              archivo=str(textos))
        p("imágenes del proyecto", "tia_hmi_proyecto", "Imágenes del proyecto", action="imagenes")
        logo = SALIDA / "Bk_Logo.png"
        Image.new("RGB", (120, 48), (0, 90, 160)).save(logo)
        p("importar una imagen", "tia_hmi_proyecto", "Imagen importada", action="importar_imagen",
          archivo=str(logo), nombre="Bk_Logo")
        for nombre, color in (("Bk_On", (0, 130, 50)), ("Bk_Off", (150, 150, 150))):
            Image.new("RGB", (64, 64), color).save(SALIDA / f"{nombre}.png")
            p(f"importar la imagen {nombre}", "tia_hmi_proyecto", "Imagen importada", action="importar_imagen",
              archivo=str(SALIDA / f"{nombre}.png"))
        p("pantalla con imagen", "tia_hmi", "Importado", action="crear_pantalla",
          especificacion=self.pantalla("Bk_Imagen", 904, objetos=[
              {"tipo": "visor_grafico", "nombre": "G_Logo", "x": 10, "y": 10, "ancho": 120, "alto": 48,
               "imagen": "Bk_Logo"},
              {"tipo": "boton", "nombre": "G_Boton", "x": 140, "y": 10, "ancho": 120, "alto": 48, "imagen": "Bk_Logo",
               "al_click": [["InvertBit", "Bk_Cmd"]]}]))
        self.ida_y_vuelta("Bk_Imagen")

    def funciones_comprobadas(self) -> None:
        """Las funciones que el servidor da por comprobadas, juntas en una pantalla que tiene que compilar."""
        catalogo = funciones_hmi.firmas(self.ctx.config.dir_tia)
        nombres = sorted({*funciones.VISTAS, *funciones.COMPROBADAS} - set(funciones.NO_EN_BOTON)
                         - set(funciones.NO_EN_KTP) - set(PIDEN_MAS) - set(EN_SU_PANTALLA))
        acciones = []
        for nombre in nombres:
            parametros = [p for p, _ in funciones.VISTAS[nombre]] if nombre in funciones.VISTAS else catalogo[nombre]
            acciones.append([nombre, *ARGUMENTOS.get(nombre, [_argumento(parametro) for parametro in parametros])])
        botones = [{"tipo": "boton", "nombre": f"Fn_{accion[0]}", "x": 4 + (i % 8) * 59, "y": 4 + (i // 8) * 22,
                    "ancho": 56, "alto": 20, "texto": "F", "al_click": [accion]} for i, accion in enumerate(acciones)]
        self.p(f"las {len(acciones)} funciones comprobadas, en una pantalla", "tia_hmi", "Importado",
               action="crear_pantalla", especificacion=self.pantalla("Bk_Fn", 950, objetos=botones))
        compilado = self.p("la pantalla de funciones compila", "tia_hmi", r"errores: 0 \| advertencias: 0",
                           action="compilar")
        (SALIDA / "compilar_funciones.txt").write_text(compilado, encoding="utf-8")
        self.banco.omitir("funciones que piden algo más para compilar", "; ".join(
            f"{nombre}: {motivo}" for nombre, motivo in PIDEN_MAS.items()))

    def objetos_nuevos(self) -> None:
        """Lista de gráficos, interruptor, campo gráfico, elipse, visor de usuarios y funciones de tecla."""
        p = self.p
        p("lista de gráficos con un rango", "tia_hmi", "Importado", action="crear_lista_graficos",
          nombre="Bk_Iconos", entradas=[[0, "Bk_Off"], [1, "Bk_On"], [2, 9, "Bk_Logo"]])
        p("leer la lista de gráficos", "tia_hmi", r"2\.\.9 = Bk_Logo", action="leer", tipo="lista_graficos",
          nombre="Bk_Iconos")
        objetos = list(NUEVOS)
        if self.conexion:
            objetos.append({"tipo": "boton", "nombre": "N_Conexion", "x": 344, "y": 222, "ancho": 124, "alto": 40,
                            "texto": "CON", "al_click": [["SetConnectionMode", 0, self.conexion]]})
        p("pantalla con los objetos nuevos", "tia_hmi", "Importado", action="crear_pantalla",
          especificacion=self.pantalla("Bk_Nuevos", 905, objetos=objetos))
        p("pantalla con funciones de tecla y al abrir", "tia_hmi", "Importado", action="crear_pantalla",
          especificacion=self.pantalla("Bk_Teclas", 906, **DE_TECLA))
        p("campo gráfico sin lista", "tia_hmi", "necesita `lista`", falla=True, action="crear_pantalla",
          especificacion=self.pantalla("Bk_Mal", 991, objetos=[
              {"tipo": "campo_grafico", "nombre": "X", "x": 4, "y": 4, "ancho": 60, "alto": 60, "tag": "Bk_Modo"}]))
        p("función que apunta a un objeto que no está", "tia_hmi", "que no está en esta pantalla", falla=True,
          action="crear_pantalla", especificacion=self.pantalla("Bk_Mal", 991, objetos=[
              {"tipo": "boton", "nombre": "X", "x": 4, "y": 4, "ancho": 60, "alto": 40, "texto": "X",
               "al_click": [["ScreenObjectCursorDown", {"objeto": "No_Esta"}]]}]))
        self.ida_y_vuelta("Bk_Nuevos")
        self.ida_y_vuelta("Bk_Teclas")
        p("vista previa de los objetos nuevos", "tia_hmi", "Vista previa", action="vista_previa", tipo="pantalla",
          nombre="Bk_Nuevos", carpeta=str(SALIDA))
        revisado = p("revisión con los objetos nuevos", "tia_hmi", r"(?i)pantalla", action="revisar")
        self.banco.anotar("la revisión no da por rotos los objetos nuevos",
                          not re.search(r"\[error\] Bk_(Nuevos|Teclas)", revisado), revisado[-900:])
        compilado = p("los objetos nuevos compilan", "tia_hmi", "errores: 0" if self.conexion else "pantalla inicial",
                      action="compilar")
        (SALIDA / "compilar_nuevos.txt").write_text(compilado, encoding="utf-8")
        avisos = [linea for linea in compilado.splitlines() if "Bk_Nuevos" in linea or "Bk_Teclas" in linea]
        self.banco.anotar("TIA no avisa de nada en los objetos nuevos", not avisos,
                          " | ".join(avisos)[:900] or "limpio")

    def dibujos_y_barras(self) -> None:
        """Símbolos y polígonos como imagen, contornos con líneas nativas y barras en las cuatro direcciones (v22)."""
        p = self.p
        bomba = {"simbolo": "bomba", "ancho": 64, "alto": 64, "fondo": "224, 224, 224",
                 "estados": [[0, "150, 150, 150"], [1, "0, 130, 50"], [2, "210, 0, 0"]]}
        p("dibujar sin TIA", "tia_hmi_proyecto", "todavía no está en TIA", action="dibujar", nombre="Bk_Bomba",
          especificacion=bomba, carpeta=str(SALIDA))
        p("dibujo con estados", "tia_hmi_proyecto", "3 estados", action="dibujar", nombre="Bk_Bomba",
          especificacion=bomba)
        p("polígono relleno y transparente", "tia_hmi_proyecto", "importado a los gráficos", action="dibujar",
          nombre="Bk_Hexagono", especificacion={"ancho": 64, "alto": 64, "color": "0, 112, 192", "figuras": [
              {"figura": "poligono_regular", "lados": 6, "x": 32, "y": 32, "radio": 28}]})
        barras = [{"tipo": "barra", "nombre": f"D_Barra_{o}", "x": 8 + i * 116, "y": 150, "ancho": 108, "alto": 100,
                   "tag": "Bk_Nivel", "minimo": 0, "maximo": 100, "orientacion": o, "escala": i % 2 == 0,
                   "paso_escala": 25, "subdivisiones": 2, "decimales": 1, "fondo_barra": "240, 240, 240"}
                  for i, o in enumerate(("arriba", "abajo", "derecha", "izquierda"))]
        p("pantalla con dibujos, contornos y barras", "tia_hmi", "Importado", action="crear_pantalla",
          especificacion=self.pantalla("Bk_Dibujos", 907, objetos=[
              {"tipo": "campo_grafico", "nombre": "D_Bomba", "x": 8, "y": 8, "ancho": 64, "alto": 64,
               "tag": "Bk_Modo", "lista": "Bk_Bomba"},
              {"tipo": "visor_grafico", "nombre": "D_Hexagono", "x": 88, "y": 8, "ancho": 64, "alto": 64,
               "imagen": "Bk_Hexagono"},
              {"tipo": "polilinea", "nombre": "D_Tubo", "puntos": [[72, 40], [80, 40], [80, 100], [300, 100]],
               "color": "0, 90, 160", "grosor": 4},
              {"tipo": "poligono", "nombre": "D_Contorno", "puntos": [[330, 10], [400, 10], [430, 60], [330, 90]],
               "color": "32, 32, 32", "grosor": 2}, *barras]))
        self.ida_y_vuelta("Bk_Dibujos")
        p("vista previa con los dibujos", "tia_hmi", "Vista previa", action="vista_previa", tipo="pantalla",
          nombre="Bk_Dibujos", carpeta=str(SALIDA), estado=1)
        compilado = p("los dibujos y las barras compilan", "tia_hmi",
                      "errores: 0" if self.conexion else "pantalla inicial", action="compilar")
        avisos = [linea for linea in compilado.splitlines() if "Bk_Dibujos" in linea or "D_" in linea]
        self.banco.anotar("TIA no avisa de nada en los dibujos", not avisos, " | ".join(avisos)[:900] or "limpio")

    def sondear_funciones(self) -> None:
        """Una importación por función: TIA dice cuál acepta. Las aceptadas quedan juntas en una pantalla."""
        catalogo = funciones_hmi.firmas(self.ctx.config.dir_tia)
        resultado, aceptadas = {}, []
        for nombre in funciones.conocidas(catalogo):
            parametros = [p for p, _ in funciones.VISTAS[nombre]] if nombre in funciones.VISTAS else catalogo[nombre]
            accion = [nombre, *[_argumento(parametro) for parametro in parametros]]
            correcta, respuesta = self.arriesgada("tia_hmi", action="crear_pantalla", especificacion=self.pantalla(
                "Bk_Fn", 950, objetos=[{"tipo": "boton", "nombre": "B", "x": 10, "y": 10, "ancho": 120, "alto": 40,
                                        "texto": "F", "al_click": [accion]}]))
            resultado[nombre] = {"estado": "ok" if correcta else "fallo", "vista": nombre in funciones.VISTAS,
                                 "accion": accion, "respuesta": "" if correcta else respuesta[:700]}
            if correcta:
                aceptadas.append(accion)
            print(f"{'ok   ' if correcta else 'falla'} función {nombre}", flush=True)
        (PRUEBAS / "banco_hmi_funciones.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
        fallan = [n for n, r in resultado.items() if r["estado"] == "fallo"]
        vistas_que_fallan = [n for n in fallan if resultado[n]["vista"]]
        self.banco.anotar(f"funciones de sistema: {len(aceptadas)} de {len(resultado)} se importan",
                          not vistas_que_fallan and len(aceptadas) > 12, "fallan: " + (", ".join(fallan) or "ninguna"))
        botones = [{"tipo": "boton", "nombre": f"Fn_{accion[0]}", "x": 4 + (i % 8) * 59, "y": 4 + (i // 8) * 22,
                    "ancho": 56, "alto": 20, "texto": "F", "al_click": [accion]} for i, accion in enumerate(aceptadas)]
        self.p("todas las funciones aceptadas en una pantalla", "tia_hmi", "Importado", action="crear_pantalla",
               especificacion=self.pantalla("Bk_Fn", 950, objetos=botones))

    def funciones_por_confirmar(self) -> None:
        """Las funciones cuya forma sale de la ayuda y TIA aún no ha importado. Un rechazo cierra TIA: van solas y
        al final. La que se importa y compila pasa a `funciones.COMPROBADAS`."""
        for nombre, argumentos in POR_CONFIRMAR.items():
            aceptada, respuesta = self.arriesgada("tia_hmi", action="crear_pantalla", especificacion=self.pantalla(
                "Bk_Pendiente", 951, objetos=[{"tipo": "boton", "nombre": "B", "x": 10, "y": 10, "ancho": 120,
                                               "alto": 40, "texto": "F", "al_click": [[nombre, *argumentos]]}]))
            compilado = self.llamar("tia_hmi", action="compilar") if aceptada else ""
            self.banco.anotar(f"función por confirmar: {nombre}", aceptada and "errores: 0" in compilado,
                              (compilado or respuesta)[:700])

    def tipos_de_variable(self) -> None:
        """Una variable HMI de cada tipo, del PLC e interna. La forma que TIA no acepta lo cierra: por eso va al
        final, con el proyecto guardado, y el mensaje de TIA dice qué variable rechazó."""
        aceptadas, respuesta = self.arriesgada(
            "tia_hmi", action="tags_de_db", db="DB_Bk_Tipos", conexion=self.conexion, prefijo="Bk_Tp",
            nombre="Bk_Tipos_PLC", conexion_confirmada=True)
        self.banco.anotar(f"una variable del PLC de cada tipo ({len(TIPOS_PLC)})",
                          aceptadas and f"con {len(TIPOS_PLC)} variables" in respuesta, respuesta)
        internas = [{"nombre": f"Bk_Ti_{tipo}", "tipo": tipo} for tipo in TIPOS_INTERNOS]
        aceptadas, respuesta = self.arriesgada("tia_hmi", action="crear_tags", nombre="Bk_Tipos_Internos",
                                               tags=internas)
        self.banco.anotar(f"una variable interna de cada tipo ({len(TIPOS_INTERNOS)})", aceptadas, respuesta)
        elementos = [{"nombre": "Bk_El_Int", "tipo": "Int", "conexion": self.conexion,
                      "tag_plc": "DB_Bk_Tipos.Lista[2]"},
                     {"nombre": "Bk_El_Real", "tipo": "Real", "conexion": self.conexion,
                      "tag_plc": "DB_Bk_Tipos.Reales[1]"}]
        aceptadas, respuesta = self.arriesgada("tia_hmi", action="crear_tags", nombre="Bk_Elementos",
                                               conexion_confirmada=True, tags=elementos)
        self.banco.anotar("variables de un elemento de arreglo", aceptadas, respuesta)
        self.p("compilar con una variable de cada tipo", "tia_hmi", "errores: 0", action="compilar")

    def revisar_y_compilar(self, nombre: str) -> str:
        p = self.p
        p("revisión de diseño del panel", "tia_hmi", r"(?i)pantalla", action="revisar")
        p("mapa de navegación", "tia_hmi", "Bk_", action="mapa")
        p("estilo del panel", "tia_hmi", r"(?i)color", action="estilo")
        carpeta = SALIDA / "exportado"
        shutil.rmtree(carpeta, ignore_errors=True)
        p("exportar el panel", "tia_hmi", r"pantallas \d+", action="exportar", carpeta=str(carpeta))
        p("revisar el panel exportado, sin TIA", "tia_hmi", r"(?i)pantalla", action="revisar", carpeta=str(carpeta))
        p("aprender objetos del panel", "tia_hmi", "Aprendidos|No había ningún tipo", action="aprender_objetos")
        return p(nombre, "tia_hmi", "errores: 0" if self.conexion else "pantalla inicial", action="compilar")

    def copias_maestras(self) -> None:
        """Lo que Openness no crea viaja en una copia maestra: pantalla y panel entero desde la librería."""
        p, ej, s = self.p, self.ej, self.s

        def maestras():
            return s.proyecto.ProjectLibrary.MasterCopyFolder.MasterCopies

        def guardar_pantalla():
            pantalla = hmi.existente(self.panel_tia(), "pantalla", "Bk_ConPlantilla")
            copia = maestras().Create(pantalla)
            pantalla.Delete()
            return str(copia.Name)

        try:
            self.banco.anotar("guardar una pantalla como copia maestra", True, ej(guardar_pantalla))
        except Exception as e:
            self.banco.anotar("guardar una pantalla como copia maestra", False, f"{type(e).__name__}: {e}")
            return
        p("pantalla desde la librería", "tia_hmi_proyecto", "copiada de la librería", action="desde_libreria",
          libreria="proyecto", elemento="Bk_ConPlantilla")
        p("la misma pantalla otra vez", "tia_hmi_proyecto", "ya tiene", falla=True, action="desde_libreria",
          libreria="proyecto", elemento="Bk_ConPlantilla")

        def guardar_panel():
            dispositivo = next(d for d, _ in hmi.paneles(s))
            return str(maestras().Create(dispositivo).Name), str(dispositivo.Name)

        try:
            copia, panel = ej(guardar_panel)
        except Exception as e:
            self.banco.anotar("guardar el panel como copia maestra", False, f"{type(e).__name__}: {e}")
            return
        self.banco.anotar("guardar el panel como copia maestra", True, copia)
        p("el panel ya existe", "tia_hmi_proyecto", "ya tiene un dispositivo", falla=True, action="desde_libreria",
          libreria="proyecto", elemento=copia)
        ej(lambda: next(d for d, _ in hmi.paneles(s)).Delete())
        p("panel entero desde la librería", "tia_hmi_proyecto", f"Dispositivo '{panel}' creado",
          action="desde_libreria", libreria="proyecto", elemento=copia)
        p("el panel de la librería trae sus pantallas", "tia_hmi", "Bk_Objetos", action="paneles")
        # La copia trae la conexión HMI y la pantalla inicial, pero no la subred: "Local subnet is not connected".
        p("el panel de la librería, recién copiado (lo que diga TIA)", "tia_hmi", r"errores: \d+", action="compilar")
        nombre_plc = ej(lambda: str(hardware.dispositivo_del_plc(s).Name))
        p("el panel de la librería a la subred del PLC", "tia_hmi", "MANUAL", action="conectar_plc", panel=panel,
          plc=nombre_plc)
        p("el panel de la librería compila ya en la subred (¿sirve su conexión HMI?)", "tia_hmi",
          "errores: 0" if self.conexion else "pantalla inicial", action="compilar")

    def ejecutar(self) -> int:
        self.preparar()
        try:
            existentes = self.ej(lambda: [str(o.Name) for o, _ in hmi._recorrer(self.panel_tia().ScreenFolder,
                                                                               "Screens")])
            self.sin_tia()
            self.variables_y_listas()
            self.pantallas()
            self.lo_que_ya_estaba(existentes)
            self.proyecto_hmi()
            self.revisar_y_compilar("compilar el panel")
            self.p("guardar antes de las funciones", "tia_proyecto", "uardado", action="guardar")
            if self.args.sondear_funciones:
                self.sondear_funciones()
                self.p("compilar con todas las funciones", "tia_hmi", r"errores: \d+", action="compilar")
            self.funciones_comprobadas()
            self.objetos_nuevos()
            self.dibujos_y_barras()
            self.p("guardar el muestrario", "tia_proyecto", "uardado", action="guardar")
            self.copias_maestras()
            self.p("bitácora", "tia_proyecto", "tia_hmi", action="bitacora")
            self.p("se guardó antes de importar", "tia_proyecto", "guardado antes de una importación HMI",
                   action="bitacora", limite=0)
            self.p("guardar antes de los tipos de variable", "tia_proyecto", "uardado", action="guardar")
            if self.conexion:
                self.tipos_de_variable()
            if self.args.funciones_pendientes:
                self.p("guardar antes de las funciones por confirmar", "tia_proyecto", "uardado", action="guardar")
                self.funciones_por_confirmar()
            self.p("guardar al final", "tia_proyecto", "uardado", action="guardar")
        finally:
            try:
                self.ej(proyecto.cerrar, self.s)
            finally:
                self.ej(self.s.desconectar)
                self.ctx.ejecutor.cerrar()
        return self.banco.cerrar("banco_hmi.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--base", type=Path, help="carpeta de un proyecto con un panel ya conectado al PLC")
    parser.add_argument("--conexion", default="HMI_Connection_1", help="nombre de la conexión HMI del proyecto base")
    parser.add_argument("--sondear-funciones", action="store_true",
                        help="lento: importar una a una todas las funciones de sistema de la ayuda")
    parser.add_argument("--pantalla", help="tamaño del panel del proyecto base, por ejemplo 480x272 (KTP400)")
    parser.add_argument("--funciones-pendientes", action="store_true",
                        help="probar las funciones de sistema cuya forma falta confirmar (un rechazo cierra TIA)")
    args = parser.parse_args()
    SALIDA.mkdir(parents=True, exist_ok=True)
    return BancoHmi(args).ejecutar()


if __name__ == "__main__":
    sys.exit(main())

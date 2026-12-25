"""Banco de hardware: arma en TIA Portal V17 real un proyecto con CPU + panel + equipo GSDML usando las herramientas.

    .venv\\Scripts\\python scripts\\banco_hardware.py [--interfaz] [--gsdml texto]

Recorre lo que hace un programador al dar de alta el hardware: catálogo, módulos, panel, equipo GSDML, subred, IP,
nombre PROFINET, sistema IO, tiempos PROFINET, protección del CPU, OB por clase y compilación de hardware.
Cada paso es una llamada a una herramienta del servidor y una comprobación del texto que devuelve.
El resultado queda en .pruebas/banco_hardware.json. El nombre del GSDML usado no se imprime ni se guarda.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for _flujo in (sys.stdout, sys.stderr):
    _flujo.reconfigure(encoding="utf-8", errors="replace")
PRUEBAS = RAIZ / ".pruebas"
os.environ["TIA_MCP_RUTAS_PERMITIDAS"] = str(PRUEBAS)
os.environ.setdefault("TIA_MCP_DIR_CONOCIMIENTO", str(PRUEBAS / "conocimiento"))

from tia_mcp.catalogo import gsdml  # noqa: E402
from tia_mcp.openness import proyecto  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

PROYECTO = "BancoHardware"
CPU = "6ES7 214-1BG40-0XB0"
MODULO_SENALES = "6ES7 223-1PL32-0XB0/V2.0"
PANEL = "6AV2 123-2GB03-0AX0/17.0.0.0"
EQUIPO = "Equipo_1"
TAGS = [{"nombre": "Banco_A", "tipo": "Bool", "direccion": "%M100.0"},
        {"nombre": "Banco_B", "tipo": "Bool", "direccion": "%M100.1"}]
LOGICA = [{"contacto": '"Banco_A"'}, {"bobina": '"Banco_B"'}]
OB_SCL = 'ORGANIZATION_BLOCK "OB_Arranque"\nBEGIN\n    "Banco_B" := FALSE;\nEND_ORGANIZATION_BLOCK\n'


class Banco:
    def __init__(self, servidor, ocultar: str) -> None:
        self._servidor, self._ocultar = servidor, ocultar
        self.resultados: dict[str, dict] = {}

    def paso(self, nombre: str, herramienta: str, espera: str, falla: bool = False, **argumentos) -> str:
        """Llama a la herramienta y comprueba que la respuesta contenga `espera` (expresión regular).

        `falla=True`: lo correcto es que la herramienta se niegue con un mensaje que contenga `espera`.
        """
        try:
            respuesta = asyncio.run(self._servidor.call_tool(herramienta, argumentos))
            contenido = respuesta[0] if isinstance(respuesta, tuple) else getattr(respuesta, "content", respuesta)
            texto = "\n".join(getattr(parte, "text", str(parte)) for parte in contenido)
        except Exception as e:
            texto = f"EXCEPCIÓN {type(e).__name__}: {e}"
        correcto = re.search(espera, texto, re.S) is not None and texto.startswith("EXCEPCIÓN") == falla
        visible = self._limpio(texto)
        self.resultados[nombre] = {"estado": "ok" if correcto else "fallo", "esperaba": espera,
                                   "respuesta": visible[:1500]}
        print(f"{'ok   ' if correcto else 'FALLO'} {nombre}: {visible[:300].replace(chr(10), ' | ')}", flush=True)
        return texto

    def _limpio(self, texto: str) -> str:
        return re.sub(re.escape(self._ocultar), "<GSDML>", texto, flags=re.I) if self._ocultar else texto


def _elegir_gsdml(filtro: str):
    """Primer GSDML instalado con cabecera (o el primero que contenga `filtro`); None si no hay ninguno."""
    candidatos = gsdml.buscar(filtro) if filtro else gsdml.instalados()
    return next((g for g in candidatos if g.cabeceras), None)


def _primera(texto: str, patron: str) -> int:
    return int(re.search(patron, texto).group(1))


def main() -> int:  # noqa: PLR0915  (guion lineal de pasos)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--gsdml", default="", help="texto para elegir el GSDML instalado (por defecto, el primero)")
    args = parser.parse_args()
    equipo = _elegir_gsdml(args.gsdml)
    servidor, ctx = crear_servidor()
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    banco = Banco(servidor, equipo.archivo if equipo else "")
    if (PRUEBAS / PROYECTO).exists():
        shutil.rmtree(PRUEBAS / PROYECTO)
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        ej(proyecto.crear, s, str(PRUEBAS), PROYECTO)
        p = banco.paso
        # ---------------------------------------------------------------- catálogo y CPU
        p("versiones del CPU", "tia_hardware", r"V4\.5", action="versiones", referencia=CPU)
        p("agregar CPU", "tia_hardware", "PLC_1", action="agregar_plc", nombre="PLC_1", referencia=f"{CPU}/V4.5")
        libres = p("posiciones libres", "tia_hardware", r"Rack_0: 2\.\.", action="posiciones", nombre="PLC_1")
        p("dónde cabe el módulo", "tia_hardware", "Rack_0", action="posiciones", nombre="PLC_1",
          referencia=MODULO_SENALES)
        p("módulo en posición inválida", "tia_red", "acepta", falla=True, action="insertar_modulo",
          dispositivo="PLC_1", identificador=MODULO_SENALES, modulo="DI16_DQ16", posicion=101)
        p("insertar módulo de señales", "tia_red", "insertado", action="insertar_modulo", dispositivo="PLC_1",
          identificador=MODULO_SENALES, modulo="DI16_DQ16", posicion=_primera(libres, r"Rack_0: (\d+)"))
        p("renombrar módulo", "tia_hardware", "DI16_DQ16 -> Tarjeta_Campo", action="cambiar_atributo",
          nombre="PLC_1", modulo="DI16_DQ16", atributo="Name", valor="Tarjeta_Campo")
        p("direcciones E/S", "tia_red", "Tarjeta_Campo", action="direcciones_io", dispositivo="PLC_1")
        # ---------------------------------------------------------------- red del PLC y panel
        p("subred del PLC", "tia_red", "PN/IE_1", action="subred", dispositivo="PLC_1")
        p("IP, máscara y router del PLC", "tia_red", r"192\.168\.0\.1", action="configurar", dispositivo="PLC_1",
          ip="192.168.0.1", mascara="255.255.255.0", nombre_profinet="plc-banco", router="192.168.0.254")
        p("quitar router", "tia_red", "UseRouter|router", action="configurar", dispositivo="PLC_1", router="no")
        p("agregar panel", "tia_red", "agregado", action="agregar_dispositivo", dispositivo="HMI_1",
          identificador=PANEL)
        p("subred del panel", "tia_red", "PN/IE_1", action="subred", dispositivo="HMI_1")
        p("IP del panel", "tia_red", r"192\.168\.0\.2", action="configurar", dispositivo="HMI_1", ip="192.168.0.2")
        # ---------------------------------------------------------------- equipo GSDML
        if equipo is None:
            banco.resultados["equipo GSDML"] = {"estado": "omitido", "respuesta": "No hay GSDML instalados en TIA."}
            print("OMITIDO equipo GSDML: no hay GSDML instalados en TIA.", flush=True)
        else:
            cabecera = equipo.cabeceras[0]
            p("listar GSDML", "tia_hardware", r"GSDML instalados", action="gsdml")
            p("detalle del GSDML", "tia_hardware", "identificador: GSD:", action="gsdml", filtro=equipo.archivo)
            p("agregar equipo GSDML", "tia_red", "agregado", action="agregar_dispositivo", dispositivo=EQUIPO,
              identificador=equipo.identificador("DAP", cabecera.id))
            p("asignar al PLC", "tia_red", "asignado a PLC_1", action="asignar_plc", dispositivo=EQUIPO,
              plc_destino="PLC_1")
            p("IP y nombre del equipo", "tia_red", r"192\.168\.0\.10", action="configurar", dispositivo=EQUIPO,
              ip="192.168.0.10", nombre_profinet="equipo-banco")
            p("atributos del equipo", "tia_hardware", r"conector_io\.PnDeviceNumber", action="atributos",
              nombre=EQUIPO)
            for atributo, valor, espera in (
                    ("conector_io.PnDeviceNumber", "7", "-> 7"),
                    ("conector_io.PnWatchdogFactor", "5", "-> 5"),
                    ("conector_io.PnUpdateTimeAutoCalculation", "no", "-> False"),
                    ("conector_io.PnUpdateTime", "8000000", "-> 8000000"),
                    ("conector_io.PnUpdateTimeAutoCalculation", "si", "-> True"),
                    ("Comment", "Equipo del banco", "-> Equipo del banco"),
                    ("Name", "Lector_1", "-> Lector_1")):
                p(f"cambiar {atributo} = {valor}", "tia_hardware", espera, action="cambiar_atributo",
                  nombre=EQUIPO, atributo=atributo, valor=valor)
            p("atributo fuera de la lista", "tia_hardware", "comprobados", falla=True, action="cambiar_atributo",
              nombre="Lector_1", atributo="nodo.IpProtocolSelection", valor="x")
            p("posiciones del equipo", "tia_hardware", "Posiciones libres", action="posiciones", nombre="Lector_1")
            p("dispositivos", "tia_hardware", "Lector_1.*equipo GSDML|equipo GSDML.*Lector_1", action="dispositivos")
        p("interfaces", "tia_red", "plc-banco", action="interfaces")
        p("identificadores de hardware", "tia_hardware", "Hw_Interface", action="identificadores",
          filtro="PROFINET")
        # ---------------------------------------------------------------- protección y compilación
        p("protección antes", "tia_hardware", "CPU PLC_1", action="proteccion")
        p("compilar hardware sin decidir protección", "tia_compilar", "Qué hacer", action="hardware")
        p("quitar protección", "tia_hardware", "acceso total", action="proteccion", valor="sin_proteccion")
        # ---------------------------------------------------------------- OB por clase
        p("ayuda de OB", "tia_programar", "CyclicInterrupt: OB30", action="ayuda_ob")
        p("tags", "tia_tags", "Banco_A", action="crear", tabla="Banco", nuevos=TAGS)
        p("OB cíclico en KOP cada 50 ms", "tia_programar", "cada 50 ms", action="crear_kop", compilar_despues=False,
          especificacion={"tipo": "OB", "nombre": "OB_Lazo", "tipo_ob": "CyclicInterrupt", "tiempo_ciclo_ms": 50,
                          "redes": [{"titulo": "copia", "logica": LOGICA}]})
        p("reimportar el OB conserva número y ciclo", "tia_programar", "cada 50 ms", action="crear_kop",
          compilar_despues=False,
          especificacion={"tipo": "OB", "nombre": "OB_Lazo", "tipo_ob": "CyclicInterrupt", "tiempo_ciclo_ms": 50,
                          "redes": [{"titulo": "copia otra vez", "logica": LOGICA}]})
        p("OB de arranque vacío en SCL", "tia_programar", "OB100 de clase Startup", action="crear_ob",
          especificacion={"nombre": "OB_Arranque", "tipo_ob": "Startup"})
        p("código SCL al OB de arranque", "tia_programar", "Importado", action="importar_scl", codigo=OB_SCL)
        p("cambiar el ciclo de un OB existente", "tia_programar", "cada 20 ms", action="crear_ob",
          especificacion={"nombre": "OB_Lazo", "tiempo_ciclo_ms": 20, "desfase_ms": 5})
        p("clase que no existe", "tia_programar", "no es una clase de OB", falla=True, action="crear_ob",
          especificacion={"nombre": "OB_Mal", "tipo_ob": "ProgrammingError"})
        p("contraseñas no pasan por el servidor", "tia_hardware", "la pone el usuario", falla=True,
          action="proteccion", valor="MiClave123")
        p("listar OB con su clase", "tia_bloques", r"OB_Arranque.*clase=Startup", action="listar", filtro="OB_")
        p("listar ciclo", "tia_bloques", r"OB_Lazo.*ciclo_ms=20", action="listar", filtro="OB_Lazo")
        p("compilar software", "tia_compilar", "errores: 0", action="software")
        p("compilar hardware", "tia_compilar", "Hardware de PLC_1.*errores: 0", action="hardware")
        p("guardar", "tia_proyecto", "uardado", action="guardar")
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    PRUEBAS.mkdir(exist_ok=True)
    (PRUEBAS / "banco_hardware.json").write_text(json.dumps(banco.resultados, ensure_ascii=False, indent=1),
                                                 encoding="utf-8")
    fallos = [n for n, r in banco.resultados.items() if r["estado"] == "fallo"]
    print(f"\n{len(banco.resultados) - len(fallos)} de {len(banco.resultados)} pasos correctos."
          + (f" FALLAN: {', '.join(fallos)}" if fallos else ""), flush=True)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

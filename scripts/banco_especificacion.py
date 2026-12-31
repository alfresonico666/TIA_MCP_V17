"""Banco de `tia_especificacion`: genera en TIA Portal V17 real el proyecto del ejemplo del repo, etapa por etapa.

    .venv\\Scripts\\python scripts\\banco_especificacion.py [--interfaz]

Usa `ejemplos\\estacion\\especificacion.yaml`: valida, enseña el plan, hace las etapas de hardware, variables y
programa (cada una compila) y comprueba que repetir una etapa no duplica nada. La etapa de HMI con variables
necesita un panel con conexión HMI: aquí se comprueba que sin confirmarla no se importa nada, y se genera una
pantalla sin variables en el panel recién agregado. El resultado queda en .pruebas/banco_especificacion.json.
"""
from __future__ import annotations

import argparse
import sys

from banco_comun import PRUEBAS, RAIZ, Banco, preparar_entorno, proyecto_limpio

preparar_entorno()

from openpyxl import Workbook  # noqa: E402

from tia_mcp.openness import proyecto  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

PROYECTO = "BancoEspecificacion"
EJEMPLO = RAIZ / "ejemplos" / "estacion" / "especificacion.yaml"
SOLO_PANTALLA = """plc: {nombre: PLC_1}
hmi:
  panel: HMI_1
  pantallas:
    - nombre: Banco
      numero: 2
      objetos:
        - {tipo: texto, nombre: Titulo, x: 8, y: 4, ancho: 464, alto: 32, texto: BANCO}
"""
NO_COMPILA = """plc: {nombre: PLC_1}
bloques:
  - scl: |
      FUNCTION_BLOCK "FB_Banco_Roto"
      { S7_Optimized_Access := 'TRUE' }
      VERSION : 0.1
         VAR_OUTPUT
            Salida : Bool;
         END_VAR

      BEGIN
          #Salida := "Variable_Que_No_Existe";
      END_FUNCTION_BLOCK
"""


def _lista_es() -> str:
    """Una lista de E/S como las de taller: título arriba, cabecera en la tercera fila, direcciones sin '%'."""
    libro = Workbook()
    for fila in (["Lista de E/S del banco"], [], ["Símbolo", "Dirección", "Descripción"],
                 ["PB_Banco", "I1.0", "Pulsador"], ["KM_Banco", "Q1.0", "Contactor"], ["Reserva", "libre", None]):
        libro.active.append(fila)
    ruta = PRUEBAS / "banco_lista_es.xlsx"
    libro.save(ruta)
    return str(ruta)


def _archivo(nombre: str, contenido: str) -> str:
    ruta = PRUEBAS / nombre
    ruta.write_text(contenido, encoding="utf-8")
    return str(ruta)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    args = parser.parse_args()
    servidor, ctx = crear_servidor()
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    banco, ejemplo = Banco(servidor), str(EJEMPLO)
    proyecto_limpio(PROYECTO)
    PRUEBAS.mkdir(exist_ok=True)
    p = banco.paso
    # ---------------------------------------------------------------- sin TIA
    p("ayuda", "tia_especificacion", "especificacion: 1", action="ayuda")
    p("leer la lista de E/S", "tia_especificacion", r"2 señales.*%Q1\.0.*NO LEÍDA", action="leer_excel",
      archivo=_lista_es())
    p("validar el ejemplo", "tia_especificacion", "Especificación válida.*9 bloques y tipos", action="validar",
      archivo=ejemplo)
    p("plan del ejemplo", "tia_especificacion", r"Etapa programa \(9 pasos", action="plan", archivo=ejemplo)
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        ej(proyecto.crear, s, str(PRUEBAS), PROYECTO)
        # ---------------------------------------------------------------- hardware
        p("hardware: crea y pide decidir la protección", "tia_especificacion", r"✔ 4\. interfaz de 'HMI_1'.*Qué hacer",
          action="generar", archivo=ejemplo, etapa="hardware")
        p("decidir la protección", "tia_hardware", "acceso total", action="proteccion", nombre="PLC_1",
          valor="sin_proteccion")
        p("hardware: repetir no duplica y compila", "tia_especificacion",
          r"Ya estaba en el proyecto.*Ya estaba en el proyecto.*errores: 0.*ETAPA TERMINADA: hardware",
          action="generar", archivo=ejemplo, etapa="hardware")
        # ---------------------------------------------------------------- variables y programa
        p("variables", "tia_especificacion", r"5 nuevas.*T_MAX_SUJECION.*errores: 0.*ETAPA TERMINADA: variables",
          action="generar", archivo=ejemplo, etapa="variables")
        p("programa", "tia_especificacion", r"✔ 9\. bloque KOP: Main.*errores: 0.*ETAPA TERMINADA: programa",
          action="generar", archivo=ejemplo, etapa="programa")
        p("programa: repetir la etapa", "tia_especificacion", r"Ya estaba en el PLC.*errores: 0.*ETAPA TERMINADA",
          action="generar", archivo=ejemplo, etapa="programa")
        p("informe", "tia_especificacion", r"Señales: 8 de 8.*Constantes: 1 de 1.*Bloques y tipos: 9 de 9.*errores: 0",
          action="informe", archivo=ejemplo)
        p("llamadas del OB1", "tia_analisis", "FB_Banda.*FB_Sujecion.*FB_Vigilancia", action="arbol")
        # ---------------------------------------------------------------- HMI
        p("variables HMI sin confirmar la conexión", "tia_especificacion", "conexion_confirmada=true", falla=True,
          action="generar", archivo=ejemplo, etapa="hmi")
        p("pantalla sin variables en el panel nuevo", "tia_especificacion", r"✔ 1\. pantalla 'Banco'",
          action="generar", archivo=_archivo("banco_solo_pantalla.yaml", SOLO_PANTALLA), etapa="hmi")
        # ---------------------------------------------------------------- lo que no compila se dice
        p("un bloque que no compila", "tia_especificacion", "ETAPA CON ERRORES DE COMPILACIÓN: programa",
          action="generar", archivo=_archivo("banco_no_compila.yaml", NO_COMPILA), etapa="programa")
        p("guardar", "tia_proyecto", "uardado", action="guardar")
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    return banco.cerrar("banco_especificacion.json")


if __name__ == "__main__":
    sys.exit(main())

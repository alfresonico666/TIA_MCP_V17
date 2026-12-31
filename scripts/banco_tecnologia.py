"""Banco de tecnología y librerías: reguladores, ejes y librerías contra TIA Portal V17.

    .venv\\Scripts\\python scripts\\banco_tecnologia.py [--libreria <ruta de la librería .al17>] [--interfaz]

Comprueba que un regulador y un eje se crean sin indicar la versión, que sus parámetros se leen y se cambian con
cada clase de valor (sí/no, entero, real) y qué dice TIA al compilar con el eje. La librería del proyecto se
prueba siempre: guardar un bloque como copia maestra y volver a copiarlo. Con --libreria se abre además esa
librería global en solo lectura, se lista, se copia uno de sus elementos al PLC y se compila.

Deja en .pruebas/tecnologia la lista completa de parámetros de cada objeto (los nombres que usa Openness).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from banco_comun import FIRMWARE, PRUEBAS, Banco, preparar_entorno, proyecto_limpio

preparar_entorno()

from tia_mcp.openness import proyecto  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

PROYECTO = "BancoTecnologia"
CPU = "6ES7 214-1AG40-0XB0"       # DC/DC/DC: un tren de pulsos necesita salidas a transistor, no de relé
SALIDA = PRUEBAS / "tecnologia"
FC_SUMA = ('FUNCTION "FC_Banco_Suma" : Int\nVAR_INPUT\n    A : Int;\n    B : Int;\nEND_VAR\nBEGIN\n'
           '    #FC_Banco_Suma := #A + #B;\nEND_FUNCTION\n')
_ENTERO = re.compile(r"-?\d+")
_REAL = re.compile(r"-?\d+[.,]\d+(E[+-]?\d+)?", re.I)


def _parametros(banco: Banco, objeto: str) -> dict[str, str]:
    """Todos los parámetros de un objeto, y la lista guardada en .pruebas/tecnologia para consultarla."""
    texto = banco.paso(f"parámetros de {objeto}", "tia_tecnologia", r" = ", action="parametros", nombre=objeto,
                       limite=0)
    SALIDA.mkdir(parents=True, exist_ok=True)
    (SALIDA / f"parametros_{objeto}.txt").write_text(texto, encoding="utf-8")
    return {nombre: valor for nombre, _, valor in (linea.strip().partition(" =") for linea in texto.splitlines()
                                                   if " = " in linea) for valor in [valor.strip()]}


def _escribir_de_cada_clase(banco: Banco, objeto: str, parametros: dict[str, str]) -> None:
    """Cambia un parámetro de cada clase de valor y lo deja como estaba. Prueba candidatos hasta que TIA acepta uno."""
    clases = {"sí/no": lambda v: v in ("True", "False"), "entero": lambda v: bool(_ENTERO.fullmatch(v)),
              "real": lambda v: bool(_REAL.fullmatch(v))}
    nuevo = {"sí/no": lambda v: v != "True", "entero": lambda v: int(v) + 1,
             "real": lambda v: float(v.replace(",", ".")) + 0.5}
    for clase, es_de_la_clase in clases.items():
        candidatos = [(n, v) for n, v in parametros.items() if es_de_la_clase(v)][:12]
        hecho = False
        for nombre, valor in candidatos:
            respuesta = banco.paso(f"{objeto}: probar {clase} en {nombre}", "tia_tecnologia", r"->|NO CAMBIADO",
                                   action="escribir_parametro", nombre=objeto, parametro=nombre,
                                   valor=nuevo[clase](valor))
            if "->" in respuesta and "NO CAMBIADO" not in respuesta:
                banco.paso(f"{objeto}: devolver {nombre}", "tia_tecnologia", "->", action="escribir_parametro",
                           nombre=objeto, valores={nombre: valor})
                hecho = True
                break
        banco.anotar(f"{objeto}: se cambia un parámetro {clase}", hecho,
                     f"{len(candidatos)} candidatos" if candidatos else "el objeto no tiene parámetros de esa clase")


def _primer_bloque(texto: str) -> str | None:
    """Ruta del primer bloque de programa de una librería (tipo de bloque, o copia maestra de un FC o un FB)."""
    for linea in texto.splitlines():
        if re.search(r"\[CodeBlock;|: (FC|FB)\]", linea):
            return linea.split("  ")[2].strip()
    return None


def _libreria_global(banco: Banco, archivo: str, elemento: str | None) -> None:
    p, nombre = banco.paso, Path(archivo).stem
    p("abrir en solo lectura", "tia_libreria", "solo lectura|ya estaba abierta", action="abrir", ruta=archivo)
    listado = p("contenido", "tia_libreria", r"copias maestras y \d+ tipos", action="contenido", libreria=nombre,
                limite=0)
    SALIDA.mkdir(parents=True, exist_ok=True)
    (SALIDA / "contenido_libreria.txt").write_text(listado, encoding="utf-8")
    elemento = elemento or _primer_bloque(listado)
    if elemento:
        p(f"copiar {elemento}", "tia_libreria", "creado en el PLC|copiado", action="copiar", libreria=nombre,
          elemento=elemento, carpeta="De_Libreria_Global")
        p("el bloque de la librería compila", "tia_compilar", r"errores: 0", action="bloque",
          nombre=elemento.rsplit("/", 1)[-1])
    else:
        banco.omitir("copiar de la librería global", "no se encontró un bloque en su contenido")
    tipo = next((linea.split("  ")[2].strip() for linea in listado.splitlines()
                 if linea.startswith("  tipo  ") and "[CodeBlock;" in linea and linea.count("/") >= 2), None)
    if tipo:
        p(f"instanciar el tipo {tipo}", "tia_libreria", "creado|instancia", action="copiar", libreria=nombre,
          elemento=tipo, carpeta="De_Libreria_Global")
        p("el tipo instanciado compila", "tia_compilar", r"errores: 0", action="bloque",
          nombre=tipo.rsplit("/", 1)[-1])
    else:
        banco.omitir("instanciar un tipo de la librería global", "no trae tipos de bloque")
    p("cerrar la librería", "tia_libreria", "cerrada", action="cerrar", libreria=nombre)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--libreria", help="archivo .al17 de una librería global (se abre en solo lectura)")
    parser.add_argument("--elemento", help="elemento de esa librería que se copia (por defecto, su primer bloque)")
    args = parser.parse_args()
    servidor, ctx = crear_servidor()
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    banco = Banco(servidor)
    proyecto_limpio(PROYECTO)
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        ej(proyecto.crear, s, str(PRUEBAS), PROYECTO)
        p = banco.paso
        p("CPU", "tia_hardware", "PLC_1", action="agregar_plc", nombre="PLC_1", referencia=f"{CPU}/{FIRMWARE}")
        # ---------------------------------------------------------------- objetos tecnológicos
        p("tipos", "tia_tecnologia", r"TO_PositioningAxis.*V\d", action="tipos")
        p("regulador sin indicar versión", "tia_tecnologia", r"creado \(V", action="crear", nombre="PID_Nivel",
          tipo="PID_Compact")
        p("eje sin indicar versión", "tia_tecnologia", r"creado \(V", action="crear", nombre="Eje_X",
          tipo="TO_PositioningAxis")
        p("tabla de órdenes sin indicar versión", "tia_tecnologia", r"creado \(V", action="crear", nombre="Tabla_X",
          tipo="TO_CommandTable")
        p("listar", "tia_tecnologia", r"PID_Nivel.*PID_Compact.*Eje_X|Eje_X.*PID_Nivel.*PID_Compact", action="listar")
        p("nombre repetido", "tia_tecnologia", "Ya existe", falla=True, action="crear", nombre="Eje_X",
          tipo="TO_PositioningAxis")
        for objeto in ("PID_Nivel", "Eje_X"):
            _escribir_de_cada_clase(banco, objeto, _parametros(banco, objeto))
        p("parámetro que no existe", "tia_tecnologia", "NO CAMBIADO", action="escribir_parametro", nombre="Eje_X",
          parametro="No.Existe", valor=1)
        p("un eje nuevo no compila (lo que diga TIA)", "tia_compilar", r"errores: \d+", action="software")
        p("generador de pulsos del eje", "tia_tecnologia", r"Actor\.Type: .* -> 2.*Pulse_1", action="generador_pulsos",
          nombre="Eje_X", generador=1)
        p("generador fuera de rango", "tia_tecnologia", "va de 1 a 4", falla=True, action="generador_pulsos",
          nombre="Eje_X", generador=5)
        p("generador en un regulador", "tia_tecnologia", "no es un eje", falla=True, action="generador_pulsos",
          nombre="PID_Nivel", generador=1)
        p("el eje compila sin pasos manuales", "tia_compilar", r"errores: 0", action="software")
        # ---------------------------------------------------------------- librería del proyecto
        p("bloque de prueba", "tia_programar", "Importado", action="importar_scl", codigo=FC_SUMA)
        p("guardar como copia maestra", "tia_libreria", "guardada", action="guardar", nombre="FC_Banco_Suma",
          carpeta="Banco")
        p("contenido de la librería del proyecto", "tia_libreria", r"copia maestra  Banco/FC_Banco_Suma",
          action="contenido", libreria="proyecto")
        p("copiar sobre un bloque que ya existe", "tia_libreria", "ya tiene el bloque", falla=True, action="copiar",
          libreria="proyecto", elemento="FC_Banco_Suma")
        p("borrar el bloque", "tia_programar", "borrado", action="borrar_bloque", nombre="FC_Banco_Suma")
        p("copiar desde la librería", "tia_libreria", "copiado", action="copiar", libreria="proyecto",
          elemento="Banco/FC_Banco_Suma", carpeta="Desde_Libreria")
        p("el bloque copiado compila", "tia_compilar", r"errores: 0", action="bloque", nombre="FC_Banco_Suma")
        # ---------------------------------------------------------------- librerías globales
        p("librerías globales", "tia_libreria", "Librerías globales", action="globales")
        if args.libreria:
            _libreria_global(banco, args.libreria, args.elemento)
        else:
            banco.omitir("librería global", "repetir con --libreria <archivo .al17> (por ejemplo, la LGF)")
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    return banco.cerrar("banco_tecnologia.json")


if __name__ == "__main__":
    sys.exit(main())

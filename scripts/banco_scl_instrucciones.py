"""Banco SCL: compila en TIA Portal V17 real una llamada por cada instrucción de librería de S7-1200.

    .venv\\Scripts\\python scripts\\banco_scl_instrucciones.py [--interfaz] [--solo RDREC,WRREC] [--fallidas]
                                                              [--simular]

Para cada instrucción de la paleta que admite SCL y cuya tabla de parámetros está en la ayuda instalada, genera
un FB con la llamada completa (`catalogo.esqueleto.bloque_de_prueba`), lo importa y lo compila. La ayuda documenta
varias versiones de algunas instrucciones: se prueba cada una. Si ninguna compila tal cual, se usa lo que responde
TIA para corregir y reintentar:

    "The formal parameter 'X' is invalid"   → la versión de esta CPU no tiene ese parámetro: se quita (queda anotado)
    "Data type T is not allowed here"       → ese tipo solo se admite como parámetro del bloque: se declara así

El resultado queda en `src/tia_mcp/catalogo/verificacion_scl_v17.json` (lo consulta `tia_instrucciones`) y el
código de cada bloque en `.pruebas/scl_instrucciones/`. `--solo` y `--fallidas` (las que fallaron la última vez)
actualizan solo esas entradas. Con `--simular` se escriben los bloques sin abrir TIA.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for _flujo in (sys.stdout, sys.stderr):
    _flujo.reconfigure(encoding="utf-8", errors="replace")
PRUEBAS = RAIZ / ".pruebas"
os.environ["TIA_MCP_RUTAS_PERMITIDAS"] = str(PRUEBAS)
os.environ.setdefault("TIA_MCP_DIR_CONOCIMIENTO", str(PRUEBAS / "conocimiento"))

from tia_mcp.catalogo import ayuda, esqueleto, paleta, verificacion_scl  # noqa: E402
from tia_mcp.configuracion import Configuracion  # noqa: E402
from tia_mcp.openness import bloques, hardware, proyecto  # noqa: E402
from tia_mcp.openness.compilacion import compilar  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

CPU = "6ES7 214-1BG40-0XB0/V4.5"
PROYECTO = "BancoSclInstrucciones"
SALIDA = PRUEBAS / "scl_instrucciones"
INTENTOS = 5
_PARAMETRO_INVALIDO = re.compile(r"The formal parameter '(\w+)' is invalid")
_TIPO_NO_PERMITIDO = re.compile(r"Data type (\w+) is not allowed here")
_NO_ES_FUNCION = re.compile(r"Invalid function")


def instrucciones_a_probar(dir_tia: Path) -> tuple[dict[str, dict], dict[str, str]]:
    """(instrucciones a probar, instrucciones sin tabla de parámetros con el motivo)."""
    probar: dict[str, dict] = {}
    sin_tabla: dict[str, str] = {}
    for instruccion in paleta.instrucciones(dir_tia):
        if "SCL" not in instruccion.lenguajes or not (instruccion.clase or instruccion.paleta != "basicas"):
            continue                                  # operaciones básicas: sintaxis propia de SCL, no una llamada
        paginas = ayuda.candidatas(dir_tia, instruccion.nombre)
        clave = instruccion.nombre.upper()
        if not paginas:
            sin_tabla[clave] = f"{instruccion.paleta}: la ayuda instalada no trae su tabla de parámetros"
            continue
        probar[clave] = {"nombre": instruccion.nombre, "paleta": instruccion.paleta, "paginas": paginas,
                         "con_instancia": esqueleto.es_bloque_con_instancia(instruccion.clase),
                         "sin_clase": not instruccion.clase}
    return probar, sin_tabla


def compilar_llamada(ctx, clave: str, dato: dict) -> dict:
    """Estado, detalle, página y parámetros omitidos de la llamada de una instrucción.

    Si la paleta no dice si es FB o función y TIA responde que el nombre no es una función, se prueba con
    instancia; cuando así compila, el resultado lleva `instancia`.
    """
    resultado = _con_cada_pagina(ctx, clave, dato)
    if resultado["estado"] != "ok" and dato["sin_clase"] and _NO_ES_FUNCION.search(resultado["detalle"]):
        como_fb = _con_cada_pagina(ctx, clave, {**dato, "con_instancia": True})
        if como_fb["estado"] == "ok":
            return {**como_fb, "instancia": True}
    return resultado


def _con_cada_pagina(ctx, clave: str, dato: dict) -> dict:
    """Primero cada versión documentada tal cual; solo si ninguna compila se permite quitar los parámetros que
    TIA rechaza. Si nada compila queda el resultado de la descripción más probable (la primera)."""
    primero: dict = {}
    for quitar_invalidos in (False, True):
        for pagina in dato["paginas"]:
            resultado = _con_esta_pagina(ctx, clave, dato, pagina, quitar_invalidos)
            if resultado["estado"] == "ok":
                return resultado
            primero = primero or resultado
    return primero


def _con_esta_pagina(ctx, clave: str, dato: dict, pagina, quitar_invalidos: bool) -> dict:
    parametros = esqueleto.de_llamada(pagina.parametros)
    omitidos: list[str] = []
    como_parametro: set[str] = set()
    resultado: dict = {}
    for _ in range(INTENTOS):
        codigo = esqueleto.bloque_de_prueba(f"SCL_{clave}"[:60], dato["nombre"],
                                            [p for p in parametros if p.nombre not in omitidos],
                                            dato["con_instancia"], frozenset(como_parametro))
        (SALIDA / f"{clave}.scl").write_text(codigo, encoding="utf-8")
        errores = _importar_y_compilar(ctx, f"SCL_{clave}"[:60], codigo)
        resultado = {"estado": "falla" if errores else "ok", "detalle": " | ".join(errores)[:500],
                     "pagina": pagina.referencia}
        if not errores:
            if omitidos:
                resultado["omitidos"] = omitidos
            break
        texto = " | ".join(errores)
        tipos = {t.upper() for t in _TIPO_NO_PERMITIDO.findall(texto)} - como_parametro
        sobran = [n for n in dict.fromkeys(_PARAMETRO_INVALIDO.findall(texto)) if n not in omitidos]
        if tipos:
            como_parametro |= tipos
        elif sobran and quitar_invalidos and 2 * (len(omitidos) + len(sobran)) < len(parametros):
            omitidos += sobran                         # quitar la mitad o más ya no verifica esa tabla
        else:
            break
    return resultado


def _importar_y_compilar(ctx, bloque: str, codigo: str) -> list[str]:
    """Errores que da TIA (lista vacía = importa y compila)."""
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    try:
        ej(lambda: ctx.programador.importar_scl(hardware.plc(s), codigo, None, False, False))
        compilacion = ej(lambda: compilar(s, bloques.buscar(hardware.plc(s), bloque)))
    except Exception as e:                             # TIA rechazó la fuente (tipo desconocido, sintaxis...)
        return [re.sub(r"\s+", " ", str(e)).split(" en Siemens.Engineering")[0][-500:]]
    errores = list(dict.fromkeys(m.texto for m in compilacion.mensajes if m.gravedad == "Error"))
    return [e for e in errores if not e.startswith("Compiling finished")] or errores


def _anteriores() -> dict:
    if not verificacion_scl.RUTA.exists():
        return {}
    return json.loads(verificacion_scl.RUTA.read_text(encoding="utf-8")).get("instrucciones", {})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--solo", default="")
    parser.add_argument("--fallidas", action="store_true")
    parser.add_argument("--simular", action="store_true")
    args = parser.parse_args()
    solo = {n.strip().upper() for n in args.solo.split(",") if n.strip()}
    anteriores = _anteriores()
    if args.fallidas:
        solo |= {clave for clave, r in anteriores.items() if r.get("estado") != "ok"}
    parcial = bool(solo) or args.fallidas
    probar, sin_tabla = instrucciones_a_probar(Configuracion.desde_entorno().dir_tia)
    if parcial:
        probar = {clave: dato for clave, dato in probar.items() if clave in solo}
    SALIDA.mkdir(parents=True, exist_ok=True)
    print(f"{len(probar)} instrucciones a compilar; {len(sin_tabla)} sin tabla de parámetros.", flush=True)
    if args.simular:
        for clave, dato in probar.items():
            (SALIDA / f"{clave}.scl").write_text(esqueleto.bloque_de_prueba(
                f"SCL_{clave}"[:60], dato["nombre"], dato["paginas"][0].parametros, dato["con_instancia"]),
                encoding="utf-8")
        return 0

    _, ctx = crear_servidor()
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    if (PRUEBAS / PROYECTO).exists():
        shutil.rmtree(PRUEBAS / PROYECTO)
    resultados: dict[str, dict] = {}
    inicio = time.time()
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        ej(proyecto.crear, s, str(PRUEBAS), PROYECTO)
        ej(hardware.agregar_plc, s, "PLC_1", CPU)
        for clave, dato in probar.items():
            resultado = resultados[clave] = compilar_llamada(ctx, clave, dato)
            print(f"{resultado['estado']:6} {dato['paleta']:12} {dato['nombre']:24} "
                  f"{'sin ' + ','.join(resultado['omitidos']) + ' ' if resultado.get('omitidos') else ''}"
                  f"{'con instancia ' if resultado.get('instancia') else ''}{resultado['detalle'][:230]}", flush=True)
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    todos = {**anteriores, **resultados} if parcial else resultados
    completo = {"cpu": CPU, "sin_tabla": dict(sorted(sin_tabla.items())), "instrucciones": dict(sorted(todos.items()))}
    verificacion_scl.RUTA.write_text(json.dumps(completo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    fallos = [clave for clave, r in resultados.items() if r["estado"] != "ok"]
    print(f"\n{len(resultados) - len(fallos)} de {len(resultados)} llamadas SCL compilan en TIA "
          f"({time.time() - inicio:.0f} s). Fallan {len(fallos)}: {', '.join(fallos)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

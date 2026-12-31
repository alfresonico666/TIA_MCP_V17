"""Banco FUP: importa y compila en TIA Portal V17 real un bloque FUP por cada patrón de uso.

    .venv\\Scripts\\python scripts\\banco_fup.py [--interfaz] [--solo retencion,flanco]

Cada caso es un FB con una sola red generada por `simaticml.kop.fup` (misma especificación JSON que KOP).
El resultado queda en .pruebas/banco_fup.json y el XML que exporta TIA en .pruebas/fup_export.
"""
from __future__ import annotations

import argparse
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

from tia_mcp.openness import bloques, hardware, proyecto  # noqa: E402
from tia_mcp.openness.compilacion import compilar  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

CPU = "6ES7 214-1BG40-0XB0/V4.5"
SALIDA = PRUEBAS / "fup_export"

FC_AUX = {"tipo": "FC", "nombre": "FC_Banco_Aux", "interfaz": {
    "Input": [{"nombre": "A", "tipo": "Bool"}], "Output": [{"nombre": "B", "tipo": "Bool"}]},
    "redes": [{"titulo": "copia", "logica": [{"contacto": "#A"}, {"bobina": "#B"}]}]}

INTERFAZ = {
    "Input": [{"nombre": n, "tipo": "Bool"} for n in ("Marcha", "Paro", "Falla", "Pulsador", "Reset", "Auto")]
    + [{"nombre": "Nivel", "tipo": "Int"}, {"nombre": "Csg_Auto", "tipo": "Real"}],
    "Output": [{"nombre": n, "tipo": "Bool"} for n in ("Motor", "Pulso", "Listo", "Alto", "Piloto", "Bocina", "Aux")]
    + [{"nombre": "Csg", "tipo": "Real"}, {"nombre": "Suma", "tipo": "Int"}],
    "Static": [{"nombre": "Pulsador_Ant", "tipo": "Bool"}, {"nombre": "Memoria", "tipo": "Bool"},
               {"nombre": "Enclavada", "tipo": "Bool"}, {"nombre": "T_Espera", "tipo": "TON_TIME"},
               {"nombre": "C_Piezas", "tipo": "CTU_INT"}, {"nombre": "Paso", "tipo": "UInt"}]}

_TON = {"caja": "TON", "instancia": "#T_Espera", "entradas": {"PT": "T#2s"}}
_ADD = {"caja": "ADD", "entradas": {"in1": "#Nivel", "in2": "1"}, "salidas": {"out": "#Suma"}}
_LLAMADA = {"llamar": "FC_Banco_Aux", "parametros": {"A": "#Marcha", "B": "#Aux"}}
_FLANCO = {"flanco": "P", "operando": "#Pulsador", "memoria": "#Pulsador_Ant"}

CASOS: dict[str, object] = {
    "retencion": [{"paralelo": [{"contacto": "#Marcha"}, {"contacto": "#Motor"}]},
                  {"contacto": "#Paro", "negado": True}, {"contacto": "#Falla", "negado": True}, {"bobina": "#Motor"}],
    "directo": [{"contacto": "#Marcha"}, {"bobina": "#Motor"}],
    "directo_negado": [{"contacto": "#Paro", "negado": True}, {"bobina": "#Motor"}],
    "bobina_negada": [{"contacto": "#Marcha"}, {"bobina": "#Aux", "negada": True}],
    "not": [{"contacto": "#Marcha"}, {"contacto": "#Auto"}, {"not": True}, {"bobina": "#Aux"}],
    "not_y_mas": [{"contacto": "#Marcha"}, {"contacto": "#Auto"}, {"not": True}, {"contacto": "#Reset"},
                  {"bobina": "#Aux"}],
    "not_tras_temporizador": [{"contacto": "#Motor"}, _TON, {"not": True}, {"bobina": "#Listo"}],
    "paralelo_negado": [{"paralelo": [{"contacto": "#Marcha", "negado": True},
                                      [{"contacto": "#Auto"}, {"contacto": "#Reset", "negado": True}]]},
                        {"bobina": "#Aux"}],
    "flanco": [_FLANCO, {"bobina": "#Pulso"}],
    "flanco_con_condicion": [{"contacto": "#Auto"}, {**_FLANCO, "flanco": "N"}, {"bobina": "#Pulso"}],
    "p_trig": [{"contacto": "#Pulsador"}, {"caja": "P_TRIG", "entradas": {"bit": "#Pulsador_Ant"}},
               {"bobina": "#Pulso"}],
    "bobina_flanco": [{"contacto": "#Pulsador"}, {"bobina_flanco": "P", "operando": "#Pulso",
                                                  "memoria": "#Pulsador_Ant"}],
    "temporizador": [{"contacto": "#Motor"}, _TON, {"bobina": "#Listo"}],
    "temporizador_sin_condicion": [_TON, {"bobina": "#Listo"}],
    "bobina_temporizador": [{"contacto": "#Motor"}, {"bobina_temporizador": "TON", "instancia": "#T_Espera",
                                                     "tiempo": "T#2s"}],
    "comparador": [{"comparar": ["#Nivel", ">", "50"], "tipo": "Int"}, {"contacto": "#Auto"}, {"bobina": "#Alto"}],
    "comparador_solo": [{"comparar": ["#Nivel", ">=", "50"], "tipo": "Int"}, {"bobina": "#Alto"}],
    "rango": [{"caja": "IN_RANGE", "entradas": {"min": "10", "in": "#Nivel", "max": "90"}}, {"bobina": "#Alto"}],
    "set": [{"contacto": "#Falla"}, {"set": "#Enclavada"}],
    "reset": [{"contacto": "#Reset"}, {"reset": "#Enclavada"}],
    "sr": [{"contacto": "#Falla"}, {"caja": "SR", "entradas": {"r1": "#Reset", "operand": "#Memoria"}},
           {"bobina": "#Aux"}],
    "move_condicionado": [{"contacto": "#Auto"}, {"caja": "MOVE", "entradas": {"in": "#Csg_Auto"},
                                                  "salidas": {"out1": "#Csg"}}],
    "suma_sin_condicion": _ADD,
    "suma_con_eno": [{"contacto": "#Auto"}, {**_ADD, "eno": True}, {"bobina": "#Aux"}],
    "derivar": [{"contacto": "#Enclavada"}, {"contacto": "#Auto"}, {"derivar": [
        {"bobina": "#Piloto"}, [{"contacto": "#Reset", "negado": True}, {"bobina": "#Bocina"}]]}],
    "bobinas_en_cadena": [{"contacto": "#Marcha"}, {"contacto": "#Auto"}, {"bobina": "#Piloto"},
                          {"bobina": "#Bocina"}],
    "contador": [{"contacto": "#Pulso"}, {"caja": "CTU", "instancia": "#C_Piezas",
                                          "entradas": {"R": "#Reset", "PV": "10"}}],
    "llamada_sin_condicion": _LLAMADA,
    "llamada_condicionada": [{"contacto": "#Auto"}, _LLAMADA],
    "bobina_sin_condicion": {"bobina": "#Aux"},
    "retorno": [{"contacto": "#Falla"}, {"retornar": True}],
    "paralelo_con_caja": [{"contacto": "#Auto"}, {"paralelo": [[{"contacto": "#Marcha"}, _TON],
                                                               {"contacto": "#Motor"}]}, {"bobina": "#Listo"}],
    "salto": [{"contacto": "#Falla"}, {"saltar": "FIN"}],
    "salto_si_no": [{"contacto": "#Auto"}, {"contacto": "#Marcha"}, {"saltar_si_no": "FIN"}],
    "salto_por_lista": [{"contacto": "#Auto"}, {"saltar_lista": "#Paso", "destinos": ["P0", "P1", "FIN"]}],
    "salto_por_lista_siempre": {"saltar_lista": "#Paso", "destinos": ["P0", "P1"]},
    "salto_por_comparacion": [{"contacto": "#Auto"}, {"saltar_segun": "#Nivel", "tipo": "Int", "si_no": "FIN",
                                                      "casos": [["==", "5", "P0"], [">", "10", "P1"]]}],
    "salto_por_comparacion_siempre": {"saltar_segun": "#Csg_Auto", "tipo": "Real", "si_no": "P0",
                                      "casos": [[">", "2.5", "P1"], ["<=", "-1.0", "FIN"]]},
}

# Las redes a las que saltan los casos `salto_*`: cada etiqueta, en su red.
DESTINOS = [{"titulo": f"Destino {etiqueta}", "etiqueta": etiqueta,
             "logica": [{"contacto": "#Reset"}, {"bobina": salida}]}
            for etiqueta, salida in (("P0", "#Piloto"), ("P1", "#Bocina"), ("FIN", "#Aux"))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--solo", default="")
    args = parser.parse_args()
    solo = {n.strip() for n in args.solo.split(",") if n.strip()}
    _, ctx = crear_servidor()
    s, ej, programador = ctx.sesion, ctx.ejecutor.ejecutar_sincrono, ctx.programador
    plc = lambda: hardware.plc(s)  # noqa: E731
    if (PRUEBAS / "BancoFup").exists():
        shutil.rmtree(PRUEBAS / "BancoFup")
    SALIDA.mkdir(parents=True, exist_ok=True)
    resultados = {}
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        ej(proyecto.crear, s, str(PRUEBAS), "BancoFup")
        ej(hardware.agregar_plc, s, "PLC_1", CPU)
        ej(lambda: programador.crear_kop(plc(), FC_AUX, None, True, False))
        for numero, (caso, logica) in enumerate(CASOS.items(), start=1):
            if solo and caso not in solo:
                continue
            nombre = f"FUP_{caso}"[:40]
            especificacion = {"tipo": "FB", "nombre": nombre, "numero": 500 + numero, "interfaz": INTERFAZ,
                              "redes": [{"titulo": caso, "logica": logica},
                                        *(DESTINOS if caso.startswith("salto") else [])]}
            try:
                ej(lambda e=especificacion: programador.crear_fup(plc(), e, None, False, False))
                resultado = ej(lambda n=nombre: compilar(s, bloques.buscar(plc(), n)))
                errores = [m.texto for m in resultado.mensajes if m.gravedad == "Error"]
                dato = {"estado": "ok" if resultado.correcto else "no_compila", "detalle": " | ".join(errores)[:400]}
                if resultado.correcto:
                    ej(lambda n=nombre, c=caso: bloques.exportar_xml(s, bloques.buscar(plc(), n),
                                                                     SALIDA / f"{c}.xml"))
            except Exception as e:
                causa = re.sub(r"\s+", " ", str(e)).split(" en Siemens.Engineering")[0]
                dato = {"estado": "rechazado", "detalle": causa[-400:]}
            resultados[caso] = dato
            print(f"{dato['estado']:11} {caso:28} {dato['detalle']}", flush=True)
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    (PRUEBAS / "banco_fup.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    fallos = [caso for caso, dato in resultados.items() if dato["estado"] != "ok"]
    print(f"\n{len(resultados) - len(fallos)} de {len(resultados)} patrones FUP importan y compilan."
          + (f" FALLAN: {', '.join(fallos)}" if fallos else ""), flush=True)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

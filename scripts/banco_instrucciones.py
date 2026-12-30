"""Banco de instrucciones KOP: comprueba el catálogo contra un TIA Portal V17 real (offline, sin PLC).

Por cada instrucción del catálogo genera un bloque, lo importa y lo compila. El resultado se guarda en
`src/tia_mcp/simaticml/kop/verificacion_v17.json`: de ahí sale la marca "verificado" de cada instrucción.

    .venv\\Scripts\\python scripts\\banco_instrucciones.py                 (todo)
    .venv\\Scripts\\python scripts\\banco_instrucciones.py --solo TON,ADD  (solo esas claves o casos)
    .venv\\Scripts\\python scripts\\banco_instrucciones.py --sondas        (formatos en estudio, no toca el JSON)

Los bloques que compilan quedan en `.pruebas/BancoKop` (proyecto de evidencia) y sus exportaciones en
`.pruebas/banco_export`, para comparar lo generado con lo que TIA escribe.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for _flujo in (sys.stdout, sys.stderr):   # al redirigir a un archivo Windows usa cp1252
    _flujo.reconfigure(encoding="utf-8", errors="replace")
PRUEBAS = RAIZ / ".pruebas"
os.environ.setdefault("TIA_MCP_RUTAS_PERMITIDAS", str(PRUEBAS))
os.environ.setdefault("TIA_MCP_DIR_CONOCIMIENTO", str(PRUEBAS / "conocimiento"))

from tia_mcp.openness import bloques, hardware, proyecto, tags  # noqa: E402
from tia_mcp.openness.compilacion import compilar  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402
from tia_mcp.simaticml.kop import instrucciones as cat  # noqa: E402

CPU = "6ES7 214-1BG40-0XB0/V4.5"  # S7-1214C AC/DC/RLY
SALIDA_JSON = RAIZ / "src" / "tia_mcp" / "simaticml" / "kop" / "verificacion_v17.json"
PREFIJOS = {"Bool": "x", "Int": "i", "DInt": "di", "UInt": "ui", "UDInt": "udi", "Real": "r", "LReal": "lr",
            "Word": "w", "DWord": "dw", "Byte": "b", "Time": "t"}
ESTATICAS = [{"nombre": f"{p}{n}", "tipo": t} for t, p in PREFIJOS.items() for n in range(1, 7)] + [
    {"nombre": "aInt", "tipo": "Array[0..9] of Int"}, {"nombre": "aInt2", "tipo": "Array[0..9] of Int"},
    {"nombre": "aBool", "tipo": "Array[0..15] of Bool"}]
CONSTANTES = [{"nombre": "K_LIMITE", "tipo": "Int", "valor_inicial": "100"}]
# Para las instrucciones de Variant, arreglos y errores: parámetros Variant y Array[*], y estáticas de otros tipos.
PARAMETROS_VARIANT = {"Input": [{"nombre": "vIn", "tipo": "Variant"}],
                      "InOut": [{"nombre": "vIO", "tipo": "Variant"}, {"nombre": "arrX", "tipo": "Array[*] of Int"}]}
ESTATICAS_EXTRA = [{"nombre": "err", "tipo": "ErrorStruct"}, {"nombre": "dbAny", "tipo": "DB_ANY"},
                   {"nombre": "bits8", "tipo": "Array[0..7] of Bool"},
                   {"nombre": "aBool32", "tipo": "Array[0..31] of Bool"},
                   {"nombre": "aWord", "tipo": "Array[0..3] of Word"},
                   {"nombre": "aByte", "tipo": "Array[0..99] of Byte"}]
_VARIANT, _VARIANT_INT = {"operand": "#vIn"}, {"in1": "#vIn", "in2": "#i1"}
_TIPO_DB = {"in1": "#dbAny", "in2": "IEC_TIMER"}
_LIMITE = {"entradas": {"arr": "#arrX", "dim": "1"}, "salidas": {"out": "#di4"}}

# Operandos que no salen de la regla general (constantes obligatorias, arreglos...).
ESPECIALES = {
    "SET_BF": {"entradas": {"operand": "#aBool[0]", "n": "4"}},
    "RESET_BF": {"entradas": {"operand": "#aBool[0]", "n": "4"}},
    "MOVE_BLK": {"entradas": {"in": "#aInt[0]", "count": "5"}, "salidas": {"out": "#aInt2[0]"}},
    "UMOVE_BLK": {"entradas": {"in": "#aInt[0]", "count": "5"}, "salidas": {"out": "#aInt2[0]"}},
    "FILL_BLK": {"entradas": {"in": "#i1", "count": "5"}, "salidas": {"out": "#aInt[0]"}},
    "UFILL_BLK": {"entradas": {"in": "#i1", "count": "5"}, "salidas": {"out": "#aInt[0]"}},
    "CALCULATE": {"ecuacion": "(IN1 + IN2) * IN1"},
    "IS_NULL": {"entradas": _VARIANT}, "NOT_NULL": {"entradas": _VARIANT}, "IS_ARRAY": {"entradas": _VARIANT},
    "EQ_TYPE": {"entradas": _VARIANT_INT}, "NE_TYPE": {"entradas": _VARIANT_INT},
    "EQ_ELEMTYPE": {"entradas": _VARIANT_INT}, "NE_ELEMTYPE": {"entradas": _VARIANT_INT},
    "EQ_TYPEOFDB": {"entradas": _TIPO_DB}, "NE_TYPEOFDB": {"entradas": _TIPO_DB},
    "GET_ERROR": {"salidas": {"error": "#err"}},
    "GET_ERR_ID": {"salidas": {"id": "#w4"}},
    "RUNTIME": {"entradas": {"mem": "#lr1"}, "salidas": {"ret_val": "#lr4"}},
    "ENDIS_PW": {"entradas": {"REQ": "#x2", "F_PWD": "#x3", "FULL_PWD": "#x3", "R_PWD": "#x3", "HMI_PWD": "#x3"},
                 "salidas": {"F_PWD_ON": "#x4", "FULL_PWD_ON": "#x4", "R_PWD_ON": "#x5", "HMI_PWD_ON": "#x5",
                             "Ret_Val": "#w4"}},
    "GATHER": {"entradas": {"IN": "#bits8"}, "salidas": {"OUT": "#b4"}},
    "SCATTER": {"entradas": {"IN": "#b1"}, "salidas": {"OUT": "#bits8"}},
    "GATHER_BLK": {"entradas": {"IN": "#aBool32[0]", "COUNT_OUT": "2"}, "salidas": {"OUT": "#aWord[0]"}},
    "SCATTER_BLK": {"entradas": {"IN": "#aWord[0]", "COUNT_IN": "2"}, "salidas": {"OUT": "#aBool32[0]"}},
    "VARIANT_GET": {"entradas": {"src": "#vIn"}, "salidas": {"dst": "#i4"}},
    "VARIANT_PUT": {"entradas": {"src": "#i1", "dst": "#vIO"}},
    "COUNT_OF_ELEMENTS": {"entradas": {"in": "#vIn"}, "salidas": {"ret_val": "#udi4"}},
    "LOWER_BOUND": _LIMITE, "UPPER_BOUND": _LIMITE,
    "FIELDREAD": {"entradas": {"index": "#di1", "member": "#aInt[0]"}, "salidas": {"value": "#i4"}},
    "FIELDWRITE": {"entradas": {"index": "#di1", "value": "#i1"}, "salidas": {"member": "#aInt[0]"}},
    "SERIALIZE": {"entradas": {"SRC_VARIABLE": "#i1", "POS": "#di1"},
                  "salidas": {"DEST_ARRAY": "#aByte", "Ret_Val": "#i4"}},
    "DESERIALIZE": {"entradas": {"SRC_ARRAY": "#aByte", "POS": "#di1"},
                    "salidas": {"DEST_VARIABLE": "#i2", "Ret_Val": "#i4"}},
    "MOVE_BLK_VARIANT": {"entradas": {"SRC": "#aInt", "COUNT": "5", "SRC_INDEX": "0", "DEST_INDEX": "0"},
                         "salidas": {"DEST": "#aInt2", "Ret_Val": "#i4"}},
}
CON_VARIANT = frozenset({"IS_NULL", "NOT_NULL", "IS_ARRAY", "EQ_TYPE", "NE_TYPE", "EQ_ELEMTYPE", "NE_ELEMTYPE",
                         "EQ_TYPEOFDB", "NE_TYPEOFDB", "GET_ERROR", "GATHER", "SCATTER", "GATHER_BLK", "SCATTER_BLK",
                         "VARIANT_GET", "VARIANT_PUT", "COUNT_OF_ELEMENTS", "LOWER_BOUND", "UPPER_BOUND",
                         "SERIALIZE", "DESERIALIZE"})


def _operando(tipo: str | None, indice: int) -> str:
    return f"#{PREFIJOS.get(tipo or 'Int', 'i')}{indice}"


def caso_de_catalogo(clave: str, completo: bool = True) -> dict:
    """Bloque FB con un escalón: contacto -> instrucción (todos los pines) -> bobina."""
    d = cat.CATALOGO[clave]
    especial = ESPECIALES.get(clave, {})
    plantillas = dict(d.plantillas)
    caja: dict = {"caja": clave}
    estaticas = list(ESTATICAS)
    if d.requiere_instancia:
        caja["instancia"] = "#inst"
        estaticas.append({"nombre": "inst", "tipo": d.tipo_instancia})
    entradas = {p: _operando(d.tipo_de(p, plantillas), n) for n, p in enumerate(d.entradas, start=2)}
    salidas = {p: _operando(d.tipo_de(p, plantillas), n) for n, p in enumerate(d.salidas, start=4)}
    caja["entradas"] = {**entradas, **especial.get("entradas", {})}
    if completo:
        caja["salidas"] = {**salidas, **especial.get("salidas", {})}
    if "ecuacion" in especial:
        caja["ecuacion"] = especial["ecuacion"]
    logica = [{"contacto": "#x1"}, caja] + ([{"bobina": "#x6"}] if d.flujo_salida else [])
    if clave in CON_VARIANT:
        return _bloque(f"B_{clave}", logica, [*estaticas, *ESTATICAS_EXTRA], parametros=PARAMETROS_VARIANT)
    return _bloque(f"B_{clave}{'' if completo else '_min'}", logica, estaticas)


def _bloque(nombre: str, logica, estaticas=None, tipo: str = "FB", constantes: bool = False,
            parametros: dict | None = None) -> dict:
    interfaz = {"Static": estaticas or ESTATICAS} if tipo == "FB" else {"Temp": estaticas or ESTATICAS}
    interfaz = {**(parametros or {}), **interfaz}
    if constantes:
        interfaz["Constant"] = CONSTANTES
    return {"tipo": tipo, "nombre": nombre, "titulo": nombre, "interfaz": interfaz,
            "redes": [{"titulo": "Prueba", "logica": logica}]}


def casos_de_elementos() -> dict[str, dict]:
    """Elementos básicos y operandos: lo que no es una caja del catálogo."""
    t_on = [*ESTATICAS, {"nombre": "tmr", "tipo": "TON_TIME"}]
    casos = {
        "contacto_nc_y_not": [{"contacto": "#x1", "negado": True}, {"not": True}, {"bobina": "#x6"}],
        "flancos_P_N": [{"flanco": "P", "operando": "#x1", "memoria": "#x2"},
                        {"flanco": "N", "operando": "#x3", "memoria": "#x4"}, {"bobina": "#x6"}],
        "bobina_negada": [{"contacto": "#x1"}, {"bobina": "#x6", "negada": True}],
        "set_reset": [{"contacto": "#x1"}, {"set": "#x5"}, {"reset": "#x6"}],
        "bobinas_en_serie": [{"contacto": "#x1"}, {"bobina": "#x4"}, {"bobina": "#x5"}, {"bobina": "#x6"}],
        "bobina_intermedia": [{"contacto": "#x1"}, {"bobina": "#x4"}, {"contacto": "#x2"}, {"bobina": "#x6"}],
        "bobina_flanco_P_N": [{"contacto": "#x1"},
                              {"derivar": [{"bobina_flanco": "P", "operando": "#x5", "memoria": "#x2"},
                                           {"bobina_flanco": "N", "operando": "#x6", "memoria": "#x3"}]}],
        "derivar": [{"contacto": "#x1"}, {"derivar": [{"bobina": "#x4"},
                                                      [{"contacto": "#x2"}, {"bobina": "#x5"}],
                                                      [{"contacto": "#x3", "negado": True}, {"set": "#x6"}]]}],
        "paralelo_anidado": [{"paralelo": [[{"contacto": "#x1"}, {"contacto": "#x2"}],
                                           {"paralelo": [{"contacto": "#x3"}, {"contacto": "#x4"}]}]},
                             {"contacto": "#x5", "negado": True}, {"bobina": "#x6"}],
        "comparadores": [{"comparar": ["#i1", "==", "#i2"]}, {"comparar": ["#i1", "<>", "5"]},
                         {"comparar": ["#r1", ">", "2.5"], "tipo": "Real"},
                         {"comparar": ["#di1", ">=", "100000"], "tipo": "DInt"},
                         {"comparar": ["#i3", "<", "#i4"]}, {"comparar": ["#t1", "<=", "T#5s"], "tipo": "Time"},
                         {"bobina": "#x6"}],
        "arreglo_indice_constante": [{"contacto": "#aBool[3]"}, {"caja": "MOVE", "entradas": {"in": "#aInt[2]"},
                                                                 "salidas": {"out1": "#aInt2[9]"}}],
        "arreglo_indice_variable": [{"contacto": "#x1"},
                                    {"caja": "MOVE", "entradas": {"in": "#aInt[#i1]"}, "salidas": {"out1": "#i4"}}],
        "bit_de_palabra": [{"contacto": "#w1.%X3"}, {"bobina": "#w2.%X0"}],
        "constante_local": ([{"comparar": ["#i1", ">", "#K_LIMITE"]}, {"bobina": "#x6"}], None, True),
        "constantes_con_tipo": [{"contacto": "#x1"},
                                {"caja": "MOVE", "entradas": {"in": "16#00FF"}, "salidas": {"out1": "#w4"}},
                                {"caja": "MOVE", "entradas": {"in": "T#2s500ms"}, "salidas": {"out1": "#t4"}},
                                {"caja": "MOVE", "entradas": {"in": "1.5"}, "salidas": {"out1": "#r4"}}],
        "variable_global_y_db": [{"contacto": '"G_Marcha"'}, {"contacto": '"DB_Banco".Permiso'},
                                 {"bobina": '"G_Motor"'}],
        "direccion_absoluta": [{"contacto": "%I0.5"}, {"bobina": "%Q0.5"}],
        "constante_de_usuario": [{"comparar": ["#i1", ">", '"G_LIMITE"']}, {"bobina": "#x6"}],
        "reset_temporizador": ([{"contacto": "#x1"}, {"caja": "TON", "instancia": "#tmr", "entradas": {"PT": "T#3s"}},
                                {"bobina": "#x6"}], t_on),
        "ADD_3_entradas": [{"contacto": "#x1"}, {"caja": "ADD", "entradas": {"in1": "#i1", "in2": "#i2", "in3": "7"},
                                                 "salidas": {"out": "#i4"}}],
        "MOVE_2_salidas": [{"contacto": "#x1"},
                           {"caja": "MOVE", "entradas": {"in": "#i1"}, "salidas": {"out1": "#i4", "out2": "#i5"}}],
        "ADD_real_y_eno": [{"contacto": "#x1"},
                           {"caja": "ADD", "plantillas": {"SrcType": "Real"}, "eno": True,
                            "entradas": {"in1": "#r1", "in2": "2"}, "salidas": {"out": "#r4"}}, {"bobina": "#x6"}],
        "cajas_en_serie": [{"contacto": "#x1"},
                           {"caja": "NORM_X", "entradas": {"min": "0", "value": "#i1", "max": "27648"},
                            "salidas": {"out": "#r4"}},
                           {"caja": "SCALE_X", "plantillas": {"DestType": "Real"},
                            "entradas": {"min": "0.0", "value": "#r4", "max": "100.0"}, "salidas": {"out": "#r5"}}],
        "caja_libre_RD_SYS_T": ([{"contacto": "#x1"},
                                 {"caja_libre": {"parte": "RD_SYS_T", "version": "1.0",
                                                 "plantillas": {"date_type": "DTL"}},
                                  "salidas": {"OUT": "#ahora", "RET_VAL": "#i4"}}],
                                [*ESTATICAS, {"nombre": "ahora", "tipo": "DTL"}]),
        "TON_salidas_libres": ([{"contacto": "#x1"}, {"caja": "TON", "instancia": "#tmr",
                                                      "entradas": {"PT": "T#3s"}}], t_on),
        "bobinas_de_temporizador": ([{"contacto": "#x1"}, {"derivar": [
            {"bobina_temporizador": "TON", "instancia": "#tmr", "tiempo": "T#3s"},
            {"bobina_temporizador": "TP", "instancia": "#tmr2", "tiempo": "#t1"},
            {"bobina_temporizador": "TOF", "instancia": "#tmr3", "tiempo": "T#500ms"},
            {"bobina_temporizador": "TONR", "instancia": "#tmr4", "tiempo": "T#1m"},
            [{"bobina_temporizador": "PT", "instancia": "#tmr", "tiempo": "T#8s"}, {"bobina": "#x6"}]]}],
            [*ESTATICAS, *({"nombre": n, "tipo": "IEC_TIMER"} for n in ("tmr", "tmr2", "tmr3", "tmr4"))]),
        "saltos_y_etiqueta": [{"contacto": "#x1"}, {"saltar": "FIN"}],
        "salto_por_lista": [{"contacto": "#x1"}, {"saltar_lista": "#ui1", "destinos": ["P0", "P1", "P0"]}],
        "salto_por_comparacion": [{"contacto": "#x1"}, {"saltar_segun": "#i1", "tipo": "Int", "si_no": "P1", "casos": [
            ["==", "5", "P0"], ["<>", "#i2", "P1"], [">", "10", "P0"], [">=", "20", "P1"], ["<", "-5", "P0"],
            ["<=", "-20", "P1"]]}],
        "salto_por_comparacion_real": [{"saltar_segun": "#r1", "tipo": "Real", "si_no": "P0",
                                        "casos": [[">", "2.5", "P0"], ["<=", "#r2", "P1"]]}],
        "caja_libre_con_eno": ([{"contacto": "#x1"},
                                {"caja_libre": {"parte": "GATHER", "version": "1.2",
                                                "plantillas": {"src_type": "Bool", "dest_type": "Byte"}},
                                 "eno": True, "entradas": {"IN": "#bits8"}, "salidas": {"OUT": "#b4"}},
                                {"bobina": "#x6"}], [*ESTATICAS, *ESTATICAS_EXTRA]),
        "retornos": [{"contacto": "#x1"}, {"retornar": True}],
    }
    resultado = {}
    for nombre, valor in casos.items():
        logica, estaticas, constantes, parametros = (valor, None, False, None) if isinstance(valor, list) \
            else (*valor, False, None)[:4]
        resultado[nombre] = _bloque(f"E_{nombre}", logica, estaticas, constantes=bool(constantes),
                                    parametros=parametros)
    for nombre in ("salto_por_lista", "salto_por_comparacion", "salto_por_comparacion_real"):
        resultado[nombre]["redes"] += [
            {"titulo": "Destino 0", "etiqueta": "P0", "logica": [{"contacto": "#x2"}, {"bobina": "#x5"}]},
            {"titulo": "Destino 1", "etiqueta": "P1", "logica": [{"contacto": "#x3"}, {"bobina": "#x6"}]}]
    saltos = resultado["saltos_y_etiqueta"]["redes"]
    saltos.append({"titulo": "Salto si no", "logica": [{"contacto": "#x2"}, {"saltar_si_no": "FIN"}]})
    saltos.append({"titulo": "Se salta", "logica": [{"contacto": "#x3"}, {"bobina": "#x5"}]})
    saltos.append({"titulo": "Destino", "etiqueta": "FIN", "logica": [{"contacto": "#x4"}, {"bobina": "#x6"}]})
    retornos = resultado["retornos"]["redes"]
    for valor in ("TRUE", "FALSE", "#x3"):
        retornos.append({"titulo": f"RET {valor}", "logica": [{"contacto": "#x2"}, {"retornar": valor}]})
    retornos.append({"titulo": "Resto", "logica": [{"contacto": "#x4"}, {"bobina": "#x6"}]})
    rt = resultado["reset_temporizador"]
    rt["redes"].append({"titulo": "RT", "logica": [{"contacto": "#x2"}, {"reset_temporizador": "#tmr"}]})
    return resultado


# --------------------------------------------------------------------------- sondas (formatos en estudio)
def _acceso(uid: int, nombre: str) -> str:
    return f'<Access Scope="LocalVariable" UId="{uid}"><Symbol><Component Name="{nombre}" /></Symbol></Access>'


def _flg(partes: str, cables: str, etiquetas: str = "") -> str:
    ns = "http://www.siemens.com/automation/Openness/SW/NetworkSource/FlgNet/v4"
    return f'<FlgNet xmlns="{ns}">{etiquetas}<Parts>{partes}</Parts><Wires>{cables}</Wires></FlgNet>'


def _cable(uid: int, *extremos: str) -> str:
    return f'<Wire UId="{uid}">' + "".join(extremos) + "</Wire>"


def _nc(uid: int, pin: str) -> str:
    return f'<NameCon UId="{uid}" Name="{pin}" />'


def _ic(uid: int) -> str:
    return f'<IdentCon UId="{uid}" />'


def _contacto_y(parte: str, extra_partes: str = "", extra_cables: str = "", etiquetas: str = "") -> str:
    """x1 --| |-- [parte con UId 23, flujo por 'in'] más lo que se añada."""
    return _flg(_acceso(21, "x1") + '<Part Name="Contact" UId="22" />' + parte + extra_partes,
                _cable(40, "<Powerrail />", _nc(22, "in")) + _cable(41, _ic(21), _nc(22, "operand"))
                + _cable(42, _nc(22, "out"), _nc(23, "in")) + extra_cables, etiquetas)


def sondas() -> dict[str, list[str]]:
    """nombre -> lista de FlgNet (una por red) con formatos por confirmar."""
    casos = {}
    real = '<Access Scope="LocalVariable" UId="24"><Symbol><Component Name="r1" /></Symbol></Access>'
    bobina = _acceso(25, "x6") + '<Part Name="Coil" UId="26" />'
    cables = (_cable(43, _ic(24), _nc(23, "operand")) + _cable(44, _nc(23, "out"), _nc(26, "in"))
              + _cable(45, _ic(25), _nc(26, "operand")))

    def validez(parte: str) -> str:   # x1 --| |--[parte]--( x6 ); el flujo entra por `pre`
        return _flg(_acceso(21, "x1") + '<Part Name="Contact" UId="22" />' + parte + real + bobina,
                    _cable(40, "<Powerrail />", _nc(22, "in")) + _cable(41, _ic(21), _nc(22, "operand"))
                    + _cable(42, _nc(22, "out"), _nc(23, "pre")) + cables)

    for nombre in ("NOK", "Not_OK", "NOTOK", "NOT_OK"):
        casos[f"validez_{nombre}"] = [validez(f'<Part Name="{nombre}" UId="23" />')]
    for pin in ("operand", "out", "pre"):
        casos[f"validez_OK_negado_{pin}"] = [validez(f'<Part Name="OK" UId="23"><Negated Name="{pin}" /></Part>')]
    return casos


def documento_de_sonda(nombre: str, redes: list[str], documento, bloque_desde_json, cultura: str) -> str:
    base = _bloque(nombre, [{"contacto": "#x1"}, {"bobina": "#x6"}],
                   [*ESTATICAS, {"nombre": "tmr", "tipo": "IEC_TIMER"}])
    base["numero"] = 900
    base["redes"] = [{"titulo": f"Red {n}", "logica": [{"contacto": "#x1"}, {"bobina": "#x6"}]}
                     for n in range(1, len(redes) + 1)]
    xml = documento(bloque_desde_json(base), cultura)
    trozos = iter(redes)
    return re.sub(r"<FlgNet .*?</FlgNet>", lambda _: next(trozos), xml, flags=re.S)


# --------------------------------------------------------------------------- ejecución
class Banco:
    def __init__(self, con_interfaz: bool) -> None:
        _, self.ctx = crear_servidor()
        self.s = self.ctx.sesion
        self.ej = self.ctx.ejecutor.ejecutar_sincrono
        self.con_interfaz = con_interfaz
        self.resultados: dict[str, dict] = {}

    def plc(self):
        return hardware.plc(self.s)

    def preparar(self, nombre_proyecto: str) -> None:
        if (PRUEBAS / nombre_proyecto).exists():
            shutil.rmtree(PRUEBAS / nombre_proyecto)
        print("Iniciando TIA Portal V17 (instancia propia)...", flush=True)
        print(self.ej(self.s.conectar, self.con_interfaz, None, True), flush=True)
        print(self.ej(proyecto.crear, self.s, str(PRUEBAS), nombre_proyecto), flush=True)
        print(self.ej(hardware.agregar_plc, self.s, "PLC_1", CPU), flush=True)
        self.ej(lambda: tags.crear_o_actualizar(self.s, self.plc(), "Tabla de variables estándar", [
            {"nombre": "G_Marcha", "direccion": "%I0.0"}, {"nombre": "G_Motor", "direccion": "%Q0.0"}]))
        self.ej(lambda: tags.tabla_por_nombre(self.plc(), "Tabla de variables estándar").UserConstants.Create(
            "G_LIMITE", "Int", "100"))   # constante de usuario: en KOP lleva otro alcance que una variable
        self.ej(lambda: self.ctx.programador.importar_scl(self.plc(), (
            'DATA_BLOCK "DB_Banco"\n{ S7_Optimized_Access := \'TRUE\' }\nVERSION : 0.1\nNON_RETAIN\n   STRUCT\n'
            "      Permiso : Bool;\n   END_STRUCT;\nBEGIN\nEND_DATA_BLOCK\n"), None, False, False))

    def probar(self, caso: str, importar) -> dict:
        """Importa (con `importar()`), compila el bloque y devuelve {estado, detalle, segundos}."""
        inicio = time.time()

        def paso():
            nombre = importar()
            resultado = compilar(self.s, bloques.buscar(self.plc(), nombre))
            return nombre, resultado

        try:
            nombre, resultado = self.ej(paso)
        except Exception as e:
            dato = {"estado": "falla_importar", "detalle": _limpiar(str(e))}
        else:
            if resultado.correcto:
                dato = {"estado": "ok", "detalle": ""}
                if resultado.advertencias:
                    dato["detalle"] = "advertencias: " + " | ".join(m.texto for m in resultado.mensajes)[:300]
                self._exportar(nombre, caso)
            else:
                dato = {"estado": "falla_compilar",
                        "detalle": " | ".join(m.texto for m in resultado.mensajes if m.gravedad == "Error")[:600]}
                self.ej(lambda: bloques.borrar(bloques.buscar(self.plc(), nombre)))
        dato["segundos"] = round(time.time() - inicio, 1)
        self.resultados[caso] = dato
        print(f"{dato['estado']:15} {caso:32} {dato['segundos']:5.1f}s  {dato['detalle'][:200]}", flush=True)
        return dato

    def _exportar(self, nombre: str, caso: str) -> None:
        try:
            xml = self.ej(lambda: bloques.xml_de(self.s, bloques.buscar(self.plc(), nombre)))
            destino = PRUEBAS / "banco_export"
            destino.mkdir(parents=True, exist_ok=True)
            (destino / f"{caso}.xml").write_text(xml, encoding="utf-8")
        except Exception as e:
            print(f"   (no se pudo exportar {nombre}: {e})", flush=True)

    def kop(self, caso: str, especificacion: dict) -> dict:
        def importar():
            self.ctx.programador.crear_kop(self.plc(), especificacion, None, False, False)
            return especificacion["nombre"]
        return self.probar(caso, importar)

    def cerrar(self, guardar: bool) -> None:
        if guardar:
            print(self.ej(lambda: compilar(self.s, self.plc()).resumen())[:1500], flush=True)
            print(self.ej(proyecto.guardar, self.s), flush=True)
        self.ej(proyecto.cerrar, self.s)
        self.ej(self.s.desconectar)
        self.ctx.ejecutor.cerrar()


def _limpiar(texto: str) -> str:
    """Deja solo la causa que da TIA (sin la cadena de llamadas de Openness)."""
    plano = re.sub(r"\s+", " ", texto)
    causa = plano.rsplit("Composition'. ", 1)[-1].split(" en Siemens.Engineering", 1)[0]
    return causa.replace(str(PRUEBAS), "<pruebas>")[:500]


def variantes() -> dict[str, list[cat.DefinicionCaja]]:
    """Definiciones candidatas para instrucciones cuyo formato aún no está confirmado (modo --variantes)."""
    # Ejemplo (así se descubrió que ROL se llama `Rl`):
    #   from dataclasses import replace
    #   return {"ROL": [replace(cat.CATALOGO["ROL"], parte="Rl"), replace(cat.CATALOGO["ROL"], parte="ROL")]}
    # TIA responde con la causa exacta: nombre de instrucción inexistente, pin que no existe, plantilla que falta.
    return {}


def _guardar_json(banco: Banco, claves: list[str], elementos: list[str]) -> None:
    anterior = json.loads(SALIDA_JSON.read_text(encoding="utf-8")) if SALIDA_JSON.exists() else {}
    instr = {k: v for k, v in anterior.get("instrucciones", {}).items() if k in cat.CATALOGO}
    for clave in claves:
        completo, minimo = banco.resultados.get(clave), banco.resultados.get(f"{clave}_min")
        fallos = [f"{r['estado']}: {r['detalle']}" for r in (completo, minimo) if r and r["estado"] != "ok"]
        instr[clave] = {"estado": "falla" if fallos else "ok", "detalle": " || ".join(fallos)[:500]}
    vigentes = casos_de_elementos()
    elem = {k: v for k, v in anterior.get("elementos", {}).items() if k in vigentes}
    for nombre in elementos:
        r = banco.resultados[nombre]
        elem[nombre] = {"estado": "ok" if r["estado"] == "ok" else "falla", "detalle": r["detalle"][:500]}
    datos = {"tia": "TIA Portal V17", "cpu": CPU, "fecha": date.today().isoformat(),
             "instrucciones": dict(sorted(instr.items())), "elementos": dict(sorted(elem.items()))}
    SALIDA_JSON.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\nGuardado {SALIDA_JSON.name}: {sum(v['estado'] == 'ok' for v in instr.values())}/{len(instr)} "
          f"instrucciones y {sum(v['estado'] == 'ok' for v in elem.values())}/{len(elem)} elementos verificados.")


def main() -> int:  # noqa: PLR0915 - guion de banco: un modo tras otro
    parser = argparse.ArgumentParser()
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--solo", default="", help="claves o casos separados por coma")
    parser.add_argument("--sondas", action="store_true", help="probar formatos en estudio (no guarda el JSON)")
    parser.add_argument("--variantes", action="store_true", help="probar definiciones candidatas (no guarda)")
    args = parser.parse_args()
    solo = {c.strip() for c in args.solo.split(",") if c.strip()}
    banco = Banco(args.interfaz)
    banco.preparar("BancoSondas" if args.sondas or args.variantes else "BancoKop")
    try:
        if args.variantes:
            for clave, candidatas in variantes().items():
                if solo and clave not in solo:
                    continue
                original = cat.CATALOGO[clave]
                for n, candidata in enumerate(candidatas, start=1):
                    cat.CATALOGO[clave] = candidata
                    try:
                        especificacion = caso_de_catalogo(clave)
                    finally:
                        cat.CATALOGO[clave] = original
                    especificacion["nombre"] = f"V_{clave}_{n}"

                    def importar(esp=especificacion, candidata=candidata, clave=clave, original=original):
                        cat.CATALOGO[clave] = candidata
                        try:
                            banco.ctx.programador.crear_kop(banco.plc(), esp, None, False, False)
                        finally:
                            cat.CATALOGO[clave] = original
                        return esp["nombre"]
                    r = banco.probar(f"{clave}#{n}", importar)
                    print(f"      parte={candidata.parte} tpl={candidata.plantillas} ver={candidata.version} "
                          f"sinENO={candidata.eno_desactivado} | {r['detalle']}", flush=True)
            banco.cerrar(guardar=False)
            return 0
        if args.sondas:
            from tia_mcp.openness.proyecto import cultura_edicion  # noqa: PLC0415
            from tia_mcp.simaticml.kop.desde_json import bloque_desde_json  # noqa: PLC0415
            from tia_mcp.simaticml.kop.generador import documento  # noqa: PLC0415
            cultura = banco.ej(lambda: cultura_edicion(banco.s.proyecto))
            for nombre, redes in sondas().items():
                if solo and not any(s in nombre for s in solo):
                    continue
                xml = documento_de_sonda(f"S_{nombre}", redes, documento, bloque_desde_json, cultura)

                def importar(xml=xml, nombre=nombre):
                    banco.ctx.programador.importar_xml(banco.plc(), xml, None, False, False)
                    return f"S_{nombre}"
                banco.probar(nombre, importar)
            banco.cerrar(guardar=False)
            return 0
        claves = [c for c, d in cat.CATALOGO.items() if d.familia != "regulacion" and (not solo or c in solo)]
        elementos = {n: e for n, e in casos_de_elementos().items() if not solo or n in solo}
        for nombre, especificacion in elementos.items():
            banco.kop(nombre, especificacion)
        for clave in claves:
            banco.kop(clave, caso_de_catalogo(clave))
            d = cat.CATALOGO[clave]
            if d.es_libreria and d.salidas and d.requiere_instancia:   # una función sin su salida no compila
                banco.kop(f"{clave}_min", caso_de_catalogo(clave, completo=False))
        _guardar_json(banco, claves, list(elementos))
        banco.cerrar(guardar=True)
    except BaseException:
        banco.ctx.ejecutor.cerrar()
        raise
    fallos = {c: r for c, r in banco.resultados.items() if r["estado"] != "ok"}
    print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: " + ", ".join(fallos))
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

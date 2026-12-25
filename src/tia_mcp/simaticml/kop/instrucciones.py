"""Catálogo de instrucciones de caja KOP/FUP para S7-1200 (TIA Portal V17, FlgNet v4).

Cada entrada describe la instrucción tal como TIA la escribe en SimaticML: nombre del `<Part>`,
pines, plantillas y versión. Las claves son los nombres que se ven en TIA (TON, MOVE, IN_RANGE...).

El estado "verificado" NO se escribe a mano: sale de `verificacion_v17.json`, que genera
`scripts/banco_instrucciones.py` importando y compilando cada instrucción en un TIA V17 real.

Reglas de formato comprobadas en exportaciones reales de V17:
- Operaciones básicas (Move, Add, Convert...): pines en minúscula, sin `Version`, con
  `DisabledENO="true"` (así las inserta TIA) y los pines libres sin cable.
- Instrucciones de librería (TON, CTU, R_TRIG...): pines con el nombre de su interfaz, `Version`,
  instancia, y los pines de datos libres cableados a `<OpenCon>`.
- Tipo "Auto": `<AutomaticTyped Name="SrcType"/>` en lugar del `TemplateValue` (TIA deduce el tipo).
- MIN, MAX, LIMIT, SEL, DECO y ENCO usan plantillas propias (`value_type`, `return_type`, `src_type`), y
  SEL, MUX y DEMUX no admiten desactivar ENO. ROL y ROR se llaman `Rl` y `Rr`; NOT_OK se llama `NOK`.
  SET_BF/RESET_BF reciben el flujo por `en`. TIA rechaza los nombres o pines incorrectos al importar,
  con un mensaje exacto (así se confirmó cada formato: ver scripts/banco_instrucciones.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from ...errores import EntradaInvalida

AUTO = "Auto"
_RUTA_VERIFICACION = Path(__file__).with_name("verificacion_v17.json")


@dataclass(frozen=True)
class DefinicionCaja:
    parte: str                         # atributo Name del <Part>
    flujo_entrada: str | None          # pin que recibe el flujo de corriente
    flujo_salida: str | None           # pin que entrega el flujo a lo que sigue (None: cierra el escalón)
    entradas: tuple[str, ...] = ()
    salidas: tuple[str, ...] = ()
    plantillas: dict[str, str] = field(default_factory=dict)   # TemplateValue Name -> valor por defecto
    version: str | None = None
    tipo_instancia: str | None = None  # Datatype para declararla como multiinstancia en Static
    requiere_instancia: bool = False
    cardinalidad: int | None = None    # valor mínimo de la plantilla Card
    abanico: str | None = None         # prefijo de los pines que crecen con Card: "in" (in1..inN) u "out"
    abanico_desde: int = 1             # primer índice del abanico (MUX y DEMUX empiezan en 0)
    familia: str = ""
    descripcion: str = ""
    tipos: dict[str, str] = field(default_factory=dict)        # pin -> tipo de dato ("Bool", "$SrcType"...)
    nota: str = ""
    eno_desactivado: bool = False      # operaciones básicas EN/ENO: TIA las inserta sin evaluar ENO
    ecuacion: bool = False             # CALCULATE lleva <Equation>

    @property
    def es_libreria(self) -> bool:
        return self.version is not None

    def pines_validos(self, que: str) -> tuple[str, ...]:
        return self.entradas if que == "entradas" else self.salidas

    def acepta(self, pin: str, que: str) -> bool:
        if pin in self.pines_validos(que):
            return True
        lado = "entradas" if self.abanico == "in" else "salidas"
        return bool(self.abanico) and que == lado and _indice_abanico(self.abanico, pin) is not None

    def tipo_de(self, pin: str, plantillas: dict[str, str]) -> str | None:
        """Tipo de dato esperado en `pin`, resolviendo referencias a plantillas ($SrcType)."""
        tipo = self.tipos.get(pin)
        if tipo is None and self.abanico and _indice_abanico(self.abanico, pin) is not None:
            tipo = self.tipos.get(f"{self.abanico}{self.abanico_desde}")
        if tipo is None:
            return None
        if tipo.startswith("$"):
            valor = plantillas.get(tipo[1:], self.plantillas.get(tipo[1:]))
            return None if valor in (None, AUTO) else valor
        return tipo


def _indice_abanico(prefijo: str, pin: str) -> int | None:
    resto = pin[len(prefijo):]
    return int(resto) if pin.startswith(prefijo) and resto.isdigit() else None


# --------------------------------------------------------------------------- constructores
def _basica(parte: str, entradas: tuple[str, ...], familia: str, descripcion: str, *,
            salidas: tuple[str, ...] = ("out",), plantillas: dict[str, str] | None = None,
            tipos: dict[str, str] | None = None, **extra) -> DefinicionCaja:
    """Operación básica con EN/ENO. Por defecto todos sus pines de datos son del tipo `SrcType`."""
    plantillas = dict(plantillas or {})
    por_defecto = {p: "$SrcType" for p in entradas} | {
        p: "$DestType" if "DestType" in plantillas else "$SrcType" for p in salidas}
    extra.setdefault("eno_desactivado", True)
    return DefinicionCaja(parte, "en", "eno", entradas, salidas, plantillas, familia=familia,
                          descripcion=descripcion, tipos=por_defecto | (tipos or {}), **extra)


def _temporizador(parte: str, descripcion: str, entradas: tuple[str, ...] = ("PT",)) -> DefinicionCaja:
    return DefinicionCaja(parte, "IN", "Q", entradas, ("ET",), {"time_type": "Time"}, "1.0", f"{parte}_TIME", True,
                          familia="temporizadores", descripcion=descripcion,
                          tipos={"PT": "$time_type", "ET": "$time_type", "R": "Bool"})


def _contador(parte: str, flujo: str, salida: str, entradas: tuple[str, ...], salidas: tuple[str, ...],
              descripcion: str) -> DefinicionCaja:
    return DefinicionCaja(parte, flujo, salida, entradas, salidas, {"value_type": "Int"}, "1.0", f"{parte}_INT", True,
                          familia="contadores", descripcion=descripcion,
                          tipos={"PV": "$value_type", "CV": "$value_type", "R": "Bool", "LD": "Bool", "CD": "Bool",
                                 "QD": "Bool"})


def _rango(parte: str, descripcion: str) -> DefinicionCaja:
    return DefinicionCaja(parte, "pre", "out", ("min", "in", "max"), (), {"SrcType": "Int"}, familia="comparacion",
                          descripcion=descripcion, tipos={"min": "$SrcType", "in": "$SrcType", "max": "$SrcType"})


def _real(parte: str, descripcion: str) -> DefinicionCaja:
    return _basica(parte, ("in",), "matematicas", descripcion, plantillas={"SrcType": "Real"})


_PID_ENTRADAS = ("Setpoint", "Input", "Input_PER", "Disturbance", "ManualEnable", "ManualValue",
                 "ErrorAck", "Reset", "ModeActivate", "Mode")
_PID_SALIDAS = ("ScaledInput", "Output", "Output_PER", "Output_PWM", "SetpointLimit_H", "SetpointLimit_L",
                "InputWarning_H", "InputWarning_L", "State", "Error", "ErrorBits")
_VALOR_2 = {"in1": "$value_type", "in2": "$value_type", "out": "$value_type"}
_BITS, _MATE, _MOVER, _CONV, _LOGICA, _DESPL = ("bits", "matematicas", "transferencia", "conversion",
                                                 "logica_palabras", "desplazamiento")

CATALOGO: dict[str, DefinicionCaja] = {
    # ------------------------------------------------------------------ operaciones lógicas con bits
    "P_TRIG": DefinicionCaja("PBox", "in", "out", ("bit",), familia=_BITS, tipos={"bit": "Bool"},
                             descripcion="Flanco de subida del flujo; `bit` es la marca con el estado anterior."),
    "N_TRIG": DefinicionCaja("NBox", "in", "out", ("bit",), familia=_BITS, tipos={"bit": "Bool"},
                             descripcion="Flanco de bajada del flujo; `bit` es la marca con el estado anterior."),
    "SR": DefinicionCaja("Sr", "s", "q", ("r1", "operand"), familia=_BITS, tipos={"r1": "Bool", "operand": "Bool"},
                         descripcion="Biestable con reset dominante. `operand` es el bit que guarda; `r1` el reset."),
    "RS": DefinicionCaja("Rs", "r", "q", ("s1", "operand"), familia=_BITS, tipos={"s1": "Bool", "operand": "Bool"},
                         descripcion="Biestable con set dominante. `operand` es el bit que guarda; `s1` el set."),
    "SET_BF": DefinicionCaja("SBitfield", "en", None, ("operand", "n"), familia=_BITS,
                             tipos={"operand": "Bool", "n": "UInt"},
                             descripcion="Pone a 1 `n` bits seguidos a partir de `operand`."),
    "RESET_BF": DefinicionCaja("RBitfield", "en", None, ("operand", "n"), familia=_BITS,
                               tipos={"operand": "Bool", "n": "UInt"},
                               descripcion="Pone a 0 `n` bits seguidos a partir de `operand`."),
    "R_TRIG": DefinicionCaja("R_TRIG", "en", "eno", ("CLK",), ("Q",), version="1.0", tipo_instancia="R_TRIG",
                             requiere_instancia=True, familia=_BITS, tipos={"CLK": "Bool", "Q": "Bool"},
                             descripcion="Flanco de subida de CLK con instancia; Q vale 1 durante un ciclo."),
    "F_TRIG": DefinicionCaja("F_TRIG", "en", "eno", ("CLK",), ("Q",), version="1.0", tipo_instancia="F_TRIG",
                             requiere_instancia=True, familia=_BITS, tipos={"CLK": "Bool", "Q": "Bool"},
                             descripcion="Flanco de bajada de CLK con instancia; Q vale 1 durante un ciclo."),
    # ------------------------------------------------------------------ temporizadores IEC (flujo IN -> Q)
    "TON": _temporizador("TON", "Retardo a la conexión: Q sube cuando IN lleva PT en 1."),
    "TOF": _temporizador("TOF", "Retardo a la desconexión: Q baja PT después de que IN cae."),
    "TP": _temporizador("TP", "Impulso: Q vale 1 durante PT a partir del flanco de IN."),
    "TONR": _temporizador("TONR", "Acumulador de tiempo: suma el tiempo con IN en 1; R lo pone a cero.", ("R", "PT")),
    # ------------------------------------------------------------------ contadores IEC
    "CTU": _contador("CTU", "CU", "Q", ("R", "PV"), ("CV",), "Cuenta ascendente; Q = CV >= PV; R pone a cero."),
    "CTD": _contador("CTD", "CD", "Q", ("LD", "PV"), ("CV",), "Cuenta descendente; Q = CV <= 0; LD carga PV."),
    "CTUD": _contador("CTUD", "CU", "QU", ("CD", "R", "LD", "PV"), ("QD", "CV"),
                      "Cuenta ascendente y descendente; QU = CV >= PV; QD = CV <= 0."),
    # ------------------------------------------------------------------ comparación (==, <>, ... van como "comparar")
    "IN_RANGE": _rango("InRange", "Deja pasar el flujo si min <= in <= max."),
    "OUT_RANGE": _rango("OutRange", "Deja pasar el flujo si in < min o in > max."),
    "OK": DefinicionCaja("OK", "pre", "out", ("operand",), familia="comparacion", tipos={"operand": "Real"},
                         descripcion="Deja pasar el flujo si `operand` es un número real válido."),
    "NOT_OK": DefinicionCaja("NOK", "pre", "out", ("operand",), familia="comparacion", tipos={"operand": "Real"},
                             descripcion="Deja pasar el flujo si `operand` NO es un número real válido."),
    # ------------------------------------------------------------------ funciones matemáticas
    "CALCULATE": _basica("Calc", ("in1", "in2"), _MATE, "Calcula `ecuacion` (p. ej. '(IN1 + IN2) * IN1') en `out`.",
                         plantillas={"SrcType": "Int"}, cardinalidad=2, abanico="in", ecuacion=True),
    "ADD": _basica("Add", ("in1", "in2"), _MATE, "out = in1 + in2 (+ in3...).", plantillas={"SrcType": AUTO},
                   cardinalidad=2, abanico="in"),
    "SUB": _basica("Sub", ("in1", "in2"), _MATE, "out = in1 - in2.", plantillas={"SrcType": AUTO}),
    "MUL": _basica("Mul", ("in1", "in2"), _MATE, "out = in1 * in2 (* in3...).", plantillas={"SrcType": AUTO},
                   cardinalidad=2, abanico="in"),
    "DIV": _basica("Div", ("in1", "in2"), _MATE, "out = in1 / in2 (entre enteros trunca).",
                   plantillas={"SrcType": AUTO}),
    "MOD": _basica("Mod", ("in1", "in2"), _MATE, "out = resto de in1 / in2 (solo enteros).",
                   plantillas={"SrcType": AUTO}),
    "NEG": _basica("Neg", ("in",), _MATE, "out = -in.", plantillas={"SrcType": "Int"}),
    "ABS": _basica("Abs", ("in",), _MATE, "out = valor absoluto de in.", plantillas={"SrcType": "Int"}),
    "INC": _basica("Inc", ("operand",), _MATE, "Suma 1 a `operand` (entrada/salida).", salidas=(),
                   plantillas={"DestType": "Int"}, tipos={"operand": "$DestType"}),
    "DEC": _basica("Dec", ("operand",), _MATE, "Resta 1 a `operand` (entrada/salida).", salidas=(),
                   plantillas={"DestType": "Int"}, tipos={"operand": "$DestType"}),
    "MIN": _basica("Min", ("in1", "in2"), _MATE, "out = el menor de las entradas.", plantillas={"value_type": "Int"},
                   cardinalidad=2, abanico="in", tipos=_VALOR_2),
    "MAX": _basica("Max", ("in1", "in2"), _MATE, "out = el mayor de las entradas.", plantillas={"value_type": "Int"},
                   cardinalidad=2, abanico="in", tipos=_VALOR_2),
    "LIMIT": _basica("Limit", ("mn", "in", "mx"), _MATE, "out = in acotado entre mn y mx.",
                     plantillas={"value_type": "Int"},
                     tipos={"mn": "$value_type", "in": "$value_type", "mx": "$value_type", "out": "$value_type"}),
    "SQR": _real("Sqr", "out = in al cuadrado."),
    "SQRT": _real("Sqrt", "out = raíz cuadrada de in."),
    "LN": _real("Ln", "out = logaritmo natural de in."),
    "EXP": _real("Exp", "out = e elevado a in."),
    "SIN": _real("Sin", "out = seno de in (radianes)."),
    "COS": _real("Cos", "out = coseno de in (radianes)."),
    "TAN": _real("Tan", "out = tangente de in (radianes)."),
    "ASIN": _real("Asin", "out = arcoseno de in (radianes)."),
    "ACOS": _real("Acos", "out = arcocoseno de in (radianes)."),
    "ATAN": _real("Atan", "out = arcotangente de in (radianes)."),
    "FRAC": _real("Frac", "out = parte decimal de in."),
    "EXPT": _basica("Expt", ("in1", "in2"), _MATE, "out = in1 elevado a in2.",
                    plantillas={"SrcType": "Real", "DestType": "Real"},
                    tipos={"in1": "$SrcType", "in2": "$DestType", "out": "$SrcType"}),
    # ------------------------------------------------------------------ transferencia
    "MOVE": _basica("Move", ("in",), _MOVER, "Copia `in` a out1 (y out2, out3... si se indican).",
                    salidas=("out1",), cardinalidad=1, abanico="out"),
    "MOVE_BLK": _basica("MoveBlockI", ("in", "count"), _MOVER,
                        "Copia `count` elementos de un arreglo (desde `in`) a otro (desde `out`).",
                        tipos={"in": "Elemento", "count": "UInt", "out": "Elemento"}),
    "UMOVE_BLK": _basica("MoveBlockU", ("in", "count"), _MOVER, "Como MOVE_BLK pero sin interrupciones.",
                         tipos={"in": "Elemento", "count": "UInt", "out": "Elemento"}),
    "FILL_BLK": _basica("FillBlockI", ("in", "count"), _MOVER,
                        "Rellena `count` elementos de un arreglo (desde `out`) con el valor `in`.",
                        tipos={"in": "Int", "count": "UInt", "out": "Elemento"}),
    "UFILL_BLK": _basica("FillBlockU", ("in", "count"), _MOVER, "Como FILL_BLK pero sin interrupciones.",
                         tipos={"in": "Int", "count": "UInt", "out": "Elemento"}),
    "SWAP": _basica("Swap", ("in",), _MOVER, "Invierte el orden de los bytes de in.", plantillas={"SrcType": "Word"}),
    # ------------------------------------------------------------------ conversión
    "CONVERT": _basica("Convert", ("in",), _CONV, "Convierte `in` de SrcType a DestType.",
                       plantillas={"SrcType": "Int", "DestType": "Real"}),
    "ROUND": _basica("Round", ("in",), _CONV, "Redondea un real al entero más cercano.",
                     plantillas={"SrcType": "Real", "DestType": "DInt"}),
    "CEIL": _basica("Ceil", ("in",), _CONV, "Entero inmediato superior de un real.",
                    plantillas={"SrcType": "Real", "DestType": "DInt"}),
    "FLOOR": _basica("Floor", ("in",), _CONV, "Entero inmediato inferior de un real.",
                     plantillas={"SrcType": "Real", "DestType": "DInt"}),
    "TRUNC": _basica("Trunc", ("in",), _CONV, "Parte entera de un real (sin redondear).",
                     plantillas={"SrcType": "Real", "DestType": "DInt"}),
    "SCALE_X": _basica("Scale_X", ("min", "value", "max"), _CONV,
                       "out = min + value * (max - min); value va de 0.0 a 1.0.",
                       plantillas={"SrcType": "Real", "DestType": "Int"},
                       tipos={"min": "$DestType", "value": "$SrcType", "max": "$DestType", "out": "$DestType"}),
    "NORM_X": _basica("Normalize", ("min", "value", "max"), _CONV, "out = (value - min) / (max - min); de 0.0 a 1.0.",
                      plantillas={"SrcType": "Int", "DestType": "Real"},
                      tipos={"min": "$SrcType", "value": "$SrcType", "max": "$SrcType", "out": "$DestType"}),
    # ------------------------------------------------------------------ operaciones lógicas con palabras
    "AND": _basica("And", ("in1", "in2"), _LOGICA, "out = in1 AND in2, bit a bit.", plantillas={"SrcType": "Word"},
                   cardinalidad=2, abanico="in"),
    "OR": _basica("Or", ("in1", "in2"), _LOGICA, "out = in1 OR in2, bit a bit.", plantillas={"SrcType": "Word"},
                  cardinalidad=2, abanico="in"),
    "XOR": _basica("Xor", ("in1", "in2"), _LOGICA, "out = in1 XOR in2, bit a bit.", plantillas={"SrcType": "Word"},
                   cardinalidad=2, abanico="in"),
    "INV": _basica("Inv", ("in",), _LOGICA, "out = complemento a uno de in.", plantillas={"SrcType": "Word"}),
    "DECO": _basica("Deco", ("in",), _LOGICA, "Pone a 1 en `out` el bit cuyo número indica `in`.",
                    plantillas={"value_type": "UInt", "return_type": "Word"},
                    tipos={"in": "$value_type", "out": "$return_type"}),
    "ENCO": _basica("Enco", ("in",), _LOGICA, "out = número del bit menos significativo que está a 1 en `in`.",
                    plantillas={"src_type": "Word"}, tipos={"in": "$src_type", "out": "Int"}),
    "SEL": _basica("Sel", ("g", "in0", "in1"), _LOGICA, "out = in0 si g es 0; in1 si g es 1.",
                   plantillas={"value_type": "Int"}, eno_desactivado=False,
                   tipos={"g": "Bool", "in0": "$value_type", "in1": "$value_type", "out": "$value_type"}),
    "MUX": _basica("Mux", ("k", "in0", "in1", "else"), _LOGICA, "out = la entrada in<k>; `else` si k no existe.",
                   plantillas={"SrcType": "Int"}, tipos={"k": "UInt"}, cardinalidad=2, abanico="in", abanico_desde=0,
                   eno_desactivado=False),
    "DEMUX": _basica("Demux", ("k", "in"), _LOGICA, "Copia `in` a la salida out<k>; a `else` si k no existe.",
                     salidas=("out0", "out1", "else"), plantillas={"SrcType": "Int"}, tipos={"k": "UInt"},
                     cardinalidad=2, abanico="out", abanico_desde=0, eno_desactivado=False),
    # ------------------------------------------------------------------ desplazamiento y rotación
    "SHR": _basica("Shr", ("in", "n"), _DESPL, "Desplaza `in` n bits a la derecha.", plantillas={"SrcType": "Word"},
                   tipos={"n": "UInt"}),
    "SHL": _basica("Shl", ("in", "n"), _DESPL, "Desplaza `in` n bits a la izquierda.", plantillas={"SrcType": "Word"},
                   tipos={"n": "UInt"}),
    "ROR": _basica("Rr", ("in", "n"), _DESPL, "Rota `in` n bits a la derecha.", plantillas={"SrcType": "Word"},
                   tipos={"n": "UInt"}),
    "ROL": _basica("Rl", ("in", "n"), _DESPL, "Rota `in` n bits a la izquierda.", plantillas={"SrcType": "Word"},
                   tipos={"n": "UInt"}),
    # ------------------------------------------------------------------ regulación
    # La instancia es el objeto tecnológico (DB global): créalo antes con tia_tecnologia.
    "PID_COMPACT": DefinicionCaja("PID_Compact", "en", "eno", _PID_ENTRADAS, _PID_SALIDAS, requiere_instancia=True,
                                  version="2.2", familia="regulacion",
                                  descripcion="Regulador PID con autoajuste. Va en un OB de alarma cíclica (OB30).",
                                  nota="Versión según firmware de la CPU.",
                                  tipos={"Setpoint": "Real", "Input": "Real", "Input_PER": "Int", "Output": "Real",
                                         "Output_PER": "Int", "Output_PWM": "Bool", "State": "Int", "Error": "Bool"}),
}

ALIAS = {"CONV": "CONVERT", "CALC": "CALCULATE", "INRANGE": "IN_RANGE", "OUTRANGE": "OUT_RANGE"}
_PLANTILLAS_TIPO_CARDINALIDAD = {"Card"}

# Instrucciones KOP que no son cajas del catálogo: se escriben con su propio nodo JSON.
# nodo -> (qué hace, ejemplo JSON, nombres con los que se conoce en TIA)
ELEMENTOS_BASICOS = {
    "contacto": ("Contacto normalmente abierto; con `negado`, normalmente cerrado.",
                 '{"contacto": "#Marcha"}  {"contacto": "#Paro", "negado": true}', ("CONTACTO", "CONTACTO_NC")),
    "not": ("Invierte el flujo (--|NOT|--).", '{"not": true}', ("NOT",)),
    "flanco": ("Contacto de flanco P o N de un operando; `memoria` guarda su estado anterior.",
               '{"flanco": "P", "operando": "#Pulsador", "memoria": "#Pulsador_Mem"}', ("FLANCO_P", "FLANCO_N")),
    "bobina": ("Bobina de asignación; con `negada` asigna el flujo invertido.",
               '{"bobina": "#Motor"}  {"bobina": "#Libre", "negada": true}', ("BOBINA", "BOBINA_NEGADA")),
    "set / reset": ("Bobinas de puesta a 1 (S) y a 0 (R).", '{"set": "#Falla"}  {"reset": "#Falla"}',
                    ("SET", "RESET", "S", "R")),
    "bobina_flanco": ("Bobina P o N: operando en 1 durante un ciclo al cambiar el flujo; lleva `memoria`.",
                      '{"bobina_flanco": "P", "operando": "#Pulso", "memoria": "#Pulso_Mem"}', ()),
    "reset_temporizador": ("Bobina RT: pone a cero un temporizador IEC.",
                           '{"reset_temporizador": "#T_Arranque"}', ("RT",)),
    "bobina_temporizador": ("Bobinas TP, TON, TOF y TONR (arrancan un temporizador IEC) y PT (le carga el tiempo). "
                            "La instancia es IEC_TIMER o TON_TIME. Normalmente es más clara la caja TON/TOF/TP.",
                            '{"bobina_temporizador": "TON", "instancia": "#T_Arranque", "tiempo": "T#5s"}', ("PT",)),
    "comparar": ("Contacto de comparación ==, <>, >, >=, <, <= con `tipo` (Int por defecto).",
                 '{"comparar": ["#Nivel", ">", "50"], "tipo": "Int"}', ("CMP",)),
    "llamar": ("Llamada a un FB (con instancia) o FC del proyecto; los tipos se leen de TIA.",
               '{"llamar": "FB_Motor", "instancia": "DB_Motor1", "parametros": {"Marcha": "#Marcha"}}', ("CALL",)),
    "saltar / saltar_si_no": ("JMP y JMPN: saltan a la red que lleva esa `etiqueta`. Cierran el escalón. "
                              "Úsalos poco: una secuencia se lee mejor como máquina de estados.",
                              '{"saltar": "FIN"}  y en la red destino: {"etiqueta": "FIN", "logica": [...]}',
                              ("JMP", "JMPN", "LABEL")),
    "retornar": ("RET: termina el bloque si hay flujo; puede fijar el valor que devuelve en ENO.",
                 '{"retornar": true}  {"retornar": "TRUE"}  {"retornar": "FALSE"}  {"retornar": "#Ok"}', ("RET",)),
}


def elemento_basico(nombre: str) -> str | None:
    """Ficha de un elemento básico, buscado por su nodo JSON o por su nombre en TIA (JMP, RT, CMP >=...)."""
    clave = str(nombre).strip().upper().split(" ")[0]
    for nodo, (descripcion, ejemplo, nombres) in ELEMENTOS_BASICOS.items():
        if clave in nombres or clave.lower() in nodo.split(" / "):
            return f"{nodo} — {descripcion}\nEjemplo: {ejemplo}"
    return None


# Instrucciones básicas de S7-1200 que se dejan a SCL (allí son más claras y seguras).
MEJOR_EN_SCL = {
    "JMP_LIST": "usar CASE en SCL", "SWITCH": "usar CASE o IF/ELSIF en SCL",
    "SERIALIZE": "usar SCL", "DESERIALIZE": "usar SCL", "MOVE_BLK_VARIANT": "usar SCL",
    "VARIANT_GET": "usar SCL", "VARIANT_PUT": "usar SCL", "COUNT_OF_ELEMENTS": "usar SCL",
    "FIELDREAD": "obsoleta: indexar el arreglo directamente", "FIELDWRITE": "obsoleta: indexar el arreglo",
    "LOWER_BOUND": "usar SCL", "UPPER_BOUND": "usar SCL",
}


def clave_canonica(nombre: str) -> str:
    clave = str(nombre).strip().upper()
    return ALIAS.get(clave, clave)


def definicion(nombre: str) -> DefinicionCaja:
    clave = clave_canonica(nombre)
    if clave not in CATALOGO:
        pista = f" Para {clave}: {MEJOR_EN_SCL[clave]}." if clave in MEJOR_EN_SCL else ""
        raise EntradaInvalida(f"Instrucción '{nombre}' no está en el catálogo KOP.{pista} Disponibles: "
                              f"{', '.join(sorted(CATALOGO))}. Para otra instrucción de librería usa `caja_libre` "
                              f"(parte, version, flujo) o SCL.")
    return CATALOGO[clave]


def definicion_libre(datos: dict) -> DefinicionCaja:
    """Caja definida por quien llama (instrucciones de librería que no están en el catálogo)."""
    try:
        flujo = datos.get("flujo", ["en", "eno"])
        return DefinicionCaja(parte=str(datos["parte"]), flujo_entrada=flujo[0], flujo_salida=flujo[1],
                              entradas=tuple(datos.get("entradas", {})), salidas=tuple(datos.get("salidas", {})),
                              version=datos.get("version"), requiere_instancia=bool(datos.get("instancia")),
                              familia="libre", tipos=dict(datos.get("tipos", {})))
    except (KeyError, IndexError, TypeError) as e:
        raise EntradaInvalida('caja_libre necesita al menos {"parte": "NOMBRE"}; opcionales: version, '
                              'flujo ["en", "eno"], instancia, entradas, salidas, plantillas.') from e


def tipo_plantilla(nombre: str) -> str:
    return "Cardinality" if nombre in _PLANTILLAS_TIPO_CARDINALIDAD else "Type"


def version_tipo_sistema(tipo_dato: str) -> str | None:
    """Versión que exige TIA al declarar multiinstancias de sistema (TON_TIME, CTU_INT, ...)."""
    for d in CATALOGO.values():
        if d.tipo_instancia and d.tipo_instancia.upper() == tipo_dato.upper():
            return d.version
    return None


# --------------------------------------------------------------------------- verificación en TIA real
@lru_cache(maxsize=1)
def _verificacion() -> dict:
    if not _RUTA_VERIFICACION.exists():
        return {}
    return json.loads(_RUTA_VERIFICACION.read_text(encoding="utf-8")).get("instrucciones", {})


def estado_verificacion(clave: str) -> str:
    """'ok' (importada y compilada en TIA V17), 'falla' o 'sin_probar'."""
    return _verificacion().get(clave_canonica(clave), {}).get("estado", "sin_probar")


def con_plantillas(d: DefinicionCaja, **plantillas: str) -> DefinicionCaja:
    return replace(d, plantillas={**d.plantillas, **plantillas})


# --------------------------------------------------------------------------- ayuda
_MARCAS = {"ok": "", "falla": " [FALLA en V17: usar SCL]", "sin_probar": " [sin verificar en V17]"}


def familias() -> list[str]:
    return sorted({d.familia for d in CATALOGO.values()})


def resumen_catalogo(familia: str | None = None) -> list[str]:
    lineas = []
    for clave, d in sorted(CATALOGO.items(), key=lambda par: (par[1].familia, par[0])):
        if familia and d.familia != familia:
            continue
        pines = f"flujo {d.flujo_entrada}->{d.flujo_salida or 'fin'}; entradas {', '.join(d.entradas) or '-'}; " \
                f"salidas {', '.join(d.salidas) or '-'}"
        instancia = f"; instancia {d.tipo_instancia or 'DB'}" if d.requiere_instancia else ""
        lineas.append(f"[{d.familia}] {clave}: {pines}{instancia}{_MARCAS[estado_verificacion(clave)]}")
    return lineas


def ayuda_instruccion(nombre: str) -> str:
    """Ficha de una instrucción: qué hace, pines con su tipo, plantillas, instancia y ejemplo JSON."""
    clave = clave_canonica(nombre)
    if clave not in CATALOGO:
        basico = elemento_basico(nombre)
        if basico:
            return basico
        if clave in MEJOR_EN_SCL:
            return f"{clave}: no se genera en KOP; {MEJOR_EN_SCL[clave]}."
        parecidas = [c for c in CATALOGO if clave[:3] and c.startswith(clave[:3])]
        return (f"'{nombre}' no está en el catálogo de cajas KOP. " + (f"Parecidas: {', '.join(parecidas)}. "
                if parecidas else "") + "Elementos básicos (contacto, bobina, comparar...): action='ayuda_kop'.")
    d = CATALOGO[clave]

    def pin(p: str) -> str:
        tipo = d.tipos.get(p, "")
        return f"{p} ({tipo.replace('$', 'plantilla ')})" if tipo else p

    lineas = [f"{clave} — {d.descripcion}", f"Familia: {d.familia}. Estado: {estado_verificacion(clave)}.",
              f"Flujo: entra por `{d.flujo_entrada}`, sale por `{d.flujo_salida or '(cierra el escalón)'}`.",
              f"Entradas: {', '.join(map(pin, d.entradas)) or '-'}",
              f"Salidas: {', '.join(map(pin, d.salidas)) or '-'}"]
    if d.abanico:
        lineas.append(f"Admite más pines `{d.abanico}N` (desde {d.abanico}{d.abanico_desde}); Card se calcula solo.")
    if d.plantillas:
        lineas.append("Plantillas: " + ", ".join(f"{n}={v}" for n, v in d.plantillas.items())
                      + (" (Auto = TIA deduce el tipo de los operandos)" if AUTO in d.plantillas.values() else ""))
    if d.requiere_instancia:
        lineas.append(f"Instancia obligatoria: #Multiinstancia de tipo {d.tipo_instancia} en Static, o \"DB\"."
                      if d.tipo_instancia else "Instancia obligatoria: el DB del objeto tecnológico.")
    if d.ecuacion:
        lineas.append('Lleva "ecuacion": "(IN1 + IN2) * IN1".')
    if d.nota:
        lineas.append(d.nota)
    ejemplo = {"caja": clave}
    if d.requiere_instancia:
        ejemplo["instancia"] = "#Instancia"
    if d.entradas:
        ejemplo["entradas"] = {p: "..." for p in d.entradas}
    if d.salidas:
        ejemplo["salidas"] = {p: "..." for p in d.salidas}
    lineas.append("Ejemplo: " + json.dumps(ejemplo, ensure_ascii=False))
    return "\n".join(lineas)

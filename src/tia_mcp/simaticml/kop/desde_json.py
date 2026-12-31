"""Convierte la especificación JSON que envía Claude en elementos KOP.

Bloque:
  {"tipo": "FB", "nombre": "FB_Motor", "numero": 10, "titulo": "...", "comentario": "...",
   "interfaz": {"Input": [{"nombre": "Marcha", "tipo": "Bool", "comentario": "..."}],
                "Static": [{"nombre": "T_Arranque", "tipo": "TON_TIME"}]},
   "redes": [{"titulo": "...", "comentario": "...", "logica": NODO, "etiqueta": "FIN"}]}   (etiqueta: opcional)

NODO (una lista equivale a "serie"):
  {"contacto": "#Marcha"}                    {"contacto": "#Paro", "negado": true}      {"not": true}
  {"flanco": "P", "operando": "#Pulsador", "memoria": "#Pulsador_Flanco"}
  {"bobina": "#Motor"}   {"bobina": "#Libre", "negada": true}   {"set": "#Falla"}   {"reset": "#Falla"}
  {"bobina_flanco": "P", "operando": "#Pulso", "memoria": "#Pulso_Mem"}   {"reset_temporizador": "#T_Arranque"}
  {"bobina_temporizador": "TON", "instancia": "#T_Arranque", "tiempo": "T#5s"}      (TP, TON, TOF, TONR o PT)
  {"saltar": "FIN"}   {"saltar_si_no": "FIN"}        (JMP / JMPN a la red que lleva "etiqueta": "FIN")
  {"saltar_lista": "#Paso", "destinos": ["P0", "P1", "P2"]}                 (JMP_LIST: #Paso = 0 salta a P0...)
  {"saltar_segun": "#Nivel", "tipo": "Int", "casos": [["==", "0", "VACIO"], [">", "90", "LLENO"]],
   "si_no": "NORMAL"}                               (SWITCH: el primer caso que se cumple; si ninguno, `si_no`)
  {"retornar": true}  {"retornar": "TRUE"}  {"retornar": "FALSE"}  {"retornar": "#Ok"}       (RET)
  {"comparar": ["#Nivel", ">", "50"], "tipo": "Int"}
  {"caja": "TON", "instancia": "#T_Arranque", "entradas": {"PT": "T#5s"}, "salidas": {"ET": "#Tiempo"}}
  {"caja": "ADD", "entradas": {"in1": "#A", "in2": "#B", "in3": "5"}, "salidas": {"out": "#Suma"}}
  {"caja": "CALCULATE", "ecuacion": "(IN1 + IN2) * IN1", "plantillas": {"SrcType": "Real"}, "entradas": {...}}
  {"caja_libre": {"parte": "RD_SYS_T", "version": "1.0", "flujo": ["en", "eno"],
                  "plantillas": {"date_type": "DTL"}}, "salidas": {"OUT": "#Ahora", "RET_VAL": "#Ret"}}
  {"llamar": "FB_Motor", "instancia": "DB_Motor1", "parametros": {"Marcha": "\"Marcha\""}}
  {"serie": [NODO, ...]}   {"paralelo": [NODO, NODO, ...]}   (paralelo = condiciones en O)
  {"derivar": [NODO, NODO, ...]}                              (varias salidas con el mismo flujo; va al final)
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ...errores import EntradaInvalida
from ..ob import clase_ob
from .elementos import (
    Bobina,
    BobinaTemporizador,
    Caja,
    CasoSalto,
    Comparacion,
    Contacto,
    ContactoFlanco,
    DefinicionBloque,
    Derivacion,
    LlamadaBloque,
    Negacion,
    Paralelo,
    Parametro,
    Red,
    Retorno,
    Salto,
    SaltoLista,
    SaltoSegun,
    Serie,
    Variable,
)

# bloque llamado -> {parámetro: (sección, tipo)}; lo provee el servicio leyendo TIA
InterfazDe = Callable[[str], dict[str, tuple[str, str]]]


def bloque_desde_json(datos: dict[str, Any], interfaz_de: InterfazDe | None = None) -> DefinicionBloque:
    try:
        return DefinicionBloque(
            tipo=str(datos["tipo"]).upper(),
            nombre=datos["nombre"],
            numero=int(datos["numero"]),
            titulo=datos.get("titulo", ""),
            comentario=datos.get("comentario", ""),
            tipo_ob=clase_ob(datos.get("tipo_ob", "ProgramCycle")).clase,
            interfaz={seccion: [_variable(v) for v in variables]
                      for seccion, variables in datos.get("interfaz", {}).items()},
            redes=[_red(r, interfaz_de) for r in datos["redes"]],
        )
    except KeyError as e:
        raise EntradaInvalida(f"Falta el campo obligatorio {e} en la especificación del bloque.") from e


def _variable(datos: dict[str, Any]) -> Variable:
    return Variable(nombre=datos["nombre"], tipo=datos.get("tipo", "Bool"), comentario=datos.get("comentario", ""),
                    valor_inicial=str(datos.get("valor_inicial", "")), version=datos.get("version"))


def _red(datos: dict[str, Any], interfaz_de: InterfazDe | None) -> Red:
    return Red(titulo=datos.get("titulo", ""), comentario=datos.get("comentario", ""),
               logica=nodo(datos["logica"], interfaz_de), etiqueta=str(datos.get("etiqueta", "")))


def nodo(datos: Any, interfaz_de: InterfazDe | None = None) -> Any:
    try:
        return _nodo(datos, interfaz_de)
    except (KeyError, ValueError) as e:
        raise EntradaInvalida(f"Nodo KOP incompleto o mal formado ({e}): {datos!r}. Ver action='ayuda_kop'.") from e


def _nodo(datos: Any, interfaz_de: InterfazDe | None) -> Any:  # noqa: PLR0912
    if isinstance(datos, list):
        return Serie(*(nodo(d, interfaz_de) for d in datos))
    if not isinstance(datos, dict):
        raise EntradaInvalida(f"Nodo KOP no válido: {datos!r}")
    if "serie" in datos:
        return Serie(*(nodo(d, interfaz_de) for d in datos["serie"]))
    if "paralelo" in datos:
        return Paralelo(*(nodo(d, interfaz_de) for d in datos["paralelo"]))
    if "derivar" in datos:
        return Derivacion(*(nodo(d, interfaz_de) for d in datos["derivar"]))
    if "contacto" in datos:
        return Contacto(datos["contacto"], bool(datos.get("negado", False)))
    if "not" in datos:
        return Negacion()
    if "flanco" in datos:
        return ContactoFlanco(datos["operando"], datos["memoria"], str(datos["flanco"]).upper())
    if "bobina_flanco" in datos:
        return Bobina(datos["operando"], f"{str(datos['bobina_flanco']).upper()}Coil", memoria=datos["memoria"])
    if "reset_temporizador" in datos:
        return Bobina(datos["reset_temporizador"], "ResetIECTimerCoil")
    if "bobina_temporizador" in datos:
        return BobinaTemporizador(str(datos["bobina_temporizador"]).upper(), datos["instancia"], str(datos["tiempo"]))
    if "saltar" in datos or "saltar_si_no" in datos:
        return Salto(str(datos.get("saltar") or datos["saltar_si_no"]), si_no="saltar_si_no" in datos)
    if "saltar_lista" in datos:
        return SaltoLista(str(datos["saltar_lista"]), tuple(str(e) for e in datos["destinos"]))
    if "saltar_segun" in datos:
        casos = tuple(CasoSalto(str(operador), str(valor), str(etiqueta))
                      for operador, valor, etiqueta in datos["casos"])
        return SaltoSegun(str(datos["saltar_segun"]), casos, str(datos["si_no"]), str(datos.get("tipo", "Int")))
    if "retornar" in datos:
        valor = datos["retornar"]
        return Retorno(None if valor is True or valor in ("", None) else str(valor))
    if "bobina" in datos:
        return Bobina(datos["bobina"], negada=bool(datos.get("negada", False)))
    for clave, tipo in (("set", "SCoil"), ("reset", "RCoil")):
        if clave in datos:
            return Bobina(datos[clave], tipo)
    if "comparar" in datos:
        a, operador, b = datos["comparar"]
        return Comparacion(a, operador, b, datos.get("tipo", "Int"))
    if "caja" in datos or "caja_libre" in datos:
        libre = datos.get("caja_libre")
        if libre is not None and (not isinstance(libre, dict) or "parte" not in libre):
            raise EntradaInvalida('caja_libre debe ser un objeto con al menos {"parte": "NOMBRE"}.')
        plantillas = {**(libre or {}).get("plantillas", {}), **datos.get("plantillas", {})}
        return Caja(datos.get("caja") or (libre or {})["parte"], datos.get("instancia"),
                    {p: str(v) for p, v in datos.get("entradas", {}).items()},
                    {p: str(v) for p, v in datos.get("salidas", {}).items()},
                    {p: str(v) for p, v in plantillas.items()},
                    datos.get("version") or (libre or {}).get("version"), bool(datos.get("eno", False)),
                    datos.get("ecuacion"), libre)
    if "llamar" in datos:
        return _llamada(datos, interfaz_de)
    raise EntradaInvalida(f"Nodo KOP no reconocido (claves: {', '.join(datos)}). Ver la ayuda de crear_kop.")


def _llamada(datos: dict[str, Any], interfaz_de: InterfazDe | None) -> LlamadaBloque:
    bloque = datos["llamar"]
    tipo = str(datos.get("tipo", "FB" if datos.get("instancia") else "FC")).upper()
    interfaz = interfaz_de(bloque) if interfaz_de else {}
    parametros = {}
    for nombre, valor in datos.get("parametros", {}).items():
        explicito = valor if isinstance(valor, dict) else {"op": valor}
        seccion, tipo_dato = interfaz.get(nombre, (explicito.get("seccion"), explicito.get("tipo")))
        if not seccion or not tipo_dato:
            raise EntradaInvalida(f"No conozco la sección/tipo del parámetro '{nombre}' de {bloque}. "
                                  f"¿Existe el bloque? Si no, indícalo: {{\"op\": ..., \"seccion\": \"Input\", "
                                  f"\"tipo\": \"Bool\"}}.")
        parametros[nombre] = Parametro(seccion, tipo_dato, explicito["op"])
    return LlamadaBloque(bloque, tipo, datos.get("instancia"), parametros)

"""Herramientas de programa: `tia_bloques` (leer), `tia_programar` (escribir), `tia_udt`, `tia_compilar`."""
from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..errores import EntradaInvalida
from ..openness import bloques, conocimiento, hardware, tipos, vigilar
from ..openness.compilacion import compilar
from ..simaticml import ob
from ..simaticml.estilos import maquina_estados
from ..simaticml.kop.instrucciones import resumen_catalogo
from ..simaticml.lector import leer_bloque
from ..simaticml.texto import bloque_como_texto
from .contexto import ESCRITURA, LECTURA, Contexto, accion_desconocida, requerido

AYUDA_KOP = """Especificación JSON de crear_kop y crear_fup (fichas de cada instrucción: tia_instrucciones):
{"tipo": "FB|FC|OB", "nombre": "FB_Motor", "numero": 10 (opcional), "titulo": "", "comentario": "",
 "tipo_ob": "ProgramCycle|Startup|CyclicInterrupt|..." (solo OB; clases y números: action='ayuda_ob'),
 "tiempo_ciclo_ms": 100, "desfase_ms": 0 (solo OB CyclicInterrupt),
 "interfaz": {"Input": [{"nombre": "Marcha", "tipo": "Bool", "comentario": ""}],
              "Static": [{"nombre": "T_Arranque", "tipo": "TON_TIME"}, {"nombre": "Datos", "tipo": "\\"UDT_Motor\\""},
                         {"nombre": "Lista", "tipo": "Array[0..9] of Int"}],
              "Constant": [{"nombre": "MAXIMO", "tipo": "Int", "valor_inicial": "100"}]},
 "redes": [{"titulo": "", "comentario": "", "logica": NODO}]}
NODO (lista = serie):
 {"contacto": "#Marcha"} {"contacto": "#Paro", "negado": true} {"not": true}
 {"flanco": "P", "operando": "#S", "memoria": "#S_Mem"}
 {"bobina": "#Motor"} {"bobina": "#Libre", "negada": true} {"set": "#X"} {"reset": "#X"}
 {"bobina_flanco": "P", "operando": "#Pulso", "memoria": "#Pulso_Mem"} {"reset_temporizador": "#T_Arranque"}
 {"bobina_temporizador": "TON", "instancia": "#T_Arranque", "tiempo": "T#5s"}   (TP, TON, TOF, TONR o PT)
 {"saltar": "FIN"} {"saltar_si_no": "FIN"}  (la red destino lleva "etiqueta": "FIN")  {"retornar": true}
 {"saltar_lista": "#Paso", "destinos": ["P0", "P1", "P2"]}   (JMP_LIST: #Paso = 0 salta a P0, 1 a P1...)
 {"saltar_segun": "#Nivel", "tipo": "Int", "casos": [["==", "0", "VACIO"], [">", "90", "LLENO"]],
  "si_no": "NORMAL"}   (SWITCH: salta a la etiqueta del primer caso que se cumple; si ninguno, a `si_no`)
 {"comparar": ["#Nivel", ">", "50"], "tipo": "Int"}
 {"caja": "TON", "instancia": "#T_Arranque", "entradas": {"PT": "T#5s"}, "salidas": {"ET": "#Tiempo"}}
 {"caja": "ADD", "entradas": {"in1": "#A", "in2": "#B", "in3": "5"}, "salidas": {"out": "#Suma"}}  (tipo Auto)
 {"caja": "MOVE", "entradas": {"in": "0"}, "salidas": {"out1": "#A", "out2": "#B"}}
 {"caja": "CALCULATE", "ecuacion": "(IN1 + IN2) * IN1", "plantillas": {"SrcType": "Real"}, "entradas": {...}}
 {"caja_libre": {"parte": "RD_SYS_T", "version": "1.0", "plantillas": {"date_type": "DTL"}},
  "salidas": {"OUT": "#Ahora", "RET_VAL": "#Ret"}}   (instrucción de librería que no está en el catálogo)
 {"llamar": "FB_Motor", "instancia": "DB_Motor1", "parametros": {"Marcha": "\\"Marcha\\""}}  (tipos leídos de TIA)
 {"serie": [...]}   {"paralelo": [NODO, NODO]}  (condiciones en O)
 {"derivar": [NODO, NODO]}  (varias salidas con el mismo flujo; va al final del escalón)
Reglas: tras una bobina pueden ir más bobinas; las cajas con EN/ENO se insertan como en TIA (ENO sin evaluar:
 "eno": true lo activa); los pines de datos sin usar se pueden omitir; "plantillas" fija el tipo (SrcType...).
Operandos: #local, "Global", "DB".campo, #Inst.Q, #Lista[3], #Lista[#i], #Palabra.%X0, #CONSTANTE,
 T#5s, 10, 2.5, TRUE, 16#FF, %I0.0 (mejor simbólico).
FUP (crear_fup): la MISMA especificación. Los contactos en serie pasan a ser entradas de una caja AND, el paralelo
 una caja OR, "negado" y "not" una marca de negación en el pin, y una bobina una asignación. Una caja o llamada
 sin condición delante queda con EN libre (se ejecuta siempre)."""


AYUDA_OB = """OB de un S7-1200 (cada clase se creó en TIA V17, firmware V4.5). `tipo_ob` es la clase:
- KOP o FUP: crear_kop / crear_fup con "tipo": "OB", "tipo_ob" y, en la alarma cíclica, "tiempo_ciclo_ms".
- SCL: crear_ob (OB vacío de esa clase) y después importar_scl con ORGANIZATION_BLOCK del mismo nombre.
Sin "numero" se usa el habitual de la clase si está libre; si no, uno libre desde 123.
Un OB debe ser delgado: solo llama a los FB y FC que hacen el trabajo.
Clase: número, uso"""


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_bloques(action: Literal["listar", "leer", "xml", "fuente", "exportar_todo"],
                          plc: str | None = None, nombre: str | None = None, filtro: str | None = None,
                          carpeta: str | None = None, limite: int = formato.LIMITE_POR_DEFECTO) -> str:
        """Leer el programa del PLC (`plc` opcional si hay uno solo).

        - listar: bloques con tipo, número, lenguaje, consistencia y carpeta (`filtro` por texto); de cada OB,
          su clase y, si es de alarma cíclica, cada cuántos ms se ejecuta.
        - leer: `nombre` → KOP/FUP como lógica en texto + interfaz; SCL/STL/DB como fuente. Un bloque que ya
          existía hay que leerlo (leer, xml o fuente) antes de escribir encima con tia_programar.
        - xml: SimaticML crudo del bloque `nombre` (para copiar formato o editar a mano).
        - fuente: fuente SCL/STL/DB generada por TIA.
        - exportar_todo: XML + .scl + .txt + UDT + tags a `carpeta` (para versionar en Git) y perfil de estilo.
        """
        def ejecutar():
            s = ctx.sesion
            sw = hardware.plc(s, plc)
            if action == "listar":
                filas = [formato.fila(b.nombre, tipo=b.tipo, n=b.numero, lenguaje=b.lenguaje, clase=b.clase_ob,
                                      ciclo_ms=b.ciclo_ms, desfase_ms=b.desfase_ms or None, carpeta=b.carpeta,
                                      instancia_de=b.instancia_de, inconsistente="sí" if not b.consistente else None)
                         for b in bloques.listar(sw)]
                return formato.lineas("Bloques", formato.filtrar(filas, filtro), limite)
            if action == "exportar_todo":
                destino = requerido(carpeta, "carpeta", action)
                return conocimiento.exportar_programa(s, destino)
            if action not in ("leer", "xml", "fuente"):
                raise accion_desconocida(action, ["listar", "leer", "xml", "fuente", "exportar_todo"])
            bloque = bloques.buscar(sw, requerido(nombre, "nombre", action))
            contenido = _contenido(s, sw, bloque, action)
            vigilar.visto(s, sw, bloque)
            return contenido
        return await ctx.ejecutar(ejecutar, "tia_bloques", action)

    @servidor.tool(annotations=ESCRITURA)
    async def tia_programar(action: Literal["crear_kop", "crear_fup", "importar_scl", "importar_xml", "crear_ob",
                                            "crear_db_instancia", "borrar_bloque", "ayuda_kop", "ayuda_ob",
                                            "crear_maquina_estados", "ayuda_maquina_estados"],
                            plc: str | None = None, especificacion: dict[str, Any] | None = None,
                            codigo: str | None = None, xml: str | None = None, carpeta: str | None = None,
                            nombre: str | None = None, fb: str | None = None, numero: int | None = None,
                            compilar_despues: bool = True, restaurar_si_falla: bool = True,
                            sobrescribir: bool = False) -> str:
        """Escribir programa. Cada escritura valida, respalda el bloque si existía, importa y COMPILA;
        si no compila y el bloque existía, lo restaura. Devuelve los errores para corregirlos.

        Un bloque o UDT que ya estaba en el proyecto antes de esta sesión no se pisa sin haberlo leído
        (tia_bloques / tia_udt leer), ni si cambió en TIA después de leerlo; borrarlo pide lo mismo.
        `sobrescribir`=true lo reemplaza o lo borra sin leer: solo cuando el usuario lo pidió así.

        - ayuda_kop: formato JSON de los bloques KOP y catálogo de cajas. La ficha de cada instrucción
          (pines, tipos, ejemplo) está en tia_instrucciones(action='ayuda', nombre=...).
        - crear_kop: `especificacion` JSON (FB/FC/OB en KOP). Usa action='ayuda_kop' la primera vez.
        - crear_fup: la misma `especificacion`, pero el bloque se crea en FUP (cajas AND/OR, asignaciones).
        - importar_scl: `codigo` SCL con uno o varios FUNCTION_BLOCK/FUNCTION/DATA_BLOCK/TYPE.
          Ideal para PID, cálculos, máquinas de estado y UDT. Un ORGANIZATION_BLOCK nuevo entra siempre como
          ciclo de programa: para otra clase, crea antes el OB con crear_ob y usa el mismo nombre.
        - crear_ob: `especificacion` {"nombre", "tipo_ob", "numero" (opcional), "tiempo_ciclo_ms", "desfase_ms"}
          → OB vacío en SCL de esa clase (arranque, alarma cíclica...), listo para importar_scl. Si el OB ya
          existe, solo le cambia el tiempo de ciclo. Clases y números: action='ayuda_ob'.
        - importar_xml: `xml` SimaticML completo.
        - crear_maquina_estados: `especificacion` de una máquina de estados Moore o Mealy → FB en KOP o FUP
          (comparadores + MOVE) o SCL (CASE), más su diagrama de estados (Mermaid) para documentar.
          Ver action='ayuda_maquina_estados'. Para programación por BANDERAS (S/R) usa crear_kop.
        - crear_db_instancia: `nombre` del DB + `fb` [+ `numero`].
        - borrar_bloque: `nombre`. Si ya estaba en el proyecto, hay que haberlo leído (o `sobrescribir`=true).
        `carpeta` = carpeta de bloques destino ('Motores/Bombas'), se crea si no existe.
        """
        def ejecutar():
            if action == "ayuda_kop":
                return "\n".join([AYUDA_KOP, "", "Catálogo de cajas (KOP y FUP):", *resumen_catalogo()])
            if action == "ayuda_maquina_estados":
                return maquina_estados.__doc__ or ""
            if action == "ayuda_ob":
                return "\n".join([AYUDA_OB, *(f"  {linea}" for linea in ob.ayuda_clases())])
            ctx.exigir_escritura()
            sw = hardware.plc(ctx.sesion, plc)
            p = ctx.programador
            p.sobrescribir_sin_leer = sobrescribir
            if action == "crear_kop":
                return p.crear_kop(sw, requerido(especificacion, "especificacion", action), carpeta,
                                   compilar_despues, restaurar_si_falla)
            if action == "crear_fup":
                return p.crear_fup(sw, requerido(especificacion, "especificacion", action), carpeta,
                                   compilar_despues, restaurar_si_falla)
            if action == "importar_scl":
                return p.importar_scl(sw, requerido(codigo, "codigo", action), carpeta, compilar_despues,
                                      restaurar_si_falla)
            if action == "importar_xml":
                return p.importar_xml(sw, requerido(xml, "xml", action), carpeta, compilar_despues,
                                      restaurar_si_falla)
            if action == "crear_ob":
                return p.crear_ob(sw, requerido(especificacion, "especificacion", action), carpeta)
            if action == "crear_maquina_estados":
                return _crear_maquina_estados(p, sw, requerido(especificacion, "especificacion", action), carpeta,
                                              compilar_despues, restaurar_si_falla)
            if action == "crear_db_instancia":
                return bloques.crear_db_instancia(sw, requerido(nombre, "nombre", action),
                                                  requerido(fb, "fb", action), numero)
            if action == "borrar_bloque":
                return _borrar(ctx.sesion, sw, bloques.buscar(sw, requerido(nombre, "nombre", action)),
                               bloques.borrar, sobrescribir)
            raise accion_desconocida(action, ["crear_kop", "crear_fup", "importar_scl", "importar_xml", "crear_ob",
                                              "crear_db_instancia", "borrar_bloque", "ayuda_kop", "ayuda_ob",
                                              "crear_maquina_estados", "ayuda_maquina_estados"])
        return await ctx.ejecutar(ejecutar, "tia_programar", action)

    @servidor.tool(annotations=ESCRITURA)
    async def tia_udt(action: Literal["listar", "leer", "crear", "borrar"], plc: str | None = None,
                      nombre: str | None = None, codigo: str | None = None) -> str:
        """Tipos de datos de usuario (UDT / PLC data types).

        - listar | leer: `nombre` → estructura con tipos, valores iniciales y comentarios.
        - crear: `codigo` SCL, p. ej. TYPE "UDT_Motor" VERSION : 0.1 STRUCT Marcha : Bool; ... END_STRUCT;
          END_TYPE (varios TYPE en un mismo código; también sirve para modificar uno existente).
        - borrar: `nombre`. Si ya estaba en el proyecto, hay que haberlo leído antes.
        Para usar un UDT en una interfaz o tag, escribe el tipo entre comillas: "UDT_Motor".
        """
        def ejecutar():
            sw = hardware.plc(ctx.sesion, plc)
            if action == "listar":
                return formato.lineas("UDT", [formato.fila(n, carpeta=c, inconsistente=None if ok else "sí")
                                              for n, c, ok in tipos.listar(sw)])
            if action == "leer":
                udt = tipos.buscar(sw, requerido(nombre, "nombre", action))
                texto = bloque_como_texto(leer_bloque(tipos.xml_de(ctx.sesion, udt)))
                vigilar.visto(ctx.sesion, sw, udt)
                return texto
            ctx.exigir_escritura()
            if action == "crear":
                return ctx.programador.importar_scl(sw, requerido(codigo, "codigo", action))
            if action == "borrar":
                return _borrar(ctx.sesion, sw, tipos.buscar(sw, requerido(nombre, "nombre", action)),
                               lambda udt: tipos.borrar(sw, str(udt.Name)))
            raise accion_desconocida(action, ["listar", "leer", "crear", "borrar"])
        return await ctx.ejecutar(ejecutar, "tia_udt", action)

    _registrar_compilar(servidor, ctx)


def _registrar_compilar(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=LECTURA)
    async def tia_compilar(action: Literal["software", "bloque", "hardware"] = "software", plc: str | None = None,
                           nombre: str | None = None) -> str:
        """Compilar y obtener errores/advertencias con su ubicación (bloque › red). Si un mensaje tiene causa
        y arreglo conocidos, el informe termina con el apartado "Qué hacer".

        - software: todo el programa del PLC (la primera vez puede tardar 30-60 s).
        - bloque: solo `nombre`.
        - hardware: la configuración del equipo `nombre` (hardware y su software); sin `nombre`, la del PLC, que
          incluye sus dispositivos PROFINET. Es lo que TIA exige antes de cargar.
        """
        def ejecutar():
            s = ctx.sesion
            if action == "hardware":
                equipo = hardware.buscar_dispositivo(s, nombre) if nombre else hardware.dispositivo_del_plc(s, plc)
                with vigilar.cambio_propio(s):
                    return f"Hardware de {equipo.Name}\n{compilar(s, equipo).resumen()}"
            sw = hardware.plc(s, plc)
            objetivo = bloques.buscar(sw, requerido(nombre, "nombre", action)) if action == "bloque" else sw
            with vigilar.cambio_propio(s):
                return compilar(s, objetivo).resumen()
        return await ctx.ejecutar(ejecutar, "tia_compilar", action)


def _borrar(sesion, sw, objeto, borrar, sin_leer: bool = False) -> str:
    """Borra un bloque o un UDT; si ya estaba en el proyecto, solo después de haberlo leído (o con permiso)."""
    if not sin_leer:
        vigilar.exigir_sobrescribibles(sesion, sw, [str(objeto.Name)])
    return borrar(objeto)


def _contenido(sesion, sw, bloque, action: str) -> str:
    """El bloque como lo pide `action`: SimaticML crudo, fuente de TIA, o texto legible (leer)."""
    if action == "xml":
        return bloques.xml_de(sesion, bloque)
    if action == "fuente" or str(bloque.ProgrammingLanguage) in ("SCL", "STL"):
        return bloques.fuente_de(sesion, sw, bloque)
    return bloque_como_texto(leer_bloque(bloques.xml_de(sesion, bloque)))


def _crear_maquina_estados(programador, sw, especificacion: dict, carpeta: str | None, compilar_despues: bool,
                           restaurar_si_falla: bool) -> str:
    try:
        m = maquina_estados.leer_maquina(especificacion)
    except maquina_estados.MaquinaInvalida as e:
        raise EntradaInvalida(str(e)) from e
    if m.lenguaje in ("kop", "fup"):
        crear = programador.crear_kop if m.lenguaje == "kop" else programador.crear_fup
        resultado = crear(sw, maquina_estados.a_kop(m), carpeta, compilar_despues, restaurar_si_falla)
    else:
        resultado = programador.importar_scl(sw, maquina_estados.a_scl(m), carpeta, compilar_despues,
                                             restaurar_si_falla)
    return f"{resultado}\n\nDiagrama de estados (Mermaid):\n{maquina_estados.diagrama_mermaid(m)}"

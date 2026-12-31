"""Banco de diagnóstico: catálogo de errores, código limpio, tablas de observación y observación online.

    .venv\\Scripts\\python scripts\\banco_diagnostico.py [--interfaz]

Sin PLC: comprueba contra TIA Portal V17 que las tablas de observación se importan y se leen, que un error de
compilación trae su "Qué hacer", que las reglas de código limpio leen un proyecto real y que `tia_online`
distingue el TIA del servidor del TIA del usuario. Deja en .pruebas/observacion_export una tabla creada por TIA
y otra creada por el servidor, para comparar su formato.

Con PLC (lo hace el usuario; ver CAPACIDADES.md): con su TIA en línea, `tia_online` estado, comparar y captura;
con el servidor web del CPU activado, `tia_online` web_estado, web_explorar y web_leer.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

from banco_comun import CPU, FIRMWARE, PRUEBAS, Banco, preparar_entorno, proyecto_limpio

preparar_entorno()

from tia_mcp.openness import hardware, observacion, online, proyecto  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

PROYECTO = "BancoDiagnostico"
EXPORTADAS = PRUEBAS / "observacion_export"
TAGS = [{"nombre": "Marcha", "tipo": "Bool", "direccion": "%I0.0", "comentario": "Pulsador de marcha"},
        {"nombre": "Motor", "tipo": "Bool", "direccion": "%Q0.0", "comentario": "Contactor"},
        {"nombre": "Nivel", "tipo": "Int", "direccion": "%IW64", "comentario": "Nivel del tanque"},
        {"nombre": "Caudal", "tipo": "Real", "direccion": "%MD10", "comentario": "Caudal calculado"}]
FB_SUCIO = {"tipo": "FB", "nombre": "FB_Sucio", "interfaz": {"Output": [{"nombre": "Salida"}]},
            "redes": [{"logica": [{"contacto": '"Marcha"'}, {"bobina": "#Salida"}]},
                      {"logica": [{"contacto": "#Salida"}, {"bobina": '"Motor"'}]}]}
CONSTANTES = [{"nombre": "NIVEL_ALTO", "tipo": "Int", "valor": 80, "comentario": "Nivel de paro, %"},
              {"nombre": "GANANCIA", "tipo": "Real", "valor": "1.5"},
              {"nombre": "T_FILTRO", "tipo": "Time", "valor": "T#500ms"}]
FC_CON_CONSTANTE = {"tipo": "FC", "nombre": "FC_Con_Constante", "interfaz": {"Output": [{"nombre": "Alto"}]},
                    "redes": [{"titulo": "Nivel alto", "logica": [
                        {"comparar": ['"Nivel"', ">=", '"NIVEL_ALTO"'], "tipo": "Int"}, {"bobina": "#Alto"}]}]}
SCL_CON_ERROR = 'FUNCTION "FC_Con_Error" : Void\nBEGIN\n    "Variable_Que_No_Existe" := TRUE;\nEND_FUNCTION\n'
ENTRADAS = [{"nombre": "Marcha"}, {"nombre": '"Motor"'}, {"nombre": "Nivel"}, {"nombre": "Caudal"},
            {"direccion": "%M100.0", "formato": "Bool"}]


def _exportar(s, tabla, nombre: str) -> str:
    """XML que da TIA para una tabla de observación: sirve para comparar formatos."""
    EXPORTADAS.mkdir(parents=True, exist_ok=True)
    archivo = EXPORTADAS / f"{nombre}.xml"
    archivo.unlink(missing_ok=True)
    tabla.Export(s.sis.FileInfo(str(archivo)), s.eng.ExportOptions.WithDefaults)
    return archivo.read_text(encoding="utf-8")


def _constantes(p) -> None:
    """Constantes de usuario: crear, usar en un bloque, cambiar valor y tipo, y borrar."""
    p("crear constantes", "tia_tags", r"\+ NIVEL_ALTO Int := 80.*\+ T_FILTRO Time", action="crear_constantes",
      tabla="Banco", nuevos=CONSTANTES)
    p("listar constantes", "tia_tags", r"NIVEL_ALTO.*tipo=Int.*valor=80.*Nivel de paro", action="constantes")
    p("bloque que usa una constante", "tia_programar", r"Importado.*errores: 0", action="crear_kop",
      especificacion=FC_CON_CONSTANTE)
    p("cambiar valor y tipo", "tia_tags", r"= NIVEL_ALTO Int := 90 \(actualizada.*= GANANCIA LReal := 2.5",
      action="crear_constantes", tabla="Otra", nuevos=[{"nombre": "NIVEL_ALTO", "tipo": "Int", "valor": 90},
                                                       {"nombre": "GANANCIA", "tipo": "LReal", "valor": "2.5"}])
    p("valor que no corresponde al tipo", "tia_tags", "no es un valor de tipo Int", falla=True,
      action="crear_constantes", tabla="Banco", nuevos=[{"nombre": "NIVEL_ALTO", "tipo": "Int", "valor": "alto"}])
    p("borrar constante", "tia_tags", "borrada", action="borrar_constante", nombre="T_FILTRO")
    p("quedan dos", "tia_tags", r"Constantes de usuario \(2\)", action="constantes")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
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
        p("variables", "tia_tags", "Marcha", action="crear", tabla="Banco", nuevos=TAGS)
        _constantes(p)
        # ---------------------------------------------------------------- tablas de observación
        nativa = ej(lambda: _exportar(s, hardware.plc(s).WatchAndForceTableGroup.WatchTables.Create("Nativa"),
                                      "nativa_vacia"))
        banco.anotar("formato que exporta TIA", "PlcWatchTable" in nativa, nativa[:600])
        p("crear tabla de observación", "tia_tags", "creada con 5 entradas", action="crear_observacion",
          tabla="Prueba_Bomba", nuevos=ENTRADAS)
        p("listar tablas", "tia_tags", r"Prueba_Bomba.*entradas=5", action="observacion")
        p("leer tabla", "tia_tags", r'"Nivel".*DEC_signed', action="observacion", tabla="Prueba_Bomba")
        importada = ej(lambda: _exportar(s, observacion.buscar(hardware.plc(s), "Prueba_Bomba"), "del_servidor"))
        banco.anotar("la tabla importada conserva nombres y formatos",
                     all(t in importada for t in ('"Motor"', "%M100.0", "Float")), importada[:900])
        p("reemplazar la tabla", "tia_tags", "creada con 1 entradas", action="crear_observacion",
          tabla="Prueba_Bomba", nuevos=[{"nombre": "Motor"}])
        p("valores de modificación rechazados", "tia_tags", "solo observa", falla=True, action="crear_observacion",
          tabla="Mala", nuevos=[{"nombre": "Motor", "valor": "TRUE"}])
        p("borrar tabla", "tia_tags", "borrada", action="borrar_observacion", tabla="Prueba_Bomba")
        # ---------------------------------------------------------------- catálogo de errores
        p("error con su arreglo", "tia_programar", r"errores: [1-9].*Qué hacer:", action="importar_scl",
          codigo=SCL_CON_ERROR)
        p("borrar el bloque con error", "tia_programar", "borrado", action="borrar_bloque", nombre="FC_Con_Error")
        # ---------------------------------------------------------------- código limpio
        p("FB que usa datos globales", "tia_programar", "Importado", action="crear_kop", especificacion=FB_SUCIO)
        p("código limpio", "tia_analisis", r"FB con datos globales.*FB_Sucio.*redes sin título",
          action="codigo_limpio")
        # ---------------------------------------------------------------- observación online (sin PLC)
        p("instancias", "tia_online", "este servidor", action="instancias")
        fuera_de_linea = ej(lambda: online._estado(s, hardware.dispositivo_del_plc(s)))
        banco.anotar("estado de un PLC sin conexión", fuera_de_linea == "Offline", fuera_de_linea)
        p("el TIA del servidor no se observa", "tia_online", "usuario", falla=True, action="estado",
          pid=s.pid_propio)
        # En esta PC no hay ningún CPU: la consulta tiene que decirlo, sin salir a la red de la máquina.
        p("valores en vivo sin CPU que responda", "tia_online", "No responde el servidor web", falla=True,
          action="web_estado", ip="127.0.0.1")
        if args.interfaz:
            captura = ej(lambda: online.ventana.capturar_proceso(s.pid_propio, PRUEBAS / "capturas"))
            banco.anotar("captura de la ventana", captura.stat().st_size > 10_000, str(captura))
        else:
            banco.omitir("captura de la ventana", "TIA sin interfaz: repetir con --interfaz")
    finally:
        try:
            ej(proyecto.cerrar, s)
        finally:
            propio = ej(lambda: s.pid_propio) if args.interfaz else None
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
            if propio:      # con interfaz, desconectar deja la ventana abierta: la de este banco se cierra aquí
                subprocess.run(["taskkill", "/PID", str(propio), "/T", "/F"], capture_output=True, check=False)
    return banco.cerrar("banco_diagnostico.json")


if __name__ == "__main__":
    sys.exit(main())

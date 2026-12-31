"""Banco de robustez: respaldo antes del primer cambio, bitácora y protección de lo que ya estaba en el proyecto.

    .venv\\Scripts\\python scripts\\banco_robustez.py [--interfaz]

Crea un proyecto, lo guarda y lo cierra; al volver a abrirlo ya es "un proyecto que existía" y se comprueba contra
TIA Portal V17 que el primer cambio lo archiva, que un bloque no se pisa sin leerlo, que escribir dos veces seguidas
no da falsas alarmas (la fecha de cambio que da TIA no se mueve al compilar otros bloques), que la bitácora anota
los cambios, que no se desconecta con cambios sin guardar y que, si TIA se cierra solo, el servidor inicia
otro y reabre el proyecto.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys

from banco_comun import CPU, FIRMWARE, PRUEBAS, Banco, preparar_entorno, proyecto_limpio

preparar_entorno()

from tia_mcp import vigilancia  # noqa: E402
from tia_mcp.openness import bloques, hardware, proyecto, vigilar  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402

PROYECTO = "BancoRobustez"
AP17 = PRUEBAS / PROYECTO / f"{PROYECTO}.ap17"
MAIN = ('ORGANIZATION_BLOCK "Main"\nVAR_TEMP\n    Valor : Int;\nEND_VAR\nBEGIN\n    #Valor := 1;\n'
        'END_ORGANIZATION_BLOCK\n')


def _fb(nombre: str, valor: int) -> str:
    return (f'FUNCTION_BLOCK "{nombre}"\nVAR_OUTPUT\n    Salida : Int;\nEND_VAR\nBEGIN\n'
            f'    #Salida := {valor};\nEND_FUNCTION_BLOCK\n')


def _respaldos() -> list[str]:
    return [archivo.name for archivo in vigilancia.respaldos(AP17)]


def _terminar(pid: int | None) -> None:
    """Simula que TIA se cierra solo: termina el TIA que inició este banco, por su PID."""
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)


def _tia_se_cierra_solo(banco: Banco, s) -> None:
    """El servidor inicia otro TIA y reabre el proyecto; cerrar y desconectar no fallan si TIA ya no está."""
    p, primero = banco.paso, s.pid_propio
    _terminar(primero)
    p("la llamada que descubre que TIA se cerró", "tia_proyecto", r"TIA se cerró solo.*reabrió", falla=True,
      action="info")
    p("la siguiente funciona sin conectar ni abrir", "tia_proyecto", PROYECTO, action="info")
    p("el proyecto volvió como se guardó", "tia_bloques", "Salida", action="leer", nombre="FB_Otro")
    banco.anotar("el servidor inició otro TIA", s.pid_propio not in (None, primero), str(s.pid_propio))
    _terminar(s.pid_propio)
    p("cerrar el proyecto con TIA ya cerrado", "tia_proyecto", "ya se había cerrado", action="cerrar")
    p("desconectar con TIA ya cerrado", "tia_sesion", "No había conexión", action="desconectar")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interfaz", action="store_true")
    args = parser.parse_args()
    servidor, ctx = crear_servidor()
    s, ej = ctx.sesion, ctx.ejecutor.ejecutar_sincrono
    banco = Banco(servidor)
    proyecto_limpio(PROYECTO)
    shutil.rmtree(vigilancia.carpeta_de(AP17), ignore_errors=True)
    print(ej(s.conectar, args.interfaz, None, True), flush=True)
    try:
        p = banco.paso
        # ---------------------------------------------------------------- proyecto nuevo: nada que respaldar
        p("crear proyecto", "tia_proyecto", "Proyecto creado", action="crear", carpeta=str(PRUEBAS), nombre=PROYECTO)
        p("CPU (primer cambio de un proyecto nuevo)", "tia_hardware", "se creó en esta sesión", action="agregar_plc",
          nombre="PLC_1", referencia=f"{CPU}/{FIRMWARE}")
        p("bloque de partida", "tia_programar", "Importado", action="importar_scl", codigo=_fb("FB_Ajeno", 1))
        p("DB de partida", "tia_programar", "creado", action="crear_db_instancia", nombre="IDB_Previo", fb="FB_Ajeno")
        banco.anotar("un proyecto nuevo no se archiva", _respaldos() == [], str(_respaldos()))
        p("desconectar con cambios sin guardar", "tia_sesion", "se perderían", falla=True, action="desconectar")
        p("guardar", "tia_proyecto", "guardado", action="guardar")
        p("cerrar", "tia_proyecto", "cerrado", action="cerrar")
        # ---------------------------------------------------------------- el mismo proyecto, ahora ya existía
        p("abrir", "tia_proyecto", "abierto", action="abrir", ruta=str(AP17))
        p("estado antes de cambiar nada", "tia_sesion", "se hará antes del primer cambio", action="estado")
        p("pisar un bloque sin leerlo", "tia_programar", "no se ha leído", falla=True, action="importar_scl",
          codigo=_fb("FB_Ajeno", 2))
        banco.anotar("el primer intento de cambio archivó el proyecto", len(_respaldos()) == 1, str(_respaldos()))
        sello = ej(lambda: vigilar._sello(bloques.buscar(hardware.plc(s), "FB_Ajeno")))
        banco.anotar("TIA da la fecha de cambio del bloque", sello is not None, str(sello))
        p("leer el bloque", "tia_bloques", "Salida", action="leer", nombre="FB_Ajeno")
        p("escribir encima después de leerlo", "tia_programar", "Importado", action="importar_scl",
          codigo=_fb("FB_Ajeno", 2))
        p("bloque nuevo sin leer nada", "tia_programar", "Importado", action="importar_scl", codigo=_fb("FB_Otro", 5))
        p("volver a escribir el primero (sin falsa alarma)", "tia_programar", "Importado", action="importar_scl",
          codigo=_fb("FB_Ajeno", 3))
        p("pisar Main sin leerlo", "tia_programar", "no se ha leído", falla=True, action="importar_scl", codigo=MAIN)
        p("reemplazar Main entero por orden del usuario", "tia_programar", "Importado", action="importar_scl",
          codigo=MAIN, sobrescribir=True)
        p("borrar un bloque sin leerlo", "tia_programar", "no se ha leído", falla=True, action="borrar_bloque",
          nombre="IDB_Previo")
        p("leer el bloque que se va a borrar", "tia_bloques", "IDB_Previo", action="xml", nombre="IDB_Previo")
        p("borrarlo después de leerlo", "tia_programar", "borrado", action="borrar_bloque", nombre="IDB_Previo")
        p("bitácora", "tia_proyecto", r"tia_programar importar_scl \| Importado.*Respaldos automáticos: 1",
          action="bitacora")
        p("guardar los cambios", "tia_proyecto", "guardado", action="guardar")
        banco.anotar("un solo respaldo por apertura", len(_respaldos()) == 1, str(_respaldos()))
        _tia_se_cierra_solo(banco, s)
    finally:
        try:
            if ej(lambda: s.conectado):
                ej(proyecto.cerrar, s)
        finally:
            ej(s.desconectar)
            ctx.ejecutor.cerrar()
    return banco.cerrar("banco_robustez.json")


if __name__ == "__main__":
    sys.exit(main())

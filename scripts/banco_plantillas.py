"""Compila en TIA Portal V17 real los ejemplos de uno o varios archivos y muestra lo que responde TIA.

    .venv\\Scripts\\python scripts\\banco_plantillas.py ruta\\plantillas.md [otro.md ...]
        [--interfaz] [--advertencias] [--json salida.json]

Admite .md, .scl, .udt y .db. De un .md toma:
  - los bloques ```scl que contienen bloques completos (TYPE, DATA_BLOCK, FUNCTION, FUNCTION_BLOCK, ORGANIZATION_BLOCK);
  - los bloques ```json que son una especificación completa de crear_kop (llevan "redes") o de
    crear_maquina_estados (llevan "transiciones"). Los fragmentos sueltos se ignoran.
Por cada archivo crea un proyecto de prueba en .pruebas (instancia propia de TIA, CPU 1214C firmware 4.5), crea los
bloques en orden de dependencia (tipos, DB globales, FC, FB, DB derivados, OB), compila todo y lista los errores
por bloque.

Lo que los ejemplos usan y no definen se declara en el propio .md con una directiva (comentario HTML, no se ve al
leerlo):

    <!-- banco-tia
    tags: PB_Arranque Bool %I0.0; KM1_Motor Bool %Q0.0; TQ1_Nivel_AI Int %IW64
    objetos: PID_Nivel PID_Compact 2.3
    omitir: FB_Eje (necesita un eje tecnológico)
    -->
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for _flujo in (sys.stdout, sys.stderr):   # al redirigir a un archivo Windows usa cp1252
    _flujo.reconfigure(encoding="utf-8", errors="replace")
PRUEBAS = RAIZ / ".pruebas"
os.environ["TIA_MCP_RUTAS_PERMITIDAS"] = str(PRUEBAS)
os.environ.setdefault("TIA_MCP_DIR_CONOCIMIENTO", str(PRUEBAS / "conocimiento"))

from tia_mcp.openness import bloques, hardware, proyecto, tags, tecnologia  # noqa: E402
from tia_mcp.openness.compilacion import compilar  # noqa: E402
from tia_mcp.scl.verificacion import verificar  # noqa: E402
from tia_mcp.servidor import crear_servidor  # noqa: E402
from tia_mcp.simaticml.estilos import maquina_estados  # noqa: E402

CPU = "6ES7 214-1BG40-0XB0/V4.5"
_CERCA = re.compile(r"```(\w*)[^\n]*\n(.*?)```", re.S)
_DIRECTIVA = re.compile(r"<!--\s*banco-tia\s*\n(.*?)-->", re.S)
_INICIO = re.compile(r'^[ \t]*(TYPE|DATA_BLOCK|FUNCTION_BLOCK|FUNCTION|ORGANIZATION_BLOCK)[ \t]+("[^"]+"|\w+)', re.M)
_FIN = {"TYPE": "END_TYPE", "DATA_BLOCK": "END_DATA_BLOCK", "FUNCTION_BLOCK": "END_FUNCTION_BLOCK",
        "FUNCTION": "END_FUNCTION", "ORGANIZATION_BLOCK": "END_ORGANIZATION_BLOCK"}
_EXTENSION = {"TYPE": ".udt", "DATA_BLOCK": ".db"}
_ORDEN = {"TYPE": 0, "DATA_BLOCK": 1, "FUNCTION": 2, "FUNCTION_BLOCK": 3, "DB_DERIVADO": 4, "ORGANIZATION_BLOCK": 5}
_CLASE_KOP = {"FC": "FUNCTION", "FB": "FUNCTION_BLOCK", "OB": "ORGANIZATION_BLOCK"}


@dataclass
class Bloque:
    clase: str                         # TYPE, DATA_BLOCK, FUNCTION, FUNCTION_BLOCK u ORGANIZATION_BLOCK
    nombre: str
    codigo: str                        # fuente SCL; vacío si el bloque viene de una especificación JSON
    especificacion: dict | None = None
    origen: str = "scl"                # scl | kop | estados
    estado: str = "pendiente"          # ok | omitido | falla_importar | falla_compilar
    detalle: list[str] = field(default_factory=list)

    @property
    def orden(self) -> int:
        derivado = self.origen == "scl" and self.clase == "DATA_BLOCK" \
            and not re.search(r"^\s*(STRUCT|VAR)\b", self.codigo, re.M)
        return _ORDEN["DB_DERIVADO" if derivado else self.clase]


@dataclass
class Archivo:
    ruta: Path
    bloques: list[Bloque]
    tags: list[dict]
    objetos: list[tuple[str, str, str]]
    omitir: dict[str, str]


def leer_archivo(ruta: Path) -> Archivo:
    texto = ruta.read_text(encoding="utf-8-sig")
    es_md = ruta.suffix.lower() == ".md"
    cercas = _CERCA.findall(texto) if es_md else [("scl", texto)]
    directiva = "\n".join(_DIRECTIVA.findall(texto))
    encontrados: dict[str, Bloque] = {}   # si un nombre se repite (antes → después) gana el último
    for lenguaje, contenido in cercas:
        nuevos = _de_scl(contenido) if lenguaje.lower() == "scl" else \
            _de_json(contenido) if lenguaje.lower() == "json" else []
        encontrados.update({b.nombre: b for b in nuevos})
    ordenados = sorted(encontrados.values(), key=lambda b: b.orden)
    return Archivo(ruta, ordenados, _tags(directiva), _objetos(directiva), _omitir(directiva))


def _de_scl(fuente: str) -> list[Bloque]:
    """Bloques completos de una fuente SCL (los fragmentos sin cabecera o sin END_ se ignoran)."""
    bloques_scl = []
    for inicio in _INICIO.finditer(fuente):
        clase, nombre = inicio.group(1), inicio.group(2).strip('"')
        fin = re.compile(rf"^[ \t]*{_FIN[clase]}\b[^\n]*", re.M).search(fuente, inicio.end())
        if fin is not None:
            bloques_scl.append(Bloque(clase, nombre, fuente[inicio.start():fin.end()] + "\n"))
    return bloques_scl


def _de_json(contenido: str) -> list[Bloque]:
    """Especificación completa de crear_kop ("redes") o de crear_maquina_estados ("transiciones")."""
    es_kop, es_estados = '"redes"' in contenido, '"transiciones"' in contenido
    if not (es_kop or es_estados):
        return []
    try:
        datos = json.loads(contenido)
    except json.JSONDecodeError as e:
        nombre = (re.search(r'"nombre"\s*:\s*"([^"]+)"', contenido) or [None, "json_invalido"])[1]
        return [Bloque("FUNCTION_BLOCK", nombre, "", None, "kop", "falla_importar", [f"JSON inválido: {e}"])]
    if not isinstance(datos, dict) or "nombre" not in datos:
        return []
    if es_estados:
        return [Bloque("FUNCTION_BLOCK", datos["nombre"], "", datos, "estados")]
    return [Bloque(_CLASE_KOP.get(str(datos.get("tipo", "")).upper(), "FUNCTION_BLOCK"), datos["nombre"], "", datos,
                   "kop")]


def _campo(directiva: str, nombre: str) -> list[str]:
    encontrado = re.search(rf"^\s*{nombre}:(.*?)(?=^\s*\w+:|\Z)", directiva, re.M | re.S)
    return [p.strip() for p in encontrado.group(1).replace("\n", " ").split(";") if p.strip()] if encontrado else []


def _tags(directiva: str) -> list[dict]:
    return [dict(zip(("nombre", "tipo", "direccion"), t.split(), strict=True)) for t in _campo(directiva, "tags")]


def _objetos(directiva: str) -> list[tuple[str, str, str]]:
    return [tuple(o.split()) for o in _campo(directiva, "objetos")]


def _omitir(directiva: str) -> dict[str, str]:
    resultado = {}
    for parte in _campo(directiva, "omitir"):
        nombre, _, motivo = parte.partition("(")
        resultado[nombre.strip()] = motivo.rstrip(") ").strip() or "omitido por la directiva"
    return resultado


class Banco:
    def __init__(self, con_interfaz: bool, con_advertencias: bool = False) -> None:
        self.con_advertencias = con_advertencias
        _, self.ctx = crear_servidor()
        self.s = self.ctx.sesion
        self.ej = self.ctx.ejecutor.ejecutar_sincrono
        print("Iniciando TIA Portal V17 (instancia propia)...", flush=True)
        print(self.ej(self.s.conectar, con_interfaz, None, True), flush=True)

    def plc(self):
        return hardware.plc(self.s)

    def probar(self, archivo: Archivo, nombre_proyecto: str) -> None:
        if (PRUEBAS / nombre_proyecto).exists():
            shutil.rmtree(PRUEBAS / nombre_proyecto)
        self.ej(proyecto.crear, self.s, str(PRUEBAS), nombre_proyecto)
        self.ej(hardware.agregar_plc, self.s, "PLC_1", CPU)
        try:
            self._preparar(archivo)
            self._importar(archivo)
            self._compilar(archivo)
        finally:
            self.ej(proyecto.cerrar, self.s)

    def _preparar(self, archivo: Archivo) -> None:
        if archivo.tags:
            self.ej(lambda: tags.crear_o_actualizar(self.s, self.plc(), "Banco", archivo.tags))
        for nombre, tipo, version in archivo.objetos:   # self.plc() es Openness: siempre dentro del ejecutor
            try:
                creado = self.ej(lambda n=nombre, t=tipo, v=version: tecnologia.crear(self.s, self.plc(), n, t, v))
                print(f"   {creado}", flush=True)
            except Exception as e:
                texto = re.sub(r"\s+", " ", str(e))[:400]
                print(f"   NO se pudo crear el objeto {nombre} ({tipo} {version}): {texto}", flush=True)

    def _importar(self, archivo: Archivo) -> None:
        pendientes = []
        for bloque in archivo.bloques:
            if bloque.nombre in archivo.omitir:
                bloque.estado, bloque.detalle = "omitido", [archivo.omitir[bloque.nombre]]
                continue
            if bloque.estado == "falla_importar":   # JSON que no se pudo leer
                continue
            previo = verificar(bloque.codigo) if bloque.origen == "scl" else None
            if previo and not previo.correcto:   # se anota y se intenta igual: puede ser un falso aviso
                bloque.detalle.append("verificador previo: " + previo.resumen().replace("\n", " | "))
            if not self._generar(bloque):
                pendientes.append(bloque)
        for bloque in pendientes:     # segundo intento: quizá dependía de un bloque que venía después
            bloque.detalle = [d for d in bloque.detalle if d.startswith("verificador")]
            self._generar(bloque)

    def _crear(self, bloque: Bloque) -> None:
        """Crea el bloque sin compilar (la compilación es una sola, al final, con todo el programa)."""
        programador = self.ctx.programador
        if bloque.origen == "scl":
            temporal = PRUEBAS / f"banco_{bloque.nombre}{_EXTENSION.get(bloque.clase, '.scl')}"
            temporal.write_text(bloque.codigo, encoding="utf-8-sig")
            try:
                self.ej(lambda: bloques.importar_fuente(self.s, self.plc(), temporal, None))
            finally:
                temporal.unlink(missing_ok=True)
            return
        especificacion = bloque.especificacion
        if bloque.origen == "estados":
            maquina = maquina_estados.leer_maquina(especificacion)
            if maquina.lenguaje != "kop":
                fuente = maquina_estados.a_scl(maquina)
                self.ej(lambda: programador.importar_scl(self.plc(), fuente, None, False, False))
                return
            especificacion = maquina_estados.a_kop(maquina)
        self.ej(lambda: programador.crear_kop(self.plc(), especificacion, None, False, False))

    def _generar(self, bloque: Bloque) -> bool:
        try:
            self._crear(bloque)
            existe = self.ej(lambda: any(str(b.Name) == bloque.nombre for b, _ in bloques.recorrer(self.plc()))) \
                if bloque.clase != "TYPE" else True
            bloque.estado = "importado" if existe else "falla_importar"
            if not existe:
                bloque.detalle.append("TIA no generó el bloque (revisar la sintaxis de la cabecera).")
            return existe
        except Exception as e:
            bloque.estado = "falla_importar"
            bloque.detalle.append(re.sub(r"\s+", " ", str(e))[:600])
            return False

    def _compilar(self, archivo: Archivo) -> None:
        resultado = self.ej(lambda: compilar(self.s, self.plc()))
        print(f"   Compilación: {resultado.estado} | errores {resultado.errores} | "
              f"advertencias {resultado.advertencias}", flush=True)
        por_nombre = {b.nombre: b for b in archivo.bloques}
        sueltos = []
        for mensaje in resultado.mensajes:
            if mensaje.gravedad != "Error":
                if self.con_advertencias and mensaje.texto:
                    print(f"   · {mensaje.gravedad}: {mensaje.ubicacion}: {mensaje.texto}"[:300], flush=True)
                continue
            duenio = next((b for n, b in por_nombre.items() if re.search(rf"(^|\W){re.escape(n)}(\W|$)",
                                                                           mensaje.ubicacion)), None)
            (duenio.detalle if duenio else sueltos).append(f"{mensaje.ubicacion}: {mensaje.texto}"[:500])
            if duenio and duenio.estado == "importado":
                duenio.estado = "falla_compilar"
        for bloque in archivo.bloques:
            if bloque.estado == "importado":
                bloque.estado = "ok"
        if sueltos:
            print("   Errores sin bloque asociado:\n     " + "\n     ".join(dict.fromkeys(sueltos)), flush=True)

    def cerrar(self) -> None:
        self.ej(self.s.desconectar)
        self.ctx.ejecutor.cerrar()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archivos", nargs="+", type=Path)
    parser.add_argument("--interfaz", action="store_true")
    parser.add_argument("--advertencias", action="store_true", help="mostrar también las advertencias de TIA")
    parser.add_argument("--json", type=Path, help="guardar el resultado en este archivo")
    args = parser.parse_args()
    archivos = [leer_archivo(ruta) for ruta in args.archivos]
    banco = Banco(args.interfaz, args.advertencias)
    inicio = time.time()
    try:
        for n, archivo in enumerate(archivos, start=1):
            print(f"\n=== {archivo.ruta} ({len(archivo.bloques)} bloques)", flush=True)
            if archivo.bloques:
                banco.probar(archivo, f"BancoPlantillas_{n}")
            for bloque in archivo.bloques:
                print(f"{bloque.estado:16} {bloque.origen:8} {bloque.clase:19} {bloque.nombre}", flush=True)
                for linea in bloque.detalle if bloque.estado != "ok" else []:
                    print(f"      {linea}", flush=True)
    finally:
        banco.cerrar()
    todos = [b for a in archivos for b in a.bloques]
    fallos = [b for b in todos if b.estado not in ("ok", "omitido")]
    print(f"\n{len(todos) - len(fallos)} de {len(todos)} bloques correctos "
          f"({sum(b.estado == 'omitido' for b in todos)} omitidos) en {time.time() - inicio:.0f} s.")
    if args.json:
        args.json.write_text(json.dumps([{"archivo": str(a.ruta), "bloques": [
            {"nombre": b.nombre, "clase": b.clase, "origen": b.origen, "estado": b.estado, "detalle": b.detalle}
            for b in a.bloques]}
            for a in archivos], ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

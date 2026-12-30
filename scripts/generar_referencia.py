"""Genera la referencia de instrucciones en Markdown a partir del catálogo verificado y de la paleta de TIA.

    .venv\\Scripts\\python scripts\\generar_referencia.py <carpeta de salida>

Escribe `referencia-kop.md` (cajas y elementos que genera crear_kop, con pines, tipos, ejemplo y estado de
verificación) y `referencia-paleta.md` (todas las instrucciones de S7-1200 de esta instalación, por grupo).
Se vuelve a ejecutar tras cada cambio del catálogo: así la documentación nunca se aparta del código.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from tia_mcp import __version__
from tia_mcp.catalogo import paleta, verificacion_scl
from tia_mcp.configuracion import Configuracion
from tia_mcp.simaticml.kop import instrucciones as cat

FAMILIAS = {"bits": "Operaciones con bits", "temporizadores": "Temporizadores", "contadores": "Contadores",
            "comparacion": "Comparación", "matematicas": "Funciones matemáticas", "transferencia": "Transferencia",
            "conversion": "Conversión y escalado", "logica_palabras": "Lógica de palabras y selección",
            "desplazamiento": "Desplazamiento y rotación", "control_programa": "Control del programa",
            "regulacion": "Regulación"}
PALETAS = {"basicas": "Instrucciones básicas", "extendidas": "Instrucciones avanzadas", "tecnologia": "Tecnología",
           "comunicacion": "Comunicación", "opcionales": "Paquetes opcionales"}
ESTADOS = {"ok": "sí", "falla": "NO (usar SCL)", "sin_probar": "sin banco"}
CABECERA = ("> Archivo generado por `scripts/generar_referencia.py` del MCP `tia-v17` (versión {version}). "
            "No lo edites a mano: se\n> regenera desde el catálogo. La columna *Verificada* indica que la "
            "instrucción se importó y compiló en TIA Portal V17\n> (CPU 1214C, firmware 4.5).\n")


def _pines(d: cat.DefinicionCaja, pines: tuple[str, ...]) -> str:
    def uno(p: str) -> str:
        tipo = d.tipos.get(p, "")
        return f"`{p}` {tipo.replace('$', '→')}".strip()
    texto = ", ".join(uno(p) for p in pines) or "—"
    return texto + (f" (+ `{d.abanico}N`)" if d.abanico and d.abanico in "".join(pines) else "")


def _ejemplo(clave: str, d: cat.DefinicionCaja) -> str:
    ejemplo: dict = {"caja": clave}
    if d.requiere_instancia:
        ejemplo["instancia"] = "#Instancia"
    if d.ecuacion:
        ejemplo["ecuacion"] = "(IN1 + IN2) * IN1"
    if d.entradas:
        ejemplo["entradas"] = {p: "..." for p in d.entradas}
    if d.salidas:
        ejemplo["salidas"] = {p: "..." for p in d.salidas}
    return json.dumps(ejemplo, ensure_ascii=False)


def referencia_kop() -> str:
    lineas = ["# Cajas y elementos KOP que genera `crear_kop`", "", CABECERA.format(version=__version__),
              "Convenciones: *Flujo* es por dónde entra y sale la corriente del escalón. `→plantilla` significa que el "
              "tipo del pin lo fija\nesa plantilla (se cambia con `\"plantillas\": {\"SrcType\": \"Real\"}`); `Auto` "
              "= TIA deduce el tipo de los operandos.\nLos pines de datos que no uses se omiten. `(+ inN)` = admite "
              "más pines numerados.", ""]
    por_familia = defaultdict(list)
    for clave, d in cat.CATALOGO.items():
        por_familia[d.familia].append((clave, d))
    for familia, titulo in FAMILIAS.items():
        if familia not in por_familia:
            continue
        lineas += [f"## {titulo}", "", "| Caja | Qué hace | Flujo | Entradas | Salidas | Plantillas | Instancia | "
                   "Verificada |", "|---|---|---|---|---|---|---|---|"]
        for clave, d in sorted(por_familia[familia]):
            plantillas = ", ".join(f"{n}={v}" for n, v in d.plantillas.items()) or "—"
            instancia = (d.tipo_instancia or "DB del objeto") if d.requiere_instancia else "—"
            lineas.append(f"| **{clave}** | {d.descripcion} | `{d.flujo_entrada}` → `{d.flujo_salida or 'fin'}` | "
                          f"{_pines(d, d.entradas)} | {_pines(d, d.salidas)} | {plantillas} | {instancia} | "
                          f"{ESTADOS[cat.estado_verificacion(clave)]} |")
        lineas += ["", "Ejemplos:", ""]
        lineas += [f"- `{_ejemplo(clave, d)}`" for clave, d in sorted(por_familia[familia])]
        lineas.append("")
    lineas += ["## Elementos básicos (nodos propios, no llevan `caja`)", "", "| Nodo | Qué hace | Ejemplo |",
               "|---|---|---|"]
    lineas += [f"| `{nodo}` | {descripcion} | `{ejemplo}` |"
               for nodo, (descripcion, ejemplo, _) in cat.ELEMENTOS_BASICOS.items()]
    if cat.MEJOR_EN_SCL:
        lineas += ["", "## Instrucciones básicas que no se generan en KOP", "", "| Instrucción | Qué usar |",
                   "|---|---|"]
        lineas += [f"| {nombre} | {motivo} |" for nombre, motivo in sorted(cat.MEJOR_EN_SCL.items())]
    return "\n".join(lineas) + "\n"


def referencia_paleta(dir_tia: Path) -> str:
    todas = paleta.instrucciones(dir_tia)
    lineas = ["# Instrucciones de S7-1200 en esta instalación de TIA Portal V17", "",
              CABECERA.format(version=__version__),
              f"Total: {len(todas)}. Entre paréntesis, la versión más alta que trae la instalación; la que acepta "
              "una CPU concreta\ndepende de su firmware (TIA la elige sola si no se indica). `[sin SCL]` = solo "
              "KOP/FUP; `[solo SCL]` = no existe como\ncaja. **✔** = su llamada en SCL, con los parámetros de la "
              "ayuda de TIA, se compiló en TIA V17; **✘** = esa llamada no\ncompiló (la ficha dice qué respondió "
              "TIA). La ficha de cualquiera, con parámetros y llamada:\n"
              "`tia_instrucciones(action=\"ayuda\", nombre=...)`.", ""]
    grupos: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for i in todas:
        solo_scl = i.lenguajes == ("SCL",)
        marca = "" if {"LAD", "SCL"} <= set(i.lenguajes) else (" [solo SCL]" if solo_scl else " [sin SCL]")
        version = f" ({i.versiones[-1]})" if i.versiones and i.versiones[-1] else ""
        llamada = {"ok": " ✔", "falla": " ✘"}.get(verificacion_scl.estado(i.nombre), "")
        grupos[i.paleta][i.grupo].append(f"{i.nombre}{version}{marca}{llamada}")
    for clave, titulo in PALETAS.items():
        if clave not in grupos:
            continue
        lineas += [f"## {titulo} ({sum(map(len, grupos[clave].values()))})", ""]
        lineas += [f"- **{grupo}**: {', '.join(nombres)}" for grupo, nombres in sorted(grupos[clave].items())]
        lineas.append("")
    return "\n".join(lineas)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    destino = Path(sys.argv[1])
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "referencia-kop.md").write_text(referencia_kop(), encoding="utf-8", newline="\n")
    (destino / "referencia-paleta.md").write_text(referencia_paleta(Configuracion.desde_entorno().dir_tia),
                                                  encoding="utf-8", newline="\n")
    print(f"Escritos referencia-kop.md y referencia-paleta.md en {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

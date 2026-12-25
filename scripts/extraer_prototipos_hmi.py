"""Extrae PROTOTIPOS NEUTROS de objetos HMI (WinCC Basic/Comfort V17) desde pantallas exportadas por TIA.

Un prototipo es un objeto real exportado por TIA V17 al que se le quita todo lo del proyecto de origen
(nombre, textos, eventos, animaciones, enlaces a tags/imágenes/listas). Solo quedan los atributos que TIA
exige. El generador (`simaticml/hmi/generador.py`) los clona y les aplica la especificación. Así cada formato
está copiado de un export real sin incluir datos de clientes en el repositorio.

Uso (al soportar un objeto nuevo):
    .venv\\Scripts\\python scripts\\extraer_prototipos_hmi.py <carpeta con pantallas exportadas> [--todos]

Sin `--todos` solo escribe los tipos que aún no tienen prototipo. Revisar cada archivo nuevo antes de subirlo: no
debe quedar ningún nombre ni texto del proyecto de origen. Un usuario no necesita este guion: `tia_hmi` con
`action="aprender_objetos"` hace lo mismo con una pantalla suya y lo guarda fuera del repositorio.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tia_mcp.simaticml.hmi import extraccion


def main(carpeta: Path, todos: bool) -> None:
    hallados: dict = {}
    for archivo in sorted(carpeta.rglob("*.xml")):
        try:
            nuevos = extraccion.de_pantalla(archivo.read_bytes())
        except Exception as e:
            print(f"  (no se pudo leer {archivo.name}: {e})")
            continue
        for tipo, objeto in nuevos.items():
            hallados.setdefault(tipo, objeto)
    escritos = extraccion.guardar(hallados, extraccion.DIR_PROTOTIPOS, solo_nuevos=not todos)
    print(f"Tipos hallados: {', '.join(sorted(hallados)) or 'ninguno'}")
    print(f"Prototipos escritos: {', '.join(escritos) or 'ninguno (ya estaban todos)'}")


if __name__ == "__main__":
    argumentos = [a for a in sys.argv[1:] if a != "--todos"]
    main(Path(argumentos[0]), "--todos" in sys.argv)

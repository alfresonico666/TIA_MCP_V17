"""Dibujos para el panel: figuras y símbolos de máquina como imagen PNG, y contornos con líneas nativas.

La paleta de un panel Basic no tiene polígonos ni librería de símbolos, pero sí visor de gráficos y campo gráfico.
Aquí se dibuja la figura (o el símbolo) en un PNG con bordes suaves, con una versión por estado si se pide; se
importa a los gráficos del proyecto y se coloca con esos objetos. Un contorno sin relleno no necesita imagen:
`expandir` lo convierte en objetos `linea`.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

_SUAVIZADO = 4
_MAXIMO = 1280
_COLOR, _BORDE = "150, 150, 150", "32, 32, 32"
_FUENTE = Path(r"C:\Windows\Fonts\tahomabd.ttf")
Punto = tuple[float, float]
Figura = dict[str, Any]


class DibujoInvalido(ValueError):
    """El dibujo pedido no se puede hacer; el mensaje dice qué cambiar."""


# --------------------------------------------------------------------------- símbolos, en una rejilla de 100 x 100
def _poligono(*puntos: Punto, **claves: Any) -> Figura:
    return {"figura": "poligono", "puntos": list(puntos), **claves}


def _caja(figura: str, x: float, y: float, ancho: float, alto: float, **claves: Any) -> Figura:
    return {"figura": figura, "x": x, "y": y, "ancho": ancho, "alto": alto, **claves}


def _engrane() -> list[Figura]:
    puntos = [(50 + r * math.cos(math.radians(a * 45 + d)), 50 + r * math.sin(math.radians(a * 45 + d)))
              for a in range(8) for d, r in ((-14, 34), (-9, 47), (9, 47), (14, 34))]
    return [_poligono(*puntos), _caja("elipse", 36, 36, 28, 28, fondo=_BORDE)]


def _ventilador() -> list[Figura]:
    aspas = [{"figura": "sector", "x": 10, "y": 10, "ancho": 80, "alto": 80, "desde": a, "hasta": a + 50}
             for a in (0, 90, 180, 270)]
    return [_caja("elipse", 3, 3, 94, 94, fondo="235, 235, 235"), *aspas, _caja("elipse", 42, 42, 16, 16)]


SIMBOLOS: dict[str, Callable[[], list[Figura]]] = {
    "motor": lambda: [_caja("elipse", 4, 4, 92, 92), {"figura": "texto", "x": 50, "y": 50, "texto": "M", "tamano": 50}],
    "bomba": lambda: [_poligono((14, 97), (86, 97), (68, 72), (32, 72)), _caja("elipse", 10, 6, 80, 80),
                      _poligono((32, 22), (32, 70), (86, 46), fondo="255, 255, 255")],
    "valvula": lambda: [_poligono((4, 30), (4, 90), (96, 30), (96, 90)),
                        {"figura": "polilinea", "puntos": [(50, 60), (50, 14)]}, _caja("rectangulo", 32, 4, 36, 16)],
    "ventilador": _ventilador,
    "tanque": lambda: [_caja("rectangulo", 12, 4, 76, 92, radio=22)],
    "tolva": lambda: [_poligono((6, 6), (94, 6), (94, 44), (60, 82), (60, 96), (40, 96), (40, 82), (6, 44))],
    "cilindro": lambda: [_caja("rectangulo", 3, 28, 62, 44), _caja("rectangulo", 40, 28, 8, 44, fondo=_BORDE),
                         _caja("rectangulo", 48, 45, 44, 10, fondo="235, 235, 235"),
                         _caja("rectangulo", 91, 36, 6, 28)],
    "banda": lambda: [_caja("rectangulo", 3, 34, 94, 32, radio=16), _caja("elipse", 8, 39, 22, 22, fondo=_BORDE),
                      _caja("elipse", 70, 39, 22, 22, fondo=_BORDE)],
    "sensor": lambda: [_caja("rectangulo", 6, 34, 54, 32, radio=5), _caja("rectangulo", 60, 40, 10, 20, fondo=_BORDE),
                       *({"figura": "arco", "x": 60 - r, "y": 50 - r, "ancho": 2 * r, "alto": 2 * r,
                          "desde": -35, "hasta": 35} for r in (24, 34))],
    "engrane": _engrane,
    "alerta": lambda: [_poligono((50, 5), (96, 93), (4, 93)),
                       {"figura": "texto", "x": 50, "y": 64, "texto": "!", "tamano": 56}],
    "flecha": lambda: [_poligono((4, 34), (56, 34), (56, 10), (96, 50), (56, 90), (56, 66), (4, 66))],
    "palomita": lambda: [_poligono((6, 54), (20, 40), (40, 60), (80, 16), (94, 30), (40, 88))],
    "cruz": lambda: [_poligono((20, 6), (50, 36), (80, 6), (94, 20), (64, 50), (94, 80), (80, 94), (50, 64), (20, 94),
                               (6, 80), (36, 50), (6, 20))],
}


# --------------------------------------------------------------------------- PNG
def png(spec: dict[str, Any], destino: Path) -> Path:
    """Dibuja `spec` en `destino`. Con `simbolo`, las figuras salen de `SIMBOLOS` y se ajustan al tamaño; con
    `figuras`, las coordenadas son píxeles del dibujo."""
    ancho, alto = (_medida(spec, clave) for clave in ("ancho", "alto"))
    if bool(spec.get("simbolo")) == bool(spec.get("figuras")):
        raise DibujoInvalido("Un dibujo lleva `simbolo` o `figuras` (uno de los dos). Símbolos: "
                             + ", ".join(SIMBOLOS) + ".")
    ex = ey = float(_SUAVIZADO)
    figuras = spec.get("figuras")
    if not figuras:
        if spec["simbolo"] not in SIMBOLOS:
            raise DibujoInvalido(f"No hay un símbolo '{spec['simbolo']}'. Los que hay: {', '.join(SIMBOLOS)}.")
        figuras, ex, ey = SIMBOLOS[spec["simbolo"]](), ex * ancho / 100, ey * alto / 100
    comunes = {"fondo": spec.get("color", _COLOR), "borde": spec.get("borde", _BORDE), "grosor": spec.get("grosor", 2)}
    fondo = (*_rgb(spec["fondo"]), 255) if spec.get("fondo") else (0, 0, 0, 0)
    imagen = Image.new("RGBA", (ancho * _SUAVIZADO, alto * _SUAVIZADO), fondo)
    lienzo = ImageDraw.Draw(imagen)
    for indice, figura in enumerate(figuras, start=1):
        try:
            _dibujar(lienzo, {**comunes, **figura}, ex, ey)
        except (KeyError, TypeError, IndexError) as e:
            raise DibujoInvalido(f"Figura {indice} ({figura.get('figura') if isinstance(figura, dict) else figura}): "
                                 f"falta o no vale {e}.") from e
    imagen = imagen.resize((ancho, alto), Image.Resampling.LANCZOS)
    giro = float(spec.get("giro", 0))
    if giro:        # en grados, en el sentido de las agujas del reloj
        imagen = imagen.rotate(-giro, Image.Resampling.BICUBIC, expand=giro % 90 == 0, fillcolor=fondo)
    if spec.get("espejo"):
        imagen = imagen.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino)
    return destino


def versiones(nombre: str, spec: dict[str, Any]) -> list[tuple[int | None, str, dict[str, Any]]]:
    """(valor, nombre de la imagen, dibujo) de cada estado; sin `estados`, una sola imagen con valor None."""
    base = {clave: valor for clave, valor in spec.items() if clave != "estados"}
    estados = spec.get("estados")
    if not estados:
        return [(None, nombre, base)]
    resultado: list[tuple[int | None, str, dict[str, Any]]] = []
    for estado in estados:
        if not isinstance(estado, (list, tuple)) or len(estado) != 2:
            raise DibujoInvalido('`estados` es una lista de [valor, color] o [valor, {"color": ..., "simbolo": ...}].')
        valor, cambio = int(estado[0]), estado[1]
        resultado.append((valor, f"{nombre}_{valor}", {**base, **(cambio if isinstance(cambio, dict)
                                                                 else {"color": cambio})}))
    if len({valor for valor, _, _ in resultado}) != len(resultado):
        raise DibujoInvalido("Hay valores repetidos en `estados`.")
    return resultado


def _dibujar(d: ImageDraw.ImageDraw, f: Figura, ex: float, ey: float) -> None:
    tipo = f["figura"]
    relleno = None if f["fondo"] in (None, "") else _rgb(f["fondo"])
    borde, grosor = _rgb(f["borde"]), round(float(f["grosor"]) * _SUAVIZADO)
    if tipo in ("poligono", "polilinea"):
        puntos = [(float(x) * ex, float(y) * ey) for x, y in f["puntos"]]
        cerrado = tipo == "poligono"
        if len(puntos) < (3 if cerrado else 2):
            raise DibujoInvalido("Un polígono necesita 3 puntos o más; una polilínea, 2 o más.")
        if cerrado and relleno:
            d.polygon(puntos, fill=relleno)
        _trazo(d, [*puntos, puntos[0]] if cerrado else puntos, borde, grosor)
        return
    if tipo in ("poligono_regular", "estrella"):
        _dibujar(d, {**f, "figura": "poligono", "puntos": _vertices(f)}, ex, ey)
        return
    if tipo == "texto":
        tamano = round(float(f.get("tamano", 16)) * min(ex, ey))
        d.text((float(f["x"]) * ex, float(f["y"]) * ey), str(f["texto"]), fill=_rgb(f.get("color", f["borde"])),
               font=ImageFont.truetype(str(_FUENTE), tamano), anchor="mm")
        return
    x, y = float(f["x"]) * ex, float(f["y"]) * ey
    caja = (x, y, x + float(f["ancho"]) * ex, y + float(f["alto"]) * ey)
    contorno = borde if grosor else None
    if tipo == "rectangulo":
        d.rounded_rectangle(caja, float(f.get("radio", 0)) * min(ex, ey), fill=relleno, outline=contorno, width=grosor)
    elif tipo == "elipse":
        d.ellipse(caja, fill=relleno, outline=contorno, width=grosor)
    elif tipo == "sector":
        d.pieslice(caja, float(f["desde"]), float(f["hasta"]), fill=relleno, outline=contorno, width=grosor)
    elif tipo == "arco":
        d.arc(caja, float(f["desde"]), float(f["hasta"]), fill=borde, width=grosor)
    else:
        raise DibujoInvalido(f"No hay una figura '{tipo}'. Las que hay: poligono, polilinea, poligono_regular, "
                             f"estrella, rectangulo, elipse, sector, arco, texto.")


def _vertices(f: Figura) -> list[Punto]:
    """Vértices de un polígono regular o de una estrella, con el primero arriba (más `giro`)."""
    lados, radio = int(f.get("lados", 5)), float(f["radio"])
    if lados < 3:
        raise DibujoInvalido("`lados` tiene que ser 3 o más.")
    estrella = f["figura"] == "estrella"
    total = lados * 2 if estrella else lados
    interior = float(f.get("radio_interior", radio * 0.45))
    angulos = [math.radians(float(f.get("giro", 0)) - 90 + 360 * i / total) for i in range(total)]
    radios = [interior if estrella and i % 2 else radio for i in range(total)]
    return [(float(f["x"]) + r * math.cos(a), float(f["y"]) + r * math.sin(a))
            for a, r in zip(angulos, radios, strict=True)]


def _trazo(d: ImageDraw.ImageDraw, puntos: list[Punto], color: tuple[int, ...], grosor: int) -> None:
    if not grosor:
        return
    d.line(puntos, fill=color, width=grosor)
    radio = grosor / 2
    for x, y in puntos:         # esquinas redondas: sin ellas queda una muesca en cada vértice
        d.ellipse((x - radio, y - radio, x + radio, y + radio), fill=color)


def _medida(spec: dict[str, Any], clave: str) -> int:
    valor = spec.get(clave)
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 < valor <= _MAXIMO:
        raise DibujoInvalido(f"`{clave}` del dibujo: un entero de 1 a {_MAXIMO} (píxeles del panel).")
    return valor


def _rgb(texto: Any) -> tuple[int, int, int]:
    try:
        r, g, b = (int(p) for p in str(texto).split(","))
    except ValueError:
        raise DibujoInvalido(f"Color '{texto}' no válido: se escribe \"R, G, B\".") from None
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise DibujoInvalido(f"Color '{texto}' no válido: cada número va de 0 a 255.")
    return r, g, b


# --------------------------------------------------------------------------- contornos con líneas nativas
def expandir(objetos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cambia cada `polilinea` y `poligono` de una pantalla por sus líneas; lo demás queda igual."""
    resultado: list[dict[str, Any]] = []
    for indice, objeto in enumerate(objetos, start=1):
        if objeto.get("tipo") not in ("polilinea", "poligono"):
            resultado.append(objeto)
            continue
        cerrado = objeto["tipo"] == "poligono"
        nombre = objeto.get("nombre") or f"{objeto['tipo'].title()}_{indice}"
        if objeto.get("fondo"):
            raise DibujoInvalido(
                f"'{nombre}': un panel Basic no tiene polígonos rellenos. Dibújalo como imagen con "
                f"tia_hmi_proyecto(dibujar) y ponlo con `visor_grafico` o `campo_grafico`; sin `fondo` sale el "
                f"contorno.")
        try:
            puntos = [(int(x), int(y)) for x, y in objeto["puntos"]]
        except (KeyError, TypeError, ValueError):
            raise DibujoInvalido(f"'{nombre}' necesita `puntos`: [[x, y], [x, y], ...].") from None
        if len(puntos) < (3 if cerrado else 2):
            raise DibujoInvalido(f"'{nombre}': faltan puntos (polígono, 3 o más; polilínea, 2 o más).")
        comunes = {clave: valor for clave, valor in objeto.items() if clave not in ("tipo", "nombre", "puntos")}
        finales = [*puntos[1:], puntos[0]] if cerrado else puntos[1:]
        resultado += [{**comunes, "tipo": "linea", "nombre": f"{nombre}_L{n}", "x1": a[0], "y1": a[1], "x2": b[0],
                       "y2": b[1]} for n, (a, b) in enumerate(zip(puntos, finales, strict=False), start=1)]
    return resultado

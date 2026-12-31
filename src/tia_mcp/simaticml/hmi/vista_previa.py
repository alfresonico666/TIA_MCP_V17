"""Vista previa PNG de una pantalla HMI (SimaticML generado o exportado de TIA), sin abrir TIA.

Sirve para revisar el diseño (posiciones, colores, textos, solapes) antes de importar, documentar el proyecto
y mostrárselo al usuario. Es una aproximación: los objetos animados se dibujan en el estado del primer rango
(`estado`=0 por defecto) o en el que se pida; una imagen se dibuja como un marco con su nombre, y un objeto que
el dibujante no conoce, como un marco punteado con su tipo.
"""
from __future__ import annotations

from pathlib import Path
from typing import TypeVar

from PIL import Image, ImageDraw, ImageFont

from .lector import ObjetoHmi, PantallaHmi, leer_pantalla

_FUENTES = Path(r"C:\Windows\Fonts")
_CAJAS = ("Rectangle", "Button", "IOField", "SymbolicIOField", "DateTimeField", "TextField", "Switch")
_GRIS = (150, 150, 150)
Caja = tuple[float, float, float, float]
Color = tuple[int, ...]
Fuente = ImageFont.FreeTypeFont | ImageFont.ImageFont
_D = TypeVar("_D", Color, None)


def png_de_xml(xml: str | bytes, destino: Path, escala: int = 2, estado: int | None = None,
                imagenes: Path | None = None) -> Path:
    """`imagenes`: carpeta con los PNG; una imagen que esté ahí con su nombre se dibuja de verdad."""
    return dibujar(leer_pantalla(xml), destino, escala, estado, imagenes)


def dibujar(pantalla: PantallaHmi, destino: Path, escala: int = 2, estado: int | None = None,
            imagenes: Path | None = None) -> Path:
    ancho, alto = (pantalla.ancho or 480) * escala, (pantalla.alto or 272) * escala
    imagen = Image.new("RGB", (ancho, alto), _rgb(pantalla.fondo, (0, 0, 0)))
    lienzo = ImageDraw.Draw(imagen)
    for objeto in sorted(pantalla.objetos, key=lambda o: o.capa):  # dentro de una capa, el orden del XML
        if _se_ve(objeto, estado) and not _pegar_imagen(imagen, objeto, escala, estado, imagenes):
            _dibujar_objeto(lienzo, objeto, escala, estado)
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino)
    return destino


def _se_ve(o: ObjetoHmi, estado: int | None) -> bool:
    """Sin `estado` se dibuja todo; con él, lo que estaría a la vista si todas las variables valieran `estado`."""
    if estado is None or o.visible_en is None:
        return True
    desde, hasta, visible = o.visible_en
    return (desde <= estado <= hasta) == visible


def _pegar_imagen(lienzo: Image.Image, o: ObjetoHmi, k: int, estado: int | None, carpeta: Path | None) -> bool:
    """La imagen de un visor o campo gráfico, si su PNG está en `carpeta`. De una lista de gráficos se busca
    `<lista>_<estado>.png`, que es como los nombra `dibujos.versiones`."""
    if carpeta is None or o.tipo not in ("GraphicView", "GraphicIOField"):
        return False
    lista = o.enlaces.get("PictureList")
    dos = o.enlaces.get("PictureOn" if estado else "PictureOff")
    nombre = f"{lista}_{estado or 0}" if lista else (o.enlaces.get("Picture") or dos)
    archivo = carpeta / f"{nombre}.png"
    if not nombre or not archivo.is_file() or o.ancho <= 0 or o.alto <= 0:
        return False
    with Image.open(archivo) as original:
        figura = original.convert("RGBA").resize((o.ancho * k, o.alto * k), Image.Resampling.LANCZOS)
    lienzo.paste(figura, (o.x * k, o.y * k), figura)
    return True


def _dibujar_objeto(d: ImageDraw.ImageDraw, o: ObjetoHmi, k: int, estado: int | None) -> None:
    c = o.crudos
    caja = (o.x * k, o.y * k, (o.x + o.ancho) * k, (o.y + o.alto) * k)
    fondo, texto_color = _colores(o, estado)
    transparente = c.get("BackFillStyle") == "Transparent" or (o.tipo == "Button" and c.get("Mode") == "Invisible")
    borde = _rgb(c.get("BorderColor"), None)
    grosor = int(c.get("BorderWidth") or 0) * k
    radio = int(c.get("CornerRadius") or c.get("RoundCornerWidth") or 0) * k
    if o.tipo == "Line":
        puntos = [int(c.get(n) or 0) * k for n in ("StartLeft", "StartTop", "EndLeft", "EndTop")]
        d.line(puntos, fill=_rgb(c.get("Color"), (255, 255, 255)), width=max(1, int(c.get("LineWidth") or 1) * k))
        return
    if o.tipo in ("Circle", "Ellipse"):
        d.ellipse(caja, fill=None if transparente else fondo, outline=borde, width=max(grosor, 1 if borde else 0))
        return
    if o.tipo == "Bar":
        _barra(d, o, caja, k, estado)
        return
    if o.tipo in ("GraphicView", "GraphicIOField") or o.crudos.get("Mode") == "GraphicSwitchButton":
        imagen = o.enlaces.get("Picture") or o.enlaces.get("PictureList") or o.enlaces.get("PictureOff") or "imagen"
        _marco(d, caja, k, imagen, punteado=False)
        return
    if o.tipo not in _CAJAS:
        _marco(d, caja, k, o.tipo, punteado=True)
        return
    if not transparente or (grosor and borde):
        d.rounded_rectangle(caja, radius=min(radio, (caja[3] - caja[1]) // 2),
                            fill=None if transparente else fondo,
                            outline=borde if grosor else None, width=grosor)
    contenido = _texto_a_mostrar(o)
    if contenido:
        fuente = _fuente(o.fuente, k)
        centrado = o.tipo in ("Button", "Switch") or c.get("HorizontalAlignment") == "Center"
        _texto(d, caja, contenido, fuente, texto_color, centrado, derecha=c.get("HorizontalAlignment") == "Right")


def _barra(d: ImageDraw.ImageDraw, o: ObjetoHmi, caja: Caja, k: int, estado: int | None) -> None:
    """Una barra llena al 60 % (o al valor de `estado`, entre su mínimo y su máximo)."""
    c = o.crudos
    d.rectangle(caja, fill=_rgb(c.get("BarBackColor"), (224, 224, 224)), outline=_rgb(c.get("BorderColor"), _GRIS))
    minimo, maximo = _decimal(c.get("MinimumValue"), 0.0), _decimal(c.get("MaximumValue"), 100.0)
    lleno = 0.6 if estado is None or maximo <= minimo else min(1.0, max(0.0, (estado - minimo) / (maximo - minimo)))
    x0, y0, x1, y1 = caja
    color = _rgb(c.get("ForeColor"), (0, 112, 192))
    orientacion = c.get("BarOrientation", "Up")
    if orientacion in ("Up", "Down"):
        alto = (y1 - y0) * lleno
        d.rectangle((x0, y1 - alto, x1, y1) if orientacion == "Up" else (x0, y0, x1, y0 + alto), fill=color)
    else:
        ancho = (x1 - x0) * lleno
        d.rectangle((x0, y0, x0 + ancho, y1) if orientacion == "Right" else (x1 - ancho, y0, x1, y1), fill=color)


def _marco(d: ImageDraw.ImageDraw, caja: Caja, k: int, rotulo: str, punteado: bool) -> None:
    x0, y0, x1, y1 = caja
    if punteado:
        paso = 6 * k
        for x in range(int(x0), int(x1), paso):
            d.line((x, y0, min(x + paso // 2, x1), y0), fill=_GRIS, width=k)
            d.line((x, y1, min(x + paso // 2, x1), y1), fill=_GRIS, width=k)
        for y in range(int(y0), int(y1), paso):
            d.line((x0, y, x0, min(y + paso // 2, y1)), fill=_GRIS, width=k)
            d.line((x1, y, x1, min(y + paso // 2, y1)), fill=_GRIS, width=k)
    else:
        d.rectangle(caja, outline=_GRIS, width=k)
        d.line((x0, y0, x1, y1), fill=_GRIS, width=1)
        d.line((x0, y1, x1, y0), fill=_GRIS, width=1)
    _texto(d, caja, rotulo, _fuente("8", k), _GRIS, centrado=True)


def _colores(o: ObjetoHmi, estado: int | None) -> tuple[Color, Color]:
    fondo = _rgb(o.crudos.get("BackColor"), (200, 200, 200))
    texto = _rgb(o.crudos.get("ForeColor"), (0, 0, 0))
    if o.rangos:
        elegido = next((r for r in o.rangos if estado is not None and r[0] == str(estado)), o.rangos[0])
        fondo, texto = _rgb(elegido[1], fondo), _rgb(elegido[2], texto)
    return fondo, texto


def _texto_a_mostrar(o: ObjetoHmi) -> str:
    if o.tipo == "IOField":
        return "8" * max(1, len(o.crudos.get("FormatPattern", "999")))
    if o.tipo == "SymbolicIOField":
        lista = next((t.split("=", 1)[1] for t in o.tags if t.startswith("TextList=")), "lista")
        return f"[{lista}]"
    if o.tipo == "DateTimeField":
        fecha, hora = o.crudos.get("ShowDate") == "true", o.crudos.get("ShowTime") == "true"
        return " ".join(p for p, v in (("07/11/2026", fecha), ("12:00:00", hora)) if v)
    if o.tipo == "Button" and not o.texto and o.enlaces.get("PictureOff"):
        return f"[{o.enlaces['PictureOff']}]"
    return o.texto.split(" / ")[0] if o.texto else ""


def _texto(d: ImageDraw.ImageDraw, caja: Caja, contenido: str, fuente: Fuente, color: Color, centrado: bool,
           derecha: bool = False) -> None:
    x0, y0, x1, y1 = caja
    lineas = contenido.split("\n")
    alturas = [d.textbbox((0, 0), linea or " ", font=fuente) for linea in lineas]
    alto_total = sum(b[3] - b[1] for b in alturas) + 2 * (len(lineas) - 1)
    y = y0 + (y1 - y0 - alto_total) / 2
    for linea, b in zip(lineas, alturas, strict=True):
        ancho = b[2] - b[0]
        x = x0 + (x1 - x0 - ancho) / 2 if centrado else (x1 - ancho - 4 if derecha else x0 + 4)
        d.text((x, y - b[1]), linea, font=fuente, fill=color)
        y += (b[3] - b[1]) + 2


def _fuente(descripcion: str, k: int) -> Fuente:
    partes = descripcion.split()
    tamano = next((int(p) for p in partes if p.isdigit()), 13)
    negrita = "Bold" in descripcion
    archivo = _FUENTES / ("tahomabd.ttf" if negrita else "tahoma.ttf")
    try:
        # TIA usa puntos a 96 ppp: 1 pt ≈ 1.33 px
        return ImageFont.truetype(str(archivo), int(tamano * 1.33 * k * 0.75))
    except OSError:
        return ImageFont.load_default()


def medir_texto(contenido: str, descripcion_fuente: str) -> tuple[int, int]:
    """(ancho, alto) en píxeles del panel que ocupa un texto con esa fuente: para saber si cabe en su objeto."""
    lienzo = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    fuente = _fuente(descripcion_fuente, 1)
    ancho = alto = 0.0
    for linea in contenido.split("\n"):
        caja = lienzo.textbbox((0, 0), linea or " ", font=fuente)
        ancho, alto = max(ancho, caja[2] - caja[0]), alto + (caja[3] - caja[1]) + 2
    return int(ancho), int(alto)


def _rgb(texto: str | None, por_defecto: _D) -> Color | _D:
    try:
        partes = tuple(int(p) for p in str(texto).split(","))
        return partes if len(partes) == 3 else por_defecto
    except (TypeError, ValueError):
        return por_defecto


def _decimal(texto: str | None, por_defecto: float) -> float:
    try:
        return float(texto or "")
    except ValueError:
        return por_defecto

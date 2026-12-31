"""Revisión de diseño de un panel HMI, sin TIA: lo que un ingeniero revisaría pantalla por pantalla.

Trabaja sobre las pantallas ya leídas (`lector.PantallaHmi`), así que sirve igual para lo que hay en un proyecto
que para una especificación recién generada. Cada hallazgo dice dónde está y qué hacer. Tres gravedades:
  - error: el panel no hará lo que se espera (botón que abre una pantalla que no existe, campo sin variable...).
  - aviso: funcionará, pero un operador lo sufrirá (texto cortado, botón pequeño, poco contraste...).
  - nota: conviene mirarlo (variable sin uso, pantalla a la que no se llega).

Los umbrales son criterios de diseño, no cifras de una norma: el área táctil mínima es de 40 píxeles (unos 8 mm
en un KTP400 o KTP700) y el contraste mínimo entre texto y fondo es 3:1.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .lector import (
    Evento,
    ObjetoHmi,
    PantallaHmi,
    TagHmi,
    aviso_sin_exportar,
    leer_lista_graficos,
    leer_lista_textos,
    leer_pantalla,
    leer_tabla_tags,
)
from .vista_previa import medir_texto

Anotar = Callable[[str, str, str], None]
TACTIL_MINIMO = 40
CONTRASTE_MINIMO = 3.0
_ORDEN = {"error": 0, "aviso": 1, "nota": 2}
_OPERABLES = ("Button", "IOField", "SymbolicIOField", "Switch")
_SOLO_SALIDA = "Output"
_CON_FONDO = ("Rectangle", "Circle", "Ellipse", "Button", "TextField", "IOField", "SymbolicIOField")
_TEXTOS_VISIBLES = ("Text", "TextOff", "TextOn")
_PARAMETROS_DE_PANTALLA = ("Screen name",)
_PARAMETROS_DE_VARIABLE = ("Tag",)
_MARGEN_TEXTO = 4


@dataclass(frozen=True)
class Hallazgo:
    gravedad: str
    pantalla: str
    objeto: str
    texto: str

    def linea(self) -> str:
        donde = f"{self.pantalla} / {self.objeto}" if self.objeto else self.pantalla
        return f"[{self.gravedad}] {donde}: {self.texto}"


@dataclass(frozen=True)
class Panel:
    """Lo que se sabe del panel además de sus pantallas. `None` = no se sabe (esa comprobación se omite)."""
    variables: list[TagHmi] | None = None
    listas_textos: tuple[str, ...] | None = None
    imagenes: tuple[str, ...] | None = None
    inicial: str | None = None
    paleta: tuple[str, ...] | None = None
    listas_graficos: tuple[str, ...] | None = None


def revisar(pantallas: list[PantallaHmi], panel: Panel | None = None) -> list[Hallazgo]:
    panel = panel or Panel()
    hallazgos: list[Hallazgo] = []
    for pantalla in pantallas:
        hallazgos += revisar_pantalla(pantalla, panel)
    hallazgos += _numeros_repetidos(pantallas)
    reales = [p for p in pantallas if p.tipo == "Screen"]
    if len(reales) > 1 or panel.inicial:
        hallazgos += _navegacion(reales, panel)
    if panel.variables is not None:
        hallazgos += _variables(pantallas, panel.variables)
    return sorted(hallazgos, key=lambda h: (_ORDEN.get(h.gravedad, 9), h.pantalla, h.objeto))


def revisar_pantalla(pantalla: PantallaHmi, panel: Panel | None = None) -> list[Hallazgo]:
    panel = panel or Panel()
    hallazgos: list[Hallazgo] = []

    def anotar(gravedad: str, objeto: str, texto: str) -> None:
        hallazgos.append(Hallazgo(gravedad, pantalla.nombre, objeto, texto))

    if pantalla.sin_exportar:
        anotar("nota", "", aviso_sin_exportar(pantalla.sin_exportar) + " Esta revisión no los ve.")
    for indice, objeto in enumerate(pantalla.objetos):
        _posicion(pantalla, objeto, anotar)
        _uso(objeto, panel, anotar)
        _texto(pantalla, objeto, pantalla.objetos[:indice], anotar)
        _formato(objeto, anotar)
        if panel.paleta:
            for atributo in ("BackColor", "ForeColor", "BorderColor"):
                color = _normal(objeto.crudos.get(atributo))
                if color and color not in {_normal(c) for c in panel.paleta} and not _invisible(objeto, atributo):
                    anotar("nota", objeto.nombre, f"color {color} ({atributo}) fuera de la paleta del proyecto.")
    hallazgos += _encimados(pantalla)
    hallazgos += _tactiles_pequenos(pantalla)
    for evento in pantalla.eventos:
        _destinos_sin_asignar(evento, "", anotar)
    for tecla in pantalla.teclas:
        for evento in tecla.eventos:
            _destinos_sin_asignar(evento, tecla.nombre, anotar)
    return hallazgos


# --------------------------------------------------------------------------- navegación
def navegacion(pantallas: list[PantallaHmi]) -> dict[str, list[str]]:
    """{pantalla: pantallas que abre}, por sus botones, teclas y eventos (función ActivateScreen)."""
    mapa: dict[str, list[str]] = {}
    for pantalla in pantallas:
        destinos = [destino for _, _, destino in _enlaces_de_funciones(pantalla, _PARAMETROS_DE_PANTALLA) if destino]
        mapa[pantalla.nombre] = list(dict.fromkeys(destinos))
    return mapa


def mapa_como_texto(pantallas: list[PantallaHmi], inicial: str | None = None) -> str:
    reales = [p for p in pantallas if p.tipo == "Screen"]
    plantillas = [p for p in pantallas if p.tipo != "Screen"]
    mapa = navegacion(reales)
    desde_plantilla = {p.nombre: [d for _, _, d in _enlaces_de_funciones(p, _PARAMETROS_DE_PANTALLA) if d]
                       for p in plantillas}
    lineas = [f"Mapa de navegación ({len(reales)} pantallas" + (f", inicial: {inicial})" if inicial else ")")]
    for pantalla in sorted(reales, key=lambda p: (p.nombre != inicial, _numero(p))):
        destinos = list(mapa[pantalla.nombre])
        heredados = [d for d in desde_plantilla.get(pantalla.plantilla, []) if d not in destinos]
        texto = ", ".join(destinos) or "(no abre ninguna)"
        if heredados:
            texto += f"  · por su plantilla {pantalla.plantilla}: {', '.join(heredados)}"
        lineas.append(f"  {pantalla.numero:>3} {pantalla.nombre} → {texto}")
    for nombre, destinos in desde_plantilla.items():
        if destinos:
            lineas.append(f"  plantilla {nombre} → {', '.join(dict.fromkeys(destinos))}")
    return "\n".join(lineas)


def _navegacion(pantallas: list[PantallaHmi], panel: Panel) -> list[Hallazgo]:
    hallazgos = []
    nombres = {p.nombre for p in pantallas}
    mapa = navegacion(pantallas)
    for pantalla in pantallas:
        for funcion, _, destino in _enlaces_de_funciones(pantalla, _PARAMETROS_DE_PANTALLA):
            if destino and destino not in nombres:
                hallazgos.append(Hallazgo("error", pantalla.nombre, "", f"{funcion} abre la pantalla '{destino}', "
                                          f"que no existe en el panel."))
    if panel.inicial and panel.inicial in nombres:
        alcanzadas, pendientes = {panel.inicial}, [panel.inicial]
        while pendientes:
            for destino in mapa.get(pendientes.pop(), []):
                if destino in nombres and destino not in alcanzadas:
                    alcanzadas.add(destino)
                    pendientes.append(destino)
        sin_llegar = sorted(nombres - alcanzadas)
        texto = "no se llega desde la pantalla inicial por ningún botón ni tecla."
    else:
        con_entrada = {destino for origen, destinos in mapa.items() for destino in destinos if destino != origen}
        sin_llegar = sorted(nombres - con_entrada)
        texto = "ninguna otra pantalla la abre (correcto solo si es la inicial o se abre desde una plantilla)."
    con_plantilla = {p.nombre for p in pantallas if p.plantilla}
    for nombre in sin_llegar:
        nota = " Su plantilla puede dar otro camino: mira el mapa." if nombre in con_plantilla else ""
        hallazgos.append(Hallazgo("nota", nombre, "", texto + nota))
    for pantalla in pantallas:
        if not mapa[pantalla.nombre] and not pantalla.plantilla and len(pantallas) > 1:
            hallazgos.append(Hallazgo("aviso", pantalla.nombre, "", "no abre ninguna otra pantalla y no usa "
                                      "plantilla: el operador se queda sin salida."))
    return hallazgos


def _numeros_repetidos(pantallas: list[PantallaHmi]) -> list[Hallazgo]:
    numeros = Counter(p.numero for p in pantallas if p.tipo == "Screen" and p.numero)
    return [Hallazgo("error", p.nombre, "", f"el número de pantalla {p.numero} está repetido; TIA exige que sea "
                     f"único.") for p in pantallas if p.tipo == "Screen" and numeros.get(p.numero, 0) > 1]


def _variables(pantallas: list[PantallaHmi], variables: list[TagHmi]) -> list[Hallazgo]:
    hallazgos = []
    existentes = {v.nombre for v in variables}
    usadas: set[str] = set()
    for pantalla in pantallas:
        en_pantalla: dict[str, str] = {}
        for objeto in pantalla.objetos:
            for variable in objeto.variables:
                en_pantalla.setdefault(variable, objeto.nombre)
        for funcion, _, destino in _enlaces_de_funciones(pantalla, _PARAMETROS_DE_VARIABLE):
            if destino:
                en_pantalla.setdefault(destino, funcion)
        usadas |= set(en_pantalla)
        for variable, donde in sorted(en_pantalla.items()):
            if variable not in existentes:
                hallazgos.append(Hallazgo("error", pantalla.nombre, donde, f"usa la variable HMI '{variable}', que "
                                          f"no existe en ninguna tabla del panel."))
    sin_uso = sorted(existentes - usadas)
    if sin_uso:
        muestra = ", ".join(sin_uso[:15]) + (f" y {len(sin_uso) - 15} más" if len(sin_uso) > 15 else "")
        hallazgos.append(Hallazgo("nota", "(panel)", "", f"{len(sin_uso)} variables HMI no se usan en ninguna "
                                  f"pantalla (pueden usarse en avisos o recetas, que Openness no deja leer): "
                                  f"{muestra}."))
    for tag in variables:
        if tag.conexion and not (tag.tag_plc or tag.direccion):
            hallazgos.append(Hallazgo("error", "(panel)", tag.nombre, "variable externa sin variable del PLC "
                                      "ni dirección."))
    return hallazgos


# --------------------------------------------------------------------------- un objeto
def _posicion(pantalla: PantallaHmi, o: ObjetoHmi, anotar: Anotar) -> None:
    if not pantalla.ancho or not pantalla.alto:
        return
    if o.x < 0 or o.y < 0 or o.x + o.ancho > pantalla.ancho or o.y + o.alto > pantalla.alto:
        anotar("aviso", o.nombre, f"se sale de la pantalla ({o.x},{o.y}) {o.ancho}x{o.alto} en "
               f"{pantalla.ancho}x{pantalla.alto}." + (" Tiene una animación de movimiento: comprueba el recorrido."
                                                       if any("Movement" in a for a in o.animaciones) else ""))


def _tactiles_pequenos(pantalla: PantallaHmi) -> list[Hallazgo]:
    pequenos = [o for o in pantalla.objetos if _operable(o) and min(o.ancho, o.alto) < TACTIL_MINIMO]
    if not pequenos:
        return []
    muestra = ", ".join(f"{o.nombre} ({o.ancho}x{o.alto})" for o in pequenos[:6])
    resto = f" y {len(pequenos) - 6} más" if len(pequenos) > 6 else ""
    return [Hallazgo("aviso", pantalla.nombre, pequenos[0].nombre if len(pequenos) == 1 else "",
                     f"{len(pequenos)} área(s) táctil(es) de menos de {TACTIL_MINIMO} px por lado, difíciles de "
                     f"pulsar con el dedo: {muestra}{resto}.")]


def _uso(o: ObjetoHmi, panel: Panel, anotar: Anotar) -> None:
    if o.tipo == "Button":
        if not o.eventos and not o.animaciones:      # con animación suele ser un indicador, no un mando
            anotar("aviso", o.nombre, "botón sin ninguna función: no hace nada al pulsarlo.")
        pulsar = {e.nombre for e in o.eventos}
        if "Press" in pulsar and "Release" not in pulsar and any(
                f.startswith("SetBit(") for e in o.eventos if e.nombre == "Press" for f in e.funciones):
            anotar("nota", o.nombre, "pone un bit al pulsar y no lo quita al soltar: si es un pulsador, falta "
                   "ResetBit en 'al_soltar' (o que el PLC lo borre).")
    for evento in o.eventos:
        _destinos_sin_asignar(evento, o.nombre, anotar)
    if (o.tipo in ("IOField", "SymbolicIOField", "Bar", "Switch", "GraphicIOField")
            and not o.propiedades.get("ProcessValue")):
        anotar("error", o.nombre, "no tiene variable de proceso: no mostrará ningún valor.")
    _enlaces_del_objeto(o, panel, anotar)


def _enlaces_del_objeto(o: ObjetoHmi, panel: Panel, anotar: Anotar) -> None:
    """Listas de textos y de gráficos e imágenes que el objeto usa: que existan y que no falten."""
    lista = o.enlaces.get("TextList")
    if o.tipo == "SymbolicIOField" and not lista:
        anotar("error", o.nombre, "campo simbólico sin lista de textos.")
    elif lista and panel.listas_textos is not None and lista not in panel.listas_textos:
        anotar("error", o.nombre, f"usa la lista de textos '{lista}', que no existe en el panel.")
    graficos = o.enlaces.get("PictureList")
    if o.tipo == "GraphicIOField" and not graficos and o.crudos.get("Mode") != "TwoState":
        anotar("error", o.nombre, "campo gráfico sin lista de gráficos.")
    elif graficos and panel.listas_graficos is not None and graficos not in panel.listas_graficos:
        anotar("error", o.nombre, f"usa la lista de gráficos '{graficos}', que no existe en el panel.")
    for enlace in ("Picture", "PictureOff", "PictureOn"):
        imagen = o.enlaces.get(enlace)
        if imagen and panel.imagenes is not None and imagen not in panel.imagenes:
            anotar("error", o.nombre, f"usa la imagen '{imagen}', que no está en los gráficos del proyecto.")
    if o.tipo == "GraphicView" and not o.enlaces.get("Picture"):
        anotar("aviso", o.nombre, "visor de gráficos sin imagen.")


def _destinos_sin_asignar(evento: Evento, objeto: str, anotar: Anotar) -> None:
    for funcion, parametro, destino in evento.destinos:
        if not destino:
            anotar("error", objeto, f"evento {evento.nombre}: {funcion} tiene el parámetro '{parametro}' sin "
                   f"asignar (el objeto al que apuntaba ya no existe).")


def _formato(o: ObjetoHmi, anotar: Anotar) -> None:
    """Un campo numérico tiene que mostrar entero su valor más largo (tantas cifras como su formato)."""
    formato = o.crudos.get("FormatPattern", "")
    if o.tipo != "IOField" or not formato or not o.fuente:
        return
    ancho, _ = medir_texto("8" * len(formato), o.fuente)
    if ancho > o.ancho - _MARGEN_TEXTO:
        anotar("aviso", o.nombre, f"el valor no cabe: el formato '{formato}' necesita unos {ancho} px de ancho y el "
               f"campo mide {o.ancho}.")


def _texto(pantalla: PantallaHmi, o: ObjetoHmi, anteriores: list[ObjetoHmi], anotar: Anotar) -> None:
    visibles = {c: t for c, t in o.textos.items() if c in _TEXTOS_VISIBLES}
    for composicion, por_idioma in visibles.items():
        con_texto = [idioma for idioma, texto in por_idioma.items() if texto]
        sin_texto = [idioma for idioma, texto in por_idioma.items() if not texto]
        if con_texto and sin_texto:
            anotar("aviso", o.nombre, f"texto sin traducir en {', '.join(sin_texto)} ({composicion}): el panel lo "
                   f"mostrará vacío en ese idioma.")
    textos = [t for por_idioma in visibles.values() for t in por_idioma.values() if t]
    if not textos or (o.tipo == "Button" and o.crudos.get("Mode") in ("Graphic", "Invisible")):
        return
    if o.crudos.get("FitToLargest") != "true" and o.fuente:
        ancho, alto = max((medir_texto(t, o.fuente) for t in textos), key=lambda m: m[0])
        if ancho > o.ancho - _MARGEN_TEXTO or alto > o.alto + _MARGEN_TEXTO:
            anotar("aviso", o.nombre, f"el texto no cabe: necesita unos {ancho}x{alto} px y el objeto mide "
                   f"{o.ancho}x{o.alto}.")
    color, fondo = _rgb(o.crudos.get("ForeColor")), _fondo_real(pantalla, o, anteriores)
    if color and fondo:
        contraste = _contraste(color, fondo)
        if contraste < CONTRASTE_MINIMO:
            anotar("aviso", o.nombre, f"poco contraste entre el texto ({_normal(o.crudos.get('ForeColor'))}) y su "
                   f"fondo ({', '.join(map(str, fondo))}): {contraste:.1f}:1, mínimo {CONTRASTE_MINIMO:.0f}:1.")


def _encimados(pantalla: PantallaHmi) -> list[Hallazgo]:
    """Dos objetos que se pulsan, uno sobre otro y sin una animación (visibilidad o movimiento) que los alterne."""
    operables = [o for o in pantalla.objetos if _operable(o)
                 and not any(a.startswith(("Visibility", "HorizontalMovement", "VerticalMovement"))
                             for a in o.animaciones)]
    hallazgos = []
    for i, a in enumerate(operables):
        for b in operables[i + 1:]:
            ancho = min(a.x + a.ancho, b.x + b.ancho) - max(a.x, b.x)
            alto = min(a.y + a.alto, b.y + b.alto) - max(a.y, b.y)
            if ancho > 0 and alto > 0 and ancho * alto > 0.25 * min(a.ancho * a.alto, b.ancho * b.alto):
                hallazgos.append(Hallazgo("aviso", pantalla.nombre, a.nombre, f"está encimado con '{b.nombre}' "
                                          f"({ancho}x{alto} px en común): solo se podrá pulsar el de arriba."))
    return hallazgos


# --------------------------------------------------------------------------- internos
def _enlaces_de_funciones(pantalla: PantallaHmi, parametros: tuple[str, ...]) -> list[tuple[str, str, str]]:
    eventos = [*pantalla.eventos, *(e for t in pantalla.teclas for e in t.eventos),
               *(e for o in pantalla.objetos for e in o.eventos)]
    return [d for evento in eventos for d in evento.destinos if d[1] in parametros]


def _operable(o: ObjetoHmi) -> bool:
    if o.tipo not in _OPERABLES:
        return False
    if o.tipo == "Button":
        return bool(o.eventos)             # sin eventos no es un mando: muchos se usan como rótulo o indicador
    return o.tipo == "Switch" or o.crudos.get("Mode", "") != _SOLO_SALIDA


def _invisible(o: ObjetoHmi, atributo: str) -> bool:
    if atributo == "BackColor":
        return o.crudos.get("BackFillStyle") == "Transparent"
    if atributo == "BorderColor":
        return o.crudos.get("BorderWidth", "0") == "0"
    return not any(t for por_idioma in o.textos.values() for t in por_idioma.values())


def _fondo_real(pantalla: PantallaHmi, o: ObjetoHmi, anteriores: list[ObjetoHmi]) -> tuple[int, ...] | None:
    """El color que hay detrás del texto: el del objeto si es sólido; si no, el del último objeto sólido que
    quede debajo de su centro, o el de la pantalla."""
    if o.crudos.get("BackFillStyle") != "Transparent" and o.tipo in _CON_FONDO:
        if o.rangos:
            return None                    # el fondo cambia con una animación: cada estado trae sus colores
        return _rgb(o.crudos.get("BackColor"))
    cx, cy = o.x + o.ancho / 2, o.y + o.alto / 2
    for anterior in reversed(anteriores):
        dentro = anterior.x <= cx <= anterior.x + anterior.ancho and anterior.y <= cy <= anterior.y + anterior.alto
        if dentro and anterior.tipo in _CON_FONDO and anterior.crudos.get("BackFillStyle") != "Transparent":
            return None if anterior.rangos else _rgb(anterior.crudos.get("BackColor"))
    return _rgb(pantalla.fondo)


def _rgb(texto: str | None) -> tuple[int, ...] | None:
    try:
        partes = tuple(int(p) for p in str(texto).split(","))
    except (TypeError, ValueError):
        return None
    return partes if len(partes) == 3 else None


def _normal(texto: str | None) -> str:
    color = _rgb(texto)
    return ", ".join(map(str, color)) if color else ""


def _contraste(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    """Razón de contraste entre dos colores (fórmula de luminancia relativa de WCAG 2)."""
    def luminancia(color: tuple[int, ...]) -> float:
        canales: list[float] = []
        for canal in color:
            c = canal / 255
            canales.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _numero(pantalla: PantallaHmi) -> int:
    try:
        return int(pantalla.numero)
    except ValueError:
        return 0


def como_texto(hallazgos: list[Hallazgo]) -> str:
    if not hallazgos:
        return "Revisión de diseño: sin hallazgos."
    cuenta = Counter(h.gravedad for h in hallazgos)
    resumen = ", ".join(f"{cuenta[g]} {g}{'es' if g == 'error' and cuenta[g] != 1 else 's' if cuenta[g] != 1 else ''}"
                        for g in _ORDEN if cuenta.get(g))
    return "\n".join([f"Revisión de diseño: {resumen}.", *(f"  {h.linea()}" for h in hallazgos)])


# --------------------------------------------------------------------------- un panel exportado a una carpeta
def de_carpeta(carpeta: Path, inicial: str | None = None) -> tuple[list[PantallaHmi], Panel]:
    """Pantallas, plantillas, variables y listas de un panel exportado a XML: la carpeta que deja `tia_hmi
    exportar`, o la de un panel dentro de un proyecto aprendido (`<proyecto>/HMI/<panel>`)."""
    pantallas = [leer_pantalla(a.read_bytes()) for sub in ("pantallas", "plantillas")
                 for a in sorted((carpeta / sub).rglob("*.xml"))]
    variables: list[TagHmi] = []
    for archivo in sorted((carpeta / "tags").rglob("*.xml")):
        variables += leer_tabla_tags(archivo.read_bytes())[1]
    listas = tuple(leer_lista_textos(a.read_bytes())[0] for a in sorted((carpeta / "listas_texto").glob("*.xml")))
    graficos = tuple(leer_lista_graficos(a.read_bytes())[0]
                     for a in sorted((carpeta / "listas_graficos").glob("*.xml")))
    return pantallas, Panel(variables=variables, listas_textos=listas, inicial=inicial, listas_graficos=graficos)


# --------------------------------------------------------------------------- perfil de estilo
def estilo_como_texto(pantallas: list[PantallaHmi]) -> str:
    """Cómo están hechas estas pantallas: resolución, colores, letras, tamaño de los mandos y dónde va la
    navegación. Sirve para que las pantallas nuevas sigan el estilo de un proyecto anterior."""
    if not pantallas:
        return "No hay pantallas de las que sacar un estilo."
    objetos = [o for p in pantallas for o in p.objetos]
    por_tipo: dict[str, list[ObjetoHmi]] = {}
    for objeto in objetos:
        por_tipo.setdefault(objeto.tipo, []).append(objeto)
    lineas = [f"Estilo de {len(pantallas)} pantallas y plantillas ({len(objetos)} objetos)",
              "  Resolución: " + _frecuentes(f"{p.ancho}x{p.alto}" for p in pantallas),
              "  Fondo de pantalla: " + _frecuentes(_normal(p.fondo) for p in pantallas if p.fondo),
              "  Objetos: " + ", ".join(f"{tipo} {len(lista)}" for tipo, lista in
                                        sorted(por_tipo.items(), key=lambda x: -len(x[1])))]
    for tipo, titulo in (("Button", "Botones"), ("TextField", "Textos"), ("IOField", "Campos de E/S")):
        lista = por_tipo.get(tipo, [])
        if not lista:
            continue
        lineas.append(f"  {titulo}:")
        if tipo != "TextField":
            lineas.append("    tamaño: " + _frecuentes(f"{o.ancho}x{o.alto}" for o in lista))
            lineas.append("    fondo: " + _frecuentes(_normal(o.crudos.get("BackColor")) for o in lista
                                                      if not _invisible(o, "BackColor")))
        lineas.append("    color del texto: " + _frecuentes(_normal(o.crudos.get("ForeColor")) for o in lista))
        lineas.append("    letra: " + _frecuentes(o.fuente for o in lista if o.fuente))
        if tipo == "Button":
            lineas.append("    radio de esquina: " + _frecuentes(o.crudos.get("CornerRadius", "0") for o in lista))
    barra = _barra_de_navegacion(pantallas)
    if barra:
        lineas.append(f"  Navegación: {barra}")
    colores = (_normal(o.crudos.get(a)) for o in objetos for a in ("BackColor", "ForeColor", "BorderColor")
               if o.crudos.get(a) and not _invisible(o, a))
    lineas.append("  Paleta (los 10 colores más usados): " + _frecuentes(colores, 10))
    return "\n".join(lineas)


def _frecuentes(valores: Iterable[str], cuantos: int = 4) -> str:
    cuenta = Counter(v for v in valores if v)
    return "; ".join(f"{valor} (×{veces})" for valor, veces in cuenta.most_common(cuantos)) or "—"


def _barra_de_navegacion(pantallas: list[PantallaHmi]) -> str:
    """Dónde están los botones que cambian de pantalla: en columna (misma x) o en fila (misma y)."""
    botones = [o for p in pantallas for o in p.objetos
               if any(f.startswith("ActivateScreen") for e in o.eventos for f in e.funciones)]
    if len(botones) <= 1:      # con un solo botón no hay barra que describir
        return ""
    x, en_x = Counter(o.x for o in botones).most_common(1)[0]
    y, en_y = Counter(o.y for o in botones).most_common(1)[0]
    tamano = _frecuentes((f"{o.ancho}x{o.alto}" for o in botones), 1)
    if en_x >= en_y:
        return f"botones en columna en x = {x} ({en_x} de {len(botones)}), tamaño {tamano}"
    return f"botones en fila en y = {y} ({en_y} de {len(botones)}), tamaño {tamano}"

"""Bloques de equipo y juego base de pantallas, como especificaciones para `generador`.

Los paneles Basic no tienen faceplates: un "bloque de equipo" es aquí un grupo de objetos normales (tarjeta, título,
estado, mandos) colocado donde se pida y ligado a las variables HMI del equipo. El juego base da las pantallas de
una máquina con la misma cabecera y la misma barra de navegación en todas, y la zona libre donde va el contenido.

Colores y medidas son el criterio por defecto (fondo gris, color solo en lo anormal, áreas táctiles de 48 px o más);
si el usuario tiene guía de estilo, se pasa otra `paleta`. Todo sale con objetos y funciones ya vistos en
exportaciones reales de TIA V17.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PALETA = {
    "fondo": "224, 224, 224", "tarjeta": "240, 240, 240", "borde": "176, 176, 176", "texto": "32, 32, 32",
    "texto_secundario": "96, 96, 96", "cabecera": "64, 64, 64", "navegacion": "96, 96, 96",
    "texto_claro": "255, 255, 255", "apagado": "150, 150, 150", "marcha": "0, 130, 50",
    "advertencia": "255, 200, 0", "falla": "210, 0, 0", "boton": "208, 208, 208",
}
EQUIPOS = {
    "motor": ("en_marcha", "marcha", "paro"),
    "valvula": ("abierta", "abrir", "cerrar"),
    "analogica": ("valor",),
    "pid": ("consigna", "valor", "salida"),
}
OPCIONALES = {"motor": ("falla",), "valvula": ("cerrada", "falla"), "analogica": ("falla",),
              "pid": ("en_auto", "auto", "manual", "falla")}


class ComponenteInvalido(ValueError):
    """Lo pedido no se puede maquetar; el mensaje dice qué cambiar."""


@dataclass(frozen=True)
class Rejilla:
    """Zonas fijas de una resolución, con barra de navegación lateral."""
    ancho: int
    alto: int
    cabecera: int               # alto de la cabecera
    nav_ancho: int              # ancho de cada botón de navegación
    nav_alto: int
    nav_inicio: int             # y del primer botón de navegación
    nav_paso: int
    nav_maximo: int             # botones de navegación que caben
    contenido: tuple[int, int, int, int]        # x, y, ancho, alto de la zona libre
    tactil: int                 # alto de un mando
    titulo: int                 # tamaño de letra del título
    etiqueta: int
    valor: int
    columna: int                # ancho por defecto de la tarjeta de un equipo


REJILLAS = {
    (480, 272): Rejilla(480, 272, 40, 88, 48, 48, 56, 4, (112, 48, 360, 216), 48, 18, 13, 18, 174),
    (800, 480): Rejilla(800, 480, 56, 152, 56, 68, 64, 6, (176, 68, 616, 404), 56, 24, 16, 24, 304),
}


def rejilla(ancho: int, alto: int) -> Rejilla:
    try:
        return REJILLAS[(int(ancho), int(alto))]
    except KeyError:
        medidas = ", ".join(f"{a}x{b}" for a, b in REJILLAS)
        raise ComponenteInvalido(
            f"No hay rejilla para {ancho}x{alto}. Las que hay: {medidas} (KTP400 y KTP700/KTP900 Basic); para otro "
            f"panel, maqueta a mano con la habilidad de diseño.") from None


# --------------------------------------------------------------------------- juego base de pantallas
def juego_base(pantallas: list[dict[str, Any]], ancho: int = 480, alto: int = 272, variable_falla: str | None = None,
               paleta: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Una especificación por pantalla, todas con la misma cabecera (título, aviso de falla, fecha y hora) y la
    misma barra lateral; el botón de la pantalla activa cambia de color y de borde.

    `pantallas`: [{"nombre": "Principal", "titulo": "PRINCIPAL" (opcional), "numero": 1 (opcional),
    "boton": texto corto del botón (opcional)}]. `variable_falla`: variable HMI Bool que enciende "FALLA" en la
    cabecera. Cada especificación trae `zona` = [x, y, ancho, alto] libres para el contenido (se quita al generar).
    """
    r, color = rejilla(ancho, alto), {**PALETA, **(paleta or {})}
    if not pantallas:
        raise ComponenteInvalido("Indica al menos una pantalla: [{\"nombre\": \"Principal\"}].")
    if len(pantallas) > r.nav_maximo:
        raise ComponenteInvalido(
            f"En {ancho}x{alto} caben {r.nav_maximo} botones de navegación y se pidieron {len(pantallas)}. Agrupa "
            f"pantallas por estación o función (los botones no se encogen), o deja las de servicio fuera de la barra "
            f"y llega a ellas desde un botón de otra pantalla.")
    nombres = [str(p.get("nombre") or "") for p in pantallas]
    if "" in nombres or len(set(nombres)) != len(nombres):
        raise ComponenteInvalido("Cada pantalla necesita un `nombre` distinto.")
    resultado = []
    for indice, pantalla in enumerate(pantallas):
        nombre = nombres[indice]
        objetos = [
            {"tipo": "rectangulo", "nombre": "Cab_Fondo", "x": 0, "y": 0, "ancho": r.ancho, "alto": r.cabecera,
             "fondo": color["cabecera"], "borde": color["cabecera"], "grosor_borde": 0},
            {"tipo": "texto", "nombre": "Cab_Titulo", "x": 8, "y": 0, "ancho": r.ancho - 272, "alto": r.cabecera,
             "texto": str(pantalla.get("titulo") or nombre.upper()), "color": color["texto_claro"],
             "transparente": True, "alineacion": "izquierda", "fuente": {"tamano": r.titulo, "estilo": "Bold"}},
            {"tipo": "fecha_hora", "nombre": "Cab_Hora", "x": r.ancho - 148, "y": (r.cabecera - 24) // 2, "ancho": 140,
             "alto": 24, "fecha": True, "hora": True, "fondo": color["cabecera"], "color": color["texto_claro"],
             "borde": color["cabecera"]},
        ]
        if variable_falla:
            objetos.append(
                {"tipo": "texto", "nombre": "Cab_Falla", "x": r.ancho - 256, "y": 4, "ancho": 96,
                 "alto": r.cabecera - 8, "texto": "FALLA", "fondo": color["falla"], "color": color["texto_claro"],
                 "alineacion": "centro", "fuente": {"tamano": r.etiqueta, "estilo": "Bold"},
                 "visible_si": {"tag": variable_falla, "desde": 1, "hasta": 1, "visible": True}})
        for posicion, destino in enumerate(pantallas):
            activa = posicion == indice
            objetos.append(
                {"tipo": "boton", "nombre": f"Nav_{posicion + 1}", "x": 8, "y": r.nav_inicio + posicion * r.nav_paso,
                 "ancho": r.nav_ancho, "alto": r.nav_alto,
                 "texto": str(destino.get("boton") or destino.get("titulo") or nombres[posicion]),
                 "fondo": color["tarjeta"] if activa else color["navegacion"],
                 "color": color["texto"] if activa else color["texto_claro"],
                 "borde": color["texto"] if activa else color["navegacion"], "grosor_borde": 3 if activa else 1,
                 "fuente": {"tamano": r.etiqueta, "estilo": "Bold"},
                 "al_click": [["ActivateScreen", nombres[posicion], 0]]})
        resultado.append({"nombre": nombre, "numero": int(pantalla.get("numero") or indice + 1),
                          "fondo": color["fondo"], "ancho": r.ancho, "alto": r.alto, "zona": list(r.contenido),
                          "objetos": objetos})
    return resultado


# --------------------------------------------------------------------------- bloques de equipo
def bloque(equipo: str, nombre: str, x: int, y: int, variables: dict[str, str], ancho: int | None = None,
           titulo: str | None = None, unidad: str = "", formato: str = "999.9", minimo: float | None = None,
           maximo: float | None = None, panel: tuple[int, int] = (480, 272),
           paleta: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Objetos de un equipo, con (x, y) como esquina superior izquierda de su tarjeta.

    `equipo`: motor | valvula | analogica | pid. `variables`: {papel: variable HMI}; los papeles de cada equipo
    están en `EQUIPOS` (obligatorios) y `OPCIONALES`. Las órdenes son momentáneas (1 al pulsar, 0 al soltar: el
    PLC retiene) y el color del estado sale de la señal que confirma el PLC, nunca del bit de orden.
    """
    if equipo not in EQUIPOS:
        raise ComponenteInvalido(f"Equipo '{equipo}' no existe. Los que hay: {', '.join(EQUIPOS)}.")
    faltan = [papel for papel in EQUIPOS[equipo] if not variables.get(papel)]
    sobran = [papel for papel in variables if papel not in (*EQUIPOS[equipo], *OPCIONALES[equipo])]
    if faltan or sobran:
        raise ComponenteInvalido(
            f"Un bloque '{equipo}' necesita en `variables`: {', '.join(EQUIPOS[equipo])}; opcionales: "
            f"{', '.join(OPCIONALES[equipo])}."
            + (f" Faltan: {', '.join(faltan)}." if faltan else "")
            + (f" No se usan: {', '.join(sobran)}." if sobran else ""))
    r, color = rejilla(*panel), {**PALETA, **(paleta or {})}
    b = _Bloque(nombre, int(x), int(y), int(ancho or r.columna), r, color)
    b.tarjeta(titulo or nombre)
    if equipo == "motor":
        b.estado(variables["en_marcha"], "EN MARCHA", "PARADO", variables.get("falla"))
        b.mandos(("MARCHA", variables["marcha"]), ("PARO", variables["paro"]))
    elif equipo == "valvula":
        b.estado(variables["abierta"], "ABIERTA", "CERRADA" if not variables.get("cerrada") else "NO ABIERTA",
                 variables.get("falla"))
        if variables.get("cerrada"):
            b.piloto(variables["cerrada"], "CERRADA")
        b.mandos(("ABRIR", variables["abrir"]), ("CERRAR", variables["cerrar"]))
    elif equipo == "analogica":
        b.valor("Valor", variables["valor"], formato, unidad, "salida")
        if minimo is not None and maximo is not None:
            b.barra(variables["valor"], minimo, maximo)
        if variables.get("falla"):
            b.falla(variables["falla"])
    else:
        b.valor("Consigna", variables["consigna"], formato, unidad, "entrada_salida")
        b.valor("Valor", variables["valor"], formato, unidad, "salida")
        b.valor("Salida", variables["salida"], "999.9", "%", "salida")
        if variables.get("auto") and variables.get("manual"):
            b.mandos(("AUTO", variables["auto"], variables.get("en_auto")), ("MANUAL", variables["manual"]))
        elif variables.get("en_auto"):
            b.piloto(variables["en_auto"], "AUTOMÁTICO")
        if variables.get("falla"):
            b.falla(variables["falla"])
    b.cerrar()
    return b.objetos


class _Bloque:
    """Va apilando filas dentro de la tarjeta; al cerrar, la tarjeta toma el alto que resultó."""
    MARGEN = 8

    def __init__(self, nombre: str, x: int, y: int, ancho: int, r: Rejilla, color: dict[str, Any]) -> None:
        self.nombre, self.x, self.y, self.ancho, self.r, self.color = nombre, x, y, ancho, r, color
        self.objetos: list[dict[str, Any]] = []
        self.cursor = y + self.MARGEN
        self.util = ancho - 2 * self.MARGEN

    def _nuevo(self, sufijo: str, tipo: str, **claves: Any) -> dict[str, Any]:
        objeto = {"tipo": tipo, "nombre": f"{self.nombre}_{sufijo}", **claves}
        self.objetos.append(objeto)
        return objeto

    def tarjeta(self, titulo: str) -> None:
        self._nuevo("Tarjeta", "rectangulo", x=self.x, y=self.y, ancho=self.ancho, alto=0, fondo=self.color["tarjeta"],
                    borde=self.color["borde"], grosor_borde=1)
        self._nuevo("Titulo", "texto", x=self.x + self.MARGEN, y=self.cursor, ancho=self.util, alto=20, texto=titulo,
                    color=self.color["texto"], transparente=True, alineacion="izquierda",
                    fuente={"tamano": self.r.etiqueta, "estilo": "Bold"})
        self.cursor += 24

    def piloto(self, variable: str, texto: str) -> None:
        """Círculo gris/verde con su texto al lado: estado normal, sin color de alarma."""
        self._nuevo(f"Piloto_{len(self.objetos)}", "circulo", x=self.x + self.MARGEN, y=self.cursor, ancho=24, alto=24,
                    fondo=self.color["apagado"], borde=self.color["texto"], grosor_borde=1,
                    apariencia={"tag": variable, "rangos": [[0, self.color["apagado"]], [1, self.color["marcha"]]]})
        self._nuevo(f"Piloto_Texto_{len(self.objetos)}", "texto", x=self.x + self.MARGEN + 32, y=self.cursor,
                    ancho=self.util - 32, alto=24, texto=texto, color=self.color["texto"], transparente=True,
                    alineacion="izquierda", fuente={"tamano": self.r.etiqueta, "estilo": "Regular"})
        self.cursor += 28

    def estado(self, variable: str, encendido: str, apagado: str, falla: str | None) -> None:
        """Piloto con el texto del estado (uno u otro según la variable) y, si la hay, la falla debajo."""
        self._nuevo("Piloto", "circulo", x=self.x + self.MARGEN, y=self.cursor, ancho=24, alto=24,
                    fondo=self.color["apagado"], borde=self.color["texto"], grosor_borde=1,
                    apariencia={"tag": variable, "rangos": [[0, self.color["apagado"]], [1, self.color["marcha"]]]})
        for sufijo, texto, valor in (("Estado_1", encendido, 1), ("Estado_0", apagado, 0)):
            self._nuevo(sufijo, "texto", x=self.x + self.MARGEN + 32, y=self.cursor, ancho=self.util - 32, alto=24,
                        texto=texto, color=self.color["texto"], transparente=True, alineacion="izquierda",
                        fuente={"tamano": self.r.etiqueta, "estilo": "Bold"},
                        visible_si={"tag": variable, "desde": valor, "hasta": valor, "visible": True})
        self.cursor += 28
        if falla:
            self.falla(falla)

    def falla(self, variable: str) -> None:
        self._nuevo("Falla", "texto", x=self.x + self.MARGEN, y=self.cursor, ancho=self.util, alto=22, texto="FALLA",
                    fondo=self.color["falla"], color=self.color["texto_claro"], alineacion="centro",
                    fuente={"tamano": self.r.etiqueta, "estilo": "Bold"},
                    visible_si={"tag": variable, "desde": 1, "hasta": 1, "visible": True})
        self.cursor += 26

    def valor(self, etiqueta: str, variable: str, formato: str, unidad: str, modo: str) -> None:
        alto = self.r.tactil if modo != "salida" else 28
        rotulo, hueco_unidad = self.util * 2 // 5, 34 if unidad else 0
        self._nuevo(f"Etq_{etiqueta}", "texto", x=self.x + self.MARGEN, y=self.cursor, ancho=rotulo - 2, alto=alto,
                    texto=etiqueta, color=self.color["texto"], transparente=True, alineacion="izquierda",
                    fuente={"tamano": self.r.etiqueta, "estilo": "Regular"})
        self._nuevo(f"Val_{etiqueta}", "campo_es", x=self.x + self.MARGEN + rotulo, y=self.cursor,
                    ancho=self.util - rotulo - hueco_unidad, alto=alto, tag=variable, formato=formato, modo=modo,
                    fuente={"tamano": self.r.valor, "estilo": "Bold"})
        if unidad:
            self._nuevo(f"Uni_{etiqueta}", "texto", x=self.x + self.MARGEN + self.util - 32, y=self.cursor, ancho=32,
                        alto=alto, texto=unidad, color=self.color["texto_secundario"], transparente=True,
                        alineacion="izquierda", fuente={"tamano": self.r.etiqueta, "estilo": "Regular"})
        self.cursor += alto + 4

    def barra(self, variable: str, minimo: float, maximo: float) -> None:
        self._nuevo("Barra", "barra", x=self.x + self.MARGEN, y=self.cursor, ancho=self.util, alto=24, tag=variable,
                    minimo=minimo, maximo=maximo)
        self.cursor += 28

    def mandos(self, *ordenes: tuple[Any, ...]) -> None:
        """Pulsadores momentáneos (texto, variable de orden[, variable de estado]), del mismo ancho y separados
        12 px. Con variable de estado, el botón se pinta de "en marcha" cuando el PLC lo confirma."""
        separacion = 12
        ancho = (self.util - separacion * (len(ordenes) - 1)) // len(ordenes)
        for indice, (texto, variable, *estado) in enumerate(ordenes):
            boton = self._nuevo(
                f"Btn_{texto.title().replace(' ', '')}", "boton",
                x=self.x + self.MARGEN + indice * (ancho + separacion),
                y=self.cursor, ancho=ancho, alto=self.r.tactil, texto=texto, fondo=self.color["boton"],
                color=self.color["texto"], borde=self.color["texto"], grosor_borde=1,
                fuente={"tamano": self.r.etiqueta, "estilo": "Bold"},
                al_pulsar=[["SetBit", variable]], al_soltar=[["ResetBit", variable]])
            if estado and estado[0]:
                boton["apariencia"] = {"tag": estado[0], "rangos": [
                    [0, self.color["boton"], self.color["texto"]],
                    [1, self.color["marcha"], self.color["texto_claro"]]]}
        self.cursor += self.r.tactil + 4

    def cerrar(self) -> None:
        self.objetos[0]["alto"] = self.cursor + self.MARGEN - 4 - self.y


def alto_de(objetos: list[dict[str, Any]]) -> int:
    """Alto de la tarjeta de un bloque (su primer objeto), para colocar el siguiente debajo."""
    return int(objetos[0]["alto"])

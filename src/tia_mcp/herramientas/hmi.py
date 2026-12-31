"""Herramientas `tia_hmi` (lo de un panel KTP Basic: pantallas, variables, listas, revisión) y `tia_hmi_proyecto`
(lo que vive en el proyecto: librería base, idiomas, textos, imágenes, avisos y captura del simulador)."""
from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .. import formato
from ..catalogo import funciones_hmi
from ..errores import EntradaInvalida
from ..openness import hardware, hmi, hmi_proyecto
from ..simaticml.hmi import avisos as avisos_hmi
from ..simaticml.hmi import componentes, dibujos, extraccion, funciones, generador, revision, vista_previa
from ..simaticml.hmi import especificacion as lector_spec
from ..simaticml.hmi.lector import leer_pantalla
from .contexto import ESCRITURA, Contexto, accion_desconocida, requerido

CARPETA_PROTOTIPOS = "_prototipos_hmi"      # dentro de la carpeta de conocimiento: lo aprendido en esta PC

AYUDA_HMI = """PANTALLA (crear_pantalla / crear_plantilla / vista_previa / revisar, en `especificacion`):
{"nombre": "Principal", "numero": 1, "fondo": "224, 224, 224", "ancho": 800, "alto": 480,
 "al_abrir": [...], "al_cerrar": [...], "teclas": [{"tecla": "F1", "al_pulsar": [["ActivateScreen", "Inicio", 0]]}],
 "objetos": [OBJETO, ...]}      (480x272 = KTP400; 800x480 = KTP700/KTP900. Colores "R, G, B".)
OBJETO: "tipo" + "x", "y", "ancho", "alto" (+ "nombre"). Tipos con nombre en español:
 rectangulo  {"fondo", "borde", "grosor_borde", "radio_esquina"}
 texto       {"texto": "TITULO" | {"es-MX": "Marcha", "en-US": "Start"}, "fuente": {"tamano": 24, "estilo": "Bold"},
              "color", "fondo", "transparente": true, "alineacion": "izquierda|centro|derecha"}  ("\\n" = otra línea)
 boton       {"texto", "texto_on", "fondo", "color", "borde", "radio_esquina", "imagen", "imagen_on",
              "modo": "invisible", "autorizacion": "Grupo", "al_pulsar": [["SetBit", "Cmd_Marcha"]],
              "al_soltar": [["ResetBit", "Cmd_Marcha"]], "al_click": [["ActivateScreen", "Diagnostico", 0]]}
 circulo     {"fondo", "borde"}
 campo_es    {"tag": "Velocidad", "formato": "999.9", "modo": "salida|entrada|entrada_salida"}  (sin eventos:
              TIA no los admite en un campo de E/S)
 campo_simbolico {"tag": "Modo", "lista": "Modos", "modo": "entrada_salida", "al_cambiar": [...]}
 fecha_hora  {"fecha": true, "hora": true}
 barra       {"tag": "Nivel", "minimo": 0, "maximo": 100, "orientacion": "arriba|abajo|derecha|izquierda",
              "color" (relleno), "fondo_barra", "escala": true|false, "paso_escala": 25, "subdivisiones", "decimales"}
 visor_grafico {"imagen": "Logo"}      (la imagen tiene que estar en los gráficos del proyecto)
 linea       {"x1", "y1", "x2", "y2", "color", "grosor"}
 polilinea | poligono {"puntos": [[10, 10], [60, 10], [35, 50]], "color", "grosor"}  (tuberías y contornos: salen
              como líneas; el polígono se cierra solo. Relleno: dibújalo como imagen, abajo)
 elipse      {"fondo", "borde", "grosor_borde"}
 interruptor {"tag": "Modo_Auto", "texto_on": "AUTO", "texto_off": "MANUAL"}  (botón que cambia de texto), o sin
              textos (deslizante ON/OFF), o {"imagen_on": "Abierto", "imagen_off": "Cerrado"}; "valor_on": 1,
              "al_cambiar", "al_encender", "al_apagar": [...]. Escribe la variable él solo: no necesita funciones.
 campo_grafico {"tag": "Estado", "lista": "Iconos"}  (una imagen por valor; la lista se crea con
              crear_lista_graficos), o {"tag": "Falla", "modo": "dos_estados", "imagen_on": "Alerta",
              "imagen_off": "Ok"}; "modo": "salida|entrada|entrada_salida|dos_estados"
 visor_usuarios {}      (lista de usuarios para iniciar sesión y administrarlos en el panel)
Otros tipos: action='objetos' lista los que hay; los aprendidos con aprender_objetos se piden por su nombre en TIA.
Para cualquier objeto:
 "capa": 0..31    "atributos": {"NombreEnTIA": valor}    "enlaces": {"Picture": "Logo"}
 "propiedades": {"ProcessValue": "Variable"}    "textos": {"HelpText": "..."}    "eventos": {"NombreEnTIA": [...]}
 "apariencia": {"tag": "Motor", "rangos": [[0, "150, 150, 150"], [1, "0, 130, 50", "255, 255, 255"], [[2, 9], "..."]]}
   (rango = [valor | [desde, hasta], fondo, texto opcional])    "parpadeo_en": 1
 "visible_si": {"tag": "Falla", "desde": 1, "hasta": 1, "visible": true}
 "mover_x" | "mover_y": {"tag": "Pos", "desde": 0, "hasta": 100, "destino": 300}
FUNCIONES en eventos: [["Funcion", argumento, ...]]. Texto = nombre de variable o pantalla; número = valor;
 null en el nombre de pantalla = esta misma pantalla (así lee TIA un botón que abre la pantalla en la que está).
 {"objeto": "Nombre"} = un objeto de esta misma pantalla (["ScreenObjectCursorDown", {"objeto": "Usuarios"}]).
 Algunas solo compilan en una tecla de función (PageUp, GoToHome, PressButton...) o al abrir la pantalla
 (SimulateTag): la ficha de cada una lo dice.
 action='funciones' las lista y marca las comprobadas en TIA; con `nombre`, su ficha y parámetros. SetBit, ResetBit
 e InvertBit piden una variable Bool. Momentáneo: SetBit al pulsar + ResetBit al soltar.
TAGS (crear_tags): `nombre` de la tabla + `tags`: [{"nombre": "Cmd_Marcha", "tipo": "Bool|Int|Real|Word|...",
 "conexion": "HMI_Connection_1", "tag_plc": "DB_HMI.Cmd_Marcha", "ciclo": "100 ms", "adquisicion": "visible|continua",
 "escala": {"plc": [0, 27648], "hmi": [0, 100]}, "valor_inicial": 0, "comentario": "..."}]
 Sin `conexion` = variable interna. En el panel un tiempo (Time) se guarda como DInt en milisegundos y un texto
 (String, Char, WChar) como WString; Byte, Word y DWord, como enteros sin signo; Date y Time_Of_Day, como fecha y
 hora. Un elemento de un arreglo: "tag_plc": "DB_HMI.Recetas[2]".
 Con "direccion": "%DB10.DBW4" en vez de `tag_plc` = acceso absoluto.
 tags_de_db arma esta lista desde un bloque de datos del PLC.
LISTAS (crear_lista_textos): `nombre` + `entradas`: {"0": "Parado", "1": "En marcha"} o
 [[0, "Parado"], [1, 9, "En marcha"]] ([desde, hasta, texto] = rango).
LISTAS DE GRÁFICOS (crear_lista_graficos): igual, con el nombre de una imagen del proyecto en lugar del texto:
 [[0, "Valvula_Cerrada"], [1, "Valvula_Abierta"]]. Las imágenes: tia_hmi_proyecto(imagenes / importar_imagen).
DIBUJOS (tia_hmi_proyecto dibujar): polígonos rellenos y símbolos de máquina (motor, bomba, valvula, tanque...) como
 imagen, una por estado; se ponen con visor_grafico o, si cambian con una variable, con campo_grafico.
PLANTILLA (crear_plantilla): igual que una pantalla; una pantalla la usa con "plantilla": "Nombre".
Lo que no entra por XML (visor de avisos, de curvas, de recetas, de diagnóstico, navegador): se trae con una
pantalla de la librería base, tia_hmi_proyecto(desde_libreria). Conexión HMI y pantalla inicial: vienen en el panel
de la librería base."""

_SIN_TIA = ("ayuda", "funciones", "objetos", "juego_base", "bloque_equipo")
_ACCIONES = ["paneles", "agregar_panel", "conectar_plc", "leer", "xml", "especificacion", "crear_pantalla",
             "crear_plantilla", "crear_tags", "tags_de_db", "crear_lista_textos", "crear_lista_graficos",
             "importar_xml", "compilar", "exportar", "vista_previa", "revisar", "mapa", "estilo", "funciones",
             "objetos", "aprender_objetos", "juego_base", "bloque_equipo", "ayuda"]
_ACCIONES_PROYECTO = ["desde_libreria", "idiomas", "activar_idioma", "exportar_textos", "importar_textos",
                      "imagenes", "importar_imagen", "dibujar", "avisos", "captura_simulador"]


def registrar(servidor: MCPServer, ctx: Contexto) -> None:
    locales = ctx.config.dir_conocimiento / CARPETA_PROTOTIPOS
    if locales not in extraccion.CARPETAS:
        extraccion.CARPETAS.append(locales)
    _registrar_panel(servidor, ctx)
    _registrar_proyecto(servidor, ctx)


def _registrar_panel(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_hmi(action: Literal["paneles", "agregar_panel", "conectar_plc", "leer", "xml", "especificacion",
                                      "crear_pantalla", "crear_plantilla", "crear_tags", "tags_de_db",
                                      "crear_lista_textos", "crear_lista_graficos", "importar_xml", "compilar",
                                      "exportar", "vista_previa", "revisar", "mapa", "estilo", "funciones",
                                      "objetos", "aprender_objetos", "juego_base", "bloque_equipo", "ayuda"],
                      panel: str | None = None, plc: str | None = None, nombre: str | None = None,
                      referencia: str | None = None,
                      tipo: Literal["pantalla", "plantilla", "tags", "lista_textos", "lista_graficos", "conexion",
                                    "ciclo", "global", "vista_general"] | None = None,
                      especificacion: dict[str, Any] | None = None, pantallas: list[dict[str, Any]] | None = None,
                      tags: list[dict[str, Any]] | None = None,
                      entradas: dict[str, str] | list[list[Any]] | None = None, xml: str | None = None,
                      carpeta: str | None = None, db: str | None = None, conexion: str | None = None,
                      rutas: list[str] | None = None, prefijo: str | None = None, filtro: str | None = None,
                      estado: int | None = None, conexion_confirmada: bool = False,
                      sobrescribir: bool = False) -> str:
        """Paneles HMI KTP Basic: leer, generar, revisar y compilar. `panel` es opcional si hay uno solo.

        Leer y aprender
        - paneles: cada panel con sus pantallas, plantillas, tablas de variables, listas, ciclos y conexiones.
        - leer: `tipo` + `nombre` → resumen legible. xml: el SimaticML crudo. `tipo`: pantalla, plantilla, tags,
          lista_textos, lista_graficos, conexion, ciclo, global (pantalla global), vista_general.
        - especificacion: `tipo` (pantalla|plantilla) + `nombre` → el JSON que la vuelve a generar igual. Es la
          forma de modificar una pantalla que ya existe: leerla, cambiar el JSON y crear_pantalla.
        - exportar: todo el panel a `carpeta` (XML).
        - estilo: colores, letras, tamaños y navegación que usa el panel (o un panel exportado en `carpeta`, p. ej.
          el de un proyecto aprendido): para que lo nuevo siga el estilo del equipo.
        - funciones: funciones de sistema de un panel Basic (`filtro` opcional); con `nombre`, su ficha.
        - objetos: tipos de objeto disponibles; con `nombre`, los atributos que admite en `atributos`.
        - aprender_objetos: saca de la pantalla `nombre` (o de todas, o de un panel exportado en `carpeta`) el
          formato de los tipos de objeto que aún no se conocen, para poder generarlos después.
        Generar (ver action='ayuda'; todo reemplaza si ya existe). Un rechazo de TIA puede cerrarlo: en el TIA
        que inició el servidor, el proyecto se guarda antes de cada importación.
        - crear_pantalla | crear_plantilla: `especificacion`.
        - crear_tags: `nombre` (tabla) + `tags`. crear_lista_textos | crear_lista_graficos: `nombre` + `entradas`.
        - tags_de_db: variables HMI de los datos del bloque de datos `db` del PLC (`plc`) por la `conexion`;
          `rutas` = solo esas partes del DB (["Motor1", "Ajustes.Tiempo"]), `prefijo` de los nombres. Devuelve la
          lista para revisarla; con `nombre` crea además la tabla de variables.
        - importar_xml: `tipo` + `xml` (SimaticML HMI completo).
        - juego_base: `pantallas` [{"nombre", "titulo", "boton"}] + `especificacion` {"ancho", "alto",
          "variable_falla"} → una especificación por pantalla con la misma cabecera y navegación, y la `zona` libre.
        - bloque_equipo: `especificacion` {"equipo": motor|valvula|analogica|pid, "nombre", "x", "y", "variables":
          {...}, "titulo", "unidad", "formato", "minimo", "maximo", "panel": [480, 272]} → objetos para añadir a
          la lista `objetos` de una pantalla.
        Variables con `conexion`: pasa `conexion_confirmada`=true SOLO si esa conexión HMI ya existe en el panel
        (tia_hmi paneles): importar variables con una conexión que no existe CIERRA TIA.
        Lo que ya estaba en el panel hay que leerlo antes de escribir encima (leer o especificacion);
        `sobrescribir`=true lo reemplaza sin leer, solo si el usuario lo pidió así.
        Una pantalla con visores (leer lo avisa) no se importa encima: los borraría.
        Revisar y ver
        - vista_previa: PNG en `carpeta`, desde `especificacion` (sin TIA) o de la pantalla `nombre`. `estado`=0|1
          la dibuja como se vería con todas las variables en ese valor (colores y visibilidad). Las imágenes cuyo
          PNG esté en `carpeta` (tia_hmi_proyecto dibujar) salen dibujadas.
        - revisar: revisión de diseño del panel (fuera de pantalla, encimados, texto que no cabe, áreas táctiles,
          contraste, botones sin función, variables sin uso, navegación). También sin TIA: `especificacion`,
          `pantallas` (varias) o `carpeta` (panel exportado). `nombre` = pantalla inicial.
        - mapa: qué pantalla abre cuál (mismas fuentes que revisar).
        - compilar: compila el panel; los errores conocidos traen "Qué hacer".
        Hardware: agregar_panel (`nombre` + `referencia` con versión, p. ej. '6AV2 123-2DB03-0AX0/17.0.0.0') y
        conectar_plc (`panel` + `plc` a la misma subred). Mejor: tia_hmi_proyecto(desde_libreria), que trae el
        panel con su conexión HMI y su pantalla inicial.
        """
        def ejecutar():  # noqa: PLR0912 - una rama corta por acción
            if action in _SIN_TIA:
                return _sin_tia(ctx, action, nombre, filtro, especificacion, pantallas)
            if action == "vista_previa" and especificacion is not None:
                generado = _generar(ctx, generador.generar_pantalla, especificacion)
                destino = Path(requerido(carpeta, "carpeta", action)).expanduser() / f"{generado.nombre}.png"
                dibujada = vista_previa.png_de_xml(generado.xml, destino, estado=estado, imagenes=destino.parent)
                return f"Vista previa: {dibujada}{generado.nota()}"
            if action in ("revisar", "mapa", "estilo"):
                fuera = _pantallas_sin_tia(ctx, especificacion, pantallas, carpeta)
                if fuera is not None:
                    return _informe(action, *fuera, nombre)
            if action == "aprender_objetos" and carpeta:
                ctx.exigir_escritura(cambia_proyecto=False)
                return _aprender_de_carpeta(ctx, Path(carpeta).expanduser())
            if action == "crear_tags":
                _exigir_conexion_confirmada(tags or [], conexion_confirmada)
            s = ctx.sesion
            if action == "agregar_panel":
                ctx.exigir_escritura()
                return hmi.agregar_panel(s, requerido(nombre, "nombre", action),
                                         requerido(referencia, "referencia", action))
            if action == "conectar_plc":
                ctx.exigir_escritura()
                return hmi.conectar_a_plc(s, requerido(panel, "panel", action), requerido(plc, "plc", action))
            if action == "paneles":
                return _paneles(s)
            h = hmi.panel(s, panel)
            if action in ("leer", "xml"):
                elegido = requerido(tipo, "tipo", action)
                cual = "" if elegido in ("global", "vista_general") else requerido(nombre, "nombre", action)
                return (hmi.leer if action == "leer" else hmi.xml_de)(s, h, elegido, cual)
            if action == "especificacion":
                leida = hmi.especificacion_de(s, h, tipo or "pantalla", requerido(nombre, "nombre", action))
                return _especificacion_como_texto(leida)
            if action == "compilar":
                return hmi.compilar_panel(s, h).resumen()
            if action == "exportar":
                return "\n".join(hmi.exportar(s, h, Path(requerido(carpeta, "carpeta", action)).expanduser()))
            if action == "vista_previa":
                pantalla = requerido(nombre, "nombre", action)
                destino = Path(requerido(carpeta, "carpeta", action)).expanduser() / f"{pantalla}.png"
                dibujada = vista_previa.png_de_xml(hmi.xml_de(s, h, "pantalla", pantalla), destino, estado=estado,
                                                   imagenes=destino.parent)
                return f"Vista previa: {dibujada}"
            if action in ("revisar", "mapa", "estilo"):
                return _informe(action, *hmi.para_revisar(s, h, nombre), nombre)
            if action == "aprender_objetos":
                ctx.exigir_escritura(cambia_proyecto=False)
                nuevos = hmi.aprender_objetos(s, h, ctx.config.dir_conocimiento / CARPETA_PROTOTIPOS, nombre)
                return _aprendidos(nuevos)
            if action == "tags_de_db":
                lista, omitidos = hmi.tags_de_db(
                    s, hardware.plc(s, plc), requerido(db, "db", action), requerido(conexion, "conexion", action),
                    rutas, prefijo=prefijo)
                if not nombre:
                    return _tags_como_texto(lista, omitidos)
                _exigir_conexion_confirmada(lista, conexion_confirmada)
                ctx.exigir_escritura()
                generado = _generar(ctx, generador.generar_tags, nombre, lista, culturas=hmi.culturas_proyecto(s))
                creados = hmi.importar(s, h, "tags", generado.xml, sobrescribir)
                return (f"Tabla de variables '{', '.join(creados)}' creada en {h.Name} con {len(lista)} variables "
                        f"del bloque de datos {db}.{_omitidos(omitidos)}{generado.nota()}")
            ctx.exigir_escritura()
            parametros = {"especificacion": especificacion, "nombre": nombre, "tags": tags, "entradas": entradas,
                          "xml": xml, "tipo": tipo}
            tipo_import, contenido, nota = _xml_a_importar(ctx, action, parametros, hmi.culturas_proyecto(s))
            importados = hmi.importar(s, h, tipo_import, contenido, sobrescribir)
            return (f"Importado en {h.Name} ({tipo_import}): {', '.join(importados)}. Compila con "
                    f"action='compilar'.{nota}")
        return await ctx.ejecutar(ejecutar, "tia_hmi", action)


def _registrar_proyecto(servidor: MCPServer, ctx: Contexto) -> None:
    @servidor.tool(annotations=ESCRITURA)
    async def tia_hmi_proyecto(action: Literal["desde_libreria", "idiomas", "activar_idioma", "exportar_textos",
                                               "importar_textos", "imagenes", "importar_imagen", "dibujar", "avisos",
                                               "captura_simulador"],
                               libreria: str | None = None, elemento: str | None = None, panel: str | None = None,
                               idioma: str | None = None, idioma_destino: str | None = None,
                               archivo: str | None = None, nombre: str | None = None, carpeta: str | None = None,
                               avisos: list[dict[str, Any]] | None = None, conexion: str | None = None,
                               plantilla: str | None = None, columnas: dict[str, str] | None = None,
                               especificacion: dict[str, Any] | None = None, actualizar_origen: bool = False,
                               sobrescribir: bool = False) -> str:
        """Lo del HMI que no es una pantalla: arranque desde la librería base, idiomas, textos, imágenes y avisos.

        - desde_libreria: `libreria` (nombre de una abierta con tia_libreria, o 'proyecto') + `elemento` (copia
          maestra) → crea lo que lleve: un panel ya configurado (con su conexión HMI, pantalla inicial, clases de
          aviso y usuarios), un grupo PLC + panel, o una pantalla, plantilla o tabla de variables en `panel`.
          Es la forma de tener lo que Openness no deja crear (conexión HMI, pantalla inicial, visor de avisos).
          El panel llega sin subred: únelo al PLC con tia_hmi(conectar_plc) y compila.
        - idiomas: idiomas del proyecto. activar_idioma: `idioma` (p. ej. 'en-US').
        - exportar_textos: `archivo` .xlsx nuevo + `idioma` (origen) + `idioma_destino` → Excel para traducir.
          importar_textos: `archivo` ya traducido (`actualizar_origen`=true también cambia el texto de origen).
        - imagenes: gráficos del proyecto; con `nombre`, el XML con que TIA exporta esa imagen.
          importar_imagen: `archivo` (png, jpg, bmp, svg...) [+ `nombre`] → queda disponible para "imagen".
        - dibujar: `nombre` + `especificacion` → figura o símbolo como imagen (un panel Basic no tiene polígonos ni
          librería de símbolos). Con `carpeta` solo deja los PNG (sin TIA, para verlos); sin ella los importa a los
          gráficos del proyecto y, si hay `estados`, crea en `panel` la lista de gráficos `nombre`.
          {"simbolo": "bomba", "ancho": 64, "alto": 64, "color": "0, 130, 50", "borde", "grosor", "giro": 90,
          "espejo": true, "fondo": "224, 224, 224", "estados": [[0, "150, 150, 150"], [1, "0, 130, 50"]]}
          Símbolos: motor, bomba, valvula, ventilador, tanque, tolva, cilindro, banda, sensor, engrane,
          alerta, flecha, palomita, cruz.
          O "figuras" en píxeles en vez de "simbolo": [{"figura": "poligono", "puntos": [[x, y], ...], "fondo"},
          {"figura": "poligono_regular"|"estrella", "lados", "x", "y", "radio", "giro"}, {"figura": "polilinea"},
          {"figura": "rectangulo"|"elipse"|"arco"|"sector", "x", "y", "ancho", "alto", "radio", "desde", "hasta"},
          {"figura": "texto", "x", "y", "texto", "tamano"}]. `fondo` = color de la pantalla; sin él, transparente.
        - avisos: `avisos` [{"texto": "Paro de emergencia accionado", "condicion": "NOT \\"E_Paro\\"", "clase":
          "Errors"}] + `conexion` → reparte un bit por aviso y devuelve el SCL del DB y de la función que los
          escribe (impórtalo con tia_programar importar_scl) y las variables HMI (créalas con tia_hmi crear_tags).
          Con `plantilla` (un Excel exportado del editor 'Avisos HMI' de TIA, con al menos la fila de títulos) y
          `carpeta`, escribe además el Excel que el usuario importa en ese editor: Openness no tiene API de
          avisos. `columnas` = {campo: título} si alguna columna no se reconoce sola.
        - captura_simulador: PNG de la ventana del simulador del panel en `carpeta`. Lo arranca el usuario en TIA.
        Las contraseñas de usuarios del panel nunca pasan por aquí: las pone el usuario en TIA.
        """
        def ejecutar():
            if action == "avisos":
                return _avisos(ctx, avisos, conexion, plantilla, carpeta, columnas)
            if action == "dibujar":
                return _dibujar(ctx, requerido(nombre, "nombre", action),
                                requerido(especificacion, "especificacion", action), carpeta, panel, sobrescribir)
            s = ctx.sesion
            if action == "idiomas":
                return "\n".join(hmi_proyecto.idiomas(s))
            if action == "imagenes":
                if nombre:
                    return hmi_proyecto.xml_de_imagen(s, nombre)
                return formato.lineas("Imágenes del proyecto", hmi_proyecto.imagenes(s))
            if action == "captura_simulador":
                destino = Path(carpeta).expanduser() if carpeta else ctx.config.dir_trabajo / "capturas"
                return hmi_proyecto.captura_simulador(s, destino)
            if action == "exportar_textos":
                ctx.exigir_escritura(cambia_proyecto=False)
                return hmi_proyecto.exportar_textos(
                    s, Path(requerido(archivo, "archivo", action)).expanduser(), requerido(idioma, "idioma", action),
                    requerido(idioma_destino, "idioma_destino", action))
            ctx.exigir_escritura()
            if action == "desde_libreria":
                return hmi_proyecto.desde_libreria(s, requerido(libreria, "libreria", action),
                                                   requerido(elemento, "elemento", action), panel)
            if action == "activar_idioma":
                return hmi_proyecto.activar_idioma(s, requerido(idioma, "idioma", action))
            if action == "importar_textos":
                return hmi_proyecto.importar_textos(s, Path(requerido(archivo, "archivo", action)).expanduser(),
                                                    actualizar_origen)
            if action == "importar_imagen":
                return hmi_proyecto.importar_imagen(s, Path(requerido(archivo, "archivo", action)).expanduser(),
                                                    nombre)
            raise accion_desconocida(action, _ACCIONES_PROYECTO)
        return await ctx.ejecutar(ejecutar, "tia_hmi_proyecto", action)


# --------------------------------------------------------------------------- sin TIA
def _sin_tia(ctx: Contexto, action: str, nombre: str | None, filtro: str | None, especificacion: dict | None,
             pantallas: list[dict] | None) -> str:
    try:
        if action == "ayuda":
            return AYUDA_HMI
        if action == "funciones":
            return _funciones(ctx, nombre, filtro)
        if action == "objetos":
            return _objetos(nombre)
        if action == "juego_base":
            opciones = especificacion or {}
            juego = componentes.juego_base(
                requerido(pantallas, "pantallas", action), int(opciones.get("ancho", 480)),
                int(opciones.get("alto", 272)), opciones.get("variable_falla"), opciones.get("paleta"))
            return ("Una especificación por pantalla. Añade el contenido en `objetos` dentro de `zona` "
                    "[x, y, ancho, alto], revisa con action='revisar' (pantallas=[...]) y créalas con "
                    "crear_pantalla.\n" + "\n".join(_json_pantalla(p) for p in juego))
        opciones = dict(requerido(especificacion, "especificacion", action))
        equipo, nombre_bloque = opciones.pop("equipo", ""), opciones.pop("nombre", "")
        panel = tuple(opciones.pop("panel", (480, 272)))
        objetos = componentes.bloque(equipo, nombre_bloque, opciones.pop("x", 0), opciones.pop("y", 0),
                                     opciones.pop("variables", {}), panel=panel, **opciones)
        return (f"Bloque '{equipo}' de {objetos[0]['ancho']}x{componentes.alto_de(objetos)} px. Añade estos objetos "
                f"a `objetos` de la pantalla:\n" + ",\n".join(json.dumps(o, ensure_ascii=False) for o in objetos))
    except componentes.ComponenteInvalido as e:
        raise EntradaInvalida(str(e)) from e
    except TypeError as e:
        raise EntradaInvalida(f"Parámetro no válido para {action}: {e}. Mira el formato en la descripción de la "
                              f"herramienta.") from e


def _catalogo(ctx: Contexto) -> dict[str, tuple[str, ...]] | None:
    """Funciones de sistema de Basic según la ayuda de WinCC instalada; None si no está."""
    return funciones_hmi.firmas(ctx.config.dir_tia) or None


def _funciones(ctx: Contexto, nombre: str | None, filtro: str | None) -> str:
    todas = funciones_hmi.funciones(ctx.config.dir_tia)
    if nombre:
        ficha = todas.get(nombre)
        if ficha is None:
            if nombre in funciones.VISTAS:
                firma = ", ".join(parametro for parametro, _ in funciones.VISTAS[nombre])
                return f"{nombre}({firma})  [probada en exportaciones reales]"
            parecidas = difflib.get_close_matches(nombre, [*todas, *funciones.VISTAS], n=5, cutoff=0.4)
            raise EntradaInvalida(f"No hay una función de sistema '{nombre}' para paneles Basic."
                                  + (f" Parecidas: {', '.join(parecidas)}." if parecidas else ""))
        lineas = [f"{ficha.firma()}  [{_estado_funcion(nombre)}]", ficha.descripcion]
        lineas += [f"  {parametro}: {explicacion}" for parametro, explicacion in ficha.parametros]
        lineas.append("En un evento: [\"" + ficha.nombre + "\"" + "".join(f", <{p}>" for p in ficha.nombres) + "]. "
                      "Un texto es el nombre de una variable o pantalla; un número, un valor; en 'Screen object', "
                      "el nombre de un objeto de la misma pantalla.")
        return "\n".join(lineas)
    nombres = funciones.conocidas(_catalogo(ctx))
    if filtro:
        nombres = [n for n in nombres if filtro.lower() in n.lower()
                   or (n in todas and filtro.lower() in todas[n].descripcion.lower())]
    origen = "" if todas else (" (no se encontró la ayuda de WinCC en esta instalación: solo las vistas en "
                               "exportaciones reales)")
    return formato.lineas(f"Funciones de sistema de paneles Basic{origen}; * = comprobada en TIA V17, "
                          f"- = no existe en un panel Basic, ! = no compila en un botón o el panel no la tiene, "
                          f"~ = solo se configura en TIA",
                          [f"{_marca_funcion(n)} {todas[n].firma() if n in todas else n}" for n in nombres])


def _marca_funcion(nombre: str) -> str:
    if nombre in funciones.NO_EN_BASIC:
        return "-"
    if funciones.solo_en_tia(nombre):
        return "~"
    if nombre in funciones.NO_EN_BOTON or nombre in funciones.NO_EN_KTP:
        return "!"
    return "*" if nombre in funciones.VISTAS or nombre in funciones.COMPROBADAS else " "


def _estado_funcion(nombre: str) -> str:
    if nombre in funciones.NO_EN_BASIC:
        return "NO existe en un panel Basic: TIA V17 rechaza la pantalla que la usa"
    if motivo := funciones.solo_en_tia(nombre):
        return f"solo se configura en TIA: {motivo}"
    if nombre in funciones.NO_EN_BOTON:
        return f"se importa, pero TIA V17 no la compila en un botón: {funciones.donde_vale(nombre)}"
    if nombre in funciones.NO_EN_KTP:
        return "se importa, pero un KTP700 Basic no la tiene: compila con la advertencia \"Invalid function\""
    if nombre in funciones.VISTAS:
        return "probada en exportaciones reales"
    return "comprobada: TIA V17 la importa" if nombre in funciones.COMPROBADAS else "aún sin comprobar en TIA"


def _objetos(nombre: str | None) -> str:
    disponibles = generador.tipos_disponibles()
    if not nombre:
        return ("Tipos de objeto que se pueden generar: " + ", ".join(disponibles) + ".\nCon `nombre`, los "
                "atributos de ese tipo. Los visores de avisos, de curvas, de recetas y de diagnóstico y el "
                "navegador no entran por XML en un panel Basic (Openness V17 no deja colocarlos): llegan en una "
                "pantalla copiada de la librería, tia_hmi_proyecto(desde_libreria).")
    clase = generador.TIPOS.get(nombre, nombre)
    try:
        prototipo = extraccion.cargar(clase)
    except extraccion.FaltaPrototipo:
        raise EntradaInvalida(f"No se conoce el objeto '{nombre}'. Disponibles: {', '.join(disponibles)}. Para "
                              f"aprender uno nuevo: action='aprender_objetos'.") from None
    atributos = prototipo.find("AttributeList")
    lineas = [f"{a.tag} = {a.text or ''}" for a in atributos if isinstance(a.tag, str)]
    eventos = ", ".join(generador.EVENTOS_VISTOS.get(clase, ())) or "ninguno visto todavía"
    return formato.lineas(f"Objeto {nombre} ({clase} en TIA): atributos que admite `atributos` y su valor por "
                          f"defecto. Eventos vistos en exportaciones reales: {eventos}", lineas)


def _pantallas_sin_tia(ctx: Contexto, especificacion: dict | None, pantallas: list[dict] | None,
                       carpeta: str | None):
    """(pantallas leídas, datos del panel) de las especificaciones o de un panel exportado; None si no se dieron."""
    if especificacion is None and not pantallas:
        if not carpeta:
            return None
        origen = Path(carpeta).expanduser()
        if not (origen / "pantallas").is_dir():
            raise EntradaInvalida(f"'{origen}' no es un panel exportado: tiene que contener la carpeta 'pantallas' "
                                  f"(la deja tia_hmi exportar; en un proyecto aprendido está en HMI/<panel>).")
        return revision.de_carpeta(origen)
    leidas = []
    for spec in [*(pantallas or []), *([especificacion] if especificacion is not None else [])]:
        leidas.append(leer_pantalla(_generar(ctx, generador.generar_pantalla, spec).xml.encode("utf-8")))
    return leidas, revision.Panel()


def _informe(action: str, pantallas: list, panel: revision.Panel, inicial: str | None) -> str:
    if action == "mapa":
        return revision.mapa_como_texto(pantallas, inicial)
    if action == "estilo":
        return revision.estilo_como_texto(pantallas)
    datos = revision.Panel(panel.variables, panel.listas_textos, panel.imagenes, inicial, panel.paleta,
                           panel.listas_graficos)
    return revision.como_texto(revision.revisar(pantallas, datos))


def _aprender_de_carpeta(ctx: Contexto, carpeta: Path) -> str:
    hallados: dict = {}
    for archivo in sorted(carpeta.rglob("*.xml")):
        try:
            encontrados = extraccion.de_pantalla(archivo.read_bytes())
        except Exception:       # tablas de variables, listas... no son pantallas
            continue
        for tipo, prototipo in encontrados.items():
            hallados.setdefault(tipo, prototipo)
    return _aprendidos(extraccion.guardar(hallados, ctx.config.dir_conocimiento / CARPETA_PROTOTIPOS))


def _aprendidos(nuevos: list[str]) -> str:
    if not nuevos:
        return "No había ningún tipo de objeto nuevo: todos los de esas pantallas ya se sabían generar."
    return (f"Aprendidos {len(nuevos)} tipos de objeto: {', '.join(nuevos)}. Ya se pueden pedir con "
            f"\"tipo\": \"<ese nombre>\"; sus atributos, con action='objetos'. Quedan guardados en esta PC.")


# --------------------------------------------------------------------------- con TIA
def _paneles(sesion) -> str:
    bloques = []
    for dispositivo, h in hmi.paneles(sesion):
        c = hmi.contenido(h)
        bloques.append(formato.secciones(
            f"Panel {dispositivo.Name} (software {c.panel})",
            formato.lineas("Pantallas", c.pantallas), formato.lineas("Plantillas", c.plantillas),
            formato.lineas("Tablas de tags", c.tablas_tags), formato.lineas("Listas de textos", c.listas_textos),
            formato.lineas("Listas de gráficos", c.listas_graficos), formato.lineas("Ciclos", c.ciclos),
            formato.lineas("Conexiones", c.conexiones)))
    return formato.secciones(*bloques) or "No hay paneles HMI en el proyecto."


def _exigir_conexion_confirmada(tags: list[dict], confirmada: bool) -> None:
    if any(t.get("conexion") for t in tags) and not confirmada:
        raise EntradaInvalida(
            "Hay tags enlazados a una conexión HMI. Si la conexión no existe, TIA se CIERRA al importarlos "
            "(comprobado en V17). Comprueba que está en tia_hmi(paneles) o pregunta al usuario si ya la creó "
            "(Dispositivos y redes → Conexión HMI) y repite con conexion_confirmada=true; si no, crea los tags sin "
            "`conexion` (internos) para previsualizar.")


def _generar(ctx: Contexto, funcion, *argumentos, culturas: tuple[str, ...] | None = None):
    """Llama a un generador de pantallas (con el catálogo de funciones de la ayuda) o de variables y listas."""
    try:
        if funcion in (generador.generar_pantalla, generador.generar_plantilla):
            return funcion(*argumentos, culturas or generador.CULTURAS_POR_DEFECTO, _catalogo(ctx))
        return funcion(*argumentos, culturas or generador.CULTURAS_POR_DEFECTO)
    except generador.EspecificacionHmiInvalida as e:
        raise EntradaInvalida(str(e)) from e
    except (KeyError, TypeError, AttributeError) as e:
        raise EntradaInvalida(f"La especificación no tiene la forma esperada ({type(e).__name__}: {e}). Mira "
                              f"action='ayuda'.") from e


def _xml_a_importar(ctx: Contexto, action: str, p: dict, culturas: tuple[str, ...]) -> tuple[str, str, str]:
    """(tipo de importación, SimaticML, nota de lo no visto en una exportación real) según la acción."""
    if action in ("crear_pantalla", "crear_plantilla"):
        funcion = generador.generar_pantalla if action == "crear_pantalla" else generador.generar_plantilla
        generado = _generar(ctx, funcion, requerido(p["especificacion"], "especificacion", action),
                            culturas=culturas)
        return action.removeprefix("crear_"), generado.xml, generado.nota()
    if action == "crear_tags":
        generado = _generar(ctx, generador.generar_tags, requerido(p["nombre"], "nombre", action),
                            requerido(p["tags"], "tags", action), culturas=culturas)
        return "tags", generado.xml, generado.nota()
    if action in ("crear_lista_textos", "crear_lista_graficos"):
        de_textos = action == "crear_lista_textos"
        funcion = generador.generar_lista_textos if de_textos else generador.generar_lista_graficos
        generado = _generar(ctx, funcion, requerido(p["nombre"], "nombre", action),
                            requerido(p["entradas"], "entradas", action), culturas=culturas)
        return ("lista_textos" if de_textos else "lista_graficos"), generado.xml, generado.nota()
    if action == "importar_xml":
        return requerido(p["tipo"], "tipo", action), requerido(p["xml"], "xml", action), ""
    raise accion_desconocida(action, _ACCIONES)


def _especificacion_como_texto(leida: lector_spec.Leida) -> str:
    cabecera = (f"Especificación de la {'plantilla' if leida.es_plantilla else 'pantalla'} (idiomas: "
                f"{', '.join(leida.culturas)}). Cámbiala y vuelve a crearla con "
                f"{'crear_plantilla' if leida.es_plantilla else 'crear_pantalla'}.")
    partes = [cabecera, _json_pantalla(leida.especificacion)]
    if leida.sin_convertir:
        partes.append("NO se pudo pasar a la especificación (se perdería al regenerar la pantalla; si importa, "
                      "edita el XML con action='xml' e 'importar_xml'):\n"
                      + "\n".join(f"  - {s}" for s in leida.sin_convertir))
    return "\n".join(partes)


def _json_pantalla(spec: dict) -> str:
    """JSON con un objeto por línea: se lee y se edita mejor que en una sola línea."""
    cabeza = {k: v for k, v in spec.items() if k != "objetos"}
    objetos = ",\n  ".join(json.dumps(o, ensure_ascii=False) for o in spec.get("objetos", []))
    return json.dumps(cabeza, ensure_ascii=False)[:-1] + f', "objetos": [\n  {objetos}\n]}}'


def _tags_como_texto(tags: list[dict], omitidos: list[str]) -> str:
    if not tags:
        return f"Ese bloque de datos no da ninguna variable HMI.{_omitidos(omitidos)}"
    return (f"{len(tags)} variables HMI. Revísalas y créalas con action='crear_tags' (o repite con `nombre` = tabla):"
            f"\n[" + ",\n ".join(json.dumps(t, ensure_ascii=False) for t in tags) + f"]{_omitidos(omitidos)}")


def _omitidos(omitidos: list[str]) -> str:
    return ("\nNo se incluyeron:\n" + "\n".join(f"  - {o}" for o in omitidos)) if omitidos else ""


def _dibujar(ctx: Contexto, nombre: str, spec: dict[str, Any], carpeta: str | None, panel: str | None,
             sobrescribir: bool) -> str:
    destino = Path(carpeta).expanduser() if carpeta else ctx.config.dir_trabajo / "dibujos"
    ctx.exigir_escritura(cambia_proyecto=not carpeta)
    try:
        hechos = [(valor, imagen, dibujos.png(dibujo, destino / f"{imagen}.png"))
                  for valor, imagen, dibujo in dibujos.versiones(nombre, spec)]
    except dibujos.DibujoInvalido as e:
        raise EntradaInvalida(str(e)) from e
    archivos = "\n".join(f"  {archivo}" for _, _, archivo in hechos)
    if carpeta:
        return (f"Dibujado (todavía no está en TIA):\n{archivos}\nMíralo y repite sin `carpeta` para importarlo.")
    s = ctx.sesion
    con_estados = hechos[0][0] is not None
    h = hmi.panel(s, panel) if con_estados else None
    for _, imagen, archivo in hechos:
        hmi_proyecto.importar_imagen(s, archivo, imagen)
    if h is None:
        return (f"Dibujo '{nombre}' importado a los gráficos del proyecto:\n{archivos}\nÚsalo con "
                f'{{"tipo": "visor_grafico", "imagen": "{nombre}"}}.')
    lista = _generar(ctx, generador.generar_lista_graficos, nombre, [[valor, imagen] for valor, imagen, _ in hechos],
                     culturas=hmi.culturas_proyecto(s))
    hmi.importar(s, h, "lista_graficos", lista.xml, sobrescribir)
    return (f"Dibujo '{nombre}' con {len(hechos)} estados: imágenes importadas y lista de gráficos '{nombre}' creada "
            f'en {h.Name}.\n{archivos}\nÚsalo con '
            f'{{"tipo": "campo_grafico", "lista": "{nombre}", "tag": "<variable>"}}.')


def _avisos(ctx: Contexto, avisos: list[dict] | None, conexion: str | None, plantilla: str | None,
            carpeta: str | None, columnas: dict[str, str] | None) -> str:
    try:
        plan = avisos_hmi.planear(requerido(avisos, "avisos", "avisos"), requerido(conexion, "conexion", "avisos"))
        partes = [plan.como_texto(), "SCL para el PLC (tia_programar importar_scl; llama a la función desde el OB "
                  "cíclico, después de los bloques de los equipos):\n" + plan.scl,
                  "Variables HMI (tia_hmi crear_tags, con conexion_confirmada=true):\n["
                  + ",\n ".join(json.dumps(t, ensure_ascii=False) for t in plan.tags) + "]"]
        if plantilla:
            ctx.exigir_escritura(cambia_proyecto=False)
            destino = Path(requerido(carpeta, "carpeta", "avisos")).expanduser() / "Avisos_HMI.xlsx"
            donde = avisos_hmi.escribir_excel(plan, Path(plantilla).expanduser(), destino, columnas)
            partes.append(f"Excel de avisos: {destino}\n  " + "\n  ".join(donde) + "\nLo importa el usuario en TIA: "
                          "panel › 'Avisos HMI' › pestaña 'Avisos de bit' › botón 'Importar'. Las clases tienen que "
                          "existir con ese nombre en 'Clases de avisos'.")
        else:
            partes.append("Falta el Excel para el editor de avisos: pídele al usuario que exporte una vez los avisos "
                          "de bit desde TIA (panel › 'Avisos HMI' › 'Exportar'; basta un aviso de ejemplo) y repite "
                          "con `plantilla` = ese archivo y `carpeta` = dónde dejar el nuevo.")
        return "\n\n".join(partes)
    except avisos_hmi.AvisosInvalidos as e:
        raise EntradaInvalida(str(e)) from e

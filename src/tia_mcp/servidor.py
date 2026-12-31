"""Construcción del servidor MCP: configuración, sesión con TIA y registro de herramientas."""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

from . import __version__
from .configuracion import Configuracion
from .herramientas import registrar_todas
from .herramientas.contexto import Contexto
from .openness.hilo_tia import EjecutorTia
from .openness.indice import IndicePrograma
from .openness.programacion import Programador
from .openness.sesion import SesionTia
from .seguridad import GuardiaRutas

INSTRUCCIONES = """Servidor para programar Siemens TIA Portal V17 (S7-1200) mediante Openness.
Flujo: tia_sesion(conectar) → tia_proyecto(abrir/crear, solo COPIAS) → leer/programar → tia_compilar.
- Antes de programar en un proyecto nuevo, revisa tia_conocimiento(listar/perfil) para seguir el estilo del equipo.
- Proyecto nuevo completo: tia_especificacion(ayuda) → un YAML con todo → validar → plan → generar por etapas
  (hardware, variables, programa, hmi); cada etapa compila. Para un cambio suelto, las herramientas de siempre.
- Hardware: tia_hardware(versiones / gsdml / posiciones) dice qué existe y dónde cabe antes de agregarlo con
  tia_red(agregar_dispositivo / insertar_modulo). No inventes identificadores ni posiciones.
- KOP: tia_programar(ayuda_kop) y luego crear_kop. SCL: importar_scl (PID, cálculos, UDT con TYPE).
- OB de arranque, alarma cíclica, etc.: tia_programar(ayuda_ob). En SCL, crear_ob antes de importar_scl.
- Antes de usar una instrucción: tia_instrucciones(ayuda, nombre) da sus pines, tipos y un ejemplo; (listar)
  muestra todas las de S7-1200 con sus versiones. No inventes pines: TIA rechaza la importación.
- Toda escritura compila sola; si hay errores, corrígelos y vuelve a importar.
- Diagnóstico: tia_analisis(diagnostico/referencias/arbol). Red PROFINET: tia_red.
- Antes de dar un programa por bueno: tia_analisis(codigo_limpio) y simplifica lo que señale.
- Errores: el informe trae "Qué hacer" cuando el mensaje de TIA es conocido; aplícalo antes de probar otra cosa.
- Pruebas: tia_tags(crear_observacion) deja al usuario una tabla con las señales que debe mirar.
- Antes de entregar: tia_compilar(hardware). Si pide decidir la protección del CPU, pregúntale al usuario;
  nunca la quites por tu cuenta ni manejes contraseñas.
- No existe descarga al PLC, forzado ni escritura de valores: cargar y poner en línea lo hace el usuario en TIA.
- Cuando el usuario YA está en línea: tia_online(estado / comparar / captura) solo mira su TIA para diagnosticar.
- Valores reales de un CPU sin TIA: tia_online(web_estado → web_explorar → web_leer) lee por su servidor web,
  si el usuario lo activó y creó un usuario web de solo lectura. Solo lee; la contraseña nunca es un parámetro.
  Pídele que deje a la vista lo que hay que leer (tabla de observación, red en Observar, búfer de diagnóstico).
- Antes de escribir una función general, mira si ya está en una librería: tia_libreria(contenido, filtro).
- Antes de reescribir un bloque que el equipo ya tiene: tia_conocimiento(bloques) y (reutilizar) lo traen de un
  proyecto aprendido con lo que necesita.
- Ejes y PID: tia_tecnologia(crear) sin versión; los nombres de los parámetros se copian de `parametros`. Un eje
  por pulsos no compila hasta darle su generador: (generador_pulsos).
- Proyecto que ya existía: el primer cambio lo archiva solo, y un bloque o UDT que ya estaba hay que leerlo antes
  de escribir encima (tia_bloques / tia_udt leer). tia_proyecto(bitacora) dice qué se cambió y dónde está el respaldo.
- Al terminar: tia_proyecto(guardar) antes de tia_sesion(desconectar); cerrar sin guardar descarta los cambios
  (no lo ya guardado: en el TIA que inició el servidor, cada importación HMI guarda antes el proyecto).
- Si TIA se cierra solo (un rechazo de importación HMI lo cierra), el servidor inicia otro y reabre el proyecto
  como quedó en su último guardado: lee el aviso y repite solo lo que se perdió.
- Una respuesta muy larga llega recortada y dice en qué archivo quedó entera: léelo por partes o pide menos.
- Trace: dale al usuario la receta (señales, OB, disparo); cuando exporte la medición a CSV, analízala con
  tia_trace (primero cabecera).
- Equipos reales de la red: tia_dcp(buscar / comparar / parpadear) con el usuario presente. asignar_nombre y
  asignar_ip solo con la máquina detenida, el equipo confirmado y la autorización expresa del usuario; nunca en un CPU.
- HMI: tia_hmi(ayuda) da el formato; para cambiar una pantalla que ya existe, léela con (especificacion). Antes de
  entregar: (revisar) y (compilar). Conexión HMI, pantalla inicial y visor de avisos llegan con el panel de la
  librería base: tia_hmi_proyecto(desde_libreria). Una pantalla con visores no se vuelve a importar (los
  borraría): se cambia en TIA. Las contraseñas del panel las pone el usuario.
Responde al usuario en español."""


def crear_servidor(config: Configuracion | None = None) -> tuple[MCPServer, Contexto]:
    config = config or Configuracion.desde_entorno()
    sesion = SesionTia(config, GuardiaRutas(config.rutas_permitidas))
    ctx = Contexto(config=config, sesion=sesion, ejecutor=EjecutorTia(), indice=IndicePrograma(),
                   programador=Programador(sesion),
                   solo_lectura=os.environ.get("TIA_MCP_SOLO_LECTURA", "") == "1")
    servidor = MCPServer("tia-v17", instructions=INSTRUCCIONES, version=__version__)
    registrar_todas(servidor, ctx)
    return servidor, ctx

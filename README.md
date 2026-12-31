# TIA_MCP_V17

Servidor **MCP** (Model Context Protocol) para que **Claude Code** programe, diagnostique y documente
proyectos de **Siemens TIA Portal V17** (S7-1200 / S7-1500) usando **TIA Openness**. Gratis y de código abierto.

- Programa en **KOP (Ladder)**, **SCL** y **FUP**, crea **UDT**, **PID_Compact**, tags y bloques, y **compila solo**.
- **Lee** escalones KOP como lógica en texto, calcula **referencias cruzadas**, **árbol de llamadas** y
  **diagnostica** problemas típicos (doble bobina, instancias compartidas, direcciones solapadas...).
- **Red PROFINET**: IP, nombres PROFINET, subred, asignar servos / lectores DMC / ET 200 al PLC, direcciones E/S.
- **Organiza tags** en tablas por categoría (LVDTs, finales de carrera, E/S...) con simulación previa.
- **HMI WinCC Basic/Comfort** (KTP400/KTP700): agrega el panel, genera **pantallas** desde JSON (botones con
  SetBit/ResetBit/ActivateScreen, indicadores con color por valor, campos E/S y simbólicos, fecha/hora), tablas
  de **tags HMI** y **listas de textos**; lee pantallas existentes como texto para copiar su diseño y compila.
- **Estilos de programación**: genera **máquinas de estados Moore o Mealy** en KOP, FUP o SCL (con su diagrama
  Mermaid); la programación por **banderas** (S/R) se hace con el KOP normal.
- **Aprende** el estilo del equipo (PLC **y HMI**) a partir de proyectos anteriores (`PERFIL_ESTILO.md`).
- **Diagnóstico**: cada error conocido de TIA sale con su arreglo, revisión de **código limpio** y **tablas de
  observación** para tus pruebas. Cuando tú ya estás en línea, **mira** tu TIA (estado, comparación con el PLC,
  captura de pantalla) sin cambiar nada.
- **Ejes y reguladores**: crea el eje de posicionamiento o el PID y ajusta sus parámetros.
- **Librerías**: abre la LGF u otra librería global en solo lectura y copia al PLC los bloques que hagan falta.
- **Red de seguridad**: archiva el proyecto antes del primer cambio, anota cada cambio en una bitácora y no pisa
  un bloque que ya estaba sin haberlo leído.
- **Trace**: analiza la medición que exportas a CSV (tiempos entre señales, pulsos, respuesta al escalón de un PID).
- **Puesta en marcha PROFINET**: busca los equipos reales de la red, los compara con el proyecto, hace parpadear
  uno y le da su nombre de dispositivo (con confirmación por MAC).
- **Seguro por diseño**: solo trabaja sobre copias; nunca descarga, se conecta a un PLC, fuerza ni escribe valores.

👉 Lista completa de lo que puede y no puede hacer: **[CAPACIDADES.md](CAPACIDADES.md)**

## Requisitos

| | |
|---|---|
| Windows 10/11 | Openness solo existe en Windows |
| TIA Portal **V17** con **Openness** | Viene en el instalador de TIA (componente "TIA Openness") |
| Usuario en el grupo **"Siemens TIA Openness"** | Luego cerrar sesión de Windows |
| Python **3.10 – 3.13** | https://www.python.org (marcar "Add to PATH") |
| [Claude Code](https://claude.com/claude-code) | El cliente que usa el MCP |
| [Npcap](https://npcap.com) (opcional) | Solo para `tia_dcp` (equipos PROFINET reales). Suele estar ya instalado con TIA o Wireshark |

## Instalación (una vez por PC)

```powershell
git clone https://github.com/alfresonico666/TIA_MCP_V17.git
cd TIA_MCP_V17
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

El instalador comprueba TIA y Openness, crea el entorno Python, instala dependencias, verifica la
instalación y registra el servidor en Claude Code como **`tia-v17`** (disponible en todos tus proyectos).
Con `-SoloLectura` lo registra en modo solo lectura (para diagnosticar sin modificar nada).

Comprobar:

```powershell
.venv\Scripts\python -m tia_mcp --verificar      # instalación
.venv\Scripts\python scripts\prueba_en_vivo.py   # prueba completa contra TIA (crea un proyecto en .pruebas\)
```

En Claude Code escribe `/mcp`: debe aparecer `tia-v17` conectado.

> **Primera conexión**: TIA muestra un aviso de seguridad de Openness pidiendo autorizar a `python.exe`.
> Responde **"Sí a todo"**.

## Uso

Habla con Claude en lenguaje natural, por ejemplo:

- *"Conéctate a TIA y abre la copia `C:\Users\yo\Proyectos\_copias\Linea3\Linea3.ap17`"*
- *"Haz un FB en KOP de arranque/paro con retención y un TON de 5 s de confirmación, y llámalo en el OB1"*
- *"Crea un UDT para motores y un FB en SCL que lo use"*
- *"Configura un PID_Compact para la temperatura del horno en el OB30"*
- *"¿Dónde se escribe `Motor_Bomba`? Haz un diagnóstico del programa"*
- *"Agrega el servo V90 a la red con IP 192.168.0.30 y nombre `servo-eje-x` y asígnalo al PLC"*
- *"Organiza los tags por categorías, primero muéstrame la simulación"*
- *"Aprende del proyecto `C:\...\_copias\Prensa2023.zap17` y programa igual"*
- *"Lee la pantalla HOME del KTP400 y hazme una pantalla de diagnóstico con el mismo diseño"*
- *"Haz el arranque/paro del motor como máquina de estados Moore en KOP (Reposo, Marcha, Falla)"*
- *"¿Qué parámetros lleva RDREC y cómo se llama en SCL? Úsalo para leer el registro 47 del variador"*
- *"Hazme una tabla de observación con las señales de la bomba para probarla en PLCSIM"*
- *"Ya estoy en línea: ¿está cargado lo último? Mira mi pantalla y dime por qué no arranca el motor"*
- *"Abre la LGF y dime si ya trae una función para pasar un entero a texto; si está, cópiala al PLC"*
- *"Crea el eje del alimentador y déjalo en milímetros, con 200 mm/s de velocidad máxima"*
- *"Con la lista de E/S de `Lista_ES.xlsx` y esta descripción de la estación, escribe la especificación, enséñame el plan y genera el proyecto por etapas"* (ejemplo: `ejemplos\estacion\especificacion.yaml`)
- *"Te dejé la medición del Trace en `salida\cilindro.csv`: ¿cuánto tarda el sensor desde la orden?"*
- *"Busca los equipos de la red y dime cuál falta por nombrar; ponle `variador-bomba` al que parpadee"*

### Herramientas (20 herramientas, 152 acciones)

| Herramienta | Para qué |
|---|---|
| `tia_sesion` | Conectar / estado / desconectar |
| `tia_proyecto` | Abrir, crear, desarchivar, guardar, cerrar, archivar; bitácora de cambios |
| `tia_hardware` | Equipos y catálogo: versiones de una referencia, GSDML instalados con sus módulos, posiciones válidas, atributos (valor anterior → nuevo), protección del CPU, identificadores de hardware |
| `tia_red` | PROFINET: IP, máscara, router, nombres, subred, sistema IO, poner y quitar módulos, direcciones E/S |
| `tia_bloques` | Leer bloques (KOP como texto, SCL como fuente), XML, exportar para Git |
| `tia_programar` | Crear KOP o FUP (JSON), **máquinas de estados Moore/Mealy**, importar SCL/XML, OB de cualquier clase con su tiempo de ciclo, DB de instancia |
| `tia_instrucciones` | Todas las instrucciones de S7-1200 de tu TIA (versiones, lenguajes) y la ficha de cualquiera: parámetros con tipo y descripción (de la ayuda instalada), llamada en SCL y caja para KOP |
| `tia_udt` | Tipos de datos de usuario |
| `tia_compilar` | Compilar el programa, un bloque o el hardware de un equipo y devolver errores con ubicación |
| `tia_tags` | Tablas, constantes de usuario, ocupación de direcciones, siguiente libre, organizar por categorías, tablas de observación |
| `tia_tecnologia` | Reguladores PID, ejes de posicionamiento (con accionamiento por pulsos) y tablas de órdenes: crear y ajustar parámetros |
| `tia_libreria` | Librerías globales (solo lectura) y del proyecto: contenido, copiar al PLC, guardar copias maestras |
| `tia_analisis` | Referencias cruzadas, árbol de llamadas, diagnóstico, código limpio |
| `tia_conocimiento` | Aprender de proyectos anteriores (PLC + HMI), leer su perfil de estilo y reutilizar sus bloques como plantillas propias |
| `tia_hmi` | Paneles HMI: pantallas, plantillas, variables y listas desde JSON, leer a JSON, revisión de diseño, mapa, estilo, vista previa PNG, compilar, exportar |
| `tia_hmi_proyecto` | HMI a nivel de proyecto: librería base, idiomas, textos, imágenes, avisos por Excel, captura del simulador |
| `tia_online` | Solo lectura. Con el usuario ya en línea: TIA abiertos, estado de conexión, comparación proyecto ↔ PLC, captura de la ventana. Sin TIA: valores reales de un CPU por su servidor web (estado, explorar, leer) |
| `tia_trace` | Medición de Trace exportada a CSV: formato, resumen, flancos, tiempo entre señales, respuesta al escalón |
| `tia_especificacion` | Proyecto completo desde un archivo YAML: leer la lista de E/S de un Excel, validar sin TIA, plan en seco, generar por etapas (hardware, variables, programa, HMI) compilando cada una, e informe |
| `tia_dcp` | Equipos PROFINET reales: tarjetas de red, buscar, comparar con el proyecto, parpadear, dar el nombre de dispositivo y la dirección IP (nunca a un CPU) |

## Configuración (variables de entorno opcionales)

| Variable | Por defecto | Uso |
|---|---|---|
| `TIA_MCP_RUTAS_PERMITIDAS` | `%USERPROFILE%\Proyectos\_copias;%USERPROFILE%\Proyectos\*\tia_proyecto` | Dónde se permite abrir/crear proyectos (`;` separa, admite `*`) |
| `TIA_MCP_DIR_TIA` | `C:\Program Files\Siemens\Automation\Portal V17` | Instalación de TIA |
| `TIA_MCP_DIR_CONOCIMIENTO` | `%USERPROFILE%\Proyectos\_conocimiento_tia` | Salida de "aprender" (código de clientes: fuera del repo) |
| `TIA_MCP_SOLO_LECTURA` | vacío | `1` = no permite escribir |
| `TIA_MCP_RESPALDO_AUTOMATICO` | `1` | `0` = no archivar el proyecto antes del primer cambio |
| `TIA_MCP_PRESUPUESTO_RESPUESTA` | `40000` | Caracteres como máximo por respuesta de una herramienta (`0` = sin tope) |
| `TIA_MCP_WEB_USUARIO` | `Everybody` | Usuario del servidor web del CPU para leer valores en vivo. Tiene que ser de solo lectura |
| `TIA_MCP_WEB_CLAVE` | vacío | Su contraseña. Solo se lee de aquí: nunca es parámetro de una herramienta |

Si el repositorio está dentro de una carpeta central (`<central>\mcp\TIA_MCP_V17`, con `<central>\proyectos` y
`<central>\agentes` al lado), los valores por defecto pasan a ser `<central>\proyectos\_copias`,
`<central>\proyectos\*\tia_proyecto` y `<central>\agentes\plc\ejemplos\_aprendido`.

Para cambiarlas: `claude mcp add --scope user -e TIA_MCP_RUTAS_PERMITIDAS="D:\Copias" tia-v17 -- <repo>\.venv\Scripts\python.exe -m tia_mcp`

## Arquitectura

```
src/tia_mcp/
├─ herramientas/   capa MCP delgada: una herramienta con `action` por área (sin lógica de negocio)
├─ openness/       ÚNICA capa que toca .NET/TIA (hilo STA dedicado, sesión, proyecto, bloques, tags, red...)
├─ simaticml/      Python puro: generador KOP y FUP (JSON → XML), lector XML → lógica en texto, validador XSD
│   ├─ hmi/        pantallas, tags HMI y listas (prototipos neutros copiados de exports V17)
│   └─ estilos/    máquinas de estados Moore/Mealy → KOP, FUP o SCL + diagrama Mermaid
├─ analisis/       Python puro: referencias, árbol de llamadas, diagnóstico, código limpio, errores conocidos,
│                  direcciones, estilo, organizar tags, mediciones de Trace
├─ campo/          red real de la máquina, sin TIA: PROFINET DCP (buscar, parpadear, nombre de dispositivo, IP)
├─ vivo/           Python puro: valores de un CPU real por su servidor web (API web, HTTPS), solo lectura
├─ scl/            Python puro: verificación previa y usos de operandos en SCL
├─ especificacion/ Python puro: proyecto descrito en YAML (modelo y validación, lista de E/S en Excel, plan)
├─ catalogo/       Python puro: paleta de instrucciones y tablas de parámetros leídas de la instalación de TIA,
│                  llamada SCL y caja KOP de cada instrucción de librería, resultado del banco SCL,
│                  lector de los GSDML instalados
├─ seguridad.py    guardia de rutas (solo copias)
└─ servidor.py     arma el servidor y registra las herramientas
```

Decisiones tomadas a partir de otros MCP de TIA (TiaCommander, heilingbrunner/tiaportal-mcp, eponce00/tiaopen-mcp, Macsion):
herramientas agrupadas por `action` (menos contexto para el LLM), respuestas compactas con tope y aviso de truncado,
errores como `isError` con mensaje accionable, **un solo hilo STA** para Openness (TIA rechaza llamadas cruzadas),
respaldo y restauración al sobrescribir, logging solo a stderr (stdout es el canal MCP) y pruebas offline contra
los XSD oficiales. Formatos de KOP verificados con exports reales de V17.

## Desarrollo

```powershell
.venv\Scripts\python -m pytest                          # pruebas sin TIA (generador, lector, análisis, seguridad, capas)
.venv\Scripts\python -m ruff check src tests scripts   # estilo
.venv\Scripts\python -m mypy                            # tipos estrictos en las capas de Python puro
.venv\Scripts\python scripts\prueba_en_vivo.py    # contra TIA real
```

- Nueva regla de diagnóstico: una función en `analisis/diagnostico.py` agregada a `REGLAS`.
- Nueva instrucción KOP: agrégala a `simaticml/kop/instrucciones.py` y pásala por `scripts/banco_instrucciones.py`
  (la importa y compila en TIA; con `--variantes` se prueban formatos candidatos y TIA dice qué pin o plantilla falla).
- Cambio en el generador FUP: `scripts\banco_fup.py` importa y compila sus 32 patrones en TIA.
- Cambio en hardware, red u OB: `scripts\banco_hardware.py` arma en TIA un proyecto con CPU, módulo, panel y un
  equipo GSDML instalado, llamando a las herramientas y comprobando cada respuesta.
- Atributo de hardware nuevo: se agrega a `COMPROBADOS` en `openness/atributos.py` solo después de cambiarlo y
  leerlo de vuelta en TIA real.
- Cambio en el lector de la ayuda o en las llamadas SCL: `scripts\banco_scl_instrucciones.py` compila en TIA la
  llamada de cada instrucción de librería (`--fallidas` repite solo las que fallaron) y actualiza
  `catalogo/verificacion_scl_v17.json`.
- Ejemplos de código en Markdown (SCL o JSON de `crear_kop`): `scripts\banco_plantillas.py <archivos .md>` los
  importa y compila en TIA e informa errores y advertencias por archivo.
- Nuevo objeto HMI: exporta una pantalla que lo tenga (`tia_hmi exportar`), ejecuta
  `scripts\extraer_prototipos_hmi.py <carpeta>` y agrégalo a `TIPOS` en `simaticml/hmi/generador.py`.
- Cada función nueva o limitación descubierta se documenta en [CAPACIDADES.md](CAPACIDADES.md).

## Licencia

MIT. No afiliado a Siemens. "SIMATIC", "TIA Portal" y "STEP 7" son marcas de Siemens AG.

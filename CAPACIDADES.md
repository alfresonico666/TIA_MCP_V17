# Capacidades de TIA_MCP_V17

Lista viva de **lo que el MCP puede hacer, lo que no, y por qué**. Mantenla al día en cada versión.
Leyenda: ✅ disponible y probado en TIA real · ⏳ implementado, falta su prueba en TIA real (ver la lista del final) ·
🧪 disponible pero sin verificar en todos los casos · ❌ fuera de alcance · 🗺️ planeado.

> Todo trabaja sobre **copias** de proyectos y **offline**. El MCP **nunca** descarga a un PLC, ni se conecta a
> uno, ni escribe o fuerza valores, ni cambia RUN/STOP: eso lo hace siempre una persona desde TIA Portal.
> Cuando el usuario ya está en línea con su TIA, el MCP puede **mirar** (estado, comparación, captura): sección 11.
> Lo único que se escribe en un equipo real es su **nombre de dispositivo PROFINET**, con la MAC confirmada y nunca
> en un CPU: sección 13.

## 1. Sesión y proyecto — `tia_sesion`, `tia_proyecto`

| Función | Estado | Notas |
|---|---|---|
| Conectarse a un TIA abierto o iniciarlo (con o sin interfaz) | ✅ | La 1.ª vez TIA pide autorizar a Python: "Sí a todo" |
| Abrir proyecto `.ap17` (normal o **solo lectura**) | ✅ | Solo en rutas permitidas (copias). En solo lectura TIA V17 **no permite exportar** (leer bloques/pantallas): para leer, abrir la copia en modo normal |
| Conectar a una **instancia propia** de TIA (`nueva_instancia`) | ✅ | No interfiere con el TIA que el usuario tenga abierto |
| Crear proyecto nuevo | ✅ | Nombres sin acentos ni espacios |
| Desarchivar `.zap17` → copia en ruta permitida | ✅ | El `.zap17` original no se toca |
| Guardar, cerrar, archivar `.zap17` (entregas / GitHub Release) | ✅ | |
| **Respaldo automático**: antes del primer cambio en un proyecto que ya existía, el servidor lo archiva en `_mcp\<Proyecto>\respaldos`, junto a la carpeta del proyecto | ⏳ | Una vez desde que se abre el proyecto. Un proyecto creado o desarchivado en la sesión no lo necesita. Si no se puede archivar, no se cambia nada. Se conservan los 10 respaldos automáticos más recientes. Se desactiva con `TIA_MCP_RESPALDO_AUTOMATICO=0` |
| **Bitácora** por proyecto (`bitacora`): fecha, herramienta, acción y resultado de cada cambio hecho con el servidor, también los que fallaron | ⏳ | Archivo `_mcp\<Proyecto>\bitacora.txt`. `tia_sesion estado` dice dónde está y cuál es el respaldo de la sesión. Las lecturas no se anotan |
| No **desconectar** (cerrando el TIA que inició el servidor) con cambios sin guardar | ⏳ | Pide guardar, o cerrar el proyecto para descartarlos |
| No cambiar ni cerrar un proyecto abierto en **el TIA del usuario** que tenga cambios suyos sin guardar | ⏳ | Solo cuando el servidor se conectó a un TIA que no inició él |
| Bloqueo si TIA tiene abierto un proyecto que no es copia | ✅ | Regla de seguridad |
| Proyectos V13–V16 (actualizar a V17) | ❌ | El equipo solo usa V17 |

## 2. Hardware y red PROFINET — `tia_hardware`, `tia_red`

| Función | Estado | Notas |
|---|---|---|
| Listar dispositivos y módulos (referencia, versión, dónde va, posición, IP), también los de equipos GSDML | ✅ | |
| Agregar CPU por referencia (ej. `6ES7 214-1BG40-0XB0/V4.5`) | ✅ | |
| **Versiones de una referencia** en el catálogo de TIA (`versiones`) | ✅ | Con la referencia completa y sin versión. Openness V17 no busca por fragmentos |
| **GSDML instalados** (`gsdml`): la lista y, de uno, sus cabeceras, módulos y submódulos con el identificador listo, las ranuras donde va cada uno y lo que ya viene puesto | ✅ | Lee los archivos que TIA dejó instalados; no necesita TIA abierto. Instalar un GSDML nuevo es manual: Openness V17 no tiene API |
| **Posiciones libres** de un equipo y dónde acepta TIA un módulo (`posiciones`) | ✅ | Se le pregunta a TIA. S7-1214C: 2..9 módulos de señales, 101..103 de comunicación, Signal Board en la CPU |
| Ver interfaces: IP, máscara, nombre PROFINET, subred, sistema IO, rol | ✅ | |
| Cambiar IP / máscara / **nombre PROFINET** / **router** | ✅ | Configuración del proyecto, no del equipo real. En un dispositivo IO la máscara y el router los fija su PLC |
| Crear/conectar subred (PN/IE_1) | ✅ | |
| **Asignar un equipo al sistema IO del PLC** (servo, lector DMC, ET 200, variador) | ✅ | Lo conecta a la subred del PLC si hace falta |
| Agregar equipo por referencia de catálogo (panel, ET 200) | ✅ | SINAMICS V90/S210 requieren su HSP instalado en TIA |
| Agregar equipo por **GSDML** (`GSD:<ARCHIVO.XML>/DAP/<id>`) | ✅ | El GSDML debe estar instalado en TIA |
| Insertar módulos: de señales, Signal Board, módulo o **telegrama** de un equipo GSDML | ✅ | Si la posición no sirve, la respuesta dice dónde sí lo acepta TIA |
| Quitar un módulo (`quitar_modulo`), p. ej. el telegrama que viene de fábrica | ✅ | No quita lo integrado en el equipo |
| Borrar un equipo (`borrar_dispositivo`) | ✅ | Nunca un PLC ni un panel |
| Ver y **cambiar direcciones E/S** (%I/%Q) de cada módulo | ✅ | |
| **Ver atributos** de un equipo o módulo, de su nodo de red y de su conexión con el PLC (`atributos`) | ✅ | Marca cuáles se pueden cambiar aquí |
| **Cambiar atributos** con valor anterior → nuevo (`cambiar_atributo`): nombre y comentario; router y nombre PROFINET; número de dispositivo, tiempo de actualización (automático o fijo) y factor de vigilancia | ✅ | Lista cerrada de atributos comprobados; lo demás se cambia en TIA. Si el equipo no admite el valor, se devuelve la respuesta de TIA |
| Renombrar un equipo renombra también su cabecera (de ahí sale su nombre PROFINET automático) | ⏳ | |
| **Protección del CPU** (`proteccion`): ver el estado y dejar el CPU sin contraseñas | ✅ | Un CPU con firmware 4.5 creado por Openness no compila el hardware hasta decidir su protección. Las contraseñas **no pasan por el servidor**: las pone el usuario en TIA |
| **Identificadores de hardware** (`identificadores`): constantes de sistema de cada módulo, interfaz y equipo | ✅ | Es el valor de `ID` / `LADDR` en RDREC, WRREC, contadores rápidos, DPRD_DAT |
| **Compilar el hardware** de un equipo (`tia_compilar`, `hardware`) con qué hacer ante los mensajes conocidos | ⏳ | La compilación se probó en vivo (CPU + módulos + equipo GSDML: 0 errores); falta el recorrido por la herramienta |
| Marcas de sistema y de ciclo, arranque, tiempo de ciclo máximo, filtros de entrada, activar contadores rápidos y generadores de pulsos | ❌ | Openness V17 no expone esas propiedades del CPU: se ajustan en TIA (Propiedades del CPU) |
| Asignar nombre PROFINET al equipo real / buscar equipos en la red | ⏳ | No es de Openness: se hace por DCP con `tia_dcp` (sección 13) |
| Parámetros internos de drives (Startdrive, V-ASSISTANT) | ❌ | No los expone Openness V17 |

**Verificación en TIA real.** Los servicios de esta sección se ejecutaron contra TIA Portal V17 (CPU 1214C,
firmware 4.5, un panel KTP700 Basic y un equipo GSDML instalado) con el resultado que indica cada fila.
`scripts/banco_hardware.py` repite todo el recorrido a través de las herramientas y comprueba cada respuesta;
está escrito y **pendiente de ejecutar** (ver la lista del final).

## 3. Programa — `tia_bloques`, `tia_programar`, `tia_compilar`

| Función | Estado | Notas |
|---|---|---|
| Listar bloques (tipo, número, lenguaje, consistencia, carpeta) | ✅ | |
| └ De cada OB, su clase y cada cuántos milisegundos se ejecuta | ⏳ | |
| **Leer KOP/FUP como lógica en texto** (`"Motor" := ("Marcha" OR "Motor") AND ...`) | ✅ | Incluye saltos, etiquetas, RET, rangos y bobinas de temporizador; en FUP, cajas AND / OR / XOR y pines negados |
| Leer SCL/STL/DB como fuente | ✅ | |
| XML SimaticML crudo de cualquier bloque | ✅ | |
| **Crear FB/FC/OB en KOP** desde JSON | ✅ | Validado contra XSD V17 antes de importar |
| **OB de cualquier clase del S7-1200** (`tipo_ob`): ciclo, arranque, alarma cíclica, de retardo, de proceso, horaria, error de tiempo, diagnóstico, extracción de módulo, fallo de estación, estado, actualización, perfil | ✅ | Cada clase se importó en TIA V17. La lista y sus números: `tia_programar(ayuda_ob)`. Una clase que no existe en S7-1200 se rechaza antes de importar |
| Número del OB elegido solo (el habitual de su clase o uno libre desde 123) y conservado al volver a importar | ⏳ | |
| **Tiempo de ciclo y desfase** de un OB de alarma cíclica (`tiempo_ciclo_ms`, `desfase_ms`) | ⏳ | El cambio se probó en vivo (50 ms, desfase 10 ms); falta el recorrido por la herramienta |
| **OB en SCL de cualquier clase**: `crear_ob` crea el OB vacío y `importar_scl` le pone el código | ⏳ | Probado en vivo por partes: una fuente SCL sola siempre crea un OB de ciclo; sobre un OB que ya existe conserva clase, número y tiempo de ciclo |
| MC-Servo y MC-Interpolator | ❌ | Los crea TIA al añadir un eje; MC-PreServo y MC-PostServo solo compilan si existe MC-Servo |
| KOP · Elementos: contactos NA/NC, NOT, flancos P/N, bobina normal / negada / set / reset / de flanco P-N, serie, paralelo | ✅ | |
| KOP · **Varias bobinas en serie** y **derivaciones** (`derivar`: varias salidas con el mismo flujo) | ✅ | Como las dibuja TIA |
| KOP · Comparadores (==, <>, >, >=, <, <=) de cualquier tipo | ✅ | |
| KOP · Bits: F_TRIG, N_TRIG, P_TRIG, RESET_BF, RS, R_TRIG, SET_BF, SR | ✅ |  |
| KOP · Temporizadores: TOF, TON, TONR, TP | ✅ |  |
| KOP · Contadores: CTD, CTU, CTUD | ✅ |  |
| KOP · Comparación: IN_RANGE, NOT_OK, OK, OUT_RANGE | ✅ |  |
| KOP · Matemáticas: ABS, ACOS, ADD, ASIN, ATAN, CALCULATE, COS, DEC, DIV, EXP, EXPT, FRAC, INC, LIMIT, LN, MAX, MIN, MOD, MUL, NEG, SIN, SQR, SQRT, SUB, TAN | ✅ |  |
| KOP · Transferencia: FILL_BLK, MOVE, MOVE_BLK, SWAP, UFILL_BLK, UMOVE_BLK | ✅ |  |
| KOP · Conversión: CEIL, CONVERT, FLOOR, NORM_X, ROUND, SCALE_X, TRUNC | ✅ |  |
| KOP · Lógica de palabras: AND, DECO, DEMUX, ENCO, INV, MUX, OR, SEL, XOR | ✅ |  |
| KOP · Desplazamiento y rotación: ROL, ROR, SHL, SHR | ✅ |  |
| KOP · Regulación: PID_COMPACT | 🧪 | Sin banco automático: PID_COMPACT (necesita su objeto tecnológico) |
| KOP · Bobinas de temporizador TP / TON / TOF / TONR, **RT** (reset) y **PT** (cargar tiempo) | ✅ | |
| KOP · Control del programa: **JMP, JMPN, LABEL, RET** (con valor TRUE / FALSE / operando) | ✅ | Etiqueta por red; se comprueba que el destino exista |
| KOP · Operandos: **arreglos** con índice constante o variable, **bit de palabra** (`#W.%X0`), constantes locales y de usuario, hexadecimales, tiempos, DB, direcciones absolutas | ✅ | |
| KOP · `ENO` como lo inserta TIA (sin evaluar en operaciones básicas; `"eno": true` lo activa) y tipo automático | ✅ | |
| KOP · **Cualquier otra instrucción de librería** con `caja_libre` (parte, versión, pines) | ✅ | Probado con RD_SYS_T; los pines salen de `tia_instrucciones` o de la ayuda de TIA |
| KOP · llamadas a FB (con instancia) y FC, con tipos leídos de TIA | ✅ | |
| KOP · JMP_LIST, SWITCH, SERIALIZE, DESERIALIZE, VARIANT_*, MOVE_BLK_VARIANT | ❌ | Por diseño: en SCL son más claras (CASE, acceso directo); la herramienta lo indica |
| **Máquinas de estados Moore / Mealy** → FB en KOP (comparadores + MOVE), FUP o SCL (CASE) + diagrama Mermaid | ✅ | `crear_maquina_estados`; un salto por ciclo; prioridad = orden de las transiciones; set/reset como banderas |
| Programación por **banderas** (S/R, retenciones) | ✅ | Con `crear_kop` (set/reset/contactos) |
| **Importar SCL** (FB, FC, OB, DB, varios bloques a la vez) | ✅ | Con verificación previa que dice la línea de cada fallo: bloque, sección `VAR` / `STRUCT` o estructura de control sin cerrar o mal anidada, `END_…` que sobra, paréntesis y corchetes sin pareja, comentario `(*` sin terminar, acentos en identificadores. No cuentan como código los textos, los comentarios, los nombres de variable ni el texto libre de `REGION`, `END_REGION` y `TITLE` |
| Importar XML SimaticML | ✅ | |
| Crear DB de instancia, borrar bloques, carpetas de bloques | ✅ | |
| **Restauración automática**: si un bloque existente no compila tras cambiarlo, se restaura | ✅ | |
| **No pisar lo ajeno**: un bloque o UDT que ya estaba en el proyecto no se sobrescribe ni se borra sin haberlo leído, ni si cambió en TIA después de leerlo | ⏳ | `sobrescribir=true` lo reemplaza o lo borra sin leer, solo por orden del usuario. Lo creado en la sesión no tiene esa traba. Cubre bloques y UDT; variables, tablas de observación, hardware y pantallas HMI solo tienen el respaldo del proyecto (las pantallas, en v13). Falta comprobar en TIA que la fecha de cambio del bloque no se mueve al compilar otros |
| **Compilar** y devolver la lista completa de mensajes con ubicación (bloque › red), los errores antes que las advertencias | ✅ | Claude los corrige y reintenta. Openness V17 no da el número de línea |
| **Compilar el hardware** (`hardware`) | ⏳ | Ver la sección 2 |
| **Crear FB/FC/OB en FUP** desde el mismo JSON que KOP (`crear_fup`) | ✅ | Generador básico (FUP se usa poco: la prioridad es KOP y SCL). Serie = caja `&`, paralelo = caja `>=1`, negación en el pin, asignaciones, set/reset, flancos, comparadores, temporizadores, contadores, cajas del catálogo y llamadas |
| FUP · Límites | ❌ | `not` al inicio de una red; una misma señal negada y sin negar en la misma red; ramas en paralelo que terminan en asignación (usar `derivar`). La herramienta lo indica con el motivo |
| GRAPH, STL nuevo, bloques de seguridad (F) | ❌ | No existen en S7-1200 (GRAPH, STL) o no los edita Openness V17 de forma fiable |
| Bloques con protección de know-how | ❌ | Se listan pero no se leen |

**Verificación en TIA real.** `scripts/banco_instrucciones.py` genera un bloque por instrucción y por elemento, lo
importa en una instancia propia de TIA Portal V17 (CPU 1214C, firmware 4.5), lo compila y guarda el resultado en
`src/tia_mcp/simaticml/kop/verificacion_v17.json`. Estado actual: **70 de 71 cajas** y **28 de 28 casos de
elementos** importan y compilan con 0 errores. La marca "verificado" de cada ficha sale de ese archivo, y una prueba
automática falla si se agrega una caja sin pasarla por el banco. Los formatos se descubrieron con las respuestas de TIA al
importar (nombre de instrucción inexistente, pin que no existe, plantilla que falta), no por suposición.

**FUP verificado igual.** `scripts/banco_fup.py` genera 32 patrones FUP (retención, serie y paralelo, negaciones,
flancos, set/reset, comparadores, temporizadores, contadores, MOVE, aritmética, llamadas, saltos y retorno), los
importa, los compila y los vuelve a exportar: **32 de 32 importan y compilan con 0 errores**. Lo que TIA V17 exige
en FUP y no en KOP (comprobado con sus respuestas): no hay barra de alimentación ni contactos; el operando entra
directo al pin; la negación de un operando va en el pin que lo consume y la de la salida de una caja, en el pin de
salida de esa caja; un `EN` sin condición lleva conexión abierta y una entrada de flujo sin condición, la constante
`TRUE`. El lenguaje de un bloque no se puede cambiar por la API ni reetiquetando el XML de KOP.

`scripts/banco_plantillas.py` hace lo mismo con bloques de código escritos en archivos Markdown (los ejemplos de las
habilidades de los agentes): importa cada bloque SCL o JSON, compila e informa errores y advertencias por archivo.

## 3.1 Catálogo de instrucciones — `tia_instrucciones`

| Función | Estado | Notas |
|---|---|---|
| **Listar todas las instrucciones de S7-1200** de la instalación (390: básicas 163, extendidas 105, comunicación 61, opcionales 36, tecnología 25) con grupo, lenguajes (KOP/FUP/SCL) y versiones | ✅ | Se lee de la paleta que instala TIA; no se copia nada de Siemens al repositorio. No necesita proyecto abierto |
| **Ficha de una instrucción**: qué hace, pines con su tipo, plantillas, instancia, ejemplo JSON y si está verificada | ✅ | Cajas KOP y elementos básicos (JMP, RET, RT...) |
| **Parámetros de cualquier instrucción** (RDREC, WRREC, TSEND_C, MB_CLIENT, MC_Power, GET_DIAG, PID_Compact, SinaPos…): nombre, declaración, tipo para S7-1200 y descripción | ✅ | Se leen al momento de la ayuda que instala TIA (`Help\en-US`, en inglés); ese texto no se copia al repositorio. 287 de las 390 instrucciones de la paleta tienen tabla. Se descartan los parámetros que la ayuda marca como inexistentes en S7-1200 |
| **Llamada en SCL** lista para completar de cada instrucción de librería (FB con su instancia, o función con su valor devuelto) y **caja para KOP** (`caja_libre`) | ✅ | **169 de 188** llamadas verificadas compilando en TIA V17. La ficha dice el resultado de cada una, los parámetros que la CPU del banco no acepta y, si falló, lo que respondió TIA |
| Llamadas que TIA no acepta como las documenta la ayuda (19) | ❌ | La ficha muestra la respuesta de TIA. TIA no reconoce el nombre como llamada en SCL: `S_CONV`, `T_CONV`, `T_COMBINE`; no reconoce el tipo de la instancia con esta CPU: `TM_MAIL`, `ACK_FCT_WARN`; un parámetro pide un dato del proyecto real que el banco no puede inventar: `Modbus_Comm_Load` (su `MB_DB` es el de la instancia de `Modbus_Master`: así sí compila), `MC_ReadParam` / `MC_WriteParam` (una variable del objeto tecnológico), `MB_RED_CLIENT` / `MB_RED_SERVER`, `GEO2LOG` / `LOG2GEO`, `GetInstanceName` / `GetInstancePath` / `GetSymbolName` y cuatro de PROFIenergy (`PE_*`) |
| Instrucciones de librería sin tabla en la ayuda instalada (46) | ❌ | SIMATIC Ident / RFID (29), USS de segunda generación y `USS_DRV` (5), GPRS `TC_*` (5), Energy Suite (2), `SinaInfeed`, `BasicPosControl` / `TO_BasicPos`, `GetSymbolPath`, `FileDelete`. La ficha lo indica; su interfaz se ve insertándolas en TIA o con F1 |

**Llamadas SCL verificadas igual.** `scripts/banco_scl_instrucciones.py` toma cada instrucción de librería con SCL,
genera un FB que la llama con todos sus parámetros conectados a variables del tipo que indica la ayuda, lo importa y
lo compila en TIA Portal V17 (CPU 1214C, firmware 4.5). El resultado queda en
`src/tia_mcp/catalogo/verificacion_scl_v17.json` (estado, mensaje del compilador y referencia de la página de ayuda;
una prueba impide guardar otra cosa). Cuando la ayuda documenta varias versiones de una instrucción se prueba cada
una y se anota la que acepta la CPU. Las correcciones salen de las respuestas de TIA, no de suposiciones:
`The formal parameter 'X' is invalid` (esa versión no lo tiene: no va en la llamada), `Data type T is not allowed
here` (`REMOTE`, `MB_BASE`, `USS_BASE`: solo como parámetro del bloque) e `Invalid function name` (la paleta no la
marca como FB pero necesita instancia: `TURCV`, `TUSEND`).

## 4. Tipos de datos de usuario (UDT) — `tia_udt`

| Función | Estado | Notas |
|---|---|---|
| Listar y leer UDT (estructura, valores iniciales, comentarios) | ✅ | |
| **Crear / modificar UDT** con SCL (`TYPE "UDT_Motor" ... END_TYPE`) | ✅ | Varios a la vez |
| Usar UDT en interfaces KOP (`"tipo": "\"UDT_Motor\""`) y en tags | ✅ | El tipo va entre comillas |
| Borrar UDT | ✅ | |

## 5. Variables (tags) — `tia_tags`

| Función | Estado | Notas |
|---|---|---|
| Listar tablas, leer tabla, buscar por nombre/dirección/comentario | ✅ | |
| Crear o actualizar tags con comentario (idempotente) | ✅ | |
| Borrar tags | ✅ | |
| **Ocupación de direcciones y solapamientos** (%I/%Q/%M) | ✅ | |
| **Siguiente dirección libre** por área y tipo | ✅ | |
| **Organizar tags en tablas por categoría** (LVDTs, finales de carrera, pulsadores, pilotos, válvulas, motores, analógicas, E/S digitales, marcas) | ✅ | Reglas por **prefijo, texto en el nombre, comentario, dirección (`%IW*`) o tipo**; la primera que coincide gana |
| └ Modo **simulación** (muestra el plan sin tocar nada) | ✅ | Es el modo por defecto; `aplicar=true` lo ejecuta |
| └ Reglas propias o sugeridas | ✅ | `reglas_sugeridas` muestra las de fábrica |
| Renombrar tags | ❌ | Openness V17 no lo permite (nombre de solo lectura) |
| Constantes de usuario | 🧪 | Se leen para escribirlas bien en KOP; crearlas o editarlas, planeado |
| **Tablas de observación**: listar y leer sus entradas (`observacion`) | ⏳ | Avisa si alguna entrada trae un valor de modificación puesto en TIA |
| **Crear una tabla de observación** con las señales de una prueba (`crear_observacion`) y borrarla | ⏳ | Formato de visualización según el tipo de la variable. Openness V17 no deja escribir las entradas por propiedades: se importa su XML. El usuario la abre en TIA y pulsa Observar |
| Valores de modificación en tablas de observación; tablas de forzado | ❌ | Por seguridad: este servidor solo observa. Se rechaza cualquier campo de valor, y una prueba automática lo vigila |

## 6. Objetos tecnológicos (PID, ejes) — `tia_tecnologia`

| Función | Estado | Notas |
|---|---|---|
| Tipos que hay para S7-1200 y sus versiones en la instalación (`tipos`) | ✅ | No necesita proyecto. Las versiones salen del catálogo de instrucciones de TIA |
| Crear **PID_Compact**, PID_3Step, PID_Temp | ✅ | Con la versión indicada |
| Crear **sin indicar la versión**: prueba las de la instalación, de la más nueva a la más antigua, y se queda con la que acepta el firmware | ⏳ | |
| Crear un **eje de posicionamiento** (`TO_PositioningAxis`) | ✅ | Con la versión indicada (V7.0 en firmware 4.5, por el banco de plantillas). Recién creado no compila: TIA responde «No pulse generator selected» hasta que el eje tiene su accionamiento |
| Crear una **tabla de órdenes** (`TO_CommandTable`) | ⏳ | |
| Leer parámetros con filtro (`parametros`) | ✅ | Un eje tiene cientos: se filtra por la parte que interesa |
| **Escribir parámetros**, uno o varios a la vez, con el valor convertido al tipo exacto del parámetro | ⏳ | Muestra de cada uno el valor anterior → el nuevo; si uno falla, dice cuál y sigue con los demás |
| Configurar el eje completo (accionamiento, unidades, mecánica, límites, referenciado) por parámetros | ⏳ | Los nombres se leen del propio objeto. Falta comprobar en TIA cuáles admite por esta vía; en particular, si el accionamiento (generador de pulsos) se puede elegir así o queda como paso del usuario |
| Llamada al PID en OB de alarma cíclica (OB30) por SCL o KOP | ✅ | |
| Programa de movimiento (MC_Power, MC_Home, MC_MoveAbsolute...) | ✅ | Por SCL, con la ficha de `tia_instrucciones` |
| Autoajuste del PID, panel de mando y puesta en servicio del eje | ❌ | Son online: los hace el usuario |
| **Contadores rápidos (HSC), PWM y PTO**: activarlos y configurarlos | ❌ | En S7-1200 no son objetos tecnológicos: se activan en las propiedades de la CPU, que Openness V17 no expone. El programa (CTRL_HSC_EXT, CTRL_PWM, CTRL_PTO) sí se escribe |
| **Avisos de programa** (Program_Alarm, ProDiag) | ❌ | No existen en S7-1200. Las alarmas se hacen con bits y la palabra de avisos del panel (plantilla compilada en la habilidad `plc-arquitectura`) |

## 6.1 Librerías — `tia_libreria`

Para usar bloques ya hechos y probados (la LGF de Siemens, las librerías del equipo) en vez de escribirlos de
nuevo. Una librería global se abre **siempre en solo lectura**.

| Función | Estado | Notas |
|---|---|---|
| Librerías globales que TIA conoce y cuáles están abiertas (`globales`) | ⏳ | De Siemens, de la empresa y del usuario |
| **Abrir** una librería global por su archivo `.al17` o por su nombre (`abrir`) | ⏳ | Solo lectura. Una comprimida (`.zal17`) o de otra versión de TIA se abre antes en TIA: convertirla escribe en su carpeta |
| **Contenido** de una librería global o de la del proyecto (`contenido`): copias maestras con lo que contienen y tipos con sus versiones | ⏳ | Con filtro |
| **Copiar al PLC** una copia maestra (bloque, carpeta de bloques, UDT, tabla de variables, objeto tecnológico) | ⏳ | Las copias maestras que agrupan varios objetos se arrastran en TIA |
| **Instanciar un tipo** (bloque o UDT) con su versión por defecto o una concreta | ⏳ | Queda ligado a la librería, como en TIA |
| **Guardar** un bloque, UDT o tabla de variables como copia maestra en la librería del proyecto (`guardar`) | ⏳ | |
| Crear o modificar una librería global, publicar versiones de tipos, actualizar el proyecto desde la librería | 🗺️ | |

## 7. Diagnóstico y referencias cruzadas — `tia_analisis`

Openness V17 **no** tiene API de referencias cruzadas: el MCP las calcula leyendo todos los bloques
(KOP/FUP por XML y SCL por su fuente).

| Función | Estado | Notas |
|---|---|---|
| **Referencias cruzadas** de un operando (lee / escribe / instancia, bloque y red) | ✅ | Incluye miembros `"DB".campo` |
| Quién llama a un bloque y con qué instancia | ✅ | |
| **Árbol de llamadas** desde los OB | ✅ | Detecta recursión |
| Bloques nunca llamados | ✅ | |
| Diagnóstico: **doble bobina**, set sin reset, **instancia compartida**, marcas leídas sin escribir, **direcciones solapadas**, bloques no llamados, inconsistentes, DB de instancia huérfanos, redes vacías, tags sin uso | ✅ | Cada regla es una función: fácil de ampliar |
| **Qué hacer con cada error conocido**: los informes de compilación e importación añaden un apartado "Qué hacer" | ⏳ | Catálogo hecho solo con mensajes que TIA V17 devolvió de verdad (hardware, llamadas, variables y tipos, importación); falta ver el apartado en una respuesta real de las herramientas |
| **Código limpio** (`codigo_limpio`): FB que usa datos globales, instancia global dentro de un FB, direcciones sin nombre, OB con lógica, bloques y redes largos, redes sin título, bloques sin descripción, parámetros sin comentario, nombres por defecto | ⏳ | Dice qué simplificar, sin tocar nada. Los umbrales están en `analisis/codigo_limpio.py` |
| Valores en vivo y búfer de diagnóstico | ❌ | Openness V17 no los da. Ver la sección 11: captura de pantalla del TIA en línea |

## 8. HMI (WinCC Basic / Comfort, p. ej. KTP400 Basic) — `tia_hmi`

Openness V17 maneja las HMI **solo importando/exportando XML**. Los formatos se copiaron de exports reales
de V17 (prototipos neutros en `simaticml/hmi/prototipos`).

| Función | Estado | Notas |
|---|---|---|
| Agregar panel por referencia (`6AV2 123-2DB03-0AX0/17.0.0.0` = KTP400 Basic) | ✅ | |
| Conectar panel y PLC a la misma subred | ✅ | |
| **Conexión HMI integrada** (simbólica) | ❌ | Openness V17 no puede crearla: 1 vez a mano en "Dispositivos y redes" (el MCP explica cómo). Usar proyecto/plantilla base |
| **Pantalla inicial** del runtime | ❌ | No expuesta por Openness: 1 vez a mano |
| Listar pantallas, plantillas, tablas de tags, listas de textos | ✅ | Las conexiones integradas no se listan |
| **Leer una pantalla como texto** (objetos, posición, colores, fuente, eventos, animaciones, tags) | ✅ | Para copiar diseños de proyectos anteriores |
| **Generar pantallas** desde JSON: rectángulo, texto, botón (Click/Press/Release: SetBit, ResetBit, InvertBit, ActivateScreen, SetTag), círculo, campo E/S, campo simbólico, fecha/hora, línea | ✅ | Importado y compilado en V17 |
| Animaciones: color por valor (RangeAppearance) y visibilidad | ✅ | Un rango sin color de texto conserva el del objeto (antes tomaba el del fondo y el texto desaparecía) |
| Evento `al_cambiar` en campos de entrada | 🧪 | Acciones al confirmar un valor. Existe desde v2 y ahora figura en la ayuda; falta comprobarlo en un panel |
| **Leer una lista de textos** (`leer` con `tipo="lista_textos"`) | ✅ | Valor → texto, para reutilizarla en otro proyecto |
| Tamaño de pantalla por panel (`ancho`/`alto`: KTP400 480x272, KTP700/900 800x480) y rectángulos con esquinas redondeadas (`radio_esquina`) | ✅ | |
| Cambiar el modelo de panel (KTP400 → KTP700) | ❌ | Openness V17 no tiene API de "cambiar dispositivo": se hace en TIA (clic derecho → Cambiar dispositivo), conserva conexión y tags |
| Tablas de **tags HMI** (externos simbólicos o internos) | ✅ | Externos: la conexión debe existir — si no, **TIA se cierra** al importarlos; por eso `crear_tags` exige `conexion_confirmada`. Nombres únicos en todas las tablas |
| **Listas de textos** (para campos simbólicos) | ✅ | |
| Textos en todos los idiomas activos del proyecto | ✅ | Evita textos vacíos si el runtime arranca en otro idioma |
| Compilar el panel / exportar todo el panel a XML (también en `aprender`) | ✅ | |
| **Vista previa PNG** de una pantalla (desde JSON o desde el panel) | ✅ | Para revisar diseño y documentar sin abrir TIA |
| Comprobación previa del **número de pantalla** (único por panel) | ✅ | Un import rechazado invalida el proyecto en la sesión: se evita antes |
| Mensajes de error de importación con la **causa real** de TIA | ✅ | |
| Imágenes, barras, interruptores, teclas de función | 🗺️ | Se agregan copiando un export real |
| Visor de alarmas, popups, alarmas HMI | ❌ | No soportados por Openness en paneles Basic |
| WinCC Unified, RT Professional | ❌ | Otra API |

## 8.1 HMI completo (v13) — `tia_hmi`, `tia_hmi_proyecto`

Todo lo de esta tabla está escrito y pasa el linter y las pruebas que ya existían, pero **no se ha probado contra
TIA Portal** y sus pruebas automáticas propias están por escribir. Lo comprobado sin TIA: 34 de 34 pantallas y
plantillas reales salen idénticas tras leerlas a JSON y volver a generarlas.

| Función | Estado | Notas |
|---|---|---|
| Generador por prototipos: cualquier objeto con prototipo, `atributos`, `enlaces`, `propiedades`, `textos`, `capa` | ⏳ | Prototipos neutros sacados de exportaciones reales; lo no visto en una exportación sale con aviso |
| Objetos nuevos: barra, visor de gráficos, botón gráfico e invisible, teclas de función, eventos de pantalla | ⏳ | |
| Animaciones: apariencia por rangos, visibilidad, movimiento horizontal y vertical | ⏳ | |
| Textos en varios idiomas y de varias líneas; plantillas (`crear_plantilla`) | ⏳ | El enlace pantalla → plantilla no se ha visto en una exportación |
| Todas las funciones de sistema de Basic (`funciones`): 96, leídas de la ayuda de WinCC instalada | ⏳ | 12 vistas en exportaciones reales; el resto se genera con la misma regla |
| `especificacion`: pantalla o plantilla existente → JSON que la regenera igual | ⏳ | Dice lo que no pudo convertir |
| `aprender_objetos`: prototipos de tipos nuevos desde una pantalla del usuario o un panel exportado | ⏳ | Se guardan en la carpeta de conocimiento, fuera del repo |
| Variables HMI: absolutas, modo de adquisición, escala lineal, valor inicial; `tags_de_db` desde un DB del PLC | ⏳ | Los arreglos no se expanden |
| Listas de textos con rangos; lectura y exportación de listas de gráficos, ciclos, pantalla global y vista general | ⏳ | |
| `revisar`, `mapa`, `estilo`: revisión de diseño, navegación y perfil de estilo (panel, JSON o carpeta exportada) | ⏳ | Sin TIA para JSON y carpetas |
| `vista_previa` con `estado`: colores y visibilidad como con las variables en 0 o 1 | ⏳ | |
| `juego_base` y `bloque_equipo` (motor, válvula, analógica, PID) | ⏳ | Rejillas de 480×272 y 800×480 |
| No pisar pantallas, plantillas, tablas ni listas que ya estaban sin leerlas (`sobrescribir`) | ⏳ | |
| `tia_hmi_proyecto desde_libreria`: panel, grupo PLC + panel, pantalla, plantilla o tabla desde una copia maestra | ⏳ | Vía para conexión HMI, pantalla inicial, visor de avisos, usuarios |
| Idiomas del proyecto, exportar e importar textos para traducir | ⏳ | |
| `importar_imagen` a los gráficos del proyecto | ⏳ | Aprende el formato de una imagen ya exportada por TIA |
| `avisos`: un bit por aviso, SCL del DB y la función, variables HMI y Excel para el editor de TIA | ⏳ | El Excel parte de uno exportado por el usuario; lo importa él |
| `captura_simulador`: PNG del simulador del panel | ⏳ | Lo arranca el usuario |
| Avisos HMI, recetas y usuarios por API | ❌ | Openness V17 no los tiene. Recetas: estructura a mano en el editor; contraseñas, siempre el usuario |

## 9. Aprender de proyectos anteriores — `tia_conocimiento`

| Función | Estado | Notas |
|---|---|---|
| **Aprender** de un `.ap17` (copia) o `.zap17`: se abre la copia, se exporta todo (PLC **y HMI**) y se cierra | ✅ | Nunca se guarda el proyecto (v1 abría en solo lectura y fallaba: corregido en v2) |
| `PERFIL_ESTILO.md`: prefijos y estilo de nombres, estructura, % comentado, instrucciones más usadas, multiinstancia vs DB, árbol de llamadas, redes de ejemplo | ✅ | Claude lo lee antes de programar |
| Exportar el programa (XML + `.scl` + `.txt` legible + UDT + tags) para **versionarlo en Git** | ✅ | `tia_bloques` → `exportar_todo` |

## 10. Seguridad (por diseño)

- ✅ Solo abre/crea proyectos en **rutas permitidas** (`_copias`, `*/tia_proyecto`, configurable). Si el repo vive en
  una carpeta central (`<central>\mcp\TIA_MCP_V17`), las rutas por defecto son las de esa carpeta.
- ✅ Se niega a tocar un proyecto abierto que no sea copia.
- ✅ Modo **solo lectura** del servidor (`TIA_MCP_SOLO_LECTURA=1`) para diagnosticar sin riesgo.
- ⏳ **Red de seguridad de cada sesión** (v12): el proyecto se archiva antes del primer cambio, cada cambio queda en
  la bitácora y lo que ya estaba no se pisa sin leerlo. El servidor solo borra archivos suyos: sus temporales y
  los respaldos automáticos que pasan de 10.
- ✅ Las **contraseñas del CPU no pasan por el servidor**: solo puede dejar un CPU sin protección, y solo por decisión
  del usuario. Poner o cambiar una contraseña se hace en TIA.
- ✅ Los atributos de hardware que se pueden cambiar son una **lista cerrada** de los comprobados en TIA real.
- ❌ **Descarga al PLC, conectarse a un PLC, escribir o forzar valores, RUN/STOP**: no existen en el MCP y no se
  agregarán. Una prueba automática revisa que el código no contenga ninguna de esas llamadas.
- ✅ La observación online **no cambia nada**: mira el TIA que el usuario tiene abierto, no guarda ni cierra su
  proyecto, y ese proyecto nunca pasa a ser el de trabajo del servidor (las herramientas que escriben no lo ven).
- ✅ Las **librerías globales** se abren solo para leer: nunca se guardan, se convierten ni se actualizan (una
  prueba automática lo vigila).
- ✅ En la red real (`tia_dcp`) solo existe **buscar, parpadear y dar el nombre de dispositivo**. No se cambia la IP
  ni se restablece de fábrica (una prueba automática lo vigila). El nombre se escribe solo si el equipo responde en
  ese momento, no es un CPU, el nombre es válido, ningún otro equipo lo tiene y se repite la MAC como confirmación;
  sin esa confirmación la llamada es una simulación. El modo solo lectura del servidor también lo bloquea.

## 11. Observación online, solo lectura — `tia_online`

Para diagnosticar cuando **el usuario ya está en línea** con su TIA Portal (PLCSIM o CPU real). El servidor no
establece ni corta la conexión: si el PLC no está en línea, lo dice y no hace nada más.

| Función | Estado | Notas |
|---|---|---|
| TIA Portal abiertos (`instancias`): PID, proyecto, cuál es del usuario y cuál del servidor | ⏳ | |
| **Estado de conexión** de cada PLC del proyecto del usuario (`estado`): en línea, offline, no alcanzable, protegido, incompatible | ⏳ | La 1.ª vez TIA pide permiso para Openness en la ventana del usuario |
| **Comparar el proyecto con el PLC** (`comparar`): qué bloques difieren o faltan | ⏳ | Solo con el PLC ya en línea. Responde a "¿está cargado lo último?" |
| **Captura PNG** de la ventana de TIA del usuario (`captura`) | ⏳ | Para leer lo que Openness V17 no da: valores de una tabla de observación, una red con Observar, el búfer de diagnóstico. Solo esa ventana, nunca el resto de la pantalla. Captura comprobada con una ventana de prueba; falta con TIA |
| Leer valores del CPU real por su servidor web | 🗺️ | **Requiere tu decisión**: hay que activar el servidor web del CPU, crear un usuario de solo lectura y cargarlo una vez. No se implementa hasta que lo autorices. PLCSIM V17 no tiene servidor web |
| Poner en línea, cargar, forzar, modificar valores, RUN/STOP | ❌ | No existen y no se agregarán |

## 12. Mediciones de Trace — `tia_trace`

Openness V17 no da acceso a los Trace (ni crearlos ni leerlos). El usuario configura y registra el Trace en TIA con
la receta que le da el agente, exporta la medición a CSV y el MCP calcula. No necesita TIA abierto.

| Función | Estado | Notas |
|---|---|---|
| Leer la medición exportada (`cabecera`): separador, decimal, columna de tiempo y su unidad, paso entre muestras, señales | ⏳ | El formato no se da por supuesto: se detecta y se enseña para comprobarlo; `opciones` lo corrige. Falta ajustarlo con una medición real exportada de TIA |
| `resumen`: flancos y tiempos en 1 y en 0 de las binarias; mínimo, máximo, media y desviación de las analógicas | ⏳ | Probado con mediciones sintéticas de resultado conocido |
| `flancos` de una señal y **tiempo `entre` dos señales** (de la orden al sensor, de un paso al siguiente) | ⏳ | Con su resolución (± una muestra). Analógicas, con umbral |
| **Respuesta al escalón** (`escalon`): sobreimpulso, tiempo de subida, establecimiento, oscilación y error final; con el regulador en manual, ganancia, constante de tiempo y tiempo muerto del proceso | ⏳ | Modelo de primer orden con tiempo muerto por el método de dos puntos |
| Crear, transferir o activar un Trace; leer un `.ttrecx` | ❌ | Sin API en V17. Lo hace el usuario en TIA |

## 13. Equipos PROFINET reales (DCP) — `tia_dcp`

No usa TIA ni Openness: habla con los equipos por una tarjeta de red de la PC (librería libre `pnio-dcp`; necesita
Npcap). Es lo que hace TIA en "Dispositivos accesibles" y "Asignar nombre de dispositivo". Se usa con el usuario
presente.

| Función | Estado | Notas |
|---|---|---|
| Tarjetas de red de la PC (`adaptadores`) | ✅ | No envía nada a la red |
| **Buscar equipos** (`buscar`): nombre de dispositivo, MAC, IP, tipo | ⏳ | Falta probar con equipos reales |
| **Comparar el proyecto con la red** (`comparar`): qué equipos están con su nombre, cuáles faltan, cuáles no tienen nombre, nombres repetidos | ⏳ | La comparación está probada con datos simulados |
| **Parpadear** el LED de un equipo (`parpadear`) | ⏳ | Para que el usuario confirme cuál es |
| **Dar el nombre de dispositivo** (`asignar_nombre`) | ⏳ | Simulación por defecto. Se ejecuta solo con la MAC repetida, la máquina detenida y la autorización del usuario. Las protecciones están probadas con un equipo simulado |
| Cambiar la IP de un equipo, restablecer de fábrica, cambiar el nombre de un CPU | ❌ | No existen y no se agregarán |

## 14. Planeado 🗺️

- **Cierre de v13:** pruebas automáticas de los módulos HMI nuevos, banco `scripts/banco_hmi.py`, muestrario y
  librería base del usuario, generación de listas de gráficos y del CSV de recetas (falta una exportación real).
- Librería global propia del equipo (crearla, publicar versiones, actualizar proyectos).
- Plantillas propias de bloques KOP a partir de proyectos aprendidos.

## Historial de versiones

| Versión | Cambios |
|---|---|
| v1_ServidorMCPInicial | KOP, SCL, UDT, PID, red PROFINET, tags, análisis, aprender |
| v2_SoporteHMIyEstilos | HMI (`tia_hmi`), máquinas de estados Moore/Mealy, instancia propia de TIA, `aprender` corregido (exporta en modo normal + HMI), lector KOP sin cuelgues en redes grandes |
| v3_VistaPreviaYSeguridadHMI | Vista previa PNG de pantallas; `conexion_confirmada` (evita que TIA se cierre); número de pantalla validado antes de importar; parpadeo con `FlashingType=Medium` (valor real de V17); errores de importación con la causa de TIA |
| v4_HmiKtp700YTarjetas | Tamaño de pantalla configurable (KTP700 800x480), rectángulos redondeados (`RoundCornerWidth/Height`; antes heredaban 10x15 del prototipo) y vista previa coherente |
| v5_CatalogoInstruccionesKop | Catálogo KOP de 19 a 71 cajas (bits, temporizadores, contadores, comparación, matemáticas, transferencia, conversión, lógica de palabras, desplazamiento), todas verificadas importando y compilando en TIA V17 con `scripts/banco_instrucciones.py`; elementos nuevos (NOT, bobina negada y de flanco, bobinas en serie, `derivar`, RT, PT, bobinas de temporizador, JMP/JMPN/LABEL/RET); operandos con arreglos, bits de palabra, constantes locales/de usuario y hexadecimales; `caja_libre` para cualquier instrucción de librería; herramienta `tia_instrucciones` (390 instrucciones de la instalación con versiones y fichas); cajas con `ENO` y tipo automático como las inserta TIA; pines de datos opcionales; rutas por defecto que detectan la carpeta central; corrección: CTUD y F_TRIG ahora verificados, índices de arreglo ya soportados |
| v6_GeneradorFup | `crear_fup`: FB/FC/OB en FUP con el mismo JSON que KOP, y máquinas de estados en FUP; 32 patrones verificados importando y compilando en TIA V17 (`scripts/banco_fup.py`); el lector entiende cajas AND / OR / XOR y pines negados. HMI: se lee una lista de textos y el texto conserva su color en los rangos de apariencia. SCL: el verificador previo ya no confunde el texto de `REGION` / `TITLE` con palabras clave. `scripts/banco_plantillas.py` (compila en TIA los bloques de ejemplo de archivos Markdown) y `scripts/generar_referencia.py` (tabla de instrucciones desde el catálogo) |
| v7_SclExperto | `tia_instrucciones` da ahora los **parámetros de cualquier instrucción** (leídos de la ayuda instalada de TIA: 287 de las 390), su **llamada en SCL** y su caja para KOP; 169 de 188 llamadas de instrucciones de librería verificadas importando y compilando en TIA V17 (`scripts/banco_scl_instrucciones.py`), con la versión documentada que acepta la CPU, los parámetros que no existen en S7-1200 y las que necesitan instancia según respondió TIA. Verificador previo de SCL con la línea de cada fallo (secciones, estructuras, paréntesis, comentarios sin terminar) y sin falsos errores por nombres de variable, texto tras `END_REGION` o `//` dentro de un texto. La compilación devuelve la lista completa con los errores primero. La referencia generada marca las llamadas SCL verificadas |
| v8_HardwareProfinet | `tia_hardware`: versiones de una referencia, GSDML instalados con sus módulos e identificadores, posiciones válidas, atributos con valor anterior → nuevo (tiempos PROFINET, router, nombres), protección del CPU, identificadores de hardware, borrar equipos. `tia_red`: router y quitar módulos. OB de cualquier clase del S7-1200 con su número, tiempo de ciclo de la alarma cíclica y `crear_ob` para OB en SCL. `tia_compilar(hardware)`. Corregido: escribir un número entero en un atributo cerraba TIA |
| v9_DiagnosticoYOnline | Catálogo de errores conocidos con "Qué hacer" en los informes de compilación e importación. `tia_analisis(codigo_limpio)` con 10 reglas de simplicidad. `tia_tags`: tablas de observación (listar, leer, crear, borrar), solo para observar. Herramienta nueva `tia_online` (instancias, estado, comparar, captura) para mirar el TIA del usuario cuando él ya está en línea, sin cambiar nada. Prueba automática que impide llamadas de descarga, forzado, conexión o contraseñas. Bancos con módulo común (`scripts/banco_comun.py`) y `scripts/banco_diagnostico.py` |
| v10_TraceYDcp | Herramienta nueva `tia_trace`: lee una medición de Trace exportada a CSV y calcula tiempos entre señales, pulsos y la respuesta a un escalón (también el modelo del proceso). Herramienta nueva `tia_dcp`: buscar equipos PROFINET en la red, compararlos con el proyecto, hacer parpadear uno y darle su nombre de dispositivo con la MAC confirmada. Nunca cambia la IP, ni un CPU, ni restablece de fábrica |
| v11_TecnologiaYLibrerias | Ejes de posicionamiento y tablas de órdenes; los objetos tecnológicos se crean sin tener que saber la versión; se cambian varios parámetros a la vez con el tipo exacto de cada uno. Herramienta nueva `tia_libreria`: abrir librerías globales en solo lectura (LGF), ver su contenido, copiar bloques y tipos al PLC y guardar copias maestras en la librería del proyecto |
| v12_Robustez | Respaldo automático del proyecto antes del primer cambio, bitácora de cambios por proyecto (`tia_proyecto bitacora`), protección de bloques y UDT que ya estaban (leer antes de escribir encima o borrar; aviso si cambiaron en TIA), y no perder cambios sin guardar al cerrar o desconectar |
| v13_HmiCompleto | HMI de inicio a fin (sección 8.1): generador por prototipos, todas las funciones de sistema, lector a JSON, revisión de diseño, mapa, estilo, bloques de equipo y juego base, variables desde un DB, plantillas, y la herramienta nueva `tia_hmi_proyecto` (librería base, idiomas, textos, imágenes, avisos por Excel, captura del simulador). Dependencia nueva: `openpyxl`. Publicada sin pruebas propias ni prueba en TIA |

## Pendiente de prueba en TIA real

Lo marcado con ⏳ está implementado y pasa las pruebas automáticas, pero aún no se ejecutó contra TIA Portal.
Se prueba todo junto al final; hasta entonces no cuenta como comprobado.

| Versión | Qué falta probar | Cómo |
|---|---|---|
| v8 | Recorrido completo de hardware por las herramientas: CPU, módulo, panel, equipo GSDML, red, atributos, protección, OB por clase con su número y tiempo de ciclo, `crear_ob` + SCL, lista de bloques con la clase, compilación de hardware con sus indicaciones, renombrado de equipos | `scripts\banco_hardware.py` |
| v9 | Sin PLC: tablas de observación (el XML que acepta TIA se ajusta comparándolo con una tabla exportada), "Qué hacer" en un error real, `codigo_limpio` sobre un proyecto, `tia_online` instancias y estado sin conexión, captura de la ventana de TIA | `scripts\banco_diagnostico.py` y `scripts\banco_diagnostico.py --interfaz` |
| v9 | Con el usuario en línea (PLCSIM o CPU): `tia_online` estado, comparar (antes y después de cargar un cambio) y captura de una tabla de observación con valores | A mano, con el usuario: él abre su TIA, pone en línea y pide el diagnóstico |
| v10 | `tia_trace` con una medición real exportada de TIA (ajustar el lector a su formato exacto) | Con el usuario: registra un Trace, lo exporta a CSV y se analiza |
| v10 | `tia_dcp` con equipos reales: buscar, comparar con el proyecto, parpadear y dar un nombre | Con el usuario y un equipo PROFINET, máquina detenida |
| v11 | Objetos tecnológicos sin indicar versión, eje y tabla de órdenes, escritura de parámetros de cada tipo, compilación con un eje | `scripts/banco_tecnologia.py` |
| v11 | Librería del proyecto (guardar y copiar) y una librería global en solo lectura: abrir, contenido, copiar un bloque y compilarlo | `scripts/banco_tecnologia.py --libreria <archivo .al17>` (la LGF) |
| v12 | Respaldo antes del primer cambio (que `Archive` funcione en ese momento), bitácora, bloque que no se pisa ni se borra sin leerlo, dos escrituras seguidas sin falsa alarma (fecha de cambio que da TIA), desconectar con cambios sin guardar | `scripts/banco_robustez.py` |
| v13 | Todo lo de la sección 8.1: importar y compilar cada objeto, evento, función y animación; plantilla y su enlace; copias maestras de panel y de grupo; idiomas y textos; imagen; variables desde un DB; no pisar pantallas; Excel de avisos en el editor; captura del simulador | Banco `scripts/banco_hmi.py` (por escribir) con un KTP400 y un KTP700; con el usuario: librería base, muestrario, importar el Excel y simulador |

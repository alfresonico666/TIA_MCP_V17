# Capacidades de TIA_MCP_V17

Lista viva de **lo que el MCP puede hacer, lo que no, y por qué**. Mantenla al día en cada versión.
Leyenda: ✅ disponible y probado en TIA real · ⏳ implementado, falta su prueba en TIA real (ver la lista del final) ·
🧪 disponible pero sin verificar en todos los casos · ❌ fuera de alcance · 🗺️ planeado.

> Todo trabaja sobre **copias** de proyectos y **offline**. El MCP **nunca** descarga a un PLC, ni lo pone en
> línea, ni escribe o fuerza valores, ni cambia RUN/STOP: eso lo hace siempre una persona desde TIA Portal. Lo
> único que hace con un CPU real es **leer** valores por su servidor web (sección 11).
> Cuando el usuario ya está en línea con su TIA, el MCP puede **mirar** (estado, comparación, captura): sección 11.
> Lo único que se escribe en un equipo real es su **nombre de dispositivo PROFINET** y su **dirección IP**, con la
> MAC confirmada y nunca en un CPU: sección 13.

## 1. Sesión y proyecto — `tia_sesion`, `tia_proyecto`

| Función | Estado | Notas |
|---|---|---|
| Conectarse a un TIA abierto o iniciarlo (con o sin interfaz) | ✅ | La 1.ª vez TIA pide autorizar a Python: "Sí a todo" |
| Abrir proyecto `.ap17` (normal o **solo lectura**) | ✅ | Solo en rutas permitidas (copias). En solo lectura TIA V17 **no permite exportar** (leer bloques/pantallas): para leer, abrir la copia en modo normal |
| Conectar a una **instancia propia** de TIA (`nueva_instancia`) | ✅ | No interfiere con el TIA que el usuario tenga abierto |
| Crear proyecto nuevo | ✅ | Nombres sin acentos ni espacios |
| Desarchivar `.zap17` → copia en ruta permitida | ✅ | El `.zap17` original no se toca |
| Guardar, cerrar, archivar `.zap17` (entregas / GitHub Release) | ✅ | |
| **Respaldo automático**: antes del primer cambio en un proyecto que ya existía, el servidor lo archiva en `_mcp\<Proyecto>\respaldos`, junto a la carpeta del proyecto | ✅ | Una vez desde que se abre el proyecto. Un proyecto creado o desarchivado en la sesión no lo necesita. Si no se puede archivar, no se cambia nada. Se conservan los 10 respaldos automáticos más recientes. Se desactiva con `TIA_MCP_RESPALDO_AUTOMATICO=0` |
| **Bitácora** por proyecto (`bitacora`): fecha, herramienta, acción y resultado de cada cambio hecho con el servidor, también los que fallaron | ✅ | Archivo `_mcp\<Proyecto>\bitacora.txt`. `tia_sesion estado` dice dónde está y cuál es el respaldo de la sesión. Las lecturas no se anotan |
| No **desconectar** (cerrando el TIA que inició el servidor) con cambios sin guardar | ✅ | Pide guardar, o cerrar el proyecto para descartarlos |
| No cambiar ni cerrar un proyecto abierto en **el TIA del usuario** que tenga cambios suyos sin guardar | ⏳ | Solo cuando el servidor se conectó a un TIA que no inició él |
| **Reconexión sola** (v17): si el TIA que inició el servidor se cierra solo o deja de responder (un rechazo de importación HMI lo provoca), la llamada que lo descubre falla diciéndolo, y el servidor ya inició otro TIA igual y reabrió el proyecto como quedó en su último guardado | ✅ | No hace falta conectar ni abrir de nuevo. Queda en la bitácora. Si el proceso sigue abierto sin responder y era un TIA sin ventana, se termina por su PID; uno con ventana no se toca y se avisa. El TIA del usuario nunca se reinicia: se pide conectar de nuevo |
| `cerrar` y `desconectar` **no fallan si TIA ya no está** (v17) | ✅ | Responden que ya se había cerrado, sin iniciar otro TIA. `cerrar` con `guardar_cambios` sí avisa de que ya no se pudo guardar |
| **Presupuesto de tamaño por respuesta** (v17): una respuesta de más de 40 000 caracteres (unas 10 000 fichas) llega recortada en un salto de línea y dice en qué archivo quedó entera | ✅ | Vale para todas las herramientas; no depende de TIA. El archivo está en la carpeta de trabajo del servidor (`respuestas\<herramienta>_<acción>.txt`). `TIA_MCP_PRESUPUESTO_RESPUESTA` lo cambia (0 = sin tope). Las ayudas fijas más largas ocupan 12 500 caracteres |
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
| Renombrar un equipo renombra también su cabecera (de ahí sale su nombre PROFINET automático) | ✅ | |
| **Protección del CPU** (`proteccion`): ver el estado y dejar el CPU sin contraseñas | ✅ | Un CPU con firmware 4.5 creado por Openness no compila el hardware hasta decidir su protección. Las contraseñas **no pasan por el servidor**: las pone el usuario en TIA |
| **Identificadores de hardware** (`identificadores`): constantes de sistema de cada módulo, interfaz y equipo | ✅ | Es el valor de `ID` / `LADDR` en RDREC, WRREC, contadores rápidos, DPRD_DAT |
| **Compilar el hardware** de un equipo (`tia_compilar`, `hardware`) con qué hacer ante los mensajes conocidos | ✅ | CPU + módulo + panel + equipo GSDML: 0 errores y el aviso normal de protección sin configurar, con su explicación |
| Marcas de sistema y de ciclo, arranque, tiempo de ciclo máximo, filtros de entrada, activar contadores rápidos y generadores de pulsos | ❌ | Openness V17 no expone esas propiedades del CPU: se ajustan en TIA (Propiedades del CPU) |
| Asignar nombre PROFINET y dirección IP al equipo real / buscar equipos en la red | ✅ | No es de Openness: se hace por DCP con `tia_dcp` (sección 13) |
| Parámetros internos de drives (Startdrive, V-ASSISTANT) | ❌ | No los expone Openness V17 |

**Verificación en TIA real.** Los servicios de esta sección se ejecutaron contra TIA Portal V17 (CPU 1214C,
firmware 4.5, un panel KTP700 Basic y un equipo GSDML instalado) con el resultado que indica cada fila.
`scripts/banco_hardware.py` repite todo el recorrido a través de las herramientas y comprueba cada respuesta;
está escrito y **pendiente de ejecutar** (ver la lista del final).

## 3. Programa — `tia_bloques`, `tia_programar`, `tia_compilar`

| Función | Estado | Notas |
|---|---|---|
| Listar bloques (tipo, número, lenguaje, consistencia, carpeta) | ✅ | |
| └ De cada OB, su clase y cada cuántos milisegundos se ejecuta | ✅ | |
| **Leer KOP/FUP como lógica en texto** (`"Motor" := ("Marcha" OR "Motor") AND ...`) | ✅ | Incluye saltos, etiquetas, RET, rangos y bobinas de temporizador; en FUP, cajas AND / OR / XOR y pines negados |
| Leer SCL/STL/DB como fuente | ✅ | |
| XML SimaticML crudo de cualquier bloque | ✅ | |
| **Crear FB/FC/OB en KOP** desde JSON | ✅ | Validado contra XSD V17 antes de importar |
| **OB de cualquier clase del S7-1200** (`tipo_ob`): ciclo, arranque, alarma cíclica, de retardo, de proceso, horaria, error de tiempo, diagnóstico, extracción de módulo, fallo de estación, estado, actualización, perfil | ✅ | Cada clase se importó en TIA V17. La lista y sus números: `tia_programar(ayuda_ob)`. Una clase que no existe en S7-1200 se rechaza antes de importar |
| Número del OB elegido solo (el habitual de su clase o uno libre desde 123) y conservado al volver a importar | ✅ | |
| **Tiempo de ciclo y desfase** de un OB de alarma cíclica (`tiempo_ciclo_ms`, `desfase_ms`) | ✅ | |
| **OB en SCL de cualquier clase**: `crear_ob` crea el OB vacío y `importar_scl` le pone el código | ✅ | Una fuente SCL sola siempre crea un OB de ciclo; sobre un OB que ya existe conserva clase, número y tiempo de ciclo |
| MC-Servo y MC-Interpolator | ❌ | Los crea TIA al añadir un eje; MC-PreServo y MC-PostServo solo compilan si existe MC-Servo |
| KOP · Elementos: contactos NA/NC, NOT, flancos P/N, bobina normal / negada / set / reset / de flanco P-N, serie, paralelo | ✅ | |
| KOP · **Varias bobinas en serie** y **derivaciones** (`derivar`: varias salidas con el mismo flujo) | ✅ | Como las dibuja TIA |
| KOP · Comparadores (==, <>, >, >=, <, <=) de cualquier tipo | ✅ | |
| KOP · Bits: F_TRIG, N_TRIG, P_TRIG, RESET_BF, RS, R_TRIG, SET_BF, SR | ✅ |  |
| KOP · Temporizadores: TOF, TON, TONR, TP | ✅ |  |
| KOP · Contadores: CTD, CTU, CTUD | ✅ |  |
| KOP · Comparación: IN_RANGE, NOT_OK, OK, OUT_RANGE; de tipo y de puntero: EQ_TYPE, NE_TYPE, EQ_ELEMTYPE, NE_ELEMTYPE, EQ_TYPEOFDB, NE_TYPEOFDB, IS_NULL, NOT_NULL, IS_ARRAY | ✅ | En las de tipo, `in2` es una variable del tipo con el que se compara (un nombre de tipo como `Int` no vale en KOP); en `EQ_TYPEOFDB` / `NE_TYPEOFDB`, el nombre de un tipo de sistema (`IEC_TIMER`) |
| KOP · Matemáticas: ABS, ACOS, ADD, ASIN, ATAN, CALCULATE, COS, DEC, DIV, EXP, EXPT, FRAC, INC, LIMIT, LN, MAX, MIN, MOD, MUL, NEG, SIN, SQR, SQRT, SUB, TAN | ✅ |  |
| KOP · Transferencia: FILL_BLK, MOVE, MOVE_BLK, SWAP, UFILL_BLK, UMOVE_BLK; con Variant y arreglos: MOVE_BLK_VARIANT, SERIALIZE, DESERIALIZE, VARIANT_GET, VARIANT_PUT, COUNT_OF_ELEMENTS, LOWER_BOUND, UPPER_BOUND, FIELDREAD, FIELDWRITE; bits ↔ palabra: GATHER, SCATTER, GATHER_BLK, SCATTER_BLK | ✅ | Las de Variant y serializar antes se dejaban a SCL; desde v15 se generan con el formato que exporta TIA |
| KOP · Conversión: CEIL, CONVERT, FLOOR, NORM_X, ROUND, SCALE_X, TRUNC | ✅ |  |
| KOP · Lógica de palabras: AND, DECO, DEMUX, ENCO, INV, MUX, OR, SEL, XOR | ✅ |  |
| KOP · Desplazamiento y rotación: ROL, ROR, SHL, SHR | ✅ |  |
| KOP · Regulación: PID_COMPACT | 🧪 | Sin banco automático: PID_COMPACT (necesita su objeto tecnológico) |
| KOP · Bobinas de temporizador TP / TON / TOF / TONR, **RT** (reset) y **PT** (cargar tiempo) | ✅ | |
| KOP · Control del programa: **JMP, JMPN, LABEL, RET** (con valor TRUE / FALSE / operando) | ✅ | Etiqueta por red; se comprueba que el destino exista |
| KOP · Saltos múltiples: **JMP_LIST** (`saltar_lista`: salta a la etiqueta que ocupa el lugar del índice) y **SWITCH** (`saltar_segun`: un comparador por caso y la etiqueta `si_no`) | ✅ | TIA exige al menos 2 salidas ("At least two non-Boolean inputs are necessary"): con menos, la herramienta lo dice antes de importar. El lector los devuelve como texto. En FUP se generan igual, pero ahí están sin comprobar (⏳) |
| KOP · Control del programa (cajas): RE_TRIGR, STP, ENDIS_PW, GET_ERROR, GET_ERR_ID, RUNTIME | ✅ |  |
| KOP · Operandos: **arreglos** con índice constante o variable, **bit de palabra** (`#W.%X0`), constantes locales y de usuario, hexadecimales, tiempos, DB, direcciones absolutas | ✅ | |
| KOP · `ENO` como lo inserta TIA (sin evaluar en operaciones básicas; `"eno": true` lo activa) y tipo automático | ✅ | |
| KOP · **Cualquier otra instrucción de librería** con `caja_libre` (parte, versión, pines) | ✅ | Probado con RD_SYS_T; los pines salen de `tia_instrucciones` o de la ayuda de TIA |
| KOP · llamadas a FB (con instancia) y FC, con tipos leídos de TIA | ✅ | |
| KOP · **Paleta básica completa**: las 128 instrucciones básicas de S7-1200 que existen en KOP | ✅ | 99 cajas del catálogo y 29 como elementos de red (contactos, bobinas, flancos, comparadores, saltos, bobinas de temporizador). Comparado con la paleta que instala TIA. Las avanzadas, de tecnología y de comunicación van con `caja_libre` o en SCL (sección 3.1) |
| **Máquinas de estados Moore / Mealy** → FB en KOP (comparadores + MOVE), FUP o SCL (CASE) + diagrama Mermaid | ✅ | `crear_maquina_estados`; un salto por ciclo; prioridad = orden de las transiciones; set/reset como banderas |
| Programación por **banderas** (S/R, retenciones) | ✅ | Con `crear_kop` (set/reset/contactos) |
| **Importar SCL** (FB, FC, OB, DB, varios bloques a la vez) | ✅ | Con verificación previa que dice la línea de cada fallo: bloque, sección `VAR` / `STRUCT` o estructura de control sin cerrar o mal anidada, `END_…` que sobra, paréntesis y corchetes sin pareja, comentario `(*` sin terminar, acentos en identificadores. No cuentan como código los textos, los comentarios, los nombres de variable ni el texto libre de `REGION`, `END_REGION` y `TITLE` |
| Importar XML SimaticML | ✅ | |
| Crear DB de instancia, borrar bloques, carpetas de bloques | ✅ | |
| **Restauración automática**: si un bloque existente no compila tras cambiarlo, se restaura | ✅ | |
| **No pisar lo ajeno**: un bloque o UDT que ya estaba en el proyecto no se sobrescribe ni se borra sin haberlo leído, ni si cambió en TIA después de leerlo | ✅ | `sobrescribir=true` lo reemplaza o lo borra sin leer, solo por orden del usuario. Lo creado en la sesión no tiene esa traba. Cubre bloques y UDT; variables, tablas de observación, hardware y pantallas HMI solo tienen el respaldo del proyecto (las pantallas, en v13). |
| **Compilar** y devolver la lista completa de mensajes con ubicación (bloque › red), los errores antes que las advertencias | ✅ | Claude los corrige y reintenta. Openness V17 no da el número de línea |
| **Compilar el hardware** (`hardware`) | ✅ | Ver la sección 2 |
| **Crear FB/FC/OB en FUP** desde el mismo JSON que KOP (`crear_fup`) | ✅ | Generador básico (FUP se usa poco: la prioridad es KOP y SCL). Serie = caja `&`, paralelo = caja `>=1`, negación en el pin, asignaciones, set/reset, flancos, comparadores, temporizadores, contadores, cajas del catálogo y llamadas |
| FUP · Saltos: `saltar`, `saltar_si_no`, `saltar_lista` (JMP_LIST) y `saltar_segun` (SWITCH) | ✅ | Se generan y cumplen el esquema de TIA; dicen lo mismo que en KOP. Seis casos en `scripts\banco_fup.py`, con sus redes de destino |
| FUP · Límites | ❌ | `not` al inicio de una red; una misma señal negada y sin negar en la misma red; ramas en paralelo que terminan en asignación (usar `derivar`). La herramienta lo indica con el motivo |
| GRAPH, STL nuevo, bloques de seguridad (F) | ❌ | No existen en S7-1200 (GRAPH, STL) o no los edita Openness V17 de forma fiable |
| Bloques con protección de know-how | ❌ | Se listan pero no se leen |

**Verificación en TIA real.** `scripts/banco_instrucciones.py` genera un bloque por instrucción y por elemento, lo
importa en una instancia propia de TIA Portal V17 (CPU 1214C, firmware 4.5), lo compila y guarda el resultado en
`src/tia_mcp/simaticml/kop/verificacion_v17.json`. Estado actual: **99 de 100 cajas** (la que falta, PID_COMPACT,
necesita su objeto tecnológico y no entra en el banco) y **32 de 32 casos de elementos** importan y compilan con 0
errores. La marca "verificado" de cada ficha sale de ese archivo, y una prueba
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
| **Constantes de usuario**: listarlas con tipo, valor, comentario y tabla (`constantes`) | ✅ | |
| └ Crearlas o actualizarlas (`crear_constantes`: nombre, tipo, valor, comentario; idempotente) y borrarlas (`borrar_constante`) | ✅ | Los nombres son únicos en el PLC: la que ya existe se actualiza en su tabla. Si TIA rechaza un valor, el error dice cuál y qué quedó hecho antes. En KOP, FUP y SCL se escriben entre comillas (`"VEL_MAX"`): el generador las reconoce como constantes |
| **Tablas de observación**: listar y leer sus entradas (`observacion`) | ✅ | Avisa si alguna entrada trae un valor de modificación puesto en TIA. Una tabla que TIA da por inconsistente no se recorre (hacerlo cierra TIA): se lista como «inconsistente» |
| **Crear una tabla de observación** con las señales de una prueba (`crear_observacion`) y borrarla | ✅ | Basta el nombre de la variable o una dirección: TIA resuelve la dirección y el formato de visualización (según el tipo). Openness V17 no deja escribir las entradas por propiedades: se importa su XML, sin valores ni disparos de modificación. El usuario la abre en TIA y pulsa Observar |
| Valores de modificación en tablas de observación; tablas de forzado | ❌ | Por seguridad: este servidor solo observa. Se rechaza cualquier campo de valor, y una prueba automática lo vigila |

## 6. Objetos tecnológicos (PID, ejes) — `tia_tecnologia`

| Función | Estado | Notas |
|---|---|---|
| Tipos que hay para S7-1200 y sus versiones en la instalación (`tipos`) | ✅ | No necesita proyecto. Las versiones salen del catálogo de instrucciones de TIA |
| Crear **PID_Compact**, PID_3Step, PID_Temp | ✅ | Con la versión indicada |
| Crear **sin indicar la versión**: prueba las de la instalación, de la más nueva a la más antigua, y se queda con la que acepta el firmware | ✅ | Con firmware 4.5: PID_Compact V2.3 (la V2.4 la rechaza el firmware), eje y tabla de órdenes V8.0 |
| Crear un **eje de posicionamiento** (`TO_PositioningAxis`) | ✅ | Con la versión indicada (V7.0 en firmware 4.5, por el banco de plantillas). Recién creado no compila: TIA responde «No pulse generator selected» hasta que el eje tiene su accionamiento; la respuesta de `crear` lo avisa |
| **Accionamiento por tren de pulsos** del eje (`generador_pulsos`: `generador` 1 a 4 = Pulse_1 a Pulse_4), para que el eje compile sin pasos manuales | ✅ | Escribe los dos parámetros que da la documentación de Openness (tipo de accionamiento y generador) con su tipo entero exacto. Necesita una CPU con salidas a transistor (DC/DC/DC) o una Signal Board. Por comprobar en TIA: que al elegir el generador TIA lo active solo en la CPU, que es lo que hace su editor |
| Crear una **tabla de órdenes** (`TO_CommandTable`) | ✅ | |
| Leer parámetros con filtro (`parametros`) | ✅ | Un eje tiene cientos: se filtra por la parte que interesa |
| **Escribir parámetros**, uno o varios a la vez, con el valor convertido al tipo exacto del parámetro | ✅ | Muestra de cada uno el valor anterior → el nuevo; si uno falla, dice cuál y sigue con los demás. Algunos parámetros los calcula TIA y son de solo lectura: lo dice |
| Configurar el eje completo (accionamiento, unidades, mecánica, límites, referenciado) por parámetros | 🧪 | Los nombres se leen del propio objeto. Comprobado: se escriben parámetros del eje de cada tipo (tipo de accionamiento, mecánica); otros los calcula TIA y son de solo lectura (velocidades del accionamiento, resolución del encóder). Falta elegir el generador de pulsos por esta vía: sin él el eje no compila («No pulse generator selected») y hoy es un paso del usuario en TIA (ver Planeado) |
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
| Librerías globales que TIA conoce y cuáles están abiertas (`globales`) | ✅ | De Siemens, de la empresa y del usuario |
| **Abrir** una librería global por su archivo `.al17` o por su nombre (`abrir`) | ✅ | Solo lectura. Una comprimida (`.zal17`) o de otra versión de TIA se abre antes en TIA: convertirla escribe en su carpeta |
| **Contenido** de una librería global o de la del proyecto (`contenido`): copias maestras con lo que contienen y tipos con sus versiones | ✅ | Con filtro |
| **Copiar al PLC** una copia maestra (bloque, carpeta de bloques, UDT, tabla de variables, objeto tecnológico) | ✅ | Las copias maestras que agrupan varios objetos se arrastran en TIA |
| **Instanciar un tipo** (bloque o UDT) con su versión por defecto o una concreta | ✅ | Queda ligado a la librería, como en TIA: el tipo (y los que necesita) pasa a la librería del proyecto. Comprobado con un bloque de la LGF, que compila |
| **Guardar** un bloque, UDT o tabla de variables como copia maestra en la librería del proyecto (`guardar`) | ✅ | |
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
| **Qué hacer con cada error conocido**: los informes de compilación e importación añaden un apartado "Qué hacer" | ✅ | Catálogo hecho solo con mensajes que TIA V17 devolvió de verdad (hardware, llamadas, variables y tipos, importación) |
| **Código limpio** (`codigo_limpio`): FB que usa datos globales, instancia global dentro de un FB, direcciones sin nombre, OB con lógica, bloques y redes largos, redes sin título, bloques sin descripción, parámetros sin comentario, nombres por defecto | ✅ | Dice qué simplificar, sin tocar nada. Los umbrales están en `analisis/codigo_limpio.py` |
| Valores en vivo y búfer de diagnóstico | ❌ | Openness V17 no los da. Ver la sección 11: captura de pantalla del TIA en línea |

## 8. HMI (WinCC Basic / Comfort, p. ej. KTP400 Basic) — `tia_hmi`

Openness V17 maneja las HMI **solo importando/exportando XML**. Los formatos se copiaron de exports reales
de V17 (prototipos neutros en `simaticml/hmi/prototipos`).

| Función | Estado | Notas |
|---|---|---|
| Agregar panel por referencia (`6AV2 123-2DB03-0AX0/17.0.0.0` = KTP400 Basic) | ✅ | |
| Conectar panel y PLC a la misma subred | ✅ | A la subred que ya tenga el PLC; si no tiene, crea `PN/IE_1` |
| **Conexión HMI integrada** (simbólica) | ❌ | Openness V17 no puede crearla. Llega hecha con el panel de la librería base (`tia_hmi_proyecto desde_libreria` + `conectar_plc`, sección 8.1); si no, 1 vez a mano en "Dispositivos y redes" (el MCP explica cómo) |
| **Pantalla inicial** del runtime | ❌ | No expuesta por Openness: llega con el panel de la librería base o se elige 1 vez a mano |
| Listar pantallas, plantillas, tablas de tags, listas de textos | ✅ | Las conexiones integradas no se listan |
| **Leer una pantalla como texto** (objetos, posición, colores, fuente, eventos, animaciones, tags) | ✅ | Para copiar diseños de proyectos anteriores |
| **Generar pantallas** desde JSON: rectángulo, texto, botón (Click/Press/Release: SetBit, ResetBit, InvertBit, ActivateScreen, SetTag), círculo, campo E/S, campo simbólico, fecha/hora, línea | ✅ | Importado y compilado en V17 |
| Animaciones: color por valor (RangeAppearance) y visibilidad | ✅ | Un rango sin color de texto conserva el del objeto (antes tomaba el del fondo y el texto desaparecía) |
| Evento `al_cambiar` en campos de entrada | ✅ | En campos simbólicos: importado y compilado. Un campo de E/S numérico **no admite eventos** al importarlo (TIA: «'Events' is a read-only attribute of type IOField»): se rechaza antes de importar, con el motivo |
| **Leer una lista de textos o de gráficos** (`leer` con `tipo="lista_textos"` o `"lista_graficos"`) | ✅ | Valor → texto o imagen, para reutilizarla en otro proyecto |
| Tamaño de pantalla por panel (`ancho`/`alto`: KTP400 480x272, KTP700/900 800x480) y rectángulos con esquinas redondeadas (`radio_esquina`) | ✅ | |
| Cambiar el modelo de panel (KTP400 → KTP700) | ❌ | Openness V17 no tiene API de "cambiar dispositivo": se hace en TIA (clic derecho → Cambiar dispositivo), conserva conexión y tags |
| Tablas de **tags HMI** (externos simbólicos o internos) | ✅ | Externos: la conexión debe existir — si no, **TIA se cierra** al importarlos; por eso `crear_tags` exige `conexion_confirmada`. Nombres únicos en todas las tablas |
| **Listas de textos** (para campos simbólicos) y **listas de gráficos** (`crear_lista_graficos`, para campos gráficos) | ✅ | Una imagen del proyecto por valor o por rango |
| Textos en todos los idiomas activos del proyecto | ✅ | Evita textos vacíos si el runtime arranca en otro idioma |
| Compilar el panel / exportar todo el panel a XML (también en `aprender`) | ✅ | |
| **Vista previa PNG** de una pantalla (desde JSON o desde el panel) | ✅ | Para revisar diseño y documentar sin abrir TIA |
| Comprobación previa del **número de pantalla** (único por panel) | ✅ | Un import rechazado invalida el proyecto en la sesión: se evita antes |
| Mensajes de error de importación con la **causa real** de TIA | ✅ | |
| Imágenes, barras, interruptores, campos gráficos, elipses, visor de usuarios, teclas de función | ✅ | Sección 8.1 |
| Visor de avisos, de curvas, de recetas y de diagnóstico, navegador, ventana e indicador de avisos, popups | ❌ | Openness V17 no deja colocarlos por XML en un panel Basic (comprobado uno a uno, sección 8.1). Llegan en una pantalla o un panel copiados de la librería (`tia_hmi_proyecto desde_libreria`); la pantalla que los tiene queda protegida (sección 8.1) |
| WinCC Unified, RT Professional | ❌ | Otra API |

## 8.1 HMI completo (v13) — `tia_hmi`, `tia_hmi_proyecto`

Comprobado contra TIA Portal V17 con `scripts/banco_hmi.py`, sobre la copia de un proyecto con un KTP700 Basic y
su conexión HMI: lo marcado ✅ se importó por las herramientas y el panel compiló con **0 errores y 0
advertencias**. Las pantallas leídas a JSON y vueltas a generar salen idénticas a las que exporta TIA (7 de 7
en TIA; 40 de 40 exportaciones reales sin TIA). Tiene además sus pruebas automáticas (`tests/test_hmi_completo.py`).
Última ejecución del banco, con lo nuevo de v16: 111 de 111 pasos.

| Función | Estado | Notas |
|---|---|---|
| Generador por prototipos: cualquier objeto con prototipo, `atributos`, `enlaces`, `propiedades`, `textos`, `capa` | ✅ | Prototipos neutros sacados de exportaciones reales; lo no visto en una exportación sale con aviso |
| Objetos nuevos: barra, visor de gráficos, botón gráfico e invisible, teclas de función, eventos de pantalla | ✅ | Importados y compilados: barra, visor de gráficos, botón con imagen, botón invisible, tecla de función (al pulsar y al soltar) y eventos al abrir y al cerrar la pantalla |
| **Elipse**, **interruptor**, **campo gráfico** y **visor de usuarios** (v16) | ✅ | Prototipos neutros en el servidor: ya no hay que aprenderlos. Interruptor: deslizante, con texto que cambia con el estado o con dos imágenes; escribe la variable él solo y tiene eventos al cambiar, al encender y al apagar; sin textos sale con ON / OFF (sin ellos TIA advierte al compilar). Campo gráfico: una imagen por valor (lista de gráficos) o dos estados con dos imágenes. Una pantalla con todos compila con 0 errores y 0 advertencias y se regenera idéntica |
| **Listas de gráficos** (`crear_lista_graficos`) y su lectura | ✅ | Valores sueltos y rangos; la revisión de diseño avisa si un campo gráfico usa una lista que no existe |
| Objetos con más de una fuente (`fuentes`: título del interruptor, cabecera de una tabla) | ✅ | `fuente` es la del texto; las demás, por su nombre en TIA |
| Polígono, polilínea, deslizador y librería de símbolos **como objetos nativos** | ❌ | TIA los importa y el panel compila, pero no están en la paleta de un panel Basic y la ayuda de Openness V17 ("Object list") no los admite en un Basic. En su lugar, las dos filas siguientes |
| **Dibujos** (`tia_hmi_proyecto dibujar`, v22): símbolos de máquina (motor, bomba, válvula, ventilador, tanque, tolva, cilindro, banda, sensor, engrane, alerta, flecha, palomita, cruz) y figuras propias (polígono, polígono regular, estrella, arco, sector, texto...) como imagen, una por estado | ✅ | Se importan a los gráficos del proyecto y, con `estados`, se crea su lista de gráficos: en la pantalla van con `campo_grafico` o `visor_grafico`. Importados y compilados en KTP700 y KTP400 con 0 errores y 0 advertencias. Falta ver en un panel real cómo pinta la transparencia: dar `fondo` = color de la pantalla la evita |
| **`polilinea` y `poligono` sin relleno** (v22): tuberías y contornos | ✅ | Salen como objetos `linea`; al leer la pantalla vuelven como líneas |
| **Barra** con `orientacion`, `escala`, `paso_escala`, `subdivisiones`, `decimales` y `fondo_barra` (v22) | ✅ | Las cuatro direcciones compilan sin advertencias |
| Visores que Openness V17 no deja crear por XML en un panel Basic | ❌ | Lo que respondió TIA con cada uno: visor de avisos, de curvas, de recetas y de diagnóstico, casilla, grupo de opciones, lista desplegable, botón redondo, ventana de pantalla: clase no admitida; visor de curvas y de recetas de Basic y navegador: no dejan fijar posición ni tamaño y no salen en la exportación; ventana de avisos: tipo no válido en la pantalla; indicador de avisos: "object is not allowed in screen" y **cierra TIA**. Se traen con una pantalla o un panel de la librería |
| **Pantallas con visores, protegidas** (v19): `leer`, `especificacion` y `revisar` avisan cuando una pantalla tiene objetos que Openness no exportó, y no se importa encima de ella | ⏳ | Openness V17 no exporta ni importa en un panel Basic los visores de avisos, de curvas y de recetas ni el navegador: importar encima de la pantalla los borraba sin avisar. Se reconocen por el hueco que dejan en el orden de foco; comprobado sin TIA en 42 pantallas exportadas (41 de corrido y una de avisos con el hueco). Ahora hace falta `sobrescribir`=true, y la bitácora dice lo que se perdió. Límite: el visor que quedó el último del orden de foco no deja huella |
| Funciones de los visores de curvas y de recetas y del navegador (33), `ScreenObjectCursorLeft` y `SimulateSystemKey` (v19) | ❌ | Se rechazan antes de importar, con el motivo: el visor al que apuntan no puede estar en una pantalla importada, y de las otras dos TIA rechazó la forma probada. Se configuran en TIA, en la pantalla que trae el visor. `TraceUserChange` solo vale en el planificador de tareas (ayuda de WinCC), que Openness no ofrece |
| `Logon` y `ShowOperatorNotes` (v19) | ✅ | Forma tomada de la ayuda instalada: `Logon` lleva dos variables (contraseña y usuario) y el parámetro de `ShowOperatorNotes` se llama `Display mode` (la ficha lo nombra distinto en el uso y en su apartado; el catálogo toma el del apartado). Importadas y compiladas en TIA (v22) |
| Animaciones: apariencia por rangos, visibilidad, movimiento horizontal y vertical | ✅ | Con parpadeo; una pantalla con las cuatro compila |
| Textos en varios idiomas y de varias líneas; plantillas (`crear_plantilla`) | ✅ | La pantalla queda enlazada a su plantilla (se lee de vuelta) |
| Funciones de sistema de Basic (`funciones`), leídas de la ayuda de WinCC instalada | ✅ | `funciones` marca cada una y dice dónde vale. De las 98, 56 se importan y compilan: 33 juntas en botones; 5 con un objeto de la misma pantalla o la conexión (cursor y página del visor de usuarios, `SetConnectionMode`); 9 solo en una tecla de función (`GoToHome`, `GoToEnd`, `PageUp`, `PageDown`, `IncreaseFocusedValue`, `DecreaseFocusedValue`, `SetBitWhileKeyPressed`, `PressButton`, `ReleaseButton`); `SimulateTag` solo al abrir la pantalla; 5 piden algo más para compilar (una variable con archivo, una ruta válida, una ventana de avisos); 2 no las tiene el KTP700; y `TraceUserChange` se importa pero no compila en ningún evento probado. Fuera de su sitio el MCP avisa antes de importar. Otras 5 no existen en un panel Basic y se rechazan antes de importar (invalidan el proyecto). Las 37 restantes están sin comprobar: 33 piden un visor de curvas, de recetas o un navegador que Openness no crea, y 4 una forma de argumento sin resolver (`Logon`, `ShowOperatorNotes`, `SimulateSystemKey`, `ScreenObjectCursorLeft`) |
| Función que apunta a **un objeto de la misma pantalla**: `{"objeto": "Nombre"}` | ✅ | El generador lo cambia por la referencia interna del objeto y comprueba que exista; al leer la pantalla vuelve a salir por su nombre |
| `especificacion`: pantalla o plantilla existente → JSON que la regenera igual | ✅ | Dice lo que no pudo convertir. Ida y vuelta idéntica en TIA |
| `aprender_objetos`: prototipos de tipos nuevos desde una pantalla del usuario o un panel exportado | 🧪 | Se guardan en la carpeta de conocimiento, fuera del repo. Ya no hace falta para el interruptor, el campo gráfico, la elipse ni el visor de usuarios. Comprobado sobre un panel sin tipos nuevos. En un panel Basic no queda nada que aprender: Openness admite 15 objetos (su ayuda, "Object list") y el servidor trae prototipo de todos; sirve para un panel Comfort |
| Variables HMI: absolutas, modo de adquisición, escala lineal, valor inicial; `tags_de_db` desde un DB del PLC | ✅ | Una variable de cada tipo importada y compilada: Bool, Byte, Word, DWord, SInt, USInt, Int, UInt, DInt, UDInt, Real, LReal, Time, Char, WChar, String, WString, DTL, Date y Time_Of_Day. Un panel Basic no tiene Time, Char ni String: van como DInt (ms) y WString, igual que hace TIA; Date y Time_Of_Day, como fecha y hora del panel. Los reales llevan su propia codificación. **Elementos de un arreglo**: `"tag_plc": "DB.Lista[2]"`; `tags_de_db` no expande los arreglos y dice cómo pedir cada elemento. LInt se rechaza antes de importar |
| Listas de textos y de gráficos con rangos; lectura y exportación de ciclos, pantalla global y vista general | ✅ | |
| `revisar`, `mapa`, `estilo`: revisión de diseño, navegación y perfil de estilo (panel, JSON o carpeta exportada) | ✅ | Sobre el panel abierto, un JSON o una carpeta exportada (sin TIA) |
| `vista_previa` con `estado`: colores y visibilidad como con las variables en 0 o 1; las imágenes cuyo PNG está en la carpeta salen dibujadas (v22) | ✅ | |
| `juego_base` y `bloque_equipo` (motor, válvula, analógica, PID) | ✅ | Rejillas de 480×272 y 800×480. Las pantallas generadas se importan y compilan |
| No pisar pantallas, plantillas, tablas ni listas que ya estaban sin leerlas (`sobrescribir`) | ✅ | |
| **Guardar antes de cada importación HMI** (v17): un rechazo puede cerrar TIA y llevarse lo que no estaba guardado | ✅ | Solo en el TIA que inició el servidor y solo si hay cambios pendientes; en el TIA del usuario no se guarda nada por él. Queda en la bitácora. Con la reconexión sola, tras un rechazo que cierra TIA el proyecto vuelve como estaba justo antes de esa importación |
| `tia_hmi_proyecto desde_libreria`: panel, grupo PLC + panel, pantalla, plantilla o tabla desde una copia maestra | ✅ | Comprobado con la librería del proyecto: una pantalla, y el **panel entero**, que llega con sus pantallas, variables, conexión HMI y pantalla inicial; le falta solo la subred (`conectar_plc`) y compila con 0 errores. Falta con el usuario: la librería base global hacia un proyecto nuevo y el grupo PLC + panel |
| Idiomas del proyecto, exportar e importar textos para traducir | ✅ | |
| `importar_imagen` a los gráficos del proyecto | ✅ | Con una plantilla neutra incluida en el servidor: ya no hace falta que el proyecto tenga antes una imagen. Las pantallas con las imágenes importadas compilan |
| `avisos`: un bit por aviso, SCL del DB y la función, variables HMI y Excel para el editor de TIA | ⏳ | El plan, el SCL y las variables salen sin TIA. El Excel parte de uno exportado por el usuario y lo importa él: falta esa prueba |
| `captura_simulador`: PNG del simulador del panel | ⏳ | Lo arranca el usuario. Sin simulador abierto lo dice; falta la captura con él abierto |
| Avisos HMI, recetas y usuarios por API | ❌ | Openness V17 no los tiene. Recetas: estructura a mano en el editor; contraseñas, siempre el usuario |

## 9. Aprender de proyectos anteriores — `tia_conocimiento`

| Función | Estado | Notas |
|---|---|---|
| **Aprender** de un `.ap17` (copia) o `.zap17`: se abre la copia, se exporta todo (PLC **y HMI**) y se cierra | ✅ | Nunca se guarda el proyecto (v1 abría en solo lectura y fallaba: corregido en v2) |
| `PERFIL_ESTILO.md`: prefijos y estilo de nombres, estructura, % comentado, instrucciones más usadas, multiinstancia vs DB, árbol de llamadas, redes de ejemplo | ✅ | Claude lo lee antes de programar |
| Exportar el programa (XML + `.scl` + `.txt` legible + UDT + tags) para **versionarlo en Git** | ✅ | `tia_bloques` → `exportar_todo` |
| **Bloques y UDT aprendidos** de un proyecto (`bloques`): clase, lenguaje, número y carpeta | ✅ | Se lee de la carpeta de conocimiento: no necesita TIA |
| **Plantillas propias** (`reutilizar`): llevar al PLC un bloque aprendido (KOP, FUP, SCL o DB) con los UDT, los bloques que llama y los DB que necesita, en orden | ✅ | Por defecto es simulación: muestra el plan. Lo que el PLC ya tiene no se toca; el bloque pedido pasa por la regla de no pisar lo no leído. `nuevo_nombre` y `reemplazos` cambian nombres de bloques, UDT, DB, variables y constantes globales en todo lo traído. Conserva la carpeta y el número que tenía en el proyecto del equipo (si el número está ocupado, el siguiente libre). Avisa de las variables globales que el PLC no tiene y se niega si falta un bloque o UDT que no se aprendió (protegido o inconsistente) |

## 10. Seguridad (por diseño)

- ✅ Solo abre/crea proyectos en **rutas permitidas** (`_copias`, `*/tia_proyecto`, configurable). Si el repo vive en
  una carpeta central (`<central>\mcp\TIA_MCP_V17`), las rutas por defecto son las de esa carpeta.
- ✅ Se niega a tocar un proyecto abierto que no sea copia.
- ✅ Modo **solo lectura** del servidor (`TIA_MCP_SOLO_LECTURA=1`) para diagnosticar sin riesgo.
- ✅ **Red de seguridad de cada sesión** (v12): el proyecto se archiva antes del primer cambio, cada cambio queda en
  la bitácora y lo que ya estaba no se pisa sin leerlo. El servidor solo borra archivos suyos: sus temporales y
  los respaldos automáticos que pasan de 10.
- ✅ **El TIA del usuario no se toca** (v17): el servidor no lo cierra, no termina su proceso ni guarda en él por su
  cuenta. Solo en el TIA que él mismo inició guarda antes de una importación HMI y, si es un TIA sin ventana que
  dejó de responder, termina su proceso (comprobando que ese PID sigue siendo un TIA Portal) para poder reabrir.
- ✅ Las **contraseñas del CPU no pasan por el servidor**: solo puede dejar un CPU sin protección, y solo por decisión
  del usuario. Poner o cambiar una contraseña se hace en TIA. La única clave que usa (v21) es la del usuario web
  de solo lectura: la lee de `TIA_MCP_WEB_CLAVE`, solo viaja en el inicio de sesión HTTPS con la huella del
  certificado confirmada, y no es parámetro de ninguna herramienta ni aparece en respuestas, errores o bitácora.
- ✅ Los atributos de hardware que se pueden cambiar son una **lista cerrada** de los comprobados en TIA real.
- ❌ **Descarga al PLC, ponerlo en línea, escribir o forzar valores, RUN/STOP**: no existen en el MCP y no se
  agregarán. Una prueba automática revisa que el código no contenga ninguna de esas llamadas, y otra (v21) que
  no nombre ningún método de la API web del CPU que no sea de lectura.
- ✅ La observación online **no cambia nada**: mira el TIA que el usuario tiene abierto, no guarda ni cierra su
  proyecto, y ese proyecto nunca pasa a ser el de trabajo del servidor (las herramientas que escriben no lo ven).
- ✅ Las **librerías globales** se abren solo para leer: nunca se guardan, se convierten ni se actualizan (una
  prueba automática lo vigila).
- ✅ En la red real (`tia_dcp`) solo existe **buscar, parpadear, dar el nombre de dispositivo y dar la dirección
  IP**. No se restablece de fábrica y a un CPU no se le cambia nada (una prueba automática lo vigila). El nombre o
  la IP se escriben solo si el equipo responde en ese momento, no es un CPU, el valor es válido, ningún otro equipo
  lo tiene (la IP, tampoco esta PC) y se repite la MAC como confirmación; sin esa confirmación la llamada es una
  simulación. El modo solo lectura del servidor también lo bloquea.

## 11. Observación online, solo lectura — `tia_online`

Para diagnosticar cuando **el usuario ya está en línea** con su TIA Portal (PLCSIM o CPU real). El servidor no
establece ni corta la conexión: si el PLC no está en línea, lo dice y no hace nada más. Desde v21, además, lee
valores de un CPU real por su servidor web, sin TIA (más abajo).

| Función | Estado | Notas |
|---|---|---|
| TIA Portal abiertos (`instancias`): PID, proyecto, cuál es del usuario y cuál del servidor | ✅ | |
| **Estado de conexión** de cada PLC del proyecto del usuario (`estado`): en línea, offline, no alcanzable, protegido, incompatible | ✅ | La 1.ª vez TIA pide permiso para Openness en la ventana del usuario. Comprobado con un S7-1211C real: `en línea` con el usuario conectado y `sin conexión` al desconectarse. Sin ver todavía: no alcanzable, protegido e incompatible |
| **Comparar el proyecto con el PLC** (`comparar`): qué bloques difieren o faltan | 🧪 | Solo con el PLC ya en línea. Responde a "¿está cargado lo último?". Comprobado con el CPU real recién cargado (respuesta: el programa del proyecto y el del PLC son iguales). Falta verlo con un cambio sin cargar |
| **Captura PNG** de la ventana de TIA del usuario (`captura`) | ✅ | Para leer lo que Openness V17 no da: valores de una tabla de observación, una red con Observar, el búfer de diagnóstico. Solo esa ventana, nunca el resto de la pantalla. Con la pantalla de Windows escalada (125 %, 150 %) sale completa y sin margen negro (v15). Comprobada con la ventana de TIA del usuario; con una tabla en línea y sus valores, falta |
| Poner en línea, cargar, forzar, modificar valores, RUN/STOP | ❌ | No existen y no se agregarán |

### Valores en vivo por el servidor web del CPU (v21) — `web_estado`, `web_explorar`, `web_leer`

Lee valores reales de un CPU sin TIA ni conexión en línea, por la API web del CPU (JSON-RPC sobre HTTPS). Vale
para un S7-1200 con firmware V4.5 o posterior (y S7-1500 desde V2.8). PLCSIM no tiene servidor web.

| Función | Estado | Notas |
|---|---|---|
| **Estado** (`web_estado`): versión de la API, modo de operación (RUN/STOP), permisos del usuario web y si se puede leer y explorar | ⏳ | Con un CPU simulado y una conexión HTTPS real en esta PC funciona; falta el CPU real |
| **Explorar** (`web_explorar`): bloques de datos y variables del CPU; con `variable` (un DB o una estructura), sus miembros, con el nombre listo para leer | ⏳ | Igual |
| **Leer** (`web_leer`): valor actual de hasta 50 variables por llamada, por su nombre de TIA (`DB_HMI.Estacion.Marcha`, `PB_Marcha`) | ⏳ | Una variable que no se pudo leer lleva su motivo y no impide leer las demás |
| Escribir un valor, cambiar RUN/STOP, tocar archivos, usuarios o la hora del CPU | ❌ | El código solo conoce ocho métodos de lectura y una prueba impide nombrar cualquier otro |

Protecciones:
- **Usuario de solo lectura obligatorio**: si el usuario web puede escribir variables, cambiar el modo, escribir
  archivos, restaurar, actualizar firmware, cambiar la hora o acusar avisos, se cierra la sesión y no se lee nada.
- **Certificado confirmado**: la primera llamada solo devuelve la huella SHA-256 del certificado del CPU, sin
  enviar usuario ni contraseña; el usuario la compara con la de su navegador y las siguientes llamadas la llevan
  en `huella`. Si el certificado cambia, no se envía nada.
- **Solo red local**: `ip` tiene que ser una dirección IPv4 privada.
- **La contraseña no pasa por la conversación**: se lee de `TIA_MCP_WEB_CLAVE` (usuario en
  `TIA_MCP_WEB_USUARIO`; sin ellas se usa el usuario sin contraseña, `Everybody`).

Lo que le toca al usuario, una vez: en las propiedades del CPU, activar el servidor web, crear en su
administración de usuarios uno que solo pueda leer variables y consultar el diagnóstico, y cargar el hardware;
en Windows, guardar el usuario y la contraseña en esas dos variables de entorno y abrir una sesión nueva. Las
variables que se quieran leer deben tener marcado «Accesible desde HMI/OPC UA/Web API» (viene marcado).

Límites: solo por nombre, no por dirección (`%MW10`). Una estructura completa no se lee de una vez: se exploran
sus miembros. `Time` llega en milisegundos y `Date` en días desde 1990-01-01. Con un antivirus que inspecciona
HTTPS, la huella que se ve (aquí y en el navegador) es la del certificado que el antivirus pone en medio.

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
Npcap). Es lo que hace TIA en "Dispositivos accesibles", "Asignar nombre de dispositivo" y "Asignar dirección
IP". Se usa con el usuario presente.

| Función | Estado | Notas |
|---|---|---|
| Tarjetas de red de la PC (`adaptadores`) | ✅ | No envía nada a la red |
| **Buscar equipos** (`buscar`): nombre de dispositivo, MAC, IP, tipo | ✅ | Probado con un S7-1211C y un KTP400 Basic reales |
| **Comparar el proyecto con la red** (`comparar`): qué equipos están con su nombre, cuáles faltan, cuáles no tienen nombre, nombres repetidos | ⏳ | La comparación está probada con datos simulados |
| **Parpadear** el LED de un equipo (`parpadear`) | ⏳ | Para que el usuario confirme cuál es |
| **Dar el nombre de dispositivo** (`asignar_nombre`) | ✅ | Simulación por defecto. Se ejecuta solo con la MAC repetida, la máquina detenida y la autorización del usuario. Probado en un KTP400 Basic real (sin nombre → nombre, leído de vuelta) |
| **Dar la dirección IP** (`asignar_ip`): IP, máscara y router opcional, guardados en el equipo | ✅ | Para un panel o un equipo nuevo sin IP al que hay que cargarle el proyecto. Mismas protecciones que el nombre; además rechaza una IP que ya tenga otro equipo o esta PC, la dirección de red, la de difusión y 0.0.0.0. Probado en un KTP400 Basic real recién sacado de la caja (sin IP → 192.168.0.2, leída de vuelta, responde al ping) |
| Restablecer de fábrica, cambiar el nombre o la IP de un CPU | ❌ | No existen y no se agregarán: el CPU los recibe del proyecto al cargar |

## 14. Planeado 🗺️

Hallazgos de la tanda de pruebas en TIA real y mejoras que faltan. **Nada de esto está implementado ni probado.**

HMI
- CSV de registros de receta: ni la ayuda instalada ni la documentación del usuario describen su estructura;
  hace falta una exportación real (editor "Recetas" → "Exportar datos de receta"). Solo cubriría los registros:
  la receta y sus elementos no tienen API y se crean en TIA.
- Librería base del usuario (panel con conexión, pantalla inicial, clases de aviso, usuarios y pantallas con
  visores): comprobar el panel y el grupo PLC + panel llevados a un proyecto nuevo.
- `SimulateSystemKey`: falta saber cómo escribe TIA la tecla (hace falta una pantalla exportada que la use).

PLC y proyecto
- Librería global propia del equipo (crearla, publicar versiones, actualizar proyectos): hoy las librerías
  globales solo se abren en solo lectura, y una prueba lo vigila. Cambiarlo necesita la autorización del usuario.
- Accionamiento del eje por PROFIdrive o por salida analógica, y sus encóderes (la documentación de Openness da
  los parámetros; hoy solo se ofrece el tren de pulsos).

## 15. Calidad interna (v17)

Las reglas de `CLAUDE.md` que antes dependían de acordarse ahora las comprueba una herramienta en cada cambio.

| Comprobación | Estado | Cómo se ejecuta |
|---|---|---|
| **Tipos estrictos** (`mypy --strict`) en las capas de Python puro (`simaticml`, `analisis`, `scl`, `catalogo`, desde v20 `especificacion` y desde v21 `vivo`) y en los módulos de la raíz | ✅ 0 avisos (eran 381) | `.venv\Scripts\python -m mypy`. `openness`, `herramientas` y `campo` quedan exentas en `pyproject.toml`: hablan con .NET, con el SDK de MCP o con la red, y pythonnet entrega objetos sin tipo (399 avisos si se les aplicara) |
| **Regla 1** como contrato: solo `openness` importa .NET (`clr`, `System`, `Siemens`, `pythonnet`) | ✅ | `import-linter`, dentro de `pytest` (`tests/test_arquitectura.py`); otra prueba comprueba que el grafo sí ve esas importaciones |
| **Capas** como contrato: `servidor` → `herramientas` → `openness` → `especificacion` (v20) → `analisis`, `scl`, `campo`, `vivo` (v21) → `simaticml`, `catalogo` → `vigilancia`, `seguridad`, `formato`, `configuracion` → `errores`; nadie importa hacia arriba | ✅ | Igual |
| **Regla 2** como contrato: `herramientas` no usa por su cuenta `lxml`, `PIL`, `openpyxl`, `pnio_dcp`, `http`, `ssl` ni `socket` (la lógica vive en las capas de abajo) | ✅ | Igual |
| `CLAUDE.md` del repo: de 27,1 KB a 4,9 KB | ✅ | Las notas de Openness pasaron a `docs\NOTAS_OPENNESS.md` (por tema, se buscan con Grep) y los bancos a `docs\BANCOS.md`: cada sesión que toca el repo carga 22 KB menos |

Métricas base (2026-12-31), para comparar en las versiones siguientes:

| Métrica | Valor |
|---|---|
| Código del servidor | 96 archivos, 15 561 líneas: `simaticml` 6 440, `openness` 4 107, `herramientas` 1 802, `analisis` 1 236, `catalogo` 899, raíz 541, `campo` 356, `scl` 180 |
| Pruebas sin TIA | 315 en 23 archivos (3 666 líneas), 5 s |
| Bancos contra TIA real | 14 guiones (2 879 líneas) |
| `ruff` (E, F, W, I, B, UP, SIM, PL, N, RUF) | 0 avisos en `src`, `tests` y `scripts`; 30 excepciones `noqa` en el código |
| `mypy` estricto | 0 avisos en 58 archivos; 38 exentos (399 avisos si se les aplicara); ningún `type: ignore` |
| Funciones de complejidad mayor que 15 | 8 |
| Funciones de más de 100 líneas | 4, las cuatro en `herramientas` (registran una herramienta con su ayuda) |
| Archivos de más de 1 000 líneas | 1 (`simaticml/hmi/generador.py`, 1 003) |
| Lo que carga cada sesión | 19 herramientas: 45 110 caracteres entre descripciones y esquemas, más 3 561 de instrucciones |
| Respuestas fijas más largas | `tia_instrucciones listar` 12 447 caracteres, `ayuda_kop` 10 516, `tia_hmi ayuda` 5 256 (presupuesto: 40 000) |

## 16. Proyecto completo desde una especificación (v20) — `tia_especificacion`

Un archivo YAML dice **qué** lleva el proyecto (PLC, panel, señales, constantes, bloques, tablas de observación,
variables HMI y pantallas). Se revisa entero sin abrir TIA, se ve el plan y se genera por etapas; cada etapa
compila al terminar. El contenido de cada bloque y de cada pantalla va en el formato que ya usan `tia_programar` y
`tia_hmi`. Ejemplo completo: `ejemplos\estacion\especificacion.yaml` (una estación inventada).

| Acción | Estado | Qué hace |
|---|---|---|
| `ayuda` | ✅ sin TIA | El formato del YAML con un ejemplo |
| `leer_excel` | ✅ sin TIA | Lee la lista de E/S de un `.xlsx` y la devuelve como bloque `senales`. Encuentra sola la fila de cabecera (Nombre, Símbolo, Tag… y Dirección, Address…), admite direcciones sin `%` y los mnemónicos alemanes (E, A) y dice qué filas no pudo leer. El Excel se abre en solo lectura y no se modifica (una prueba lo comprueba byte a byte). La especificación también puede tomar las señales directamente con `excel: {archivo, hoja}` |
| `validar` | ✅ sin TIA | Devuelve **todos** los errores de una vez: claves desconocidas, direcciones que no son de `%I`, `%Q` o `%M`, IP mal escritas, nombres repetidos, fuentes SCL (verificador previo), máquinas de estados, pantallas (el mismo generador que `tia_hmi`) y bloques KOP y FUP (se convierten como al crearlos: nodos, instrucciones y los parámetros de las llamadas a bloques que la propia especificación define antes en KOP, FUP o como máquina de estados). Avisa de señales que comparten memoria y de un DB de instancia cuyo FB no se crea antes |
| `plan` | ✅ sin TIA | Los pasos que se harían, por etapa y en orden. No toca el proyecto |
| `generar` + `etapa` | ⏳ | `hardware` (CPU, módulos, IP, nombre PROFINET, panel en la subred del PLC) → `variables` (tablas de variables, constantes de usuario, tablas de observación) → `programa` (los bloques en el orden escrito: fuente SCL en línea o en archivo, KOP, FUP, máquina de estados, DB de instancia, bloque de un proyecto aprendido) → `hmi` (variables HMI de un DB, pantallas). Cada paso llama al mismo servicio que su herramienta, así que pasa por la red de seguridad (respaldo antes del primer cambio, bitácora, no pisar sin leer). Los bloques se importan sin compilar y la etapa compila una vez al final. Si un paso falla, la etapa se detiene ahí y el error trae el informe de lo que quedó hecho; lo que ya está se salta o se actualiza, así que la etapa se repite tras corregir el YAML |
| `informe` | ✅ | La evidencia: cuántas señales, constantes, bloques, pantallas y tablas HMI de la especificación están en el proyecto, cuáles faltan y el resultado de compilar el software |

Lo que **no** hace, a propósito:

- No crea ni abre el proyecto (`tia_proyecto`) ni lo guarda: eso sigue siendo un paso aparte.
- No decide la protección del CPU. En un CPU nuevo la etapa de hardware termina con el aviso de la compilación;
  la decisión es del usuario (`tia_hardware proteccion`) y después se repite la etapa.
- No crea la conexión HMI. Con `hmi.tablas` la etapa pide `conexion_confirmada=true`: importar variables con una
  conexión que no existe cierra TIA. El panel llega con su conexión desde la librería base o con el paso manual.
- No lleva equipos PROFINET, objetos tecnológicos, plantillas HMI ni listas de textos: se hacen con sus
  herramientas, antes o después de la etapa que los necesita.
- Un bloque que ya estaba en el proyecto antes de la sesión no se pisa sin `sobrescribir=true`.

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
| v14_VerificadoEnTia | Todo lo de v8 a v13 ejecutado contra TIA Portal V17 con bancos por herramientas (`scripts/tanda.py` los encadena; nuevo `scripts/banco_hmi.py`) y corregido lo que falló. Tablas de observación con el formato que acepta TIA, y sin recorrer las inconsistentes (cerraba TIA). HMI: funciones de sistema marcadas como comprobadas, inexistentes en un panel Basic o no válidas en un botón; el botón que abre su propia pantalla ya no sale como error en la revisión; campo de E/S sin eventos; una variable de cada tipo (los reales con su codificación; Time, Char y String como los guarda el panel); importar imagen; panel entero desde una copia maestra y `conectar_plc` a la subred que ya tiene el PLC. Errores de TIA con su causa completa. Al desconectar un TIA con ventana se avisa de que sigue abierto. Pruebas automáticas propias del HMI (`tests/test_hmi_completo.py`). `tia_dcp`: acción nueva `asignar_ip` (IP, máscara y router a un equipo real que no sea un CPU, como un panel nuevo; simulación por defecto y las mismas protecciones que el nombre); buscar, dar el nombre y dar la IP probados con un S7-1211C y un KTP400 Basic reales |
| v15_PaletaKopYOnline | KOP: 29 cajas nuevas (comparación de tipos y de punteros, Variant, serializar, GATHER / SCATTER, límites de arreglo, FieldRead / FieldWrite, control del programa y tiempo de ejecución) y los saltos múltiples `JMP_LIST` y `SWITCH`. Con ellas se generan las 128 instrucciones básicas de S7-1200 que existen en KOP, todas importadas y compiladas en TIA V17 (99 cajas y 32 casos de elementos). El lector KOP entiende los saltos nuevos. `tia_online` probado con un S7-1211C real y el usuario en línea: estado en línea y sin conexión, comparación sin diferencias y captura de su ventana, que ya sale completa con la pantalla de Windows escalada |
| v16_HmiObjetosYFunciones | HMI para paneles Basic: objetos nuevos (elipse, interruptor en sus tres modos, campo gráfico con lista o de dos estados, visor de usuarios), `crear_lista_graficos`, funciones de sistema que apuntan a un objeto de la misma pantalla (`{"objeto": "Nombre"}`), las funciones que solo valen en una tecla de función o al abrir la pantalla con su aviso de dónde van, variables Date, Time_Of_Day y WChar y elementos de arreglo, `importar_imagen` sin imagen previa en el proyecto, varias fuentes por objeto (`fuentes`), lectura de listas de gráficos y su comprobación en la revisión de diseño. Comprobado uno a uno qué visores no deja crear Openness V17 en un panel Basic. Banco HMI en TIA V17: 111 de 111 pasos, 0 errores y 0 advertencias |
| v17_CalidadInterna | Calidad interna (sección 15): tipos estrictos en las capas de Python puro (de 381 avisos a 0), las reglas 1 y 2 de arquitectura convertidas en contratos que pasan con las pruebas, métricas base y `CLAUDE.md` de 27 KB a 4,9 KB (notas a `docs\`). Robustez: presupuesto de tamaño por respuesta, reconexión sola cuando TIA se cierra, `cerrar` y `desconectar` que no fallan si TIA ya no está, y guardar antes de cada importación HMI. Al anotar los tipos aparecieron casos sin tratar que ahora dan un mensaje claro (pantalla sin lista de objetos, rama de un paralelo que cierra el escalón, prototipo HMI incompleto) |
| v18_PlaneadoPlc | Constantes de usuario (`tia_tags`: `constantes`, `crear_constantes`, `borrar_constante`). Eje de posicionamiento con accionamiento por tren de pulsos (`tia_tecnologia generador_pulsos`). Saltos en FUP con sus casos de banco. Plantillas propias: `tia_conocimiento bloques` y `reutilizar` llevan a otro proyecto un bloque aprendido con todo lo que necesita y con los nombres cambiados. Todo con pruebas sin TIA (334 en 25 archivos); su prueba en TIA real queda para la tanda final. Lo que carga cada sesión pasa de 45 110 a 47 336 caracteres |
| v19_PlaneadoHmi | Pantallas con visores protegidas: Openness V17 no exporta ni importa en un panel Basic los visores de avisos, de curvas y de recetas ni el navegador, así que importar encima de una pantalla que los tenía los borraba sin avisar; ahora `leer`, `especificacion` y `revisar` lo dicen, la importación se detiene y `desde_libreria` avisa al copiar una pantalla así. Funciones de sistema: las 33 de visores, `ScreenObjectCursorLeft` y `SimulateSystemKey` se rechazan antes de importar con su motivo; `Logon` y `ShowOperatorNotes` toman su forma de la ayuda; `TraceUserChange` dice dónde vale. Cerrado con la ayuda de Openness ("Object list"): en un Basic admite 15 objetos y el servidor los tiene todos; polígono, polilínea, deslizador y librería de símbolos no se ofrecen. Banco HMI: `--pantalla` (base con KTP400) y `--funciones-pendientes`. Recortado: el CSV de recetas, sin estructura documentada ni exportación real. 340 pruebas sin TIA en 26 archivos; sin probar aún en TIA real |
| v20_ProyectoDesdeEspecificacion | Herramienta nueva `tia_especificacion` (sección 16): un archivo YAML describe el proyecto entero (PLC, panel, señales, constantes, bloques, tablas de observación, variables HMI y pantallas); `leer_excel` saca las señales de la lista de E/S sin modificarla, `validar` devuelve todos los errores sin abrir TIA, `plan` enseña los pasos y `generar` hace cada etapa (hardware → variables → programa → hmi) con la red de seguridad de siempre y compilando al terminar; `informe` da la evidencia. Paquete puro `especificacion` (capa nueva en los contratos, tipos estrictos), dependencia nueva `pyyaml`, ejemplo en `ejemplos\estacion` y banco `banco_especificacion.py`. 351 pruebas sin TIA en 27 archivos. Sin ejecutar todavía contra TIA real |
| v21_ValoresEnVivo | `tia_online` lee valores de un CPU real por su servidor web, sin TIA: `web_estado`, `web_explorar` y `web_leer` (sección 11). Paquete nuevo `vivo` (Python puro, tipos estrictos, capa en los contratos; sin dependencias nuevas). Solo lectura por diseño: el código conoce ocho métodos de la API web y una prueba impide nombrar cualquier otro; un usuario web que pueda escribir o cambiar el modo se rechaza; la conexión HTTPS va atada a la huella del certificado que el usuario confirmó; la contraseña se lee de una variable de entorno y nunca es un parámetro. 362 pruebas sin TIA en 28 archivos y un ensayo con HTTPS real contra un CPU simulado en esta PC; **falta la prueba con el CPU real**. Lo que carga cada sesión pasa de 49 568 a 51 232 caracteres |
| v22_DibujosHmiYTandaTia | HMI: dibujos con estados (`tia_hmi_proyecto dibujar`), polilínea y contorno de polígono con líneas nativas, barra con orientación y escala, y vista previa con las imágenes. Tanda en TIA real de v17 a v20, con tres fallos corregidos: la reconexión no iniciaba otro TIA si el anterior todavía se estaba cerrando ("Acceso denegado"); TIA guarda sin protestar una constante cuyo valor no es de su tipo, y ahora se rechaza antes; compilar cambiaba la fecha de los bloques y repetir una etapa de `tia_especificacion` se negaba por un cambio ajeno que no existía |

## Pendiente de prueba en TIA real

La tanda de pruebas de v8 a v13 contra TIA Portal V17 se ejecutó el 2026-12-29 con los bancos por herramientas
(`scripts\tanda.py`; CPU 1214C con firmware 4.5 y KTP700 Basic): hardware 49 de 49 pasos, diagnóstico 18 de 18,
tecnología y librerías 47 de 47, robustez 25 de 25 y HMI 91 de 91. Lo que salió mal se corrigió y se repitió.
El 2026-12-30 se repitieron el banco de instrucciones KOP (99 cajas y 32 casos de elementos, v15) y el de HMI con
lo nuevo de v16 (111 de 111 pasos).

Lo que sigue marcado con ⏳ está implementado y pasa las pruebas automáticas, pero **necesita al usuario presente**
(un PLC en línea, un equipo real o algo que solo se hace en la ventana de TIA):

| Versión | Qué falta probar | Cómo |
|---|---|---|
| v9 | `tia_online`: los estados no alcanzable, protegido e incompatible; comparar con un cambio sin cargar; y la captura de una tabla de observación con valores (el 2026-12-30 se comprobaron en línea, sin conexión y la comparación sin diferencias con un S7-1211C real) | El usuario abre su TIA, pone en línea (PLCSIM o CPU) y pide el diagnóstico con la tabla a la vista |
| v10 | `tia_trace` con una medición real exportada de TIA (ajustar el lector a su formato exacto) | El usuario registra un Trace, lo exporta a CSV y se analiza |
| v10 | `tia_dcp` con equipos reales: comparar con el proyecto y parpadear (buscar, dar el nombre y dar la IP ya se probaron el 2026-12-30) | Con el usuario y un equipo PROFINET, máquina detenida |
| v12 | No cambiar ni cerrar un proyecto abierto en el TIA del usuario que tenga cambios suyos sin guardar | Con el TIA del usuario abierto en una copia modificada |
| v16 | Interruptor, campo gráfico, elipse, visor de usuarios y funciones de tecla **cargados en un panel real** (en TIA importan y compilan; falta verlos funcionar) | El usuario carga una pantalla de prueba en su KTP y dice lo que ve |
| v13 | Excel de avisos en el editor de TIA; captura del simulador del panel; librería base global llevada a un proyecto nuevo (panel y grupo PLC + panel) | Con el usuario: exporta una vez el Excel de avisos, arranca el simulador y prepara la librería base |

La **tanda de v17 a v20** se ejecutó el 2026-12-31: robustez 31 de 31, diagnóstico 26 de 26, tecnología 51 de 51,
especificación 16 de 16, hardware 49 de 49, HMI en KTP700 124 de 124 (127 de 127 con las funciones pendientes),
HMI en KTP400 124 de 124, saltos en FUP 6 de 6 y la prueba punta a punta con las plantillas propias. Los tres fallos que
salieron se corrigieron y su banco se repitió.

Lo que queda de esas versiones:

| Versión | Qué falta probar | Cómo |
|---|---|---|
| v19 | Pantallas con visores: una pantalla generada no da falsos avisos; las del proyecto base que tengan un visor se reconocen y no se pisan aunque se hayan leído | `scripts\tanda.py "hmi --base <carpeta>"`, con un proyecto base que tenga una pantalla con visor de avisos |
| v20 | Etapa `hmi` completa (variables de un DB y pantallas que las usan) en un panel con conexión HMI | Con un proyecto base que traiga el panel con su conexión: se hará con la primera máquina generada desde un Excel del usuario |
| v21 | Valores en vivo con un CPU real: la huella coincide con la del navegador, `web_estado` da el modo y los permisos, `web_explorar` lista DB y variables, `web_leer` da los valores (uno y varios de una vez), un usuario con permiso de escritura se rechaza | Con el usuario presente y su S7-1211C: él activa el servidor web, crea el usuario de solo lectura y carga; después, `tia_online` desde una sesión. El paso sin CPU va en `scripts\tanda.py diagnostico` |

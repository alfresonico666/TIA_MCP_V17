# CLAUDE.md – TIA_MCP_V17

Servidor MCP en Python (SDK `mcp` 2.x, `MCPServer`) + pythonnet sobre TIA Portal V17 Openness.
Usuario: programador PLC Siemens. Responder **en español** y explicar paso a paso.

## Comandos
- Pruebas offline: `.venv\Scripts\python -m pytest`
- Linter: `.venv\Scripts\ruff check src tests`
- Verificar instalación: `.venv\Scripts\python -m tia_mcp --verificar`
- Prueba en vivo con TIA: `.venv\Scripts\python scripts\prueba_en_vivo.py [--interfaz]`
- Banco de instrucciones KOP (importa y compila cada una en TIA): `.venv\Scripts\python scripts\banco_instrucciones.py`
  (`--solo A,B` un subconjunto; `--variantes` y `--sondas` para descubrir formatos nuevos)
- Banco FUP (32 patrones): `.venv\Scripts\python scripts\banco_fup.py`
- Banco SCL de instrucciones de librería (una llamada por instrucción): `.venv\Scripts\python
  scripts\banco_scl_instrucciones.py` (`--solo A,B`, `--fallidas`, `--simular`)
- Banco de ejemplos en Markdown (bloques SCL y JSON): `.venv\Scripts\python scripts\banco_plantillas.py <archivo.md>`
- Banco de hardware (CPU + módulo + panel + equipo GSDML, por las herramientas): `.venv\Scripts\python
  scripts\banco_hardware.py`
- Banco de tecnología y librerías (PID y eje sin versión, parámetros de cada tipo, librería del proyecto y, con
  `--libreria <archivo .al17>`, una global en solo lectura): `.venv\Scripts\python scripts\banco_tecnologia.py`
- Banco de robustez (respaldo antes del primer cambio, bitácora, no pisar un bloque sin leerlo, desconectar con
  cambios sin guardar): `.venv\Scripts\python scripts\banco_robustez.py`
- Banco de diagnóstico (errores conocidos, código limpio, tablas de observación, `tia_online` sin PLC):
  `.venv\Scripts\python scripts\banco_diagnostico.py [--interfaz]`
- Banco de HMI (variables de cada tipo y elementos de arreglo, listas de textos y de gráficos, pantallas con cada
  objeto, animación y evento, funciones de tecla y con un objeto de la pantalla, plantilla, juego base, textos e
  idiomas, imágenes, funciones de sistema comprobadas, copias maestras, no pisar lo que ya estaba):
  `.venv\Scripts\python scripts\banco_hmi.py --base <carpeta de un proyecto con panel y conexión HMI>`. El
  proyecto base solo se lee (se copia a `.pruebas`). `--sondear-funciones` es lento y solo hace falta para
  descubrir qué funciones acepta TIA.
- **Varios bancos de una vez**: `.venv\Scripts\python scripts\tanda.py hardware diagnostico "tecnologia
  --libreria <.al17>" robustez "hmi --base <carpeta>"`. Los ejecuta uno tras otro, deja el registro de cada uno en
  `.pruebas\tanda_<banco>.log` e imprime solo el total y los pasos que fallan.
- Los bancos abren su propia instancia de TIA **sin interfaz**: no hace falta que el usuario abra TIA. **Uno a la
  vez** (comprobar que no haya `Siemens.Automation.Portal` iniciado por otro banco).
  Los nuevos comparten `scripts\banco_comun.py` (clase `Banco`: un paso = una herramienta + lo que debe responder).
- Forma de trabajo con TIA real: lanzar la tanda en segundo plano, leer solo los fallos, corregir y repetir solo el
  banco afectado. Para una función nueva: una prueba sin TIA en `tests\` y **un paso** en el banco de su tema; no
  se crea un banco por función.
- Ante un error o un formato que TIA rechaza: **primero investigar la causa** (una exportación hecha por TIA, la
  ayuda instalada, los nombres dentro de los binarios de TIA, el manual de Openness, foros) y solo después probar.
  Con la hipótesis hecha, una sonda temporal fuera del repo la confirma con una sola importación y la causa exacta
  que devuelve TIA. Ir probando variantes a ciegas sale caro: cada rechazo en HMI cierra TIA.
- Lo que aún no se ha ejecutado contra TIA real se marca ⏳ en `CAPACIDADES.md` y se anota en su tabla "Pendiente
  de prueba en TIA real". Las pruebas offline y el linter van en cada cambio.

## Reglas de arquitectura
1. Solo `src/tia_mcp/openness/` importa .NET/Openness. `simaticml/`, `analisis/`, `scl/` son Python puro y llevan pruebas.
2. `herramientas/` es una capa delgada: valida parámetros, llama servicios, formatea texto. Sin lógica de negocio.
3. Toda llamada a Openness pasa por `EjecutorTia` (un solo hilo STA). Nunca llamar Openness desde otro hilo.
4. Nada de `print` en el servidor: stdout es el canal MCP. Logging a stderr.
5. Errores esperables = subclases de `ErrorTia` con mensaje accionable en español.
6. Nuevas instrucciones KOP: definirlas en `simaticml/kop/instrucciones.py` y pasarlas por el banco; solo cuenta
   como verificada la que importa y compila en TIA (`verificacion_v17.json`; una prueba lo exige).
7. Actualizar `CAPACIDADES.md` con cada función nueva o limitación descubierta.
8. El texto de la ayuda de TIA se lee de la instalación al momento (`catalogo/ayuda.py`): nunca se copia al
   repositorio. `verificacion_scl_v17.json` solo guarda estado, mensaje del compilador y la referencia de la página.

## Seguridad (no negociable)
- Nunca agregar descarga al PLC, conexión a un PLC, forzado, escritura de valores ni RUN/STOP.
  `tests/test_online_observacion.py` falla si el código contiene esas llamadas de Openness.
- `tia_online` solo **mira** el TIA del usuario cuando él ya está en línea: no pone en línea, no desconecta, no
  guarda ni cierra su proyecto, y ese proyecto nunca queda como proyecto de trabajo (`online.observar`).
- Tablas de observación: solo observar. Nada de valores de modificación ni tablas de forzado.
- Red real (`campo/dcp.py`): solo buscar, parpadear, dar el nombre de dispositivo y dar la dirección IP (esta
  última la pidió el usuario el 2026-12-30 para no configurar a mano los paneles nuevos). Nunca añadir restablecer
  de fábrica ni escritura a un CPU, y la IP solo se escribe desde `asignar_ip`, que pasa por `plan_ip`
  (`tests/test_dcp.py` lo vigila). Nombre e IP se escriben solo con la MAC confirmada; sin confirmación es
  simulación. Ninguna prueba automática envía tramas a la red, y los bancos tampoco: DCP se prueba con el usuario
  presente.
- Librerías globales (`openness/librerias.py`): solo `OpenMode.ReadOnly`. Nunca guardar, convertir
  (`OpenWithUpgrade`), archivar ni actualizar una librería (`tests/test_tecnologia_librerias.py` lo vigila). Su
  ruta llega como parámetro: no se escribe en el repo.
- Red de seguridad de la sesión (`vigilancia.py` las reglas, `openness/vigilar.py` el lado TIA): toda herramienta
  que cambia el proyecto llama antes a `ctx.exigir_escritura()` (archiva antes del primer cambio y hace que la
  llamada quede en la bitácora); las que escriben en otra parte, `exigir_escritura(cambia_proyecto=False)`. Todo
  lo que importa bloques pasa por `Programador._importar`, que no pisa lo que ya estaba sin haberse leído; borrar
  un bloque o un UDT pide lo mismo (`vigilar.exigir_sobrescribibles`). El servidor solo borra archivos suyos
  (temporales y respaldos automáticos sobrantes); nunca un archivo del usuario.
- Las contraseñas no pasan por el servidor: `proteccion` solo deja un CPU sin protección, por decisión del usuario.
- Atributos de hardware: solo se cambian los de `atributos.COMPROBADOS` (cambiados y leídos de vuelta en TIA real).
- Nombres de GSDML instalados en esta PC (archivo, fabricante, módulos): nunca en el repo, las pruebas ni las notas.
- Solo abrir/crear proyectos en rutas permitidas (`seguridad.GuardiaRutas`).
- Nunca subir a GitHub proyectos `.ap17/.zap17`, `.pruebas/` ni exportaciones de clientes.

## Versiones
Tag git + GitHub Release `vN_DescripcionSinEspaciosNiAcentos` (ej. `v1_ServidorMCPBase`).

## Notas Openness V17 (aprendidas)
- No hay API de CrossReference: se calcula en `analisis/referencias.py`.
- `GenerateOptions.None` → `getattr(GenerateOptions, "None")` en Python.
- Export no sobrescribe: borrar el archivo antes. Bloques inconsistentes no se exportan: compilar antes.
- PContact/NContact usan el pin `pre` (no `in`). Temporizadores/contadores/PID son `<Part Version=..>` con `<Instance>`.
- El XSD no valida nombres de instrucción ni de pines: solo la importación. TIA responde con la causa exacta
  ("An instruction with the name 'X' cannot be found", "connection named 'p' ... does not exist", "TemplateValue ...
  is missing/invalid"), y eso sirve para descubrir formatos: ROL/ROR = `Rl`/`Rr`, NOT_OK = `NOK`, SET_BF/RESET_BF =
  `SBitfield`/`RBitfield` con flujo por `en`, MIN/MAX/LIMIT/SEL = plantilla `value_type`, DECO = `value_type` +
  `return_type`, ENCO = `src_type`, saltos = pin `label` + `<Labels><LabelDeclaration>` en la red destino,
  bobinas CoilTON/TP/TOF/TONR = `time_type` + pines `operand`/`value`, PtCoil = `operand`/`pt`.
- Cajas de v15, con el formato que aceptó TIA: `IS_NULL` / `NOT_NULL` / `IS_ARRAY` (flujo `pre` → `out`, entrada
  `operand`, plantilla `var_type` = Variant); `EQ_Type` / `NE_Type` / `EQ_ElemType` / `NE_ElemType` (`in1`, `in2`,
  plantillas `in1_type` + `in2_type` = Variant; `in2` es una variable del tipo a comparar: un nombre de tipo da
  'Tag "Int" not defined'); `EQ_TypeOfDB` / `NE_TypeOfDB` (`in1_type` = DB_ANY, `in2_type` = Int; `in2` es un tipo
  de sistema y va como `<Access Scope="SystemType">`); `GetError` (salida `error`), `GetErrorID` (`id`), `Runtime`
  (`mem` → `ret_val`); `GATHER` / `SCATTER` y sus `_BLK` llevan `DisabledENO="false"` escrito y plantillas
  `src_type` + `dest_type` (las `_BLK`, además `count_type` = UInt); `Serialize` / `Deserialize` 2.2 (`src_type` +
  `dest_type` = Variant); `VariantGet` / `VariantPut` (`src_type` + `dst_type`; en VariantPut `dst` es entrada);
  `FieldRead` / `FieldWrite` (`SrcType`).
- Saltos múltiples: `JmpList` = pin `k`, plantilla `Card`, salidas `dest0..N` hacia `<Access Scope="Label">`.
  `Switch` = `k`, `case0..N`, `dest0..N` y `else` (obligatoria), plantillas `Card`, `CASEn` (`Type="Operation"`:
  EQ, NE, GT, GE, LT, LE) y `SrcType`. Los dos piden al menos 2 salidas ("At least two non-Boolean inputs are
  necessary").
- Operaciones básicas: sin `Version`, `DisabledENO="true"` como las inserta TIA (SEL/MUX/DEMUX no lo admiten) y
  pines sin usar sin cable; las de librería llevan `<OpenCon>` en los pines de datos libres.
- Literales hexadecimales (`16#FF`) van como `LiteralConstant` con tipo Byte/Word/DWord, no como `TypedConstant`.
- FUP (`simaticml/kop/fup.py`, mismo modelo JSON que KOP): sin `Powerrail` ni `Contact`; AND = parte `A`, OR = `O`
  (plantilla `Card`, pines `in1..inN`/`out`); el operando va directo al pin. Negación de un operando =
  `<Negated Name="pin"/>` en la parte que lo consume; negación de la salida de una caja = `<Negated>` en el pin de
  salida de la parte ORIGEN (en el destino TIA responde "The negation is misplaced"). `EN` sin condición = `<OpenCon>`;
  entrada de flujo sin condición (IN de un TON, entrada de una bobina) = constante `TRUE`. El lenguaje de un bloque
  no se cambia por API (`ProgrammingLanguage` es de solo lectura) ni reetiquetando XML de KOP.
- La cultura de edición se lee del proyecto (`cultura_edicion`): fijar `es-ES` hace que TIA rechace la importación.
- Ayuda instalada (`Help\en-US\Prog*.zip`, solo en inglés): una página `.htm` por instrucción, título
  `NOMBRE: descripción (S7-1200, S7-1500)`; otras llevan `Description of NOMBRE`, `Input parameters of NOMBRE Vn` o,
  en los bloques SINAMICS, `Input interface of the NOMBRE`. La interfaz es la PRIMERA tabla con columna
  `Declaration`; las siguientes son variantes o estructuras. Varias versiones de una instrucción = varias páginas:
  el banco SCL compila cada una y anota cuál acepta la CPU.
- SCL con instrucciones de librería: instancia sin atributos (`Inst : RDREC;`); en una función el valor devuelto es
  el parámetro `Return` o `RET_VAL`. TIA dice qué corregir: "The formal parameter 'X' is invalid" (esa versión no
  lo tiene) y "Data type T is not allowed here" (REMOTE, MB_BASE, USS_BASE, TO_...: solo como parámetro del bloque).
- SCL: "might not be initialized" solo se evita con una escritura incondicional antes de leer la salida (estado en
  Static y una sola asignación al final). Un FC que asigna su retorno solo dentro de un IF sin ELSE no compila.
- Scripts que se redirigen a archivo: fijar stdout en UTF-8 (Windows usa cp1252 y falla con → o ←).
- OB nuevos de usuario: número libre ≥ 123 (o el fijo del tipo, p. ej. OB30 alarma cíclica); otro número da
  "'101' is not a valid OB number". Clases válidas en S7-1200 FW 4.5: `simaticml/ob.py` (cada una importada en
  TIA). `ProgrammingError`, `IOAccessError`, `MC-Servo` y `MC-Interpolator` se rechazan ("Cannot create an
  organization block of type"). Una fuente SCL `ORGANIZATION_BLOCK` crea siempre un OB de ciclo; sobre un OB
  existente conserva clase, número y `CyclicTime`. Por eso `crear_ob` importa primero un OB vacío en SCL.
  `CyclicTime` y `PhaseOffset` van en milisegundos y se escriben con `atributos.poner`.
- **Enteros en `SetAttribute`: pythonnet entrega un `int` de Python a un parámetro `object` como `PyInt` y TIA se
  cierra** ("Access to a disposed object"). Se construye el valor con el tipo .NET exacto del atributo
  (`System.Int32(v)`, `System.UInt32(v)`...): `atributos.poner` lo hace. `bool` y `str` pasan bien, y las
  propiedades tipadas (`direccion.StartAddress = n`) también. El tipo se lee sin pasar por Python:
  `Type.GetTypeArray(Enumerable.ToArray[Object](obj.GetAttributes(...)))`.
- Catálogo: `Project.HwUtilities` → `FindModuleTypes("OrderNumber:<ref completa>")` da las versiones; un
  fragmento de referencia falla. `GetPlugLocations()` y `CanPlugNew(id, nombre, pos)` dicen dónde cabe un módulo;
  la Signal Board se enchufa en el ítem de la CPU, no en el bastidor.
- Equipo GSDML: dispositivo → bastidor (`/R/`) → cabecera (`/DAP/`) → módulos (`/M/`) con submódulos (`/SM/`).
  Los módulos con `UsedInSlots` vienen puestos y se pueden quitar. Las direcciones aparecen al asignar el equipo
  a un sistema IO. En un dispositivo IO la máscara y el router son de solo lectura (los da el controlador).
  Renombrar el dispositivo no renombra su cabecera, y el nombre PROFINET automático sale de la cabecera.
- CPU FW 4.5 creado por Openness: el hardware no compila ("Password must not be empty" y dos más) hasta
  decidir la protección: `PlcMasterSecretConfigurator.Unprotect()` + `PlcAccessLevelProvider` en `FullAccess`
  deja 0 errores y 1 advertencia. Compilar solo el software no lo exige.
- Propiedades del CPU que Openness V17 NO expone: marcas de sistema y de ciclo, arranque, tiempo de ciclo,
  filtros de entrada, activación de HSC y PTO. Los canales solo muestran dirección y tamaño.
- Compilar un panel recién creado: "No start screen defined" (paso manual conocido).
- Proyecto abierto en SOLO LECTURA (Secondary): **no permite Export** ("not permitted in a read-only context").
  Para leer/aprender se abre la COPIA en modo normal y se cierra sin guardar.
- Lector KOP: memoriza la expresión de cada pin (`flgnet._memoria`); sin eso, redes con ramas compartidas tardan
  tiempo exponencial (un bloque de un proyecto real colgaba el servidor).
- HMI (Siemens.Engineering.Hmi.dll): todo por XML Import/Export. **No** se puede crear la conexión HMI integrada ni
  elegir la pantalla inicial (1 vez a mano; usar proyecto/plantilla base). Tags externos exigen que la conexión
  exista. Nombres de tags HMI únicos en TODAS las tablas. Un import fallido puede invalidar el proyecto en la sesión.
  Sin pretty_print en XML HMI (TIA muestra los espacios dentro de <body><p>).
- KTP400 Basic: `6AV2 123-2DB03-0AX0/17.0.0.0`. Basic no admite por Openness: visores (avisos, curvas, recetas,
  diagnóstico), navegador ni popups; ver "HMI v16" más abajo.
- Si el usuario tiene TIA abierto trabajando, conectar con `nueva_instancia=true` para no interferir.
- Online: el estado está en el servicio `OnlineProvider` de un ítem del dispositivo (`Offline`, `Connecting`,
  `Online`, `Incompatible`, `NotReachable`, `Protected`, `Disconnecting`). Comprobados con un S7-1211C real y el
  usuario en línea: `Online`, `Offline`, la lista de instancias (`TiaPortal.GetProcesses`) y
  `PlcSoftware.CompareToOnline()` (árbol de `CompareResultElement`: `LeftName`, `RightName`, `ComparisonResult`,
  `DetailedInformation`, `Elements`) con el programa recién cargado, sin diferencias. **Falta**: verlo con
  diferencias y los estados `NotReachable`, `Protected` e `Incompatible`. Openness no da valores en vivo ni el
  búfer de diagnóstico: para eso está la captura de la ventana (`openness/ventana.py`, PrintWindow; no usa
  Openness). TIA no se adapta a la escala de pantalla de Windows: la ventana se mide con su mismo contexto de DPI
  (`SetThreadDpiAwarenessContext`); medida en píxeles reales, la imagen sale con el dibujo en una esquina y el
  resto en negro.
- Un TIA iniciado **con interfaz** no se cierra con `Dispose()`: la ventana queda abierta (sin interfaz sí se
  cierra). `desconectar` lo dice, y el banco que usa `--interfaz` cierra el suyo por su PID.
- Tablas de observación: `PlcSoftware.WatchAndForceTableGroup.WatchTables`; las propiedades de una entrada
  (`Name`, `Address`, `DisplayFormat`...) son de solo lectura, así que la tabla se crea importando XML
  (`simaticml/observacion.py`). Formato comprobado: cada entrada lleva `Address` (solo si no hay nombre),
  `DisplayFormat`, `MonitorTrigger` y `Name`; con el nombre TIA resuelve dirección y formato. `ModifyIntention` es
  de solo lectura: con él TIA rechaza la tabla (y además sería un valor de modificación: no se escribe nunca).
  **Cierran TIA**: `Entries.Create()` y recorrer las entradas de una tabla inconsistente (pasa al importar una
  tabla vacía como primera tabla del PLC). Por eso se mira `IsConsistent` antes de recorrer y nunca se importa una
  tabla sin entradas.
- Objetos tecnológicos: `TechnologicalObjects.Create(nombre, tipo, Version)`; la versión válida depende del
  firmware y Openness no la dice, así que `crear` prueba las del catálogo de la más nueva a la más antigua
  (firmware 4.5: PID_Compact V2.3, eje y tabla de órdenes V8.0).
  `TechnologicalParameter.Value` es `object`: el valor se convierte al tipo .NET exacto (`atributos.valor_net`),
  igual que en `SetAttribute`. Algunos parámetros los calcula TIA y no se escriben ("'set_Value' is not supported
  ... The property 'Value' is read-only"). Un eje recién creado no compila ("No pulse generator selected") y
  arrastra ese error a la compilación del PLC entero. S7-1200 no tiene objeto tecnológico de contaje ni avisos de
  programa.
- Librerías (comprobado con la del proyecto y con una global en solo lectura): `TiaPortal.GlobalLibraries`
  (`GetGlobalLibraryInfos`, `Open(FileInfo, OpenMode)`), `Project.ProjectLibrary`; cada una con `MasterCopyFolder`
  y `TypeFolder`. Al PLC: `Blocks.CreateFrom(MasterCopy | CodeBlockLibraryTypeVersion)`, `Types.CreateFrom(MasterCopy
  | PlcTypeLibraryTypeVersion)`, `Groups.CreateFrom(MasterCopy)`, `TagTables.CreateFrom(MasterCopy)`. Una copia
  maestra dice lo que lleva en `ContentDescriptions` (`ContentName`, `ContentType`); el `ContentType` de un equipo
  entero es `DeviceImpl` (se le quita el `Impl`). Instanciar un tipo de una librería global lo añade a la librería
  del proyecto. Como todo Openness, `ProjectLibrary` solo se toca desde el hilo STA: fuera de él responde
  "Cross-thread operation is not valid in Openness within STA".
- Robustez (comprobado): el respaldo usa `Project.Archive` antes del primer cambio, cuando el proyecto aún no
  tiene cambios sin guardar; si TIA se niega, no se cambia nada y el mensaje pide guardar y repetir. La fecha de
  cambio de un bloque o UDT es el atributo `ModifiedDate` (se guarda como texto y solo se compara consigo misma);
  si un objeto no la da, basta con haberlo leído. `Project.IsModified` dice si hay cambios sin guardar. Los bancos
  antiguos llaman a `Programador` directamente y crean proyectos nuevos: no pasan por esta red.
- Mensajes de error de TIA: la causa real suele venir en la segunda línea o en la `InnerException`
  (`proyecto.detalle_error` las junta, sin la pila).
- Trace: Openness V17 no los expone. `analisis/trace.py` lee el CSV exportado detectando el formato (falta
  ajustarlo con una medición real). Una señal llamada `Tiempo_…` no es el eje de tiempo: la columna de tiempo es la
  que está al principio o trae la unidad entre corchetes.
- DCP: `pnio_dcp.DCP(ip_de_la_tarjeta)`; `identify_all()` da `name_of_station`, `MAC`, `IP`, `netmask`, `gateway`,
  `family`. La librería no tiene cierre público: `dcp.conexion` cierra su socket al terminar cada operación.
  `set_ip_address(mac, [ip, mascara, router])` guarda de forma permanente y devuelve un código (0 = aceptado;
  5 y 6 = el equipo no lo permite ahora). Sin router se envía `0.0.0.0`. Un KTP400 Basic nuevo (con DHCP sin
  servidor, sin IP) responde a la búsqueda como `SIMATIC-HMI` y acepta nombre e IP por DCP.
- Importar tags HMI externos cuya conexión NO existe **cierra la instancia de TIA** (no solo falla): nunca
  "tantear"; `crear_tags` exige `conexion_confirmada=true`. Guardar el proyecto antes de pasos HMI arriesgados.
- HMI v13 (comprobado con `banco_hmi.py`): los hijos de un objeto se exportan por orden alfabético de
  `CompositionName` y los eventos por nombre; las animaciones, en orden de creación. Textos con formato llevan
  siempre `<body><p>` (también vacíos; salto de línea = `<br/>`). Un error fuera de `ctx.ejecutar` llega al agente
  sin mensaje: toda acción, también las que no usan TIA, pasa por `ctx.ejecutar`. Prototipos aprendidos en esta
  PC: carpeta `_prototipos_hmi` del conocimiento (nunca en el repo). Avisos, recetas y usuarios no tienen API.
- HMI, lo que respondió TIA:
  - `<Value TargetID="#0"/>` en `Screen name` es **la propia pantalla** (no "sin asignar"); `#N` apunta a otro
    objeto del mismo documento.
  - Un `IOField` no admite eventos al importarlo ("'Events' is a read-only attribute of type IOField").
  - Funciones de sistema (`simaticml/hmi/funciones.py`): 5 de la ayuda no existen en un panel Basic ("invalid name
    for a system function", e invalidan el proyecto), 11 no valen en un objeto de la pantalla ("not allowed at
    this usage location", al compilar) y 2 no las tiene el KTP700 (advertencia "Invalid function"). `SetBit`,
    `ResetBit` e `InvertBit` piden una variable Bool.
  - Variables: un panel Basic no tiene los tipos `Time`, `Char` ni `String` ("The HMI data type Time was not
    found"): TIA usa `DInt` y `WString`. Una interna con tipo de PLC (`Word`) tampoco existe. `Real` y `LReal`
    llevan `Coding` = `IEEE754Float` (lo que exporta TIA; con `Binary`: "Coding is not possible for used data
    type"). Cualquiera de estos rechazos **cierra TIA**.
  - Imagen: el archivo va en `<nombre del xml> files\DefaultImageStream.<ext>`. El XML mínimo
    (`graficos.PLANTILLA`: `DefaultDithering`, `DefaultImageStream`, `DefaultSmoothness`, `Name`) se importa sin
    haber exportado antes ninguna imagen.
  - Un panel creado desde una copia maestra trae pantallas, variables, conexión HMI y pantalla inicial, pero no la
    subred ("Local subnet is not connected"): con `conectar_plc` compila con 0 errores.
  - Al comparar una pantalla exportada con otra, quitar `<Created>` (cambia en cada exportación).
- HMI v16 (sondas en un KTP700 Basic y `banco_hmi.py`), lo que respondió TIA:
  - Un objeto importado solo con `ObjectName`, `Left`, `Top`, `Width` y `Height` se acepta y TIA pone el resto
    por defecto: así se sacan prototipos neutros de tipos nuevos sin dibujar nada.
  - Aceptados y compilados: `Ellipse` (`RadiusWidth` / `RadiusHeight` = mitad del tamaño), `Switch`,
    `GraphicIOField`, `UserView`.
  - `Switch`: `Mode` = `Switch` | `TextSwitchButton` | `GraphicSwitchButton`; textos `TextOn` / `TextOff` (sin
    ellos, advertencia "has no 'On' text defined"); enlaces `PictureOn` / `PictureOff`; variable en la propiedad
    `ProcessValue`; eventos `Change`, `SwitchOn`, `SwitchOff`; dos fuentes (`Font` y `CaptionFont`).
  - `GraphicIOField`: `Mode` = `Output` | `Input` | `InOutput` | `TwoState`; el enlace a la lista de gráficos se
    llama **`PictureList`** (con otro nombre: "The 'X' attribute ... is not supported", rechazo que no cierra TIA);
    en `TwoState`, `PictureOn` / `PictureOff`.
  - Lista de gráficos: `Hmi.TextGraphicList.GraphicList` (`ListRange` = Decimal, `Mode` = Simple, `Name`) con
    entradas `GraphicListEntry` (`DefaultEntry`, `EntryType` SingleValue | Range, `From`, `To`) y el enlace
    `Picture`. Se importa con `tipo="lista_graficos"`.
  - **No se pueden crear por Openness en un panel Basic**: `TrendView`, `RecipeView`, `AlarmView`,
    `SysDiagControl`, `FunctionTrendView` ("Class of the type ... is not supported"); `TrendViewBasic`,
    `RecipeViewBasic`, `HTMLBrowser` ("'set_Left' is not supported by type ..."; solo con nombre se "importan",
    pero quedan sin posición y fuera de la exportación: no sirven); `AlarmViewBasic`, `AlarmWindow` ("The type of
    the argument 'ScreenItems' is invalid"); `AlarmIndicator` ("object is not allowed in screen", **cierra TIA**);
    `CheckBox`, `OptionGroup`, `ComboBox`, `ListBox`, `RoundButton`, `StatusForce`, `ScreenWindow`, `Connector`,
    los arcos y segmentos, `Group` ("'set_Height' is not supported"). `Gauge` y `Clock` no son de un Basic y
    cerraron TIA.
  - `Polygon`, `Polyline`, `SymbolLibrary` y `Slider` se importan y el panel compila, pero no están en la paleta
    de un panel Basic: no se ofrecen como tipos.
  - Parámetro que apunta a un objeto de la misma pantalla: `<Value TargetID="#<ID del objeto>"/>`.
    `PressButton` / `ReleaseButton` no compilan en un botón y sí en una tecla de función (KeyDown / KeyUp), como
    `GoToHome`, `GoToEnd`, `PageUp`, `PageDown`, `IncreaseFocusedValue`, `DecreaseFocusedValue` y
    `SetBitWhileKeyPressed`. `SimulateTag(Tag, Cycle, Maximum value, Minimum value, Value)` solo compila al abrir
    la pantalla y con máximo ≥ mínimo ("The value of this parameter is too low"). `TraceUserChange` no compiló
    en ningún evento probado. `ScreenObjectCursorDown/Up` y `ScreenObjectPageDown/Up` valen con un `UserView`;
    `ScreenObjectCursorLeft`, no ("This type of graphic object is not allowed for this parameter").
    `IncreaseFocusedValue` importado con un entero se exporta como `System.Double`.
  - Variables externas: `Date` y `Time_Of_Day` → tipo HMI `DateTime` (longitud 2 y 4); `WChar` → `WString`
    (longitud 1). Un elemento de arreglo se enlaza tal cual: `DB.Lista[2]`.
- `Hmi.Screen.Screen` no expone `Number` por GetAttribute: se lee del export. Números de pantalla únicos.
- Valores válidos de `FlashingType` en rangos de apariencia: `No`, `Medium` (no `Yes`).

# Notas de Openness V17 (aprendidas de TIA real)
Formatos que TIA aceptó o rechazó, límites de Openness y lo que cierra TIA. Antes de tocar un tema, búscalo aquí con Grep;
lo nuevo que se aprenda se anota en su tema. Las reglas de seguridad están en `CLAUDE.md`, no aquí.

## General: API, exportar, sesión y proyecto
- No hay API de CrossReference: se calcula en `analisis/referencias.py`.
- `GenerateOptions.None` → `getattr(GenerateOptions, "None")` en Python.
- Export no sobrescribe: borrar el archivo antes. Bloques inconsistentes no se exportan: compilar antes.
- La cultura de edición se lee del proyecto (`cultura_edicion`): fijar `es-ES` hace que TIA rechace la importación.
- Scripts que se redirigen a archivo: fijar stdout en UTF-8 (Windows usa cp1252 y falla con → o ←).
- Proyecto abierto en SOLO LECTURA (Secondary): **no permite Export** ("not permitted in a read-only context").
  Para leer/aprender se abre la COPIA en modo normal y se cierra sin guardar.
- Si el usuario tiene TIA abierto trabajando, conectar con `nueva_instancia=true` para no interferir.
- Un TIA iniciado **con interfaz** no se cierra con `Dispose()`: la ventana queda abierta (sin interfaz sí se
  cierra). `desconectar` lo dice, y el banco que usa `--interfaz` cierra el suyo por su PID.
- Robustez (comprobado): el respaldo usa `Project.Archive` antes del primer cambio, cuando el proyecto aún no
  tiene cambios sin guardar; si TIA se niega, no se cambia nada y el mensaje pide guardar y repetir. La fecha de
  cambio de un bloque o UDT es el atributo `ModifiedDate` (se guarda como texto y solo se compara consigo misma);
  si un objeto no la da, basta con haberlo leído. `Project.IsModified` dice si hay cambios sin guardar. Los bancos
  antiguos llaman a `Programador` directamente y crean proyectos nuevos: no pasan por esta red.
- Mensajes de error de TIA: la causa real suele venir en la segunda línea o en la `InnerException`
  (`proyecto.detalle_error` las junta, sin la pila).

## KOP y FUP (SimaticML)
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
- Lector KOP: memoriza la expresión de cada pin (`flgnet._memoria`); sin eso, redes con ramas compartidas tardan
  tiempo exponencial (un bloque de un proyecto real colgaba el servidor).

## SCL, ayuda instalada y OB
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
- OB nuevos de usuario: número libre ≥ 123 (o el fijo del tipo, p. ej. OB30 alarma cíclica); otro número da
  "'101' is not a valid OB number". Clases válidas en S7-1200 FW 4.5: `simaticml/ob.py` (cada una importada en
  TIA). `ProgrammingError`, `IOAccessError`, `MC-Servo` y `MC-Interpolator` se rechazan ("Cannot create an
  organization block of type"). Una fuente SCL `ORGANIZATION_BLOCK` crea siempre un OB de ciclo; sobre un OB
  existente conserva clase, número y `CyclicTime`. Por eso `crear_ob` importa primero un OB vacío en SCL.
  `CyclicTime` y `PhaseOffset` van en milisegundos y se escriben con `atributos.poner`.

## Hardware, red y atributos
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

## Online, tablas de observación y Trace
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
- Tablas de observación: `PlcSoftware.WatchAndForceTableGroup.WatchTables`; las propiedades de una entrada
  (`Name`, `Address`, `DisplayFormat`...) son de solo lectura, así que la tabla se crea importando XML
  (`simaticml/observacion.py`). Formato comprobado: cada entrada lleva `Address` (solo si no hay nombre),
  `DisplayFormat`, `MonitorTrigger` y `Name`; con el nombre TIA resuelve dirección y formato. `ModifyIntention` es
  de solo lectura: con él TIA rechaza la tabla (y además sería un valor de modificación: no se escribe nunca).
  **Cierran TIA**: `Entries.Create()` y recorrer las entradas de una tabla inconsistente (pasa al importar una
  tabla vacía como primera tabla del PLC). Por eso se mira `IsConsistent` antes de recorrer y nunca se importa una
  tabla sin entradas.
- Trace: Openness V17 no los expone. `analisis/trace.py` lee el CSV exportado detectando el formato (falta
  ajustarlo con una medición real). Una señal llamada `Tiempo_…` no es el eje de tiempo: la columna de tiempo es la
  que está al principio o trae la unidad entre corchetes.

## Objetos tecnológicos y librerías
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

## Red real (DCP)
- DCP: `pnio_dcp.DCP(ip_de_la_tarjeta)`; `identify_all()` da `name_of_station`, `MAC`, `IP`, `netmask`, `gateway`,
  `family`. La librería no tiene cierre público: `dcp.conexion` cierra su socket al terminar cada operación.
  `set_ip_address(mac, [ip, mascara, router])` guarda de forma permanente y devuelve un código (0 = aceptado;
  5 y 6 = el equipo no lo permite ahora). Sin router se envía `0.0.0.0`. Un KTP400 Basic nuevo (con DHCP sin
  servidor, sin IP) responde a la búsqueda como `SIMATIC-HMI` y acepta nombre e IP por DCP.
- Escribir la IP por DCP lo pidió el usuario el 2026-12-30, para no configurar a mano los paneles nuevos.

## HMI
- HMI (Siemens.Engineering.Hmi.dll): todo por XML Import/Export. **No** se puede crear la conexión HMI integrada ni
  elegir la pantalla inicial (1 vez a mano; usar proyecto/plantilla base). Tags externos exigen que la conexión
  exista. Nombres de tags HMI únicos en TODAS las tablas. Un import fallido puede invalidar el proyecto en la sesión.
  Sin pretty_print en XML HMI (TIA muestra los espacios dentro de <body><p>).
- KTP400 Basic: `6AV2 123-2DB03-0AX0/17.0.0.0`. Basic no admite por Openness: visores (avisos, curvas, recetas,
  diagnóstico), navegador ni popups; ver "HMI v16" más abajo.
- Compilar un panel recién creado: "No start screen defined" (paso manual conocido).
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

## Sesión que aguanta que TIA se cierre (v17)
- Cuando TIA ya no está, `TiaPortal.Projects.Count` lanza: es la señal que usa `SesionTia.conectado`.
- Un rechazo de importación HMI puede cerrar TIA o dejarlo sin responder con el proceso
  `Siemens.Automation.Portal` todavía abierto y el proyecto tomado (visto en `banco_hmi.py`: unas veces el proceso
  ya no existía y otras seguía abierto). Por eso `proyecto.reanudar` termina ese proceso antes de iniciar otro
  TIA, pero solo si lo inició el servidor **sin ventana**; uno con ventana no se toca (puede tener algo sin
  guardar) y el del usuario, nunca.
- Antes de cada importación HMI se guarda el proyecto (solo en el TIA que inició el servidor): así, si el rechazo
  cierra TIA, al reabrir no se pierde nada de lo anterior.
- Comprobado en TIA real (2026-12-31): el TIA nuevo reabre el proyecto. `Process.Kill()` sobre un TIA que ya se está
  cerrando lanza "Acceso denegado" (0x80004005): no es un fallo, se espera con `WaitForExit` (`proyecto._terminar`).
- Compilar cambia el `ModifiedDate` de los bloques. Toda compilación del servidor va dentro de
  `vigilar.cambio_propio`; si no, el siguiente cambio se niega creyendo que otro tocó el bloque.

## Constantes, eje por pulsos y plantillas propias (v18)
Leído de la API instalada (por reflexión, sin iniciar TIA) y de la ayuda de Openness, y comprobado en TIA real el
2026-12-31 (`banco_diagnostico.py`, `banco_tecnologia.py`, `banco_fup.py` y `prueba_en_vivo.py`).
- Constantes de usuario: `PlcTagTable.UserConstants` (`PlcUserConstantComposition`): `Create(nombre, tipo, valor)`
  con los tres como texto, `Find(nombre)`; en cada una `Name`, `DataTypeName` y `Value` se pueden escribir, `Comment`
  es un texto multilingüe y `Delete()` la borra. Las de sistema (`PlcSystemConstant`) son de solo lectura. Al
  cambiar una se escribe primero el tipo y después el valor. TIA **no** rechaza un valor
  que no corresponde al tipo (`Int := alto` se guarda sin excepción): se comprueba antes (`tags._validar_constantes`).
- Eje por tren de pulsos (S7-1200): `Parameters.Find("Actor.Type").Value = 2` y
  `Parameters.Find("_Actor.Interface.PTO").Value = 0..3` (0 = Pulse_1). Los dos como `Int32` fijo: el segundo está
  vacío en un eje nuevo y no hay un valor del que leer el tipo (un entero de Python sin convertir cierra TIA).
  Hace falta una CPU con salidas a transistor: el banco de tecnología usa una DC/DC/DC. Por ver: si elegir el
  generador lo activa solo en las propiedades de la CPU (Openness no las expone), como hace el editor de TIA.
- La ayuda da también los parámetros de los otros accionamientos, sin implementar: `Actor.Type` 1 = PROFIdrive y
  0 = salida analógica, con `_Actor.Interface.DataConnection` (0 = por dirección, 1 = por bloque de datos) y los de
  encóder `_Sensor[1].Interface.*`.
- UDT desde XML: `PlcTypeGroup.Types.Import(FileInfo, ImportOptions.Override)`, igual que los bloques. Solo se usa
  para traer un UDT aprendido; para crear uno sigue siendo mejor la fuente SCL.
- Un bloque exportado por TIA lleva `<AutoNumber>` y `<Number>`. Al traerlo a otro proyecto se le pone un número
  libre de su familia (FB, FC, o los DB entre sí) porque no se sabe qué hace TIA al importar uno ocupado; un OB
  conserva el suyo.
- Dónde nombra un bloque exportado lo que usa de fuera (`simaticml/reutilizar.py`): `Member/@Datatype` (UDT y FB
  entre comillas), `CallInfo/@Name`, `Instance[@Scope="GlobalVariable"]/Component`, `InstanceOfName` (DB de
  instancia), `Access[@Scope="GlobalVariable"]/Symbol/Component` (el primero es el DB o la variable) y
  `Access[@Scope="GlobalConstant"]/Constant/@Name`.

## HMI: lo que Openness admite en un panel Basic (v19)
- La ayuda instalada de Openness (`TIAPortalOpennessenUS.zip`, páginas "Object list" y "Overview of exportable
  screen objects") dice qué objetos maneja en cada familia. En **Basic Panels**: línea, elipse, círculo, rectángulo,
  campo de texto, visor de gráficos, campo E/S, campo de fecha y hora, campo E/S gráfico, botón, interruptor, campo
  E/S simbólico, barra, teclas de función y visor de usuarios (15; el servidor tiene prototipo de todos). **No**:
  polilínea, polígono, deslizador, librería de símbolos, casilla, lista, botón redondo, reloj, indicador, ventana de
  pantalla, visor de avisos, indicador y ventana de avisos, visor de recetas, visores de curvas f(t) y f(x),
  navegador HTML, popups. Tampoco aparecen recetas, avisos, usuarios ni el planificador de tareas.
- **Un objeto no admitido no sale en la exportación de su pantalla** (sin error). Importar encima de esa pantalla
  la reemplaza entera: el visor se pierde. `Hmi.Screen.Screen` solo ofrece `Name`, `Export` y `Delete`: no hay forma
  de listar sus objetos por la API.
- Cómo se reconoce: TIA numera de corrido desde 1 los objetos que reciben el foco (`TabIndex`; los que no, llevan
  -1) y renumera al importar (lo que genera el servidor con los valores de sus prototipos vuelve de TIA de corrido).
  El objeto no exportado deja el hueco. Medido sin TIA en 42 pantallas exportadas: 41 de corrido y una pantalla de
  avisos a la que le falta el 1. Un visor que quedó el último del orden no deja hueco: ese caso no se detecta.
  Solo se cuenta en un XML con `<DocumentInfo>` (exportado por TIA).
- Consecuencia para las funciones de sistema: las que actúan sobre un visor (`TrendView*`, `RecipeView*`,
  `HTMLBrowser*`) apuntan a un objeto del mismo documento (`TargetID="#N"`), que nunca está: no se pueden importar.
  Solo llegan ya configuradas en una pantalla copiada de la librería.
- `TraceUserChange`: la ayuda de WinCC dice que solo se usa en el planificador de tareas. `ShowOperatorNotes`: la
  ficha escribe `ShowOperatorNotes (Layout)` en el uso y `Display mode` en el apartado de parámetros; con `Layout`
  TIA respondió "Invalid number of parameters". `Logon (Password, User name)`: los dos son variables (con textos
  fijos TIA respondió "the type System.String is not supported"). `SimulateSystemKey`: con un entero, "the type
  System.Int32 is not supported"; la ayuda no da la lista de teclas ni su tipo.
- Recetas: el editor "Recetas" importa y exporta **registros** de una receta como CSV (menú contextual, con
  separador de lista y decimal a elegir); la estructura del archivo no está descrita en la ayuda. En un Basic, en
  runtime, `ExportDataRecords` / `ImportDataRecords` trabajan con un archivo de texto.

## Proyecto desde una especificación (v20)

- **Importar todo y compilar una vez.** Los bloques se importan sin compilar, en orden de dependencia, y se compila
  al final de la etapa: es lo que ya hacía `banco_plantillas.py` con todos los ejemplos de las habilidades. No hace
  falta compilar entre medias para que un bloque KOP llame a otro recién importado: al leer la interfaz del bloque
  llamado, `bloques.exportar_xml` compila ese bloque si está inconsistente (`asegurar_consistente`).
- **DB de instancia por `CreateInstanceDB`:** solo está comprobado con el FB ya compilado; el generador deja
  consistente el FB antes de crearla. (Por fuente SCL, el banco de plantillas la crea sin compilar el FB.)
- **Una fuente SCL lleva la extensión de su primer bloque** (`TYPE` → `.udt`, `DATA_BLOCK` → `.db`, lo demás →
  `.scl`). En una especificación, cada clase va en su propia entrada `scl`: un tipo, un DB y un FB juntos saldrían
  con la extensión del primero, y eso no se ha probado.
- **El hardware de un CPU nuevo no compila hasta decidir su protección.** La etapa de hardware lo deja todo creado
  y termina con ese aviso; la decisión es del usuario y repetir la etapa ya compila.
- **Variables HMI y conexión:** importar variables enlazadas a una conexión HMI que no existe cierra TIA y Openness
  no deja listar las conexiones integradas, así que la etapa `hmi` no empieza sin `conexion_confirmada`.
- **Repetir una etapa en otra sesión:** los bloques que generó la sesión anterior cuentan como "ya estaban en el
  proyecto" y piden haberse leído o `sobrescribir=true`. En la misma sesión se reemplazan sin más.

## Valores en vivo por el servidor web del CPU (v21)
No es Openness: es la API web del propio CPU (`vivo/`). Fuente: el manual de funciones «Web server» de Siemens
(S7-1500, edición 11/2023, capítulo 5 "API") y la librería cliente oficial (`siemens/simatic-s7-webserver-api`),
que da por compatible el S7-1200 con firmware 4.5.x. La ayuda instalada con TIA V17 solo nombra la API web para el
S7-1500 (desde V2.8). **Nada de esto se ha visto todavía con un S7-1200 real.**
- Una sola dirección: `POST https://<ip>/api/jsonrpc` con `Content-Type: application/json`, JSON-RPC 2.0. Admite
  una lista de llamadas en un envío (cuerpo de hasta 64 KB); las respuestas se emparejan por `id`.
- Sesión: `Api.Login` (`user`, `password`) devuelve `token`, que va en la cabecera `X-Auth-Token`. Caduca a los
  dos minutos sin uso; `Api.Logout` la cierra. El usuario sin contraseña se llama `Everybody` (en inglés, aunque
  TIA lo muestre traducido) y entra con clave vacía. `Api.Version` y `Api.Browse` (métodos que ofrece ese firmware)
  no piden sesión.
- Permisos (`Api.GetPermissions`): `read_value` para leer y explorar, `read_diagnostics` para el modo de operación.
  `Api.Browse` lista también métodos que el usuario no puede usar.
- `PlcProgram.Read` (`var`, y `mode` = `simple` por defecto): solo nombres simbólicos, con el primer elemento entre
  comillas (`"DB".miembro`, `"Variable"`). Bool → `true`/`false`; `Time` → milisegundos; `Date` → días desde
  1990-01-01; `LInt`/`LWord` → texto; un `Real` infinito o un carácter fuera de rango → `null`.
- `PlcProgram.Browse` (`mode` = `children` o `var`, `var` opcional para la raíz): `name`, `datatype`,
  `has_children`, `db_number`, `address` (solo E, A, M y DB no optimizados), `array_dimensions`, `max_length`.
- `Plc.ReadOperatingMode`: `stop`, `startup`, `run`, `hold`, `unknown`.
- Errores: 2 sin permiso, 3 ocupado, 4 sin recursos, 100 usuario o contraseña, 101 ya autenticado, 200 la dirección
  no existe o no es accesible, 201 nombre mal formado, 202 no es una estructura, 203 índice de arreglo, 204 tipo
  que no se lee de una vez.
- En TIA: la variable necesita «Accesible desde HMI/OPC UA/Web API»; el DB, su acceso desde el servidor web.
- El certificado del CPU lo firma él mismo o el proyecto: no se puede validar contra Windows, así que la conexión
  se ata a su huella SHA-256 (`cliente._Atada`). En una PC cuyo antivirus inspecciona HTTPS, el cliente no ve el
  certificado del CPU sino el que el antivirus genera para él (visto en un ensayo local: mismo sujeto, otro emisor,
  huella estable entre conexiones); el navegador ve ese mismo, así que la comparación sigue valiendo.
- **Falta con el CPU real**: qué métodos ofrece un S7-1200 V4.5, cuántas lecturas admite en un envío, si mantiene
  la conexión entre peticiones, cómo se llaman sus permisos en la administración de usuarios de TIA y qué contesta
  un firmware anterior en esa dirección (se espera 404).

# CLAUDE.md – TIA_MCP_V17

Servidor MCP en Python (SDK `mcp` 2.x, `MCPServer`) + pythonnet sobre TIA Portal V17 Openness.
Usuario: programador PLC Siemens. Responder **en español** y explicar paso a paso.

## Comandos
- Pruebas sin TIA (incluyen los contratos de capas): `.venv\Scripts\python -m pytest`
- Linter y tipos: `.venv\Scripts\python -m ruff check src tests scripts` y `.venv\Scripts\python -m mypy`
- Verificar instalación: `.venv\Scripts\python -m tia_mcp --verificar`
- Bancos contra TIA real: `.venv\Scripts\python scripts\tanda.py <bancos>`, uno a la vez. Cuáles hay, sus opciones
  y la forma de trabajo: `docs\BANCOS.md`.
- Función nueva: una prueba sin TIA en `tests\` y **un paso** en el banco de su tema. Lo no ejecutado contra TIA
  real se marca ⏳ en `CAPACIDADES.md` ("Pendiente de prueba en TIA real").
- Antes de tocar Openness o un formato de importación: buscar el tema con Grep en `docs\NOTAS_OPENNESS.md`
  (formatos que TIA aceptó o rechazó, límites y lo que cierra TIA). Lo nuevo que se aprenda se anota ahí.
- Ante un rechazo de TIA: **primero investigar la causa** y después una sola sonda fuera del repo. Tantear sale
  caro: un rechazo en HMI puede cerrar TIA.

## Reglas de arquitectura
1. Solo `src/tia_mcp/openness/` importa .NET/Openness. `simaticml/`, `analisis/`, `scl/`, `catalogo/`,
   `especificacion/` y `vivo/` son Python puro, con pruebas y `mypy` estricto.
2. `herramientas/` es una capa delgada: valida parámetros, llama servicios, formatea texto. Sin lógica de negocio.
   Las reglas 1 y 2 son contratos de `import-linter` (`pyproject.toml`, `tests/test_arquitectura.py`).
3. Toda llamada a Openness pasa por `EjecutorTia` (un solo hilo STA). Nunca llamar Openness desde otro hilo.
4. Nada de `print` en el servidor: stdout es el canal MCP. Logging a stderr.
5. Errores esperables = subclases de `ErrorTia` con mensaje accionable en español.
6. Instrucciones KOP nuevas: en `simaticml/kop/instrucciones.py` y por el banco; solo cuenta como verificada la
   que importa y compila en TIA (`verificacion_v17.json`; una prueba lo exige).
7. Actualizar `CAPACIDADES.md` con cada función nueva o limitación descubierta.
8. El texto de la ayuda de TIA se lee de la instalación al momento (`catalogo/ayuda.py`): nunca se copia al repo.
9. Toda acción de una herramienta sale por `ctx.ejecutar`: presupuesto de tamaño, bitácora y reapertura si TIA
   se cerró.

## Seguridad (no negociable)
- Nunca agregar descarga al PLC, puesta en línea, forzado, escritura de valores ni RUN/STOP
  (`tests/test_online_observacion.py` falla si el código contiene esas llamadas). La única conexión con un CPU
  es la lectura por su servidor web (`vivo/`).
- Valores en vivo (`vivo/`): solo los métodos de `protocolo.METODOS` (sesión, qué ofrece el CPU, explorar, leer
  y modo de operación); `tests/test_vivo.py` falla si el código nombra cualquier otro método de la API web. No
  se trabaja con un usuario web que pueda escribir o cambiar el modo. HTTPS atado a la huella del certificado
  que el usuario confirmó, y solo a una IP de red local. La contraseña del usuario web se lee de
  `TIA_MCP_WEB_CLAVE`: nunca es parámetro de una herramienta ni sale en respuestas, errores o bitácora.
- `tia_online` solo **mira** el TIA del usuario cuando él ya está en línea: no pone en línea, no desconecta, no
  guarda ni cierra su proyecto, y ese proyecto nunca queda como proyecto de trabajo.
- Tablas de observación: solo observar. Nada de valores de modificación ni tablas de forzado.
- Red real (`campo/dcp.py`): solo buscar, parpadear, dar el nombre de dispositivo y dar la IP. Nunca restablecer
  de fábrica ni escribir a un CPU; la IP solo desde `asignar_ip`, que pasa por `plan_ip` (`tests/test_dcp.py`).
  Nombre e IP, solo con la MAC confirmada; sin confirmación es simulación. Ninguna prueba automática ni banco
  envía tramas a la red: DCP se prueba con el usuario presente.
- Librerías globales (`openness/librerias.py`): solo `OpenMode.ReadOnly`. Nunca guardar, convertir
  (`OpenWithUpgrade`), archivar ni actualizar una (`tests/test_tecnologia_librerias.py`). Su ruta llega como
  parámetro: no se escribe en el repo.
- Red de seguridad (`vigilancia.py`, `openness/vigilar.py`): toda herramienta que cambia el proyecto llama antes
  a `ctx.exigir_escritura()` (archiva antes del primer cambio y deja la llamada en la bitácora); las que escriben
  en otra parte, `exigir_escritura(cambia_proyecto=False)`. Todo lo que importa bloques pasa por
  `Programador._importar`, que no pisa lo que ya estaba sin haberse leído; borrar un bloque o un UDT pide lo
  mismo (`vigilar.exigir_sobrescribibles`). Una pantalla HMI con objetos que Openness no exporta (visores) no se
  reemplaza sin `sobrescribir` (`hmi.importar`). El servidor solo borra archivos suyos (temporales y respaldos
  automáticos sobrantes); nunca uno del usuario.
- El TIA del usuario: el servidor no lo cierra, no lo termina ni guarda en él por su cuenta. En el TIA que él
  mismo inició sí guarda antes de importar HMI y, si es **sin ventana** y dejó de responder, termina su proceso
  (`proyecto.reanudar`).
- Las contraseñas del CPU no pasan por el servidor: `proteccion` solo deja un CPU sin protección, por decisión
  del usuario. La única clave que usa el servidor es la del usuario web de solo lectura (más arriba).
- Atributos de hardware: solo se cambian los de `atributos.COMPROBADOS`.
- Nombres de GSDML instalados en esta PC (archivo, fabricante, módulos): nunca en el repo, las pruebas ni las notas.
- Solo abrir/crear proyectos en rutas permitidas (`seguridad.GuardiaRutas`).
- Nunca subir a GitHub proyectos `.ap17/.zap17`, `.pruebas/` ni exportaciones de clientes.

## Versiones
Tag git + GitHub Release `vN_DescripcionSinEspaciosNiAcentos`.

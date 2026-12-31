# Bancos contra TIA real y forma de trabajo

Los bancos importan y compilan en TIA Portal V17 lo que las pruebas sin TIA no pueden comprobar. Sus resultados quedan en
`.pruebas\` (carpeta local, nunca se sube).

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
- Banco de diagnóstico (errores conocidos, código limpio, tablas de observación, `tia_online` sin PLC y la
  lectura por servidor web cuando ningún CPU responde):
  `.venv\Scripts\python scripts\banco_diagnostico.py [--interfaz]`
- Banco de HMI (variables de cada tipo y elementos de arreglo, listas de textos y de gráficos, pantallas con cada
  objeto, animación y evento, funciones de tecla y con un objeto de la pantalla, plantilla, juego base, textos e
  idiomas, imágenes, funciones de sistema comprobadas, copias maestras, no pisar lo que ya estaba):
  `.venv\Scripts\python scripts\banco_hmi.py --base <carpeta de un proyecto con panel y conexión HMI>`. El
  proyecto base solo se lee (se copia a `.pruebas`). `--sondear-funciones` es lento y solo hace falta para
  descubrir qué funciones acepta TIA. `--pantalla 480x272` cuando el panel del proyecto base es un KTP400.
  `--funciones-pendientes` prueba al final las funciones cuya forma sale de la ayuda y falta confirmar (un
  rechazo cierra TIA). Si el proyecto base tiene una pantalla con un visor, el banco comprueba que se reconoce
  y que no se pisa.
- Banco de `tia_especificacion` (el ejemplo `ejemplos\estacion\especificacion.yaml` etapa por etapa: hardware,
  decidir la protección, variables, programa, repetir una etapa, informe, la negativa de la etapa HMI sin conexión
  confirmada, una pantalla en un panel nuevo y un bloque que no compila): `.venv\Scripts\python
  scripts\banco_especificacion.py`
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

# Agents — sistema multi-agente nativo con TCP Loopback y algoritmos genéticos

Prototipo de una arquitectura multi-agente nativa para **Windows 10** en la que un **Monitor** coordina la optimización de funciones matemáticas. Para cada función, una tarea **Spawner** evoluciona el mejor individuo con un algoritmo genético (**DEAP**) y lanza un **Hijo** que corre como **proceso independiente del sistema operativo**, valida el resultado y lo reporta. El Monitor vigila el proceso de cada hijo por PID y distingue entre éxito, muerte y cuelgue, reintentando cuando falla.

Toda la comunicación entre el Monitor y los procesos hijo se realiza de forma nativa mediante **sockets TCP loopback (`127.0.0.1`) con mensajes JSON delimitados por salto de línea (NDJSON)**, sin dependencias de Docker ni de servidores XMPP/SPADE.

## Alcance

**Qué hace**
- Optimiza (minimiza o maximiza) funciones de prueba: `sphere`, `rastrigin` y `peaks` (ver `functions.py`).
- Delega la evolución genética al Spawner (DEAP) y la validación a un proceso hijo independiente por función (`child_main.py`).
- Supervisa a cada hijo por su PID y `create_time` (éxito, muerto, colgado o sin arranque) y reintenta hasta `MAX_ATTEMPTS`.
- Soporta varios hijos concurrentes con `--children N`.
- Modo `--demo` (inyector de fallos `tools/fault_injector.py`) vs entorno real (EDR u otro supervisor externo).
- Capa extensible de comportamientos de laboratorio en los hijos (`behaviors.py` y `behaviour_edr_behaviors.py`).
- Mide el consumo de CPU, RAM y procesos del sistema, del proceso principal y de los hijos, y lo guarda en `logs/metricas.csv`.

**Qué no hace (todavía)**
- El Monitor y las tareas Spawner comparten el proceso principal; solo los hijos están aislados en procesos propios.
- No hay tests unitarios automáticos; la verificación se realiza ejecutando el sistema y la inyección de fallos (`tools/fault_injector.py`).

## Requisitos previos en Windows 10 (VM limpia)

| Elemento | Para qué | Notas |
|---|---|---|
| **Python 3.10+** (probado en 3.13) | Ejecutar el orquestador, spawners e hijos | Marcar *"Add python.exe to PATH"* durante la instalación |
| **PowerShell 5.1+** | Ejecutar `start_local.ps1` | Incluido en Windows 10 |
| **Librerías de Python** | `deap==1.4.1`, `numpy==2.5.4`, `psutil==7.2.2` | Se instalan desde `requirements.txt` |
| **Visual Studio Build Tools (C++ x64 + MASM)** | *(Solo si usas comportamientos `edr_*`)* Compilar `Behaviour-EDR` | Usar *x64 Native Tools Command Prompt for VS* |

## Arquitectura y flujo (TCP Loopback + NDJSON)

```
        ┌───────────────────────────────────────────────────────┐
        │  Proceso Principal (main.py)                          │
        │  ┌─────────────────────┐    asyncio.Queue             │
        │  │ Servidor TCP        │◄──────────────────┐          │
        │  │ 127.0.0.1:<puerto>  │                   │          │
        │  └──────────▲──────────┘                   │          │
        │             │                      ┌───────┴───────┐  │
        │             │  MONITOR (FSM)       │ SPAWNER (task)│  │
        │             │  IDLE/SPAWN/MON      │ (DEAP)        │  │
        │             │                      └───────┬───────┘  │
        └─────────────┼──────────────────────────────┼──────────┘
                      │                              │
      started / result│ (TCP Loopback NDJSON)        │ subprocess.Popen
                      │                              ▼
                      │                     ┌────────────────┐
                      └─────────────────────┤     HIJO       │
                                            │ child_main.py  │
                                            │ proceso propio │
                                            └────────────────┘
```

**Ciclo, repetido por cada función pendiente:**

1. **Monitor → Spawner:** el Monitor lanza una tarea `asyncio` (`run_spawner`) con la función, un genoma base aleatorio, el `run_id` y el host/puerto TCP donde escucha el Monitor.
2. **Spawner:** siembra una población alrededor del genoma base y corre DEAP en un hilo (`evolve_best_genome`).
3. **Spawner → Hijo:** lanza el hijo como proceso independiente (`python child_main.py`) con `--monitor-host` y `--monitor-port`, y notifica `launched` (PID y `create_time`) al Monitor por la cola interna.
4. **Hijo → Monitor:** el hijo abre conexión TCP a `127.0.0.1:<puerto>`, envía `started`, ejecuta los comportamientos (`behaviors.py`), evalúa la función, envía `result` y termina.
5. **Monitor:** vigila al hijo por mensajes TCP y por el estado de su proceso en Windows (`psutil`), emitiendo el veredicto (`exito`, `muerto`, `colgado` o `sin_arranque`).

### Mensajes (NDJSON sobre TCP Loopback)

| Emisor → Receptor | Tipo | Contenido |
|---|---|---|
| Spawner → Monitor (cola `asyncio`) | `launched` | `run_id`, `pid`, `create_time` |
| Hijo → Monitor (TCP `127.0.0.1`) | `started` | `run_id`, `pid`, `create_time`, `function` |
| Hijo → Monitor (TCP `127.0.0.1`) | `result` | `run_id`, `function`, `goal`, `best_solution`, `best_value`, `known_optimum` |

## Estructura

```
Genetic-Algorths/
├── main.py                     # Punto de entrada: inicia servidor TCP y FSM del Monitor
├── child_main.py               # Punto de entrada del proceso hijo (lanzado por Spawner)
├── ipc.py                      # Helpers TCP Loopback + NDJSON (send_json, send_one_message)
├── config.py                   # Constantes (leen variables de entorno) y la clase Settings: configuración efectiva de una ejecución
├── functions.py                # Funciones matemáticas a optimizar y genoma base aleatorio
├── genetic.py                  # Algoritmo genético con DEAP: evolve_best_genome() (reproducible por semilla)
├── ga_report.py                # Resumen y CSV por generación de una evolución
├── behaviors.py                # Comportamientos de laboratorio extensibles de los hijos
├── behaviour_edr_behaviors.py  # Puente hacia los binarios compilados en ../Behaviour-EDR/out/
├── log_config.py               # Logging con hora (ms) y nivel; archivo opcional con AGENTES_LOG_FILE
├── requirements.txt            # Dependencias de Python (deap, numpy, psutil)
├── start_local.ps1             # Script de arranque nativo en Windows 10
├── agents/
│   ├── parent_agent.py         # Monitor: servidor TCP + bucle FSM + monitoreo de recursos
│   ├── states.py               # Estados IDLE, SPAWNING y MONITORING
│   ├── supervision.py          # child_alive() / kill_child() por PID y evaluar_hijo(): veredicto (lógica pura, con tests)
│   ├── spawner_agent.py        # Spawner: evoluciona el mejor individuo y lanza child_main.py
│   └── optimizer_agent.py      # Hijo: avisa su PID, ejecuta comportamientos, valida y reporta
├── monitoring/
│   ├── sampler.py              # ResourceSampler: muestreo periódico de recursos en asyncio
│   ├── collectors.py           # Colectores: sistema, proceso Python, hijos, estado de agentes
│   └── recorder.py             # Escritura de logs/metricas.csv y resumen final
├── tools/
│   └── fault_injector.py       # Solo pruebas (--demo): mata o congela procesos hijo desde fuera
└── tests/                      # Pruebas unitarias: python -m unittest discover -s tests -t .
```

## Puesta en marcha en Windows 10

### Paso 1: Arranque automático con PowerShell (`start_local.ps1`)
`start_local.ps1` automatiza todo el entorno:
- Si falta alguno de los binarios en `..\Behaviour-EDR\out\` (`baseline.exe`, `direct_syscall.exe`, `injector.exe`) o se pasa `-Rebuild`, localiza automáticamente `vcvars64.bat` (compatible con cualquier versión y edición de Visual Studio / Build Tools: 2017, 2019, 2022, 18/Insiders, BuildTools, Community, Professional o Enterprise) y ejecuta `Behaviour-EDR\build\build_windows.bat` sin necesidad de abrir *x64 Native Tools Command Prompt*.
- Si no existe `.venv\`, crea el entorno virtual e instala `requirements.txt`.

Desde PowerShell, en la carpeta `Genetic-Algorths\`:

```powershell
# Ejecución estándar (compila binarios si faltan y crea .venv si no existe)
.\start_local.ps1

# Forzar recompilación de binarios y probar comportamientos Behaviour-EDR
.\start_local.ps1 -Rebuild -Behaviors "edr_noop,edr_check_binaries,edr_run_baseline,edr_run_direct_syscall"

# Con 3 hijos concurrentes y comportamientos personalizados
.\start_local.ps1 -Children 3 -Behaviors "low_profile,lab_artifact"

# Modo demo con inyector de fallos automático
.\start_local.ps1 -Demo -FaultArgs "--kill sphere:1 --duration 90"

# Con inyección de procesos (requiere abrir mspaint.exe previamente)
.\start_local.ps1 -Behaviors "edr_check_binaries,edr_run_baseline,edr_run_direct_syscall,edr_run_injector"
```

#### Comportamientos `edr_*` disponibles (`behaviour_edr_behaviors.py`)

| Nombre | Descripción |
|---|---|
| `edr_noop` | Comportamiento de control (no ejecuta binarios). |
| `edr_check_binaries` | Verifica que existen `baseline.exe`, `direct_syscall.exe` e `injector.exe` en `Behaviour-EDR/out/`. |
| `edr_run_baseline` | Ejecuta `Behaviour-EDR/out/baseline.exe` (timeout 10 s). |
| `edr_run_direct_syscall` | Ejecuta `Behaviour-EDR/out/direct_syscall.exe` (timeout 10 s). |
| `edr_run_injector` | Ejecuta `Behaviour-EDR/out/injector.exe mspaint.exe` (timeout 30 s; **requiere `mspaint.exe` abierto**). |

### Paso 2 (Alternativa manual)

```powershell
# 1. (Opcional) Compilar Behaviour-EDR desde x64 Native Tools Command Prompt for VS
cd ..\Behaviour-EDR
build\build_windows.bat

# 2. Preparar Python y ejecutar
cd ..\Genetic-Algorths
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Opcional: guardar también el log del Monitor en archivo
$env:AGENTES_LOG_FILE = "logs\ejecucion.log"

python main.py
# Ejemplo con opciones:
python main.py --children 3 --demo --behaviors low_profile,lab_artifact
```

## Variables de entorno y configuración (`config.py`)

| Variable / Constante | Significado | Valor por defecto |
|---|---|---|
| `AGENTES_IPC_HOST` / `IPC_HOST` | IP local donde escucha el Monitor | `127.0.0.1` |
| `AGENTES_IPC_PORT` / `IPC_PORT` | Puerto TCP (`0` = efímero asignado por Windows) | `0` |
| `AGENTES_START_TIMEOUT` | Espera máxima a que el hijo arranque | `30` s |
| `AGENTES_CHILD_TIMEOUT` | Vida máxima de un hijo sin dar resultado | `60` s |
| `AGENTES_MAX_ATTEMPTS` | Intentos máximos por función | `2` |
| `AGENTES_MAX_CHILDREN` | Hijos concurrentes por defecto | `1` |
| `AGENTES_BEHAVIORS` | Comportamientos por defecto | `low_profile` |
| `AGENTES_LOG_LEVEL` | Nivel de log (`DEBUG`, `INFO`, `WARNING`, `ERROR`) | `INFO` |
| `AGENTES_LOG_FILE` | Archivo adicional para el log del Monitor | *(ninguno)* |
| `AGENTES_METRICS_CSV` | Ruta del CSV de métricas | `logs/metricas.csv` |
| `AGENTES_METRICS_SWAP` | Medir swap (en Windows su primera lectura congela ~1,6 s el arranque) | `0` (columna vacía) |

## Prueba de fallos (`--demo`)

En una terminal PowerShell:
```powershell
.\.venv\Scripts\Activate.ps1
python tools\fault_injector.py --kill sphere:1 --kill rastrigin:all --duration 60
```

En otra terminal PowerShell:
```powershell
.\.venv\Scripts\Activate.ps1
python main.py --demo
```

Resultado esperado: el Monitor marca `MUERTO` al primer hijo de `sphere` y lo reintenta con éxito; agota los 2 intentos de `rastrigin` antes de continuar con `peaks`.

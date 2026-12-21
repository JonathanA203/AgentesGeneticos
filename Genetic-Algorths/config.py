import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_float(name, default):
    """Permite sobrescribir un valor por variable de entorno (útil para pruebas de fallos)."""
    return float(os.environ.get(name, default))


def _env_int(name, default):
    return int(os.environ.get(name, default))


def _env_bool(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


# Nombres de los estados del FSM del agente monitor
STATE_IDLE = "IDLE"
STATE_MONITORING = "MONITORING"
STATE_SPAWNING = "SPAWNING"

# Configuración de comunicación local (IPC por socket TCP loopback)
IPC_HOST = os.environ.get("AGENTES_IPC_HOST", "127.0.0.1")
IPC_PORT = _env_int("AGENTES_IPC_PORT", 0)  # 0 = puerto efímero asignado por el sistema operativo

# Funciones (functions.py) que el monitor mandará optimizar
FUNCTIONS_TO_OPTIMIZE = ["sphere", "rastrigin", "peaks"]


# --- Supervisión de hijos (cada hijo es un proceso del sistema operativo independiente) ---
# Segundos que espera el monitor a que el hijo avise de su arranque (PID) antes de darlo por perdido
START_TIMEOUT = _env_float("AGENTES_START_TIMEOUT", 30)
# Segundos máximos que puede vivir un hijo sin entregar resultado antes de considerarlo colgado
CHILD_TIMEOUT = _env_float("AGENTES_CHILD_TIMEOUT", 60)
# Segundos de gracia tras detectar que el proceso del hijo ya no existe (el resultado podría ir en camino)
DEATH_GRACE = 2.0
# Cada cuántos segundos revisa el monitor el estado del proceso del hijo
POLL_INTERVAL = 0.5
# Intentos máximos por función (el primero cuenta; un hijo muerto o colgado se reintenta)
MAX_ATTEMPTS = _env_int("AGENTES_MAX_ATTEMPTS", 2)

# Número máximo de hijos concurrentes (se puede sobrescribir con --children en main.py)
MAX_CHILDREN = _env_int("AGENTES_MAX_CHILDREN", 1)

# Modo demo: cuando True se espera/permite el uso del inyector de fallos.
# En modo real (False) se asume un EDR u otro entorno externo real.
DEMO_MODE = _env_bool("AGENTES_DEMO", False)

# Comportamientos por defecto que ejecutarán los hijos (ver behaviors.py)
# Lista separada por comas en la variable de entorno, o lista vacía.
_DEFAULT_BEHAVIORS = os.environ.get("AGENTES_BEHAVIORS", "low_profile")
DEFAULT_CHILD_BEHAVIORS = [b.strip() for b in _DEFAULT_BEHAVIORS.split(",") if b.strip()]

# Monitoreo de recursos
METRICS_ENABLED = True
METRICS_INTERVAL = 0.5  # segundos entre muestras (0.2) POC
# AGENTES_METRICS_CSV permite guardar el CSV de una corrida en otra ruta
METRICS_CSV_PATH = Path(os.environ.get("AGENTES_METRICS_CSV", Path(__file__).parent / "logs" / "metricas.csv"))


@dataclass
class Settings:
    """Configuración efectiva de una ejecución del monitor.

    Los valores por defecto salen de las constantes de arriba (que a su vez leen variables de
    entorno). `main.py` o la UI crean una instancia, aplican lo que el usuario eligió y se la pasan
    a `ParentAgent`; los estados y el monitoreo leen de aquí, no de los módulos de configuración.
    """
    functions: list = field(default_factory=lambda: list(FUNCTIONS_TO_OPTIMIZE))
    max_children: int = MAX_CHILDREN
    max_attempts: int = MAX_ATTEMPTS
    behaviors: list = field(default_factory=lambda: list(DEFAULT_CHILD_BEHAVIORS))
    demo: bool = DEMO_MODE
    start_timeout: float = START_TIMEOUT
    child_timeout: float = CHILD_TIMEOUT
    death_grace: float = DEATH_GRACE
    poll_interval: float = POLL_INTERVAL
    metrics_enabled: bool = METRICS_ENABLED
    metrics_interval: float = METRICS_INTERVAL
    metrics_csv_path: Path = METRICS_CSV_PATH
    ipc_host: str = IPC_HOST
    ipc_port: int = IPC_PORT

    def __post_init__(self):
        self.validate()

    def validate(self) -> None:
        if self.max_children < 1:
            raise ValueError("max_children debe ser >= 1")
        if self.max_attempts < 1:
            raise ValueError("max_attempts debe ser >= 1")
        for nombre in ("start_timeout", "child_timeout", "poll_interval", "metrics_interval"):
            if getattr(self, nombre) <= 0:
                raise ValueError(f"{nombre} debe ser > 0")
        if self.death_grace < 0:
            raise ValueError("death_grace debe ser >= 0")

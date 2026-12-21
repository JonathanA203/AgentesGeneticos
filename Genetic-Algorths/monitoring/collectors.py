import os

import psutil


class Collector:
    """Interfaz de un colector: devuelve {columna: valor} en cada muestra.
    Para medir algo nuevo basta con crear otro colector y registrarlo."""

    def collect(self) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        pass


class SystemCollector(Collector):
    """Consumo general del sistema (CPU, RAM, swap)."""

    def __init__(self):
        psutil.cpu_percent(None)  # la primera lectura siempre es 0: se descarta
        # psutil.swap_memory() en Windows inicializa contadores de rendimiento (PDH) en su primera
        # llamada: tarda ~1,6 s y retiene el GIL (ni un hilo evita congelar el event loop). Por eso
        # la lectura de swap es opcional (AGENTES_METRICS_SWAP=1); apagada, la columna queda vacía.
        self._swap = os.environ.get("AGENTES_METRICS_SWAP", "0").strip().lower() in ("1", "true", "yes", "on")

    def collect(self) -> dict:
        mem = psutil.virtual_memory()
        return {
            "sys_cpu_pct": psutil.cpu_percent(None),
            "sys_ram_pct": mem.percent,
            "sys_ram_used_mb": round(mem.used / 2**20, 1),
            "sys_ram_avail_mb": round(mem.available / 2**20, 1),
            "sys_swap_pct": psutil.swap_memory().percent if self._swap else None,
        }


class ProcessCollector(Collector):
    """Consumo del proceso de Python del monitor (donde viven el Monitor y los Spawners) y de los
    procesos hijo de Python (un proceso por agente hijo)."""

    def __init__(self):
        self._proc = psutil.Process(os.getpid())
        self._proc.cpu_percent(None)

    def _children(self) -> tuple[int, float]:
        n, ram = 0, 0.0
        for c in self._proc.children(recursive=True):
            try:
                if "python" in c.name().lower():
                    n += 1
                    ram += c.memory_info().rss / 2**20
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass  # el hijo terminó justo mientras se medía
        return n, round(ram, 1)

    def collect(self) -> dict:
        with self._proc.oneshot():
            row = {
                "proc_cpu_pct": self._proc.cpu_percent(None),  # puede superar 100 con varios núcleos
                "proc_ram_mb": round(self._proc.memory_info().rss / 2**20, 1),
                "proc_threads": self._proc.num_threads(),
            }
        row["hijos_proc"], row["hijos_ram_mb"] = self._children()
        return row


class AgentStateCollector(Collector):
    """Contexto del sistema multi-agente: fase del FSM y hijos activos, para poder correlacionar
    el consumo con lo que hacen los agentes. Con varios hijos concurrentes, las columnas de
    lista (funciones, intentos y PIDs) llevan un valor por hijo, en el mismo orden, unidos con '+'.
    Un PID desconocido (el hijo aún no se lanzó) aparece como '-'."""

    def __init__(self, agent):
        self._agent = agent

    def collect(self) -> dict:
        hijos = list((getattr(self._agent, "active_children", None) or {}).values())  # copia: el FSM la muta
        return {
            "fase": getattr(self._agent, "fase", ""),
            "spawners_creados": getattr(self._agent, "spawners_creados", 0),
            "hijos_activos": len(hijos),
            "funciones_activas": "+".join(h["function"] for h in hijos),
            "intentos_activos": "+".join(str(h["attempt"]) for h in hijos),
            "pids_activos": "+".join(str(h["pid"] or "-") for h in hijos),
        }

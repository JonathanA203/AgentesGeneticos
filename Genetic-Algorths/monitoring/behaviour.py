import asyncio

from config import METRICS_INTERVAL, METRICS_CSV_PATH
from monitoring.collectors import SystemCollector, ProcessCollector, AgentStateCollector
from monitoring.recorder import CsvRecorder


class ResourceMonitorBehaviour:
    """Función de monitoreo de recursos del Monitor: muestrea periódicamente
    todos los colectores registrados y escribe una fila por muestra en el CSV.

    Corre en paralelo al FSM como tarea asyncio. Para medir algo nuevo, agregar
    un colector a `self.collectors`.
    """

    def __init__(self, agent):
        self.agent = agent
        self.period = METRICS_INTERVAL
        self.collectors = []
        self.recorder = None
        self._stop_event = asyncio.Event()

    def stop(self) -> None:
        self._stop_event.set()

    async def run_loop(self) -> None:
        self.recorder = CsvRecorder(METRICS_CSV_PATH)
        self.collectors = [
            AgentStateCollector(self.agent),
            SystemCollector(),
            ProcessCollector(),
        ]
        self.agent.recorder = self.recorder  # el FSM lo usa para imprimir el resumen final
        self.agent.metrics_ready.set()

        try:
            while not self._stop_event.is_set():
                sample = {}
                for collector in self.collectors:
                    sample.update(collector.collect())
                self.recorder.write(sample)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self.period)
                except asyncio.TimeoutError:
                    pass
        finally:
            for collector in self.collectors:
                collector.close()
            self.recorder.close()

import os

import psutil

from behaviors import run_behaviors
from functions import FUNCTIONS
from ipc import send_one_message
from log_config import get_logger

log = get_logger("hijo")


# ==========================================
# AGENTE HIJO (corre en su propio proceso: avisa su PID, valida su genoma y reporta vía TCP)
# ==========================================
class OptimizerAgent:
    def __init__(
        self,
        child_name: str,
        function_name: str,
        genome: list,
        monitor_host: str,
        monitor_port: int,
        run_id: str,
        behaviors: list[str] | None = None,
    ):
        self.name = child_name
        self.function_name = function_name
        self.genome = genome
        self.monitor_host = monitor_host
        self.monitor_port = monitor_port
        self.run_id = run_id
        self.behaviors = behaviors or []

    async def _inform(self, body: dict) -> None:
        await send_one_message(
            self.monitor_host,
            self.monitor_port,
            {"run_id": self.run_id, **body},
        )

    async def run(self) -> int:
        fn = FUNCTIONS[self.function_name]
        genome = self.genome

        # 1. Avisar al monitor de este proceso: el monitor lo vigilará por PID.
        #    create_time evita confundirlo con otro proceso si el sistema reutiliza el PID.
        proc = psutil.Process(os.getpid())
        await self._inform({
            "type": "started",
            "pid": proc.pid,
            "create_time": proc.create_time(),
            "function": fn.name,
        })
        log.info(
            f"[{self.name}] Proceso {proc.pid} iniciado. Validando genoma "
            f"{[round(g, 4) for g in genome]} en '{fn.name}'..."
        )

        # 2. Capa de comportamientos de laboratorio (extensible; ver behaviors.py).
        ctx = {
            "run_id": self.run_id,
            "function": fn.name,
            "genome": genome,
            "pid": proc.pid,
        }
        if not run_behaviors(self.behaviors, ctx):
            reason = f"comportamiento abortado ({', '.join(self.behaviors)})"
            log.warning(f"[{self.name}] Un comportamiento abortó; notificando al monitor y saliendo.")
            try:
                await self._inform({
                    "type": "aborted",
                    "pid": proc.pid,
                    "reason": reason,
                })
            except Exception as exc:
                log.warning(f"[{self.name}] No se pudo notificar el aborto al monitor: {exc}")
            return 1

        # 3. Validar y reportar el resultado
        valor = fn.func(genome)
        log.info(
            f"[{self.name}] f(genoma) = {valor:.6f} (óptimo conocido {fn.known_optimum}). "
            f"Enviando resultado al monitor."
        )
        await self._inform({
            "type": "result",
            "function": fn.name,
            "goal": fn.goal,
            "best_solution": genome,
            "best_value": valor,
            "known_optimum": fn.known_optimum,
        })
        return 0

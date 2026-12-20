import asyncio
import json

from config import (
    STATE_IDLE,
    STATE_MONITORING,
    STATE_SPAWNING,
    FUNCTIONS_TO_OPTIMIZE,
    METRICS_ENABLED,
    IPC_HOST,
    IPC_PORT,
)
from agents.states import IdleState, MonitoringState, SpawningState
from log_config import get_logger
from monitoring import ResourceMonitorBehaviour

log = get_logger("monitor")


# ==========================================
# AGENTE MONITOR (Orquestador FSM nativo sobre asyncio + TCP loopback)
# ==========================================
class ParentAgent:
    def __init__(self, host: str = IPC_HOST, port: int = IPC_PORT):
        self.ipc_host = host
        self.ipc_port = port
        self.server: asyncio.AbstractServer | None = None
        self.inbox: asyncio.Queue[dict] = asyncio.Queue()

        # Variables internas de la "memoria" del agente
        self.funciones_pendientes = list(FUNCTIONS_TO_OPTIMIZE)
        self.resultados = []
        self.spawners_creados = 0
        self.active_children = {}  # run_id -> info del hijo (soporte multi-hijo)
        # Cola de reintentos: (función, número de intento). Es independiente de las funciones
        # activas, así que varios fallos simultáneos no se pisan ni se relanza un hijo que sigue vivo.
        self.reintentos_pendientes = []
        self.intentos = []  # historial de intentos: función, pid, veredicto y duración
        self.fase = ""  # fase actual del FSM, la lee el monitoreo de recursos
        self.recorder = None
        self.metrics_ready = asyncio.Event()
        if not METRICS_ENABLED:
            self.metrics_ready.set()

        # Valores por defecto (main.py puede sobrescribirlos antes de run)
        self.max_children = 1
        self.demo_mode = False
        self.child_behaviors = []

        self._running = False
        self._monitor_task: asyncio.Task | None = None
        self._monitor_behaviour: ResourceMonitorBehaviour | None = None

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Recibe mensajes NDJSON enviados por los procesos hijo vía TCP loopback."""
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                try:
                    body = json.loads(text)
                    if isinstance(body, dict):
                        await self.inbox.put(body)
                except json.JSONDecodeError:
                    log.warning(f"[IPC] Mensaje JSON inválido recibido: {text[:120]}")
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    def stop(self) -> None:
        self._running = False

    async def run(self) -> None:
        self.server = await asyncio.start_server(self._handle_client, self.ipc_host, self.ipc_port)
        sockname = self.server.sockets[0].getsockname()
        self.ipc_host = sockname[0]
        self.ipc_port = sockname[1]
        log.info(f"[IPC] Servidor TCP escuchando en {self.ipc_host}:{self.ipc_port}")

        if METRICS_ENABLED:
            self._monitor_behaviour = ResourceMonitorBehaviour(self)
            self._monitor_task = asyncio.create_task(self._monitor_behaviour.run_loop())

        states = {
            STATE_IDLE: IdleState(self),
            STATE_SPAWNING: SpawningState(self),
            STATE_MONITORING: MonitoringState(self),
        }
        current = STATE_IDLE
        self._running = True

        try:
            while self._running:
                state = states[current]
                state.next_state = None
                await state.run()
                if not self._running:
                    break
                current = state.next_state or STATE_IDLE
        finally:
            if self._monitor_behaviour is not None:
                self._monitor_behaviour.stop()
            if self._monitor_task is not None:
                try:
                    await asyncio.wait_for(self._monitor_task, timeout=5)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    self._monitor_task.cancel()
            if self.server is not None:
                self.server.close()
                try:
                    await self.server.wait_closed()
                except Exception:
                    pass

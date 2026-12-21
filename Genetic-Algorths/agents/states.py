import asyncio
import time

from config import STATE_IDLE, STATE_SPAWNING, STATE_MONITORING
from functions import FUNCTIONS, random_genome
from log_config import get_logger
from agents.spawner_agent import run_spawner
from agents.supervision import child_alive, kill_child, evaluar_hijo

log = get_logger("monitor")


# ==========================================
# ESTADOS DEL AGENTE MONITOR
# IDLE -> SPAWNING -> MONITORING -> IDLE
#                 ^----(reintento)----+
#
# Con max_children > 1 el monitor puede tener varios hijos activos a la vez.
# La lógica de veredicto por hijo vive en supervision.evaluar_hijo().
#
# Trabajo pendiente = funciones nuevas (funciones_pendientes) + reintentos
# (reintentos_pendientes) + hijos en marcha (active_children). Son tres colecciones
# separadas: un reintento nunca se confunde con una función que ya está corriendo.
#
# Todos los estados leen su configuración de `agent.settings` (config.Settings).
# ==========================================
def _hay_trabajo(agent) -> bool:
    return bool(agent.funciones_pendientes or agent.reintentos_pendientes or agent.active_children)


class State:
    def __init__(self, agent):
        self.agent = agent
        self.settings = agent.settings
        self.next_state: str | None = None

    def set_next_state(self, state_name: str) -> None:
        self.next_state = state_name


class IdleState(State):
    async def run(self):
        try:
            await asyncio.wait_for(self.agent.metrics_ready.wait(), timeout=15)
        except asyncio.TimeoutError:
            pass
        self.agent.fase = STATE_IDLE
        log.info("[IDLE] Revisando si hay funciones pendientes...")

        if _hay_trabajo(self.agent):
            log.info("[IDLE] Trabajo pendiente. Cambiando a estado SPAWNING.")
            self.set_next_state(STATE_SPAWNING)
        else:
            log.info("[IDLE] No hay más funciones. Misión cumplida.")
            self._informe_final()
            self.agent.stop()

    def _informe_final(self) -> None:
        agent = self.agent
        for r in agent.resultados:
            log.info(
                f"  {r['function']} ({r['goal']}): {r['best_value']:.6f} "
                f"(óptimo conocido {r['known_optimum']}) en {[round(g, 4) for g in r['best_solution']]}"
            )
        fallidas = {i["function"] for i in agent.intentos} - {r["function"] for r in agent.resultados}
        if fallidas:
            log.error(f"  SIN RESULTADO tras {self.settings.max_attempts} intentos: {sorted(fallidas)}")
        log.info("Intentos de hijos (cada hijo es un proceso independiente):")
        log.info(f"  {'función':<10}{'intento':>8}{'pid':>8}  {'veredicto':<12}{'duración s':>10}")
        for i in agent.intentos:
            log.info(
                f"  {i['function']:<10}{i['attempt']:>8}{str(i['pid'] or '-'):>8}  "
                f"{i['verdict']:<12}{i['seconds']:>10.1f}"
            )
        if agent.recorder:
            log.info("Consumo de recursos:")
            for linea in agent.recorder.summary().splitlines():
                log.info(f"  {linea}")


class SpawningState(State):
    async def run(self):
        self.agent.fase = STATE_SPAWNING
        max_children = self.settings.max_children

        activos = len(self.agent.active_children)
        slots = max(0, max_children - activos)

        if slots == 0:
            log.info(f"[SPAWNING] Ya hay {activos} hijo(s) activo(s) (máx {max_children}). Esperando.")
            self.set_next_state(STATE_MONITORING)
            return

        # Primero los reintentos, luego las funciones nuevas
        to_spawn = []
        while slots > 0 and self.agent.reintentos_pendientes:
            to_spawn.append(self.agent.reintentos_pendientes.pop(0))
            slots -= 1
        while slots > 0 and self.agent.funciones_pendientes:
            to_spawn.append((self.agent.funciones_pendientes.pop(0), 1))
            slots -= 1

        if not to_spawn:
            self.set_next_state(STATE_MONITORING if activos > 0 else STATE_IDLE)
            return

        for funcion, intento in to_spawn:
            self._lanzar(funcion, intento)

        self.set_next_state(STATE_MONITORING)

    def _lanzar(self, funcion: str, intento: int) -> None:
        agent = self.agent
        agent.spawners_creados += 1
        run_id = f"{funcion}-{int(time.time())}_{intento}"
        spawner_name = f"spawner_{agent.spawners_creados}_{int(time.time())}"
        log.info(
            f"[SPAWNING] Lanzando spawner {spawner_name} "
            f"(intento {intento}/{self.settings.max_attempts} de '{funcion}')"
        )

        genoma_base = random_genome(FUNCTIONS[funcion])
        orden = {
            "spawner_name": spawner_name,
            "function": funcion,
            "genome": genoma_base,
            "monitor_host": agent.ipc_host,
            "monitor_port": agent.ipc_port,
            "run_id": run_id,
            "behaviors": self.settings.behaviors,
        }
        log.info(
            f"[SPAWNING] Orden enviada: optimizar '{funcion}' con genoma base "
            f"{[round(g, 3) for g in genoma_base]}."
        )

        task = asyncio.create_task(run_spawner(orden, agent.inbox))
        task.add_done_callback(self._on_spawner_done)

        agent.active_children[run_id] = {
            "function": funcion,
            "attempt": intento,
            "pid": None,
            "create_time": None,
            "arrancado": False,
            "resultado": None,
            "gone_since": None,
            "t0": time.monotonic(),
            "veredicto": None,
        }

    @staticmethod
    def _on_spawner_done(task: asyncio.Task) -> None:
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                log.error(f"[SPAWNING] Error en tarea spawner: {exc}")


class MonitoringState(State):
    """Vigila a los hijos activos: mensajes por socket TCP + estado del proceso en el SO.
    Soporta varios hijos en paralelo (settings.max_children)."""

    async def run(self):
        agent = self.agent
        agent.fase = STATE_MONITORING
        log.info(f"[MONITORING] Vigilando {len(agent.active_children)} hijo(s) activo(s)...")

        while agent.active_children:
            try:
                body = await asyncio.wait_for(agent.inbox.get(), timeout=self.settings.poll_interval)
            except asyncio.TimeoutError:
                body = None

            if isinstance(body, dict):
                self._procesar_mensaje(body)

            cerrados = await self._revisar_hijos()
            for run_id in cerrados:
                self._cerrar_hijo(run_id)

            # Si hay un hueco libre y trabajo por lanzar, salir a SPAWNING para rellenarlo
            if (len(agent.active_children) < self.settings.max_children and
                    (agent.reintentos_pendientes or agent.funciones_pendientes)):
                break

        self.set_next_state(STATE_SPAWNING if _hay_trabajo(agent) else STATE_IDLE)

    def _procesar_mensaje(self, body: dict) -> None:
        """Aplica un mensaje (launched/started/result/aborted) al registro del hijo correspondiente."""
        run_id = body.get("run_id")
        child = self.agent.active_children.get(run_id)
        if child is None:
            return  # mensaje de un intento anterior o ajeno: se ignora
        t = body.get("type")
        if t == "launched":
            child["pid"] = body["pid"]
            child["create_time"] = body["create_time"]
            log.info(f"[MONITORING] Proceso hijo lanzado: PID {body['pid']} (run {run_id}).")
        elif t == "started":
            child["pid"] = body["pid"]
            child["create_time"] = body["create_time"]
            child["arrancado"] = True
            log.info(f"[MONITORING] El hijo confirmó su arranque (PID {body['pid']}, run {run_id}).")
        elif t == "result":
            child["resultado"] = body
            child["veredicto"] = "exito"
        elif t == "aborted":
            child["abort_reason"] = body.get("reason", "comportamiento abortado")
            child["veredicto"] = "abortado"
            log.warning(
                f"[MONITORING] El hijo reportó aborto de comportamiento "
                f"(PID {body.get('pid') or '-'}, run {run_id}): {child['abort_reason']}."
            )

    async def _revisar_hijos(self) -> list[str]:
        """Evalúa a cada hijo sin veredicto y devuelve los run_id que quedaron cerrados."""
        cerrados = []
        for run_id, child in list(self.agent.active_children.items()):
            if child["veredicto"] is None:
                pid, create_time = child["pid"], child["create_time"]
                vivo = None if pid is None else child_alive(pid, create_time)
                veredicto, matar = evaluar_hijo(child, vivo, time.monotonic(), self.settings)
                if matar:
                    # En un hilo: kill_child espera hasta 5 s y no debe congelar el event loop
                    await asyncio.to_thread(kill_child, pid, create_time)
                child["veredicto"] = veredicto
            if child["veredicto"] is not None:
                cerrados.append(run_id)
        return cerrados

    def _cerrar_hijo(self, run_id: str) -> None:
        """Registra el intento, guarda el resultado o programa el reintento."""
        agent = self.agent
        child = agent.active_children.pop(run_id)
        funcion, intento, pid = child["function"], child["attempt"], child["pid"]
        veredicto = child["veredicto"]
        max_attempts = self.settings.max_attempts
        agent.intentos.append({
            "function": funcion,
            "attempt": intento,
            "pid": pid,
            "verdict": veredicto,
            "seconds": time.monotonic() - child["t0"],
        })

        if veredicto == "exito":
            resultado = child["resultado"]
            log.info(f"[MONITORING] ¡Resultado recibido!: {resultado['function']} -> {resultado['best_value']:.6f}")
            resultado.update({"pid": pid, "attempts": intento})
            agent.resultados.append(resultado)
            return

        log.warning(
            f"[MONITORING] FALLO del hijo de '{funcion}': {veredicto.upper()} "
            f"(pid {pid or '-'}, intento {intento}/{max_attempts})."
        )
        if intento < max_attempts:
            agent.reintentos_pendientes.append((funcion, intento + 1))
            log.warning(f"[MONITORING] '{funcion}' se reintentará con un hijo nuevo (intento {intento + 1}).")
        else:
            log.error(f"[MONITORING] Se agotaron los intentos para '{funcion}'. Se continúa con las demás.")

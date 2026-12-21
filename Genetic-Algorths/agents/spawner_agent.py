import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

from config import DEFAULT_CHILD_BEHAVIORS
from functions import FUNCTIONS
from ga_report import guardar_historial, resumen_ga
from genetic import evolve_best_genome
from log_config import get_logger

log = get_logger("spawner")

ROOT = Path(__file__).resolve().parent.parent
# Carpeta de logs de los procesos hijo (se puede cambiar con AGENTES_CHILD_LOG_DIR)
LOG_DIR = Path(os.environ.get("AGENTES_CHILD_LOG_DIR", ROOT / "logs" / "hijos"))
# Historial por generación del algoritmo genético, un CSV por intento (se puede cambiar con AGENTES_GA_LOG_DIR)
GA_LOG_DIR = Path(os.environ.get("AGENTES_GA_LOG_DIR", ROOT / "logs" / "ga"))


# ==========================================
# SPAWNER (One-shot: evoluciona el mejor individuo, lanza su proceso hijo y avisa al monitor)
# ==========================================
async def run_spawner(orden: dict, inbox: asyncio.Queue) -> None:
    name = orden.get("spawner_name", "spawner")
    fn = FUNCTIONS[orden["function"]]
    log.info(f"[{name}] Orden recibida: '{fn.name}' ({fn.goal}), genoma base {[round(g, 3) for g in orden['genome']]}")

    # Selección, cruza y mutación (DEAP) en un hilo para no frenar el loop asyncio
    mejor = await asyncio.to_thread(evolve_best_genome, fn, orden["genome"])
    run_id = orden["run_id"]  # identifica este intento; el monitor ignora mensajes de otros
    log.info(f"[{name}] {resumen_ga(fn, mejor)}")
    log.info(
        f"[{name}] Mejor individuo: {[round(g, 4) for g in mejor['genome']]} (f={mejor['value']:.6f}). "
        f"Historial: {guardar_historial(GA_LOG_DIR, run_id, mejor['history'])}"
    )
    child_name = f"hijo_{fn.name}_{run_id.split('-', 1)[1]}"
    log.info(f"[{name}] Lanzando proceso hijo {child_name}")

    # Comportamientos de laboratorio que el hijo ejecutará
    behaviors = orden.get("behaviors")
    if behaviors is None:
        behaviors = list(DEFAULT_CHILD_BEHAVIORS)
    behaviors_str = ",".join(behaviors) if behaviors else ""

    # El hijo es un proceso independiente: reportará su PID y resultado al monitor vía socket TCP
    cmd = [
        sys.executable,
        str(ROOT / "child_main.py"),
        "--child-name", child_name,
        "--function", fn.name,
        "--genome", json.dumps(mejor["genome"]),
        "--monitor-host", orden["monitor_host"],
        "--monitor-port", str(orden["monitor_port"]),
        "--run-id", run_id,
        "--behaviors", behaviors_str,
    ]
    # La salida del hijo va a su propio log, porque un proceso sin consola no la mostraría
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / f"{child_name}.log", "w", encoding="utf-8") as fh:
        proc = subprocess.Popen(
            cmd,
            cwd=ROOT,
            stdout=fh,
            stderr=subprocess.STDOUT,
            env={
                **{k: v for k, v in os.environ.items() if k != "AGENTES_LOG_FILE"},
                "PYTHONIOENCODING": "utf-8",
            },
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

    # Avisar al monitor del PID ya mismo: así puede vigilarlo incluso si el hijo muere antes
    # de conectarse (el aviso propio del hijo llega más tarde, cuando su proceso ya arrancó)
    try:
        create_time = psutil.Process(proc.pid).create_time()
    except psutil.NoSuchProcess:
        create_time = time.time()  # murió al instante: la hora de creación es la de ahora

    await inbox.put({
        "type": "launched",
        "run_id": run_id,
        "pid": proc.pid,
        "create_time": create_time,
    })

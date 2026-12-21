"""Punto de entrada del proceso hijo. Lo lanza el Spawner; no se ejecuta a mano.

Cada hijo es un proceso del sistema operativo independiente: si el EDR (o cualquier otra cosa)
lo termina, el monitor y el resto del sistema siguen vivos.

Comportamientos de laboratorio (behaviors.py) se pueden activar con --behaviors.
"""
import argparse
import asyncio
import json
import sys

from config import DEFAULT_CHILD_BEHAVIORS
from agents.optimizer_agent import OptimizerAgent


async def main(args) -> int:
    if args.behaviors is not None:  # "" significa explícitamente «ninguno»
        behaviors = [b.strip() for b in args.behaviors.split(",") if b.strip()]
    else:
        behaviors = list(DEFAULT_CHILD_BEHAVIORS)

    agent = OptimizerAgent(
        child_name=args.child_name,
        function_name=args.function,
        genome=json.loads(args.genome),
        monitor_host=args.monitor_host,
        monitor_port=args.monitor_port,
        run_id=args.run_id,
        behaviors=behaviors,
    )
    return await agent.run()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--child-name", required=True)
    ap.add_argument("--function", required=True)
    ap.add_argument("--genome", required=True, help="genoma en JSON")
    ap.add_argument("--monitor-host", required=True)
    ap.add_argument("--monitor-port", type=int, required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument(
        "--behaviors",
        default=None,
        help="comportamientos de laboratorio separados por comas (ver behaviors.py); "
             "vacío = ninguno; si se omite se usa el valor por defecto de config",
    )
    sys.exit(asyncio.run(main(ap.parse_args())))

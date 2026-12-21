"""Punto de entrada del sistema multi-agente (ejecución nativa sobre sockets TCP locales).

Banderas CLI:
  --children N   Número máximo de hijos concurrentes (default: 1, o AGENTES_MAX_CHILDREN).
  --demo         Activa el modo demo (permite/espera el uso del inyector de fallos).
                 Sin esta bandera se asume entorno real con EDR u otro supervisor externo.
  --behaviors    Lista separada por comas de comportamientos de laboratorio que
                 ejecutarán los hijos (ver behaviors.py). Ejemplo: low_profile,lab_artifact
"""
import argparse
import asyncio

from config import Settings, MAX_CHILDREN
from log_config import get_logger
from agents.parent_agent import ParentAgent

log = get_logger("main")


def parse_args():
    ap = argparse.ArgumentParser(
        description="Sistema multi-agente con algoritmos genéticos (DEAP) y supervisión nativa de hijos."
    )
    ap.add_argument(
        "--children",
        type=int,
        default=None,
        metavar="N",
        help=f"Número máximo de hijos concurrentes (default: {MAX_CHILDREN}). "
             "Con N>1 el monitor puede tener varios procesos hijo activos a la vez.",
    )
    ap.add_argument(
        "--demo",
        action="store_true",
        default=None,
        help="Modo demo: se asume el uso del inyector de fallos (tools/fault_injector.py). "
             "Sin esta bandera se trabaja contra el entorno real (EDR u otro).",
    )
    ap.add_argument(
        "--behaviors",
        type=str,
        default=None,
        help="Comportamientos de laboratorio para los hijos, separados por comas "
             "(ej: low_profile,lab_artifact,heartbeat). Ver behaviors.py.",
    )
    return ap.parse_args()


def build_settings(args) -> Settings:
    """Configuración efectiva: CLI > variables de entorno > valores por defecto de config.py."""
    settings = Settings()
    if args.children is not None:
        settings.max_children = args.children
    if args.demo is not None:
        settings.demo = args.demo
    if args.behaviors is not None:
        settings.behaviors = [b.strip() for b in args.behaviors.split(",") if b.strip()]
    settings.validate()
    return settings


async def main():
    settings = build_settings(parse_args())

    log.info("Iniciando Sistema Multi-Agente v2 (DEAP, nativo TCP loopback)...")
    log.info(f"  max_children = {settings.max_children}")
    log.info(f"  demo_mode    = {settings.demo}  "
             f"({'inyector de fallos permitido' if settings.demo else 'entorno real / EDR'})")
    log.info(f"  behaviors    = {settings.behaviors or '(ninguno)'}")

    if settings.demo:
        log.info("  [demo] Recuerda lanzar el inyector en otra terminal si quieres simular muertes/cuelgues:")
        log.info("         python tools/fault_injector.py --kill sphere:1 --duration 90")
    else:
        log.info("  [real] No se usará el inyector. La supervivencia depende del entorno real (EDR, etc.).")

    padre = ParentAgent(settings)
    try:
        await padre.run()
    except KeyboardInterrupt:
        log.info("Interrupción recibida; deteniendo monitor...")
        padre.stop()


if __name__ == "__main__":
    asyncio.run(main())

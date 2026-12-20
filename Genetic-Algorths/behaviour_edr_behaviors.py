"""Comportamientos de laboratorio de Behaviour-EDR para el sistema multi-agente.

Importa el registro de comportamientos de Genetic-Algorths (proyecto hermano)
sin copiar ni modificar su código.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Localizar Genetic-Algorths como proyecto hermano.
# Este archivo vive en <repo>/Behaviour-EDR/behaviour_edr_behaviors.py
# Genetic-Algorths vive en <repo>/Genetic-Algorths/
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent          # <repo>/Behaviour-EDR
_REPO_ROOT = _HERE.parent                         # <repo>
_GENETIC_DIR = _REPO_ROOT / "Genetic-Algorths"    # <repo>/Genetic-Algorths

if not _GENETIC_DIR.is_dir():
    raise ImportError(
        f"No se encontró Genetic-Algorths en {_GENETIC_DIR}. "
        "Asegúrate de que ambos proyectos están en el mismo repositorio."
    )

sys.path.insert(0, str(_GENETIC_DIR))
from behaviors import register, available  # noqa: E402
from log_config import get_logger  # noqa: E402

log = get_logger("behaviour_edr")

# Ruta a los binarios de la PoC en el proyecto hermano Behaviour-EDR
OUT_DIR = _REPO_ROOT / "Behaviour-EDR" / "out"


def _run_edr_binary(exe_name: str, args: list[str] | None = None, timeout: int = 10) -> bool:
    """Ejecuta un binario de Behaviour-EDR/out/ y registra stdout, stderr y returncode."""
    exe = OUT_DIR / exe_name
    if not exe.exists():
        log.error(f"no existe {exe}")
        return False

    cmd = [str(exe), *(args or [])]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode == 0:
            log.info(f"{exe_name} rc={result.returncode} stdout={stdout!r} stderr={stderr!r}")
            return True
        log.error(f"{exe_name} falló rc={result.returncode} stdout={stdout!r} stderr={stderr!r}")
        return False
    except subprocess.TimeoutExpired as exc:
        log.error(f"{exe_name} expiró tras {timeout}s: {exc}")
        return False
    except OSError as exc:
        log.error(f"error del sistema al ejecutar {exe_name} (posible bloqueo EDR/AV): {exc}")
        return False
    except Exception as exc:
        log.error(f"error inesperado ejecutando {exe_name}: {exc}")
        return False


@register("edr_noop")
def _edr_noop(ctx: dict) -> bool:
    """Comportamiento de control: no hace nada. Útil para probar la integración."""
    log.info("edr_noop: OK (integración funcionando)")
    return True


@register("edr_check_binaries")
def _edr_check_binaries(ctx: dict) -> bool:
    """Comprueba que los binarios de la PoC existen, sin ejecutarlos."""
    expected = ["baseline.exe", "direct_syscall.exe", "injector.exe"]
    missing = [name for name in expected if not (OUT_DIR / name).exists()]
    if missing:
        log.error(f"FALTAN binarios en {OUT_DIR}: {missing}")
        return False
    log.info(f"binarios encontrados en {OUT_DIR}: {expected}")
    return True


@register("edr_run_baseline")
def _edr_run_baseline(ctx: dict) -> bool:
    """Ejecuta baseline.exe (ruta convencional) y captura su salida."""
    return _run_edr_binary("baseline.exe", timeout=10)


@register("edr_run_direct_syscall")
def _edr_run_direct_syscall(ctx: dict) -> bool:
    """Ejecuta direct_syscall.exe (direct syscall clásico) y captura su salida."""
    return _run_edr_binary("direct_syscall.exe", timeout=10)


@register("edr_run_injector")
def _edr_run_injector(ctx: dict) -> bool:
    """Ejecuta injector.exe sobre un proceso objetivo (por defecto mspaint.exe)."""
    target = ctx.get("inject_target", "mspaint.exe")
    return _run_edr_binary("injector.exe", [target], timeout=30)

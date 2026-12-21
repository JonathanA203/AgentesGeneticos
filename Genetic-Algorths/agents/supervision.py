import psutil

# Tolerancia (s) al comparar la hora de creación de un proceso, para detectar PIDs reutilizados
CREATE_TIME_TOLERANCE = 1.0


def _same_process(pid: int, create_time: float):
    """Devuelve el proceso solo si el PID sigue siendo el del hijo original."""
    try:
        proc = psutil.Process(pid)
        if abs(proc.create_time() - create_time) > CREATE_TIME_TOLERANCE:
            return None  # el PID fue reutilizado por otro proceso: el hijo original ya no existe
        return proc
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def child_alive(pid: int, create_time: float) -> bool:
    """¿Sigue vivo el proceso del hijo? Consulta al sistema operativo, no depende de que el hijo coopere."""
    proc = _same_process(pid, create_time)
    if proc is None:
        return False
    try:
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def kill_child(pid: int, create_time: float) -> bool:
    """Termina el proceso de un hijo colgado. Devuelve True si lo terminó."""
    proc = _same_process(pid, create_time)
    if proc is None:
        return False
    try:
        proc.kill()
        proc.wait(timeout=5)
        return True
    except (psutil.NoSuchProcess, psutil.TimeoutExpired, psutil.AccessDenied):
        return False


# ---------------------------------------------------------------------------
# Decisión de veredicto (lógica pura: no toca el sistema operativo, se puede probar sin procesos)
# ---------------------------------------------------------------------------
def evaluar_hijo(child: dict, vivo: bool | None, ahora: float, settings) -> tuple[str | None, bool]:
    """Decide el veredicto de un hijo que aún no lo tiene.

    Args:
        child:    registro del hijo (`active_children[run_id]`): usa `pid`, `arrancado`, `t0`
                  y `gone_since` (este último lo actualiza la función).
        vivo:     resultado de `child_alive`; `None` si todavía no se conoce el PID.
        ahora:    `time.monotonic()` actual.
        settings: `config.Settings` (start_timeout, child_timeout, death_grace).

    Returns:
        (veredicto, matar): veredicto es "sin_arranque", "colgado", "muerto" o None (sigue en
        marcha); `matar` indica que el proceso sigue vivo y hay que terminarlo.
    """
    elapsed = ahora - child["t0"]
    if vivo is None:  # el PID aún no se conoce: ni el spawner ni el hijo han avisado
        return ("sin_arranque", False) if elapsed > settings.start_timeout else (None, False)
    if vivo:
        child["gone_since"] = None
        if elapsed > settings.child_timeout:
            return "colgado", True
        if not child["arrancado"] and elapsed > settings.start_timeout:
            return "sin_arranque", True
        return None, False
    # El proceso ya no existe: se da un margen por si el resultado va en camino por el socket
    child["gone_since"] = child["gone_since"] or ahora
    if ahora - child["gone_since"] >= settings.death_grace:
        return "muerto", False
    return None, False

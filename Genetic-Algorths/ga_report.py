"""Reportes de una evolución genética: resumen de una línea y CSV por generación.

Separado del spawner (que solo orquesta) para que `genetic.py` quede como algoritmo puro y
estos formatos puedan reutilizarse (por ejemplo desde la UI).
"""
from __future__ import annotations

import csv
from pathlib import Path


def resumen_ga(fn, mejor: dict) -> str:
    """Una línea con lo esencial de la evolución: coste, convergencia, semilla y última mejora."""
    hist = mejor["history"]
    mejora = lambda a, b: b > a if fn.goal == "max" else b < a
    ultima_mejora, ref = 0, hist[0]["best"]
    for h in hist[1:]:
        if mejora(ref, h["best"]):
            ref, ultima_mejora = h["best"], h["gen"]
    return (
        f"AG: {hist[-1]['gen']} generaciones, {hist[-1]['evals']} evaluaciones en {mejor['elapsed_s']:.2f} s | "
        f"semilla {mejor['seed']} | "
        f"mejor: {hist[0]['best']:.6g} (gen 0) -> {hist[-1]['best']:.6g} (gen {hist[-1]['gen']}), "
        f"última mejora en gen {ultima_mejora}"
    )


def guardar_historial(directorio: Path, run_id: str, history: list) -> Path:
    """Escribe el historial por generación en `<directorio>/<run_id>.csv` y devuelve la ruta."""
    directorio = Path(directorio)
    directorio.mkdir(parents=True, exist_ok=True)
    path = directorio / f"{run_id}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["gen", "best", "mean", "std", "evals"])
        w.writeheader()
        w.writerows(history)
    return path

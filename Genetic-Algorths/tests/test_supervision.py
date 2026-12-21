"""Pruebas de la lógica de veredicto (sin lanzar procesos)."""
import unittest

from config import Settings
from agents.supervision import evaluar_hijo

S = Settings(start_timeout=10, child_timeout=30, death_grace=2)


def hijo(**kw):
    base = {"pid": 123, "arrancado": True, "t0": 0.0, "gone_since": None}
    return {**base, **kw}


class EvaluarHijoTest(unittest.TestCase):
    def test_sin_pid_espera_hasta_start_timeout(self):
        self.assertEqual(evaluar_hijo(hijo(pid=None), None, 5.0, S), (None, False))
        self.assertEqual(evaluar_hijo(hijo(pid=None), None, 11.0, S), ("sin_arranque", False))

    def test_vivo_dentro_de_plazos_sigue(self):
        self.assertEqual(evaluar_hijo(hijo(), True, 20.0, S), (None, False))

    def test_vivo_pasado_child_timeout_es_colgado_y_se_mata(self):
        self.assertEqual(evaluar_hijo(hijo(), True, 31.0, S), ("colgado", True))

    def test_vivo_que_nunca_confirmo_arranque_se_mata(self):
        self.assertEqual(evaluar_hijo(hijo(arrancado=False), True, 11.0, S), ("sin_arranque", True))

    def test_proceso_desaparecido_respeta_margen_de_gracia(self):
        c = hijo()
        self.assertEqual(evaluar_hijo(c, False, 5.0, S), (None, False))   # empieza la gracia
        self.assertEqual(evaluar_hijo(c, False, 6.0, S), (None, False))
        self.assertEqual(evaluar_hijo(c, False, 7.0, S), ("muerto", False))

    def test_si_reaparece_se_reinicia_la_gracia(self):
        c = hijo()
        evaluar_hijo(c, False, 5.0, S)
        evaluar_hijo(c, True, 6.0, S)
        self.assertIsNone(c["gone_since"])


class SettingsTest(unittest.TestCase):
    def test_valores_invalidos(self):
        with self.assertRaises(ValueError):
            Settings(max_children=0)
        with self.assertRaises(ValueError):
            Settings(child_timeout=0)


class ChildMainTest(unittest.TestCase):
    def test_behaviors_vacio_significa_ninguno(self):
        """Regresión: `--behaviors ""` no debe caer al valor por defecto (low_profile)."""
        import subprocess, sys, textwrap
        code = textwrap.dedent("""
            import asyncio, child_main
            from types import SimpleNamespace
            seen = {}
            class Fake:
                def __init__(self, **kw): seen.update(kw)
                async def run(self): return 0
            child_main.OptimizerAgent = Fake
            def go(b):
                a = SimpleNamespace(behaviors=b, child_name="c", function="sphere", genome="[0,0,0]",
                                    monitor_host="x", monitor_port=1, run_id="r")
                asyncio.run(child_main.main(a)); return seen["behaviors"]
            assert go("") == [], go("")
            assert go("noop,heartbeat") == ["noop", "heartbeat"]
            assert go(None) == ["low_profile"]
        """)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()

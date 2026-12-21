"""Pruebas del algoritmo genético y de las funciones objetivo."""
import sys
import threading
import unittest

from functions import FUNCTIONS
from genetic import evolve_best_genome


class GeneticTest(unittest.TestCase):
    def test_misma_semilla_mismo_resultado(self):
        fn = FUNCTIONS["rastrigin"]
        a = evolve_best_genome(fn, [1.0, 1.0], seed=7)
        b = evolve_best_genome(fn, [1.0, 1.0], seed=7)
        self.assertEqual(a["genome"], b["genome"])
        self.assertEqual(a["seed"], 7)

    def test_reproducible_con_hilos_concurrentes(self):
        fn = FUNCTIONS["sphere"]
        ref = evolve_best_genome(fn, [1.0] * 3, seed=3)["genome"]
        out = []
        ts = [threading.Thread(target=lambda: out.append(evolve_best_genome(fn, [1.0] * 3, seed=3)["genome"]))
              for _ in range(3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertTrue(all(o == ref for o in out))

    def test_sin_semilla_se_genera_y_se_devuelve(self):
        r = evolve_best_genome(FUNCTIONS["peaks"], [1.0, 1.0])
        self.assertIsInstance(r["seed"], int)

    def test_converge_cerca_del_optimo(self):
        for name, tol in (("sphere", 0.1), ("rastrigin", 1.0), ("peaks", 0.05)):
            fn = FUNCTIONS[name]
            r = evolve_best_genome(fn, [1.0] * fn.dimensions, seed=1)
            self.assertLess(abs(r["value"] - fn.known_optimum), tol, name)

    def test_respeta_limites(self):
        fn = FUNCTIONS["sphere"]
        low, high = fn.bounds
        r = evolve_best_genome(fn, [high] * 3, seed=2)
        self.assertTrue(all(low <= g <= high for g in r["genome"]))

    def test_hijo_no_necesita_numpy(self):
        import subprocess
        code = "import sys, agents.optimizer_agent; sys.exit(1 if 'numpy' in sys.modules else 0)"
        self.assertEqual(subprocess.run([sys.executable, "-c", code]).returncode, 0)


if __name__ == "__main__":
    unittest.main()

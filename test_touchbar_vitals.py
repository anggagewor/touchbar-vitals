import importlib.machinery
import importlib.util
import os
import tomllib
import unittest

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "touchbar-vitals")
_loader = importlib.machinery.SourceFileLoader("tbv", _path)
_spec = importlib.util.spec_from_loader("tbv", _loader)
tbv = importlib.util.module_from_spec(_spec)
_loader.exec_module(tbv)


class Vitals(unittest.TestCase):
    def test_cpu_first_sample_is_none(self):
        pct, sample = tbv.cpu_percent(None, "cpu  100 0 0 900 0 0 0 0 0 0\n")
        self.assertIsNone(pct)
        self.assertEqual(sample, (900, 1000))

    def test_cpu_delta(self):
        pct, _ = tbv.cpu_percent((900, 1000), "cpu  150 0 0 950 0 0 0 0 0 0\n")
        self.assertEqual(pct, 50)

    def test_cpu_counts_iowait_as_idle(self):
        _, sample = tbv.cpu_percent(None, "cpu  100 0 0 800 100 0 0 0 0 0\n")
        self.assertEqual(sample, (900, 1000))

    def test_cpu_no_elapsed_ticks(self):
        pct, _ = tbv.cpu_percent((900, 1000), "cpu  100 0 0 900 0 0 0 0 0 0\n")
        self.assertIsNone(pct)

    def test_mem_percent(self):
        self.assertEqual(tbv.mem_percent("MemTotal: 1000 kB\nMemFree: 10 kB\nMemAvailable: 250 kB\n"), 75)

    def test_render(self):
        out = tbv.render(None, 75, 16)
        for s in ('MediaLayerDefault = true', 'CPU --', 'RAM 75%', 'SSD 16%',
                  'Action = "Print"', 'Action = ["LeftMeta", "L"]', 'Time = "%H:%M"'):
            self.assertIn(s, out)
        cfg = tomllib.loads(out)
        self.assertTrue(cfg["MediaLayerDefault"])
        self.assertEqual(len([k for k in cfg["MediaLayerKeys"] if len(k) > 1]), 7)

    def boxes(self, out):
        return 1 + sum(k.get("Stretch", 1) for k in tomllib.loads(out)["MediaLayerKeys"])  # +1 esc

    def test_layout_fills_grid(self):
        self.assertEqual(self.boxes(tbv.render(1, 2, 3)), tbv.GRID)

    def test_layout_pads_with_spacer(self):
        old = tbv.LAYOUT
        tbv.LAYOUT = [("cpu", 2), ("lock", 1)]
        try:
            out = tbv.render(1, 2, 3)
            self.assertEqual(self.boxes(out), tbv.GRID)
            self.assertEqual(tomllib.loads(out)["MediaLayerKeys"][-1], {"Stretch": tbv.GRID - 4})
        finally:
            tbv.LAYOUT = old

    def test_layout_gap_is_blank_spacer(self):
        old = tbv.LAYOUT
        tbv.LAYOUT = [("cpu", 1), ("gap", 3), ("lock", 1)]
        try:
            keys = tomllib.loads(tbv.render(1, 2, 3))["MediaLayerKeys"]
            self.assertEqual(keys[1], {"Stretch": 3})
            self.assertEqual(keys[-1], {"Stretch": tbv.GRID - 6})
        finally:
            tbv.LAYOUT = old

    def test_layout_overflow_raises(self):
        old = tbv.LAYOUT
        tbv.LAYOUT = [("cpu", tbv.GRID)]
        try:
            with self.assertRaises(ValueError):
                tbv.render(1, 2, 3)
        finally:
            tbv.LAYOUT = old


if __name__ == "__main__":
    unittest.main()

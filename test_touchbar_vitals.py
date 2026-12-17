import importlib.machinery
import importlib.util
import os
import tempfile
import tomllib
import unittest

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "touchbar-vitals")
_loader = importlib.machinery.SourceFileLoader("tbv", _path)
_spec = importlib.util.spec_from_loader("tbv", _loader)
tbv = importlib.util.module_from_spec(_spec)
_loader.exec_module(tbv)

VALS = {"cpu": None, "temp": 56, "ram": 75, "ssd": 16, "bat": 76, "charging": False, "plugged": False, "clock": "22:41"}


def keys(out):
    return tomllib.loads(out)["MediaLayerKeys"]


class Readers(unittest.TestCase):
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

    def test_cpu_rounds_to_step(self):  # fewer distinct values, fewer tiny-dfr reloads
        pct, _ = tbv.cpu_percent((900, 1000), "cpu  153 0 0 947 0 0 0 0 0 0\n")
        self.assertEqual(pct, 55)

    def test_cpu_temp_reads_package_sensor(self):
        with tempfile.TemporaryDirectory() as root:
            for hw, idx, label, milli in (("hwmon2", 2, "Core 0", "70000"), ("hwmon2", 1, "Package id 0", "56500"),
                                          ("hwmon5", 1, "Max PECI Reported Temperature (TCMX)", "90000")):
                os.makedirs(os.path.join(root, hw), exist_ok=True)
                for suffix, text in (("label", label), ("input", milli)):
                    with open(os.path.join(root, hw, "temp%d_%s" % (idx, suffix)), "w") as f:
                        f.write(text + "\n")
            self.assertEqual(tbv.cpu_temp(root), 56)  # whole-CPU package, not a single core

    def test_cpu_temp_missing_sensor(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(tbv.cpu_temp(root))

    def test_mem_percent(self):
        self.assertEqual(tbv.mem_percent("MemTotal: 1000 kB\nMemFree: 10 kB\nMemAvailable: 250 kB\n"), 75)


class Touch(unittest.TestCase):
    def test_btn_touch_bit(self):
        keys = bytearray(tbv.KEY_BYTES)
        self.assertFalse(tbv.pressed(keys))
        keys[0x14A // 8] = 1 << (0x14A % 8)  # BTN_TOUCH = 330
        self.assertTrue(tbv.pressed(keys))
        keys[0x14A // 8] = 0xFF ^ (1 << (0x14A % 8))  # neighbouring keys only
        self.assertFalse(tbv.pressed(keys))

    def test_unreadable_digitizer_is_not_busy(self):
        old, tbv.TOUCH_NAME = tbv.TOUCH_NAME, "no such device"
        try:
            self.assertFalse(tbv.Touch().busy())
        finally:
            tbv.TOUCH_NAME = old


class Layout(unittest.TestCase):
    def setUp(self):
        self.old = tbv.LAYOUT

    def tearDown(self):
        tbv.LAYOUT = self.old

    def boxes(self, out):
        return 1 + sum(k.get("Stretch", 1) for k in keys(out))  # +1 esc

    def test_default_layout(self):
        out, svgs = tbv.render(VALS)
        cfg = tomllib.loads(out)
        self.assertTrue(cfg["MediaLayerDefault"])
        self.assertFalse(cfg["ShowButtonOutlines"])
        self.assertEqual(self.boxes(out), tbv.GRID)
        self.assertIn('Action = "Print"', out)
        self.assertIn('Action = ["LeftMeta", "L"]', out)
        self.assertEqual(len(cfg["PrimaryLayerKeys"]), 12)  # Fn layer keeps its backgrounds

    def test_volume_buttons_use_tiny_dfr_icons(self):
        tbv.LAYOUT = [("vol-", 1, None), ("mute", 1, None), ("vol+", 1, None)]
        k = keys(tbv.render(VALS)[0])
        self.assertEqual([b["Action"] for b in k[:3]], ["VolumeDown", "Mute", "VolumeUp"])
        self.assertEqual(k[0]["Icon"], "volume_down")
        self.assertNotIn("Theme", k[0])  # bundled icon lives in /usr/share/tiny-dfr, not Hatter

    def test_pads_with_spacer(self):
        tbv.LAYOUT = [("cpu", 2, None), ("lock", 1, None)]
        out, _ = tbv.render(VALS)
        self.assertEqual(self.boxes(out), tbv.GRID)
        self.assertEqual(keys(out)[-1], {"Stretch": tbv.GRID - 4})

    def test_gap_is_blank_spacer(self):
        tbv.LAYOUT = [("cpu", 1, None), ("gap", 3, None), ("lock", 1, None)]
        k = keys(tbv.render(VALS)[0])
        self.assertEqual(k[1], {"Stretch": 3})
        self.assertEqual(k[-1], {"Stretch": tbv.GRID - 6})

    def test_overflow_raises(self):
        tbv.LAYOUT = [("cpu", tbv.GRID, None)]
        with self.assertRaises(ValueError):
            tbv.render(VALS)

    def test_no_bg_uses_native_button(self):
        tbv.LAYOUT = [("cpu", 1, None), ("bat", 1, None), ("clock", 1, None), ("shot", 1, None)]
        k = keys(tbv.render(VALS)[0])
        self.assertEqual(k[0]["Text"], "CPU --")
        self.assertEqual(k[1]["Battery"], "both")
        self.assertEqual(k[2]["Time"], "%H:%M")
        self.assertEqual(k[3]["Action"], "Print")

    def test_shot_lock_drawn_with_material_glyphs(self):
        tbv.LAYOUT = [("shot", 1, None), ("lock", 1, None)]
        out, svgs = tbv.render(VALS)
        for b, name in zip(keys(out)[:2], ("shot", "lock")):
            body = svgs[b["Icon"][4:] + ".svg"]
            self.assertIn(tbv.GLYPHS[name], body)
            self.assertIn('fill="none"', body)  # no background, like tiny-dfr's own buttons

    def test_bg_draws_svg_sized_to_boxes(self):
        tbv.LAYOUT = [("ram", 2, "#123456"), ("lock", 1, "#abcdef")]
        out, svgs = tbv.render(VALS)
        k = keys(out)
        ram, lock = k[0], k[1]
        self.assertTrue(ram["Icon"].startswith("gen/"))
        self.assertEqual(ram["IconHeight"], 60)
        self.assertEqual(ram["IconWidth"], tbv.box_px(2))
        self.assertEqual(lock["IconWidth"], tbv.box_px(1))
        ram_svg = svgs[ram["Icon"][4:] + ".svg"]
        self.assertIn("#123456", ram_svg)
        self.assertIn(">75%<", ram_svg)
        self.assertIn(tbv.GLYPHS["ram"], ram_svg)  # icon replaces the "RAM" word
        self.assertNotIn("RAM", ram_svg)
        self.assertIn(tbv.GLYPHS["lock"], svgs[lock["Icon"][4:] + ".svg"])

    def test_bg_battery_and_clock_text(self):
        tbv.LAYOUT = [("bat", 1, "#111111"), ("clock", 1, "#111111")]
        _, svgs = tbv.render(dict(VALS, charging=True))
        body = "".join(svgs.values())
        self.assertIn("76%", body)
        self.assertIn("22:41", body)
        self.assertIn(tbv.GREEN, body)  # charging

    def test_battery_glyph_follows_level_and_charging(self):
        self.assertIn("battery_3_bar", tbv.battery_icon(dict(VALS, bat=50)))
        self.assertIn("battery_0_bar", tbv.battery_icon(dict(VALS, bat=3)))
        self.assertIn("battery_full", tbv.battery_icon(dict(VALS, bat=100)))
        self.assertIn("battery_charging_full", tbv.battery_icon(dict(VALS, charging=True)))
        tbv.LAYOUT = [("bat", 2, "#111111")]
        body = "".join(tbv.render(dict(VALS, charging=True))[1].values())
        self.assertIn('<path fill="%s"' % tbv.GREEN, body)  # icon takes the state colour too

    def test_one_box_vital_stacks_icon_over_value(self):
        tbv.LAYOUT = [("temp", 1, "#111111")]
        body = "".join(tbv.render(VALS)[1].values())
        w = tbv.box_px(1)
        self.assertIn('<text x="%d"' % (w // 2), body)  # value centred under the icon, not beside it
        self.assertIn(">56°C<", body)

    def test_temp_label(self):
        self.assertEqual(tbv.label("temp", VALS)[0], "TEMP 56°C")
        self.assertEqual(tbv.label("temp", dict(VALS, temp=None))[0], "TEMP --")

    def test_bg_battery_plugged_but_held(self):  # AC on, charge limit reached
        tbv.LAYOUT = [("bat", 1, "#111111")]
        _, svgs = tbv.render(dict(VALS, plugged=True))
        self.assertIn(tbv.BLUE, "".join(svgs.values()))

    def test_align_sets_text_anchor(self):
        for align, anchor in (("left", 'text-anchor="start"'), ("right", 'text-anchor="end"'),
                              ("center", 'text-anchor="middle"')):
            tbv.LAYOUT = [("ram", 2, "#111111", align)]
            self.assertIn(anchor, "".join(tbv.render(VALS)[1].values()), align)

    def test_align_defaults_to_center(self):
        tbv.LAYOUT = [("ram", 1, "#111111")]
        self.assertIn('text-anchor="middle"', "".join(tbv.render(VALS)[1].values()))

    def test_align_invalid_raises(self):
        tbv.LAYOUT = [("ram", 1, "#111111", "top")]
        with self.assertRaises(ValueError):
            tbv.render(VALS)

    def test_box_px_matches_tiny_dfr(self):
        # tiny-dfr: unit = (2170 - 16 * (GRID - 1)) / GRID; an N-box button also covers its N - 1 gaps
        self.assertEqual(tbv.box_px(tbv.GRID), tbv.BAR_W)
        self.assertEqual(tbv.box_px(1, grid=13), 152)  # the old 13-box grid / Fn layer
        self.assertEqual(tbv.box_px(2, grid=25), 159)

    def test_default_layout_is_25_half_boxes(self):
        self.assertEqual(tbv.GRID, 25)
        self.assertEqual(1 + sum(e[1] for e in tbv.LAYOUT), 25)

    def test_svg_names_are_content_addressed(self):
        tbv.LAYOUT = [("ram", 1, "#111111")]
        a = keys(tbv.render(VALS)[0])[0]["Icon"]
        b = keys(tbv.render(dict(VALS, ram=50))[0])[0]["Icon"]
        self.assertNotEqual(a, b)
        self.assertEqual(a, keys(tbv.render(VALS)[0])[0]["Icon"])


if __name__ == "__main__":
    unittest.main()

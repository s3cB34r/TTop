from __future__ import annotations

import unittest

from ttop.collectors import SystemCollector


class BatteryTests(unittest.TestCase):
    def test_status_normalization(self) -> None:
        collector = SystemCollector()
        self.assertEqual(collector._normalize_battery_status("Charging"), "charging")
        self.assertEqual(collector._normalize_battery_status("Discharging"), "discharging")
        self.assertEqual(collector._normalize_battery_status("Full"), "full")
        self.assertEqual(collector._normalize_battery_status("Not charging"), "not charging")
        self.assertEqual(collector._normalize_battery_status("weird"), "unknown")

    def test_plugged_state(self) -> None:
        collector = SystemCollector()
        self.assertTrue(collector._battery_plugged("charging"))
        self.assertTrue(collector._battery_plugged("full"))
        self.assertFalse(collector._battery_plugged("discharging"))
        self.assertFalse(collector._battery_plugged("not charging"))
        self.assertIsNone(collector._battery_plugged("unknown"))

    def test_temperature_parsing(self) -> None:
        collector = SystemCollector()
        self.assertEqual(collector._parse_battery_temperature(350), 35.0)
        self.assertEqual(collector._parse_battery_temperature(35000), 35.0)
        self.assertEqual(collector._parse_battery_temperature("32.5"), 32.5)
        self.assertIsNone(collector._parse_battery_temperature("bad"))


if __name__ == "__main__":
    unittest.main()

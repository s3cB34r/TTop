from __future__ import annotations

import unittest

from ttop.collectors import SystemCollector
from ttop.models import ThermalZone


class TemperatureTests(unittest.TestCase):
    def test_normalize_temperature(self) -> None:
        collector = SystemCollector()
        self.assertEqual(collector._normalize_temperature(45000), 45.0)
        self.assertEqual(collector._normalize_temperature(45), 45)
        self.assertIsNone(collector._normalize_temperature(-1))
        self.assertIsNone(collector._normalize_temperature(121))

    def test_thermal_priority(self) -> None:
        collector = SystemCollector()
        self.assertEqual(collector._thermal_priority("cpu-thermal"), 0)
        self.assertEqual(collector._thermal_priority("soc_max"), 0)
        self.assertEqual(collector._thermal_priority("battery"), 1)
        self.assertEqual(collector._thermal_priority("skin"), 1)
        self.assertEqual(collector._thermal_priority("quiet-therm"), 2)

    def test_select_prefers_cpu_over_hotter_skin(self) -> None:
        collector = SystemCollector()
        selected = collector._select_thermal_zone(
            [
                ThermalZone(name="skin", temperature_c=43.0, priority=collector._thermal_priority("skin")),
                ThermalZone(name="cpu", temperature_c=39.0, priority=collector._thermal_priority("cpu")),
            ]
        )
        self.assertIsNotNone(selected)
        self.assertEqual(selected.name, "cpu")

    def test_select_falls_back_to_skin(self) -> None:
        collector = SystemCollector()
        selected = collector._select_thermal_zone(
            [ThermalZone(name="skin", temperature_c=33.0, priority=collector._thermal_priority("skin"))]
        )
        self.assertIsNotNone(selected)
        self.assertEqual(selected.name, "skin")


if __name__ == "__main__":
    unittest.main()

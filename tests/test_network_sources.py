from __future__ import annotations

import unittest

from ttop.collectors import SystemCollector


class NetworkSourceTests(unittest.TestCase):
    def test_ignores_loopback_when_real_interface_exists(self) -> None:
        collector = SystemCollector()
        selected = collector._select_net_interfaces(
            {
                "lo": (10, 20, True, "proc"),
                "wlan0": (100, 200, True, "proc"),
            }
        )
        self.assertEqual(list(selected), ["wlan0"])

    def test_keeps_loopback_if_it_is_only_interface(self) -> None:
        collector = SystemCollector()
        selected = collector._select_net_interfaces({"lo": (10, 20, True, "proc")})
        self.assertEqual(list(selected), ["lo"])

    def test_keeps_android_dummy_interfaces(self) -> None:
        collector = SystemCollector()
        selected = collector._select_net_interfaces(
            {
                "lo": (10, 20, True, "proc"),
                "dummy0": (0, 0, False, "proc"),
                "ccmni1": (30, 40, True, "proc"),
            }
        )
        self.assertIn("dummy0", selected)
        self.assertIn("ccmni1", selected)
        self.assertNotIn("lo", selected)


if __name__ == "__main__":
    unittest.main()

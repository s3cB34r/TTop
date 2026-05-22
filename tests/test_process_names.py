from __future__ import annotations

import unittest

from ttop.collectors import _compact_process_label, _label_from_cmdline, format_process_name


class FakeProc:
    def __init__(self, cmdline: list[str] | None = None, name: str = "") -> None:
        self._cmdline = cmdline or []
        self._name = name

    def cmdline(self) -> list[str]:
        return self._cmdline

    def name(self) -> str:
        return self._name


class ProcessNameTests(unittest.TestCase):
    def test_python_script_name(self) -> None:
        self.assertEqual(_label_from_cmdline(["/usr/bin/python3", "/home/u/app/server.py"]), "py:server.py")

    def test_python_module_name(self) -> None:
        self.assertEqual(_label_from_cmdline(["python3", "-m", "http.server"]), "py:http.server")

    def test_node_script_name(self) -> None:
        self.assertEqual(_label_from_cmdline(["/usr/bin/node", "/srv/app/index.js"]), "node:index.js")

    def test_node_package_command(self) -> None:
        self.assertEqual(_label_from_cmdline(["node", "run", "dev"]), "node:run dev")

    def test_tmux_server_label(self) -> None:
        self.assertEqual(_label_from_cmdline(["tmux: server"]), "tmux: server")

    def test_linker_target_label(self) -> None:
        self.assertEqual(_label_from_cmdline(["/system/bin/linker64", "/data/data/com.termux/files/usr/bin/python3"]), "python3")

    def test_long_paths_are_compact(self) -> None:
        label = _compact_process_label("node:very/deep/path/to/mobile-monitor-worker.js")
        self.assertLessEqual(len(label), 32)
        self.assertTrue(label.endswith("mobile-monitor-worker.js"))

    def test_format_process_name_prefers_cmdline(self) -> None:
        proc = FakeProc(["python3", "/tmp/codex/task_runner.py"], "python3")
        self.assertEqual(format_process_name(999999, proc), "py:task_runner.py")


if __name__ == "__main__":
    unittest.main()

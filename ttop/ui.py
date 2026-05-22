from __future__ import annotations

import curses
import time

from .collectors import SystemCollector
from .formatting import bar, format_duration, human_bytes, human_rate, trim
from .models import Snapshot


CYAN = 1
GREEN = 2
YELLOW = 3
RED = 4
MAGENTA = 5
DIM = 6
WHITE = 7


class TerminalUI:
    def __init__(self, refresh: float = 1.5, unicode: bool = True, process_limit: int = 8) -> None:
        self.refresh = max(0.3, refresh)
        self.unicode = unicode
        self.process_limit = max(3, process_limit)
        self.collector = SystemCollector()
        self.status = "OK"

    def run(self) -> int:
        return curses.wrapper(self._run)

    def smoke(self, frames: int = 2) -> list[str]:
        lines: list[str] = []
        for _ in range(max(1, frames)):
            snapshot = self.collector.snapshot(self.process_limit)
            lines = render_plain(snapshot, width=80, unicode=self.unicode, refresh=self.refresh, status=self.status)
            time.sleep(min(self.refresh, 0.2))
        return lines

    def _run(self, stdscr: "curses._CursesWindow") -> int:
        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(100)
        self._init_colors()
        last_draw = 0.0
        snapshot = self.collector.snapshot(self.process_limit)
        while True:
            key = stdscr.getch()
            if key in (ord("q"), ord("Q"), 27):
                return 0
            if key in (ord("+"), ord("=")):
                self.refresh = max(0.3, self.refresh - 0.2)
            elif key in (ord("-"), ord("_")):
                self.refresh = min(10.0, self.refresh + 0.2)
            elif key in (ord("h"), ord("H"), ord("?")):
                self.status = "q quit  +/- refresh  h help"
            now = time.monotonic()
            if now - last_draw >= self.refresh:
                try:
                    snapshot = self.collector.snapshot(self.process_limit)
                    self.status = "OK"
                except Exception as exc:
                    self.status = f"collect error: {exc.__class__.__name__}"
                self._draw(stdscr, snapshot)
                last_draw = now

    def _init_colors(self) -> None:
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(CYAN, curses.COLOR_CYAN, -1)
        curses.init_pair(GREEN, curses.COLOR_GREEN, -1)
        curses.init_pair(YELLOW, curses.COLOR_YELLOW, -1)
        curses.init_pair(RED, curses.COLOR_RED, -1)
        curses.init_pair(MAGENTA, curses.COLOR_MAGENTA, -1)
        curses.init_pair(DIM, curses.COLOR_BLUE, -1)
        curses.init_pair(WHITE, curses.COLOR_WHITE, -1)

    def _draw(self, stdscr: "curses._CursesWindow", snapshot: Snapshot) -> None:
        height, width = stdscr.getmaxyx()
        canvas = curses.newpad(max(80, height + 10), max(width, 40))
        canvas.erase()
        writer = CursesWriter(canvas, width)
        draw_snapshot(writer, snapshot, self.unicode, self.refresh, self.status)
        canvas.noutrefresh(0, 0, 0, 0, height - 1, width - 1)
        curses.doupdate()


class CursesWriter:
    def __init__(self, window: "curses._CursesWindow", width: int) -> None:
        self.window = window
        self.width = width
        self.y = 0

    def line(self, text: str = "", color: int = WHITE, bold: bool = False) -> None:
        attr = curses.color_pair(color)
        if bold:
            attr |= curses.A_BOLD
        try:
            self.window.addstr(self.y, 0, trim(text, self.width - 1).ljust(max(0, self.width - 1)), attr)
        except curses.error:
            pass
        self.y += 1


def render_plain(snapshot: Snapshot, width: int, unicode: bool, refresh: float, status: str) -> list[str]:
    writer = PlainWriter(width)
    draw_snapshot(writer, snapshot, unicode, refresh, status)
    return writer.lines


class PlainWriter:
    def __init__(self, width: int) -> None:
        self.width = width
        self.lines: list[str] = []

    def line(self, text: str = "", color: int = WHITE, bold: bool = False) -> None:
        self.lines.append(trim(text, self.width))


def draw_snapshot(writer: PlainWriter | CursesWriter, snapshot: Snapshot, unicode: bool, refresh: float, status: str) -> None:
    width = writer.width
    sep = "═" * min(width, 80) if unicode else "=" * min(width, 80)
    thin = "─" * min(width, 80) if unicode else "-" * min(width, 80)
    logo = "TTop"
    battery = "--%" if snapshot.battery.percent is None else f"{snapshot.battery.percent}%"
    temp = "--" if snapshot.temperature_c is None else f"{snapshot.temperature_c:.0f}C"
    writer.line(sep, CYAN)
    writer.line(f"{logo:<6} up {format_duration(snapshot.uptime_seconds):<11} bat {battery:<4} temp {temp:<4}", CYAN, True)
    writer.line(trim(snapshot.platform, width), DIM)
    writer.line(sep, CYAN)

    writer.line("SYSTEM STATS", MAGENTA, True)
    bar_width = max(8, min(22, width - 18))
    for core in snapshot.cpu_cores[: max(1, min(len(snapshot.cpu_cores), 8))]:
        writer.line(metric_line(core.name, core.usage, bar_width, unicode), load_color(core.usage))

    writer.line(metric_line("RAM", snapshot.ram.percent, bar_width, unicode, f"{human_bytes(snapshot.ram.used)}/{human_bytes(snapshot.ram.total)}"), load_color(snapshot.ram.percent))
    if snapshot.swap.total > 0:
        writer.line(metric_line("SWP", snapshot.swap.percent, bar_width, unicode, f"{human_bytes(snapshot.swap.used)}/{human_bytes(snapshot.swap.total)}"), load_color(snapshot.swap.percent))
    writer.line(metric_line("DSK", snapshot.storage.percent, bar_width, unicode, f"{human_bytes(snapshot.storage.used)}/{human_bytes(snapshot.storage.total)}"), load_color(snapshot.storage.percent))
    load = " ".join(f"{value:.2f}" for value in snapshot.load_avg)
    down, up = ("↓", "↑") if unicode else ("DN", "UP")
    iface = active_interfaces(snapshot)
    writer.line(f"LOAD  {load:<17} NET {down}{human_rate(snapshot.network.rx_speed)} {up}{human_rate(snapshot.network.tx_speed)}", load_color(snapshot.load_avg[0] * 20))
    writer.line(f"IFACE {trim(iface, max(10, width - 14)):<18} SRC {snapshot.network.source}", CYAN)
    writer.line(thin, DIM)

    writer.line(f"{'PID':>6} {'CPU%':>6} {'MEM%':>6} NAME", MAGENTA, True)
    rows_left = max(3, 999)
    for proc in snapshot.processes[:rows_left]:
        writer.line(f"{proc.pid:>6} {proc.cpu_percent:>5.1f} {proc.mem_percent:>5.1f} {trim(proc.name, max(6, width - 23))}", load_color(proc.cpu_percent))
    writer.line(thin, DIM)
    writer.line(f"{refresh:.1f}s  {status}  q quit  +/- rate  h help", CYAN, True)


def metric_line(label: str, percent: float, width: int, unicode: bool, suffix: str | None = None) -> str:
    base = f"{label:<5}[{bar(percent, width, unicode)}] {percent:5.1f}%"
    return f"{base} {suffix}" if suffix else base


def load_color(percent: float) -> int:
    if percent >= 85:
        return RED
    if percent >= 65:
        return YELLOW
    return GREEN


def active_interfaces(snapshot: Snapshot) -> str:
    if snapshot.network.source in {"android-restricted", "restricted"}:
        hints = [iface.name for iface in snapshot.network.interfaces]
        return f"restricted:{','.join(hints[:2])}" if hints else "restricted"
    active = [iface.name for iface in snapshot.network.interfaces if iface.active]
    if not active:
        active = [iface.name for iface in snapshot.network.interfaces[:3]]
    return ",".join(active[:4]) if active else "none"


# Compatibility: keep ttop.ui imports on the advanced implementation.
from .advanced_ui import TerminalUI, render_plain  # noqa: E402,F401

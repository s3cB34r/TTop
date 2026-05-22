from __future__ import annotations

import curses
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Iterable

from .collectors import SystemCollector
from .formatting import clamp, format_duration, human_bytes, human_rate, trim
from .models import ProcessInfo, Snapshot


CYAN = 1
GREEN = 2
YELLOW = 3
RED = 4
MAGENTA = 5
DIM = 6
WHITE = 7
BLUE = 8

THEMES = {
    "cyber": (curses.COLOR_CYAN, curses.COLOR_GREEN, curses.COLOR_YELLOW, curses.COLOR_RED, curses.COLOR_MAGENTA, curses.COLOR_BLUE, curses.COLOR_WHITE, curses.COLOR_BLUE),
    "matrix": (curses.COLOR_GREEN, curses.COLOR_GREEN, curses.COLOR_YELLOW, curses.COLOR_RED, curses.COLOR_CYAN, curses.COLOR_BLUE, curses.COLOR_WHITE, curses.COLOR_GREEN),
    "amber": (curses.COLOR_YELLOW, curses.COLOR_GREEN, curses.COLOR_YELLOW, curses.COLOR_RED, curses.COLOR_MAGENTA, curses.COLOR_BLUE, curses.COLOR_WHITE, curses.COLOR_CYAN),
}


@dataclass
class RenderState:
    mode: str
    sort_key: str
    scroll: int
    refresh: float
    status: str
    unicode: bool
    theme: str
    phase: int
    rx_history: Deque[float]
    tx_history: Deque[float]


class TerminalUI:
    def __init__(
        self,
        refresh: float = 1.5,
        unicode: bool = True,
        process_limit: int = 80,
        mode: str = "normal",
        theme: str = "cyber",
    ) -> None:
        self.refresh = max(0.3, refresh)
        self.unicode = unicode
        self.process_limit = max(20, process_limit)
        self.collector = SystemCollector()
        self.status = "OK"
        self.mode = mode if mode in {"normal", "compact", "detailed"} else "normal"
        self.theme = theme if theme in THEMES else "cyber"
        self.sort_key = "cpu"
        self.scroll = 0
        self.phase = 0
        self.rx_history: Deque[float] = deque(maxlen=32)
        self.tx_history: Deque[float] = deque(maxlen=32)

    def run(self) -> int:
        return curses.wrapper(self._run)

    def smoke(self, frames: int = 2, width: int = 80, height: int = 32) -> list[str]:
        lines: list[str] = []
        for _ in range(max(1, frames)):
            snapshot = self.collector.snapshot(self.process_limit)
            self._remember_network(snapshot)
            self.phase += 1
            lines = render_plain(snapshot, width, height, self._state())
            time.sleep(min(self.refresh, 0.2))
        return lines

    def _run(self, stdscr: "curses._CursesWindow") -> int:
        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(60)
        self._init_colors()
        last_draw = 0.0
        snapshot = self.collector.snapshot(self.process_limit)
        while True:
            key = stdscr.getch()
            if key in (ord("q"), ord("Q"), 27):
                return 0
            self._handle_key(key)
            now = time.monotonic()
            if now - last_draw >= self.refresh:
                try:
                    snapshot = self.collector.snapshot(self.process_limit)
                    self.status = f"{self.mode} sort:{self.sort_key}"
                except Exception as exc:
                    self.status = f"collect error: {exc.__class__.__name__}"
                self._remember_network(snapshot)
                self.phase += 1
                self._draw(stdscr, snapshot)
                last_draw = now

    def _handle_key(self, key: int) -> None:
        if key in (ord("+"), ord("=")):
            self.refresh = max(0.3, self.refresh - 0.2)
        elif key in (ord("-"), ord("_")):
            self.refresh = min(10.0, self.refresh + 0.2)
        elif key in (ord("h"), ord("H"), ord("?")):
            self.status = "q quit h help c compact d detailed p cpu m mem arrows scroll"
        elif key in (ord("c"), ord("C")):
            self.mode = "compact"
            self.scroll = 0
        elif key in (ord("d"), ord("D")):
            self.mode = "detailed"
        elif key in (ord("p"), ord("P")):
            self.sort_key = "cpu"
            self.scroll = 0
        elif key in (ord("m"), ord("M")):
            self.sort_key = "mem"
            self.scroll = 0
        elif key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.scroll += 1
        elif key in (curses.KEY_UP, ord("k"), ord("K")):
            self.scroll = max(0, self.scroll - 1)
        elif key == curses.KEY_NPAGE:
            self.scroll += 5
        elif key == curses.KEY_PPAGE:
            self.scroll = max(0, self.scroll - 5)

    def _init_colors(self) -> None:
        curses.start_color()
        curses.use_default_colors()
        colors = THEMES.get(self.theme, THEMES["cyber"])
        for pair, foreground in zip((CYAN, GREEN, YELLOW, RED, MAGENTA, DIM, WHITE, BLUE), colors):
            curses.init_pair(pair, foreground, -1)

    def _draw(self, stdscr: "curses._CursesWindow", snapshot: Snapshot) -> None:
        height, width = stdscr.getmaxyx()
        canvas = curses.newpad(max(120, height + 20), max(width, 40))
        canvas.erase()
        writer = CursesWriter(canvas, width, height)
        draw_snapshot(writer, snapshot, self._state())
        canvas.noutrefresh(0, 0, 0, 0, height - 1, width - 1)
        curses.doupdate()

    def _remember_network(self, snapshot: Snapshot) -> None:
        self.rx_history.append(snapshot.network.rx_speed)
        self.tx_history.append(snapshot.network.tx_speed)

    def _state(self) -> RenderState:
        return RenderState(
            mode=self.mode,
            sort_key=self.sort_key,
            scroll=self.scroll,
            refresh=self.refresh,
            status=self.status,
            unicode=self.unicode,
            theme=self.theme,
            phase=self.phase,
            rx_history=self.rx_history,
            tx_history=self.tx_history,
        )


class CursesWriter:
    def __init__(self, window: "curses._CursesWindow", width: int, height: int) -> None:
        self.window = window
        self.width = width
        self.height = height
        self.y = 0

    def line(self, text: str = "", color: int = WHITE, bold: bool = False) -> None:
        if self.y >= self.height:
            return
        attr = curses.color_pair(color)
        if bold:
            attr |= curses.A_BOLD
        try:
            self.window.addstr(self.y, 0, trim(text, self.width - 1).ljust(max(0, self.width - 1)), attr)
        except curses.error:
            pass
        self.y += 1


class PlainWriter:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.y = 0
        self.lines: list[str] = []

    def line(self, text: str = "", color: int = WHITE, bold: bool = False) -> None:
        if self.y >= self.height:
            return
        self.lines.append(trim(text, self.width))
        self.y += 1


def render_plain(snapshot: Snapshot, width: int, height: int, state: RenderState) -> list[str]:
    writer = PlainWriter(width, height)
    draw_snapshot(writer, snapshot, state)
    return writer.lines


def draw_snapshot(writer: PlainWriter | CursesWriter, snapshot: Snapshot, state: RenderState) -> None:
    mode = "compact" if state.mode == "compact" or writer.height < 24 else state.mode
    width = writer.width
    sep = ("═" if state.unicode else "=") * min(width, 96)
    thin = ("─" if state.unicode else "-") * min(width, 96)
    temp = "--" if snapshot.temperature_c is None else f"{snapshot.temperature_c:.0f}C"
    writer.line(sep, CYAN)
    writer.line(f"TTop  {mode[:1].upper()}  up {format_duration(snapshot.uptime_seconds):<10} bat {battery_text(snapshot):<16} temp {temp:<5}", CYAN, True)
    if mode != "compact":
        writer.line(trim(snapshot.platform, width), DIM)
    writer.line(sep, CYAN)
    draw_system(writer, snapshot, state, mode)
    writer.line(thin, DIM)
    draw_processes(writer, snapshot, state)
    writer.line(thin, DIM)
    scroll_hint = "↑↓" if state.unicode else "up/dn"
    writer.line(f"{state.refresh:.1f}s {state.status}  q h c d p m {scroll_hint} +/-", CYAN, True)


def draw_system(writer: PlainWriter | CursesWriter, snapshot: Snapshot, state: RenderState, mode: str) -> None:
    width = writer.width
    bar_width = max(6, min(18 if mode == "compact" else 24, width - 26))
    writer.line("SYSTEM", MAGENTA, True)
    max_cores = 4 if mode == "compact" else min(len(snapshot.cpu_cores), 8)
    for core in snapshot.cpu_cores[:max_cores]:
        freq = "" if core.frequency_mhz is None or mode == "compact" else f" {core.frequency_mhz:.0f}MHz"
        writer.line(metric_line(core.name, core.usage, bar_width, state, freq), load_color(core.usage))
    if mode == "compact" and len(snapshot.cpu_cores) > max_cores:
        avg_cpu = sum(core.usage for core in snapshot.cpu_cores) / max(1, len(snapshot.cpu_cores))
        writer.line(metric_line("CPU", avg_cpu, bar_width, state, f"{len(snapshot.cpu_cores)} cores"), load_color(avg_cpu))
    writer.line(metric_line("RAM", snapshot.ram.percent, bar_width, state, f"{human_bytes(snapshot.ram.used)}/{human_bytes(snapshot.ram.total)}"), load_color(snapshot.ram.percent))
    if snapshot.swap.total > 0 and mode != "compact":
        writer.line(metric_line("SWP", snapshot.swap.percent, bar_width, state, f"{human_bytes(snapshot.swap.used)}/{human_bytes(snapshot.swap.total)}"), load_color(snapshot.swap.percent))
    writer.line(metric_line("DSK", snapshot.storage.percent, bar_width, state, f"{human_bytes(snapshot.storage.used)}/{human_bytes(snapshot.storage.total)}"), load_color(snapshot.storage.percent))
    load = " ".join(f"{value:.2f}" for value in snapshot.load_avg)
    down, up = ("↓", "↑") if state.unicode else ("DN", "UP")
    writer.line(f"NET {down}{human_rate(snapshot.network.rx_speed):<9} {up}{human_rate(snapshot.network.tx_speed):<9} {graph_line(state.rx_history, 10 if mode == 'compact' else 16, state.unicode)}", BLUE)
    writer.line(f"LOAD {load:<16} IF {trim(active_interfaces(snapshot), max(8, width - 24))}", load_color(snapshot.load_avg[0] * 20))
    if mode == "detailed":
        writer.line(f"SRC  {snapshot.network.source}  totals {human_bytes(snapshot.network.rx_total)}/{human_bytes(snapshot.network.tx_total)}", DIM)
        for iface in snapshot.network.interfaces[:3]:
            flag = "*" if iface.active else " "
            writer.line(f"{flag} {iface.name:<10} dn {human_rate(iface.rx_speed):<9} up {human_rate(iface.tx_speed):<9}", CYAN)
        thermal = ", ".join(f"{zone.name}:{zone.temperature_c:.0f}C" for zone in snapshot.thermal_zones[:3])
        if thermal:
            writer.line(f"THERM {trim(thermal, width - 6)}", load_color(snapshot.temperature_c or 0))


def draw_processes(writer: PlainWriter | CursesWriter, snapshot: Snapshot, state: RenderState) -> None:
    rows = max(1, writer.height - writer.y - 4)
    procs = sorted_processes(snapshot.processes, state.sort_key)
    max_scroll = max(0, len(procs) - rows)
    start = min(state.scroll, max_scroll)
    end = start + rows
    marker = "CPU" if state.sort_key == "cpu" else "MEM"
    writer.line(f"{'PID':>6} {'CPU%':>6} {'MEM%':>6} NAME  sort:{marker} {start + 1}-{min(end, len(procs))}/{len(procs)}", MAGENTA, True)
    for proc in procs[start:end]:
        writer.line(f"{proc.pid:>6} {proc.cpu_percent:>5.1f} {proc.mem_percent:>5.1f} {trim(proc.name, max(6, writer.width - 23))}", process_color(proc, state.sort_key))


def sorted_processes(processes: Iterable[ProcessInfo], sort_key: str) -> list[ProcessInfo]:
    if sort_key == "mem":
        return sorted(processes, key=lambda item: item.mem_percent, reverse=True)
    return sorted(processes, key=lambda item: item.cpu_percent, reverse=True)


def process_color(proc: ProcessInfo, sort_key: str) -> int:
    return load_color(proc.mem_percent * 2 if sort_key == "mem" else proc.cpu_percent)


def metric_line(label: str, percent: float, width: int, state: RenderState, suffix: str = "") -> str:
    base = f"{label:<5}[{animated_bar(percent, width, state)}] {percent:5.1f}%"
    return f"{base} {suffix}" if suffix else base


def animated_bar(percent: float, width: int, state: RenderState) -> str:
    width = max(1, width)
    filled = int(round(width * clamp(percent) / 100.0))
    pulse = state.phase % width if filled else -1
    if not state.unicode:
        return "".join("=" if idx == pulse and idx < filled else "#" if idx < filled else "-" for idx in range(width))
    return "".join("▓" if idx == pulse and idx < filled else "█" if idx < filled else "░" for idx in range(width))


def graph_line(values: Iterable[float], width: int, unicode: bool) -> str:
    data = list(values)[-width:]
    if not data:
        return ""
    peak = max(data) or 1.0
    if not unicode:
        return "".join("#" if value > peak * 0.66 else "+" if value > peak * 0.25 else "." for value in data)
    blocks = "▁▂▃▄▅▆▇█"
    return "".join(blocks[min(len(blocks) - 1, int((value / peak) * (len(blocks) - 1)))] for value in data)


def battery_text(snapshot: Snapshot) -> str:
    if snapshot.battery.percent is None:
        return "--%"
    state_map = {
        "charging": "chg",
        "discharging": "dis",
        "full": "full",
        "not charging": "idle",
        "unknown": "unk",
    }
    state = state_map.get(snapshot.battery.status, trim(snapshot.battery.status, 4))
    temp = "" if snapshot.battery.temperature_c is None else f" {snapshot.battery.temperature_c:.0f}C"
    return f"{snapshot.battery.percent}% {state}{temp}"


def load_color(percent: float) -> int:
    if percent >= 90:
        return RED
    if percent >= 72:
        return YELLOW
    if percent >= 45:
        return CYAN
    return GREEN


def active_interfaces(snapshot: Snapshot) -> str:
    if snapshot.network.source in {"android-restricted", "restricted"}:
        hints = [iface.name for iface in snapshot.network.interfaces]
        return f"restricted:{','.join(hints[:2])}" if hints else "restricted"
    active = [iface.name for iface in snapshot.network.interfaces if iface.active]
    if not active:
        active = [iface.name for iface in snapshot.network.interfaces[:3]]
    return ",".join(active[:4]) if active else "none"

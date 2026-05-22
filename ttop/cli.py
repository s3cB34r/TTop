from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from pathlib import Path

from . import __version__
from .advanced_ui import THEMES, TerminalUI
from .collectors import SystemCollector
from .formatting import human_bytes, human_rate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TTop mobile terminal system monitor")
    parser.add_argument("-r", "--refresh", type=float, default=1.5, help="refresh interval in seconds")
    parser.add_argument("-p", "--processes", type=int, default=200, help="process rows to collect for sorting/scrolling")
    parser.add_argument("--mode", choices=("normal", "compact", "detailed"), default="normal", help="initial display mode")
    parser.add_argument("--theme", choices=tuple(THEMES), default="cyber", help="terminal color theme")
    parser.add_argument("--ascii", action="store_true", help="disable unicode bars")
    parser.add_argument("--debug-net", action="store_true", help="print network source diagnostics and exit")
    parser.add_argument("--debug-temp", action="store_true", help="print thermal zone diagnostics and exit")
    parser.add_argument("--smoke-test", action="store_true", help="render a few frames without curses")
    parser.add_argument("--frames", type=int, default=2, help="smoke-test frame count")
    parser.add_argument("--version", action="version", version=f"TTop {__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.debug_net:
        return debug_net(args.refresh)
    if args.debug_temp:
        return debug_temp()
    ui = TerminalUI(
        refresh=args.refresh,
        unicode=not args.ascii,
        process_limit=args.processes,
        mode=args.mode,
        theme=args.theme,
    )
    try:
        if args.smoke_test:
            print("\n".join(ui.smoke(args.frames)))
            return 0
        return ui.run()
    except KeyboardInterrupt:
        return 0
    except Exception:
        log_error()
        print("TTop crashed; details were written to logs/ttop.log", file=sys.stderr)
        return 1


def debug_net(refresh: float) -> int:
    collector = SystemCollector()
    first = collector.network_debug_snapshot()
    time_wait = max(0.3, min(2.0, refresh))
    time.sleep(time_wait)
    second = collector.network_debug_snapshot()
    print("TTop network debug")
    print(f"source: {second.source}")
    print(f"download: {human_rate(second.rx_speed)}")
    print(f"upload:   {human_rate(second.tx_speed)}")
    print(f"totals:   down {human_bytes(second.rx_total)} up {human_bytes(second.tx_total)}")
    if second.interfaces:
        print("interfaces:")
        for iface in second.interfaces:
            flag = "active" if iface.active else "idle"
            print(
                f"  {iface.name:<12} {flag:<6} src={iface.source:<14} "
                f"down={human_rate(iface.rx_speed):<10} up={human_rate(iface.tx_speed):<10} "
                f"total={human_bytes(iface.rx_total)}/{human_bytes(iface.tx_total)}"
            )
    else:
        print("interfaces: none")
    print("probe log:")
    for item in second.debug or first.debug:
        print(f"  - {item}")
    return 0


def debug_temp() -> int:
    collector = SystemCollector()
    zones, selected, debug = collector.thermal_debug_snapshot()
    print("TTop thermal debug")
    if selected is None:
        print("selected: none")
    else:
        print(f"selected: {selected.name} {selected.temperature_c:.1f}C ({selected.path})")
    if zones:
        print("zones:")
        for zone in zones:
            marker = "*" if selected is not None and zone.path == selected.path else " "
            print(f"{marker} {zone.name:<18} {zone.temperature_c:>5.1f}C priority={zone.priority} path={zone.path}")
    else:
        print("zones: none")
    if debug:
        print("probe log:")
        for item in debug:
            print(f"  - {item}")
    return 0


def log_error() -> None:
    root = Path.cwd()
    log_dir = root / "logs"
    try:
        log_dir.mkdir(exist_ok=True)
        with (log_dir / "ttop.log").open("a", encoding="utf-8") as handle:
            handle.write(traceback.format_exc())
            handle.write("\n")
    except Exception:
        pass

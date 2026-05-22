from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

from .models import (
    BatteryStats,
    CpuCore,
    MemoryStats,
    NetworkInterface,
    NetworkStats,
    ProcessInfo,
    Snapshot,
    StorageStats,
    ThermalZone,
)


CLK_TCK = os.sysconf(os.sysconf_names.get("SC_CLK_TCK", "SC_CLK_TCK"))
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
GENERIC_PROCESS_NAMES = {
    "app_process",
    "app_process32",
    "app_process64",
    "linker",
    "linker64",
    "node",
    "nodejs",
    "python",
    "python3",
}

try:
    import psutil as _psutil
except Exception:
    _psutil = None


def format_process_name(pid: int, proc: Any = None) -> str:
    """Return a compact, Android-aware display name for a process."""
    cmdline = _safe_psutil_cmdline(proc)
    if not cmdline:
        cmdline = _read_proc_cmdline(pid)
    label = _label_from_cmdline(cmdline)
    if label:
        return _compact_process_label(label)

    comm = _read_proc_comm(pid)
    if comm:
        return _compact_process_label(comm)

    name = _safe_psutil_name(proc)
    if name:
        return _compact_process_label(name)
    return str(pid)


def _safe_psutil_cmdline(proc: Any) -> list[str]:
    if proc is None:
        return []
    try:
        cmdline = proc.cmdline()
        return [str(part) for part in cmdline if str(part)]
    except Exception:
        return []


def _safe_psutil_name(proc: Any) -> str:
    if proc is None:
        return ""
    try:
        return str(proc.name()).strip()
    except Exception:
        return ""


def _read_proc_cmdline(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except Exception:
        return []
    return [part.decode("utf-8", "replace").strip() for part in raw.split(b"\0") if part.strip()]


def _read_proc_comm(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        return ""


def _label_from_cmdline(cmdline: list[str]) -> str:
    if not cmdline:
        return ""
    executable = _basename(cmdline[0])
    lower = executable.lower()
    joined = " ".join(cmdline).lower()

    if "tmux: server" in joined or executable == "tmux: server":
        return "tmux: server"
    if "tmux: client" in joined or executable == "tmux: client":
        return "tmux: client"
    if lower == "tmux":
        return _tmux_label(cmdline)

    if _is_python(lower):
        return _python_label(cmdline)
    if lower in {"node", "nodejs"}:
        return _node_label(cmdline)
    if lower in {"linker", "linker64", "app_process", "app_process32", "app_process64"}:
        target = _first_real_command(cmdline[1:])
        return target or executable
    return _clean_arg(cmdline[0])


def _tmux_label(cmdline: list[str]) -> str:
    for arg in cmdline[1:]:
        lowered = arg.lower()
        if "server" in lowered:
            return "tmux: server"
        if "client" in lowered:
            return "tmux: client"
    return "tmux"


def _python_label(cmdline: list[str]) -> str:
    index = 1
    while index < len(cmdline):
        arg = cmdline[index]
        if arg == "-m" and index + 1 < len(cmdline):
            return f"py:{_clean_module(cmdline[index + 1])}"
        if arg == "-c":
            return "python -c"
        if arg == "--":
            index += 1
            continue
        if arg.startswith("-"):
            index += 2 if arg in {"-W", "-X", "-Q"} and index + 1 < len(cmdline) else 1
            continue
        return f"py:{_clean_arg(arg)}"
    return "python"


def _node_label(cmdline: list[str]) -> str:
    index = 1
    while index < len(cmdline):
        arg = cmdline[index]
        if arg in {"-e", "--eval"}:
            return "node -e"
        if arg in {"--", "-"}:
            index += 1
            continue
        if arg.startswith("-"):
            index += 2 if "=" not in arg and index + 1 < len(cmdline) and not cmdline[index + 1].startswith("-") else 1
            continue
        if arg in {"run", "start", "test"} and index + 1 < len(cmdline):
            return f"node:{arg} {cmdline[index + 1]}"
        return f"node:{_clean_arg(arg)}"
    return "node"


def _first_real_command(args: list[str]) -> str:
    for arg in args:
        if not arg or arg.startswith("-") or "=" in arg:
            continue
        cleaned = _clean_arg(arg)
        if cleaned.lower() not in {"linker", "linker64", "app_process", "app_process32", "app_process64"}:
            return cleaned
    return ""


def _is_python(name: str) -> bool:
    return name == "python" or name.startswith("python3") or name.startswith("pypy")


def _clean_module(value: str) -> str:
    value = value.strip()
    return value.rsplit(".", 1)[-1] if len(value) > 18 and "." in value else value


def _clean_arg(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if "/" in value:
        value = _basename(value)
    if value.endswith(".py"):
        return value
    if value.endswith(".js") or value.endswith(".mjs") or value.endswith(".cjs"):
        return value
    return value


def _basename(value: str) -> str:
    return value.rstrip("/").rsplit("/", 1)[-1] or value


def _compact_process_label(value: str, limit: int = 32) -> str:
    value = " ".join(value.replace("\n", " ").split())
    if "/" in value:
        if ":" in value:
            prefix, rest = value.split(":", 1)
            value = f"{prefix}:{_basename(rest)}"
        else:
            value = _basename(value)
    if len(value) <= limit:
        return value
    if ":" in value:
        prefix, rest = value.split(":", 1)
        shortened = f"{prefix}:{rest[-(limit - len(prefix) - 1):]}"
        if len(shortened) <= limit:
            return shortened
    return "…" + value[-(limit - 1):]


class SystemCollector:
    def __init__(self, storage_path: str = "/") -> None:
        self.storage_path = storage_path if os.path.exists(storage_path) else "."
        self._last_cpu = self._read_cpu_times()
        self._last_net, self._last_net_debug = self._read_net_interfaces()
        self._last_net_time = time.monotonic()
        self._net_speeds: dict[str, tuple[float, float]] = {}
        self._last_proc = self._read_proc_cpu()
        self._last_proc_time = time.monotonic()

    def snapshot(self, process_limit: int = 8) -> Snapshot:
        now = time.time()
        thermal_zones = self._thermal_zones()
        return Snapshot(
            timestamp=now,
            hostname=socket.gethostname(),
            platform=self._device_info(),
            uptime_seconds=self._uptime(),
            load_avg=self._load_average(),
            cpu_cores=self._cpu_usage(),
            ram=self._memory("ram"),
            swap=self._memory("swap"),
            storage=self._storage(),
            network=self._network(),
            battery=self._battery(),
            temperature_c=self._temperature(thermal_zones),
            thermal_zones=thermal_zones,
            processes=self._processes(process_limit),
        )

    def _device_info(self) -> str:
        android = self._read_text("/system/build.prop")
        model = None
        if android:
            for line in android.splitlines():
                if line.startswith("ro.product.model="):
                    model = line.split("=", 1)[1].strip()
                    break
        parts = [p for p in (model, platform.machine(), platform.system()) if p]
        return " ".join(parts[:3]) or "Linux"

    def _uptime(self) -> float:
        try:
            return float(Path("/proc/uptime").read_text().split()[0])
        except Exception:
            return 0.0

    def _load_average(self) -> tuple[float, float, float]:
        try:
            return os.getloadavg()
        except OSError:
            return (0.0, 0.0, 0.0)

    def _cpu_usage(self) -> list[CpuCore]:
        current = self._read_cpu_times()
        previous = self._last_cpu
        self._last_cpu = current
        cores: list[CpuCore] = []
        for name, times_ in current.items():
            if name == "cpu":
                continue
            prev = previous.get(name)
            if not prev:
                usage = 0.0
            else:
                total = sum(times_) - sum(prev)
                idle = (times_[3] + times_[4]) - (prev[3] + prev[4])
                usage = 0.0 if total <= 0 else max(0.0, min(100.0, (total - idle) * 100.0 / total))
            label = name.replace("cpu", "C")
            cores.append(CpuCore(name=label, usage=usage, frequency_mhz=self._cpu_frequency(label)))
        return cores or [CpuCore(name="CPU", usage=0.0)]

    def _cpu_frequency(self, label: str) -> Optional[float]:
        digits = "".join(ch for ch in label if ch.isdigit())
        if not digits:
            return None
        cpu_id = int(digits)
        candidates = (
            Path(f"/sys/devices/system/cpu/cpu{cpu_id}/cpufreq/scaling_cur_freq"),
            Path(f"/sys/devices/system/cpu/cpu{cpu_id}/cpufreq/cpuinfo_cur_freq"),
        )
        for path in candidates:
            raw = self._read_int(path)
            if raw and raw > 0:
                return raw / 1000.0
        return None

    def _read_cpu_times(self) -> dict[str, tuple[int, ...]]:
        data: dict[str, tuple[int, ...]] = {}
        try:
            with open("/proc/stat", "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.startswith("cpu"):
                        break
                    parts = line.split()
                    data[parts[0]] = tuple(int(value) for value in parts[1:8])
        except Exception:
            pass
        return data

    def _memory(self, kind: str) -> MemoryStats:
        info = self._meminfo()
        if kind == "swap":
            total = info.get("SwapTotal", 0)
            free = info.get("SwapFree", 0)
            used = max(0, total - free)
        else:
            total = info.get("MemTotal", 0)
            available = info.get("MemAvailable", info.get("MemFree", 0))
            used = max(0, total - available)
            free = available
        percent = 0.0 if total <= 0 else used * 100.0 / total
        return MemoryStats(total=total, used=used, free=free, percent=percent)

    def _meminfo(self) -> dict[str, int]:
        info: dict[str, int] = {}
        try:
            with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    key, value = line.split(":", 1)
                    info[key] = int(value.strip().split()[0]) * 1024
        except Exception:
            pass
        return info

    def _storage(self) -> StorageStats:
        try:
            usage = shutil.disk_usage(self.storage_path)
            percent = 0.0 if usage.total <= 0 else usage.used * 100.0 / usage.total
            return StorageStats(self.storage_path, usage.total, usage.used, usage.free, percent)
        except Exception:
            return StorageStats(self.storage_path)

    def _network(self) -> NetworkStats:
        now = time.monotonic()
        current, debug = self._read_net_interfaces()
        previous = self._last_net
        elapsed = max(0.001, now - self._last_net_time)
        self._last_net = current
        self._last_net_debug = debug
        self._last_net_time = now
        if not current:
            interfaces = [
                NetworkInterface(name=name, source="android-hint")
                for name in self._android_interface_hints()
            ]
            restricted = any("permission denied" in item.lower() for item in debug)
            source = "restricted" if restricted else "unavailable"
            return NetworkStats(interfaces=interfaces, source=source, debug=debug)
        interfaces: list[NetworkInterface] = []
        total_rx = total_tx = 0
        total_rx_speed = total_tx_speed = 0.0
        sources: set[str] = set()

        for name, (rx_total, tx_total, active, source) in current.items():
            prev = previous.get(name)
            raw_rx = raw_tx = 0.0
            if prev:
                raw_rx = max(0.0, (rx_total - prev[0]) / elapsed)
                raw_tx = max(0.0, (tx_total - prev[1]) / elapsed)
            old_rx, old_tx = self._net_speeds.get(name, (raw_rx, raw_tx))
            rx_speed = (old_rx * 0.55) + (raw_rx * 0.45)
            tx_speed = (old_tx * 0.55) + (raw_tx * 0.45)
            self._net_speeds[name] = (rx_speed, tx_speed)
            is_active = active or rx_speed > 1.0 or tx_speed > 1.0
            total_rx += rx_total
            total_tx += tx_total
            total_rx_speed += rx_speed
            total_tx_speed += tx_speed
            sources.add(source)
            interfaces.append(
                NetworkInterface(
                    name=name,
                    rx_total=rx_total,
                    tx_total=tx_total,
                    rx_speed=rx_speed,
                    tx_speed=tx_speed,
                    active=is_active,
                    source=source,
                )
            )

        self._net_speeds = {name: speeds for name, speeds in self._net_speeds.items() if name in current}
        interfaces.sort(key=lambda item: (not item.active, -(item.rx_speed + item.tx_speed), item.name))
        source = "+".join(sorted(sources)) if sources else "fallback"
        return NetworkStats(
            rx_speed=total_rx_speed,
            tx_speed=total_tx_speed,
            rx_total=total_rx,
            tx_total=total_tx,
            interfaces=interfaces,
            source=source,
            debug=debug,
        )

    def _read_net_interfaces(self) -> tuple[dict[str, tuple[int, int, bool, str]], list[str]]:
        debug: list[str] = []
        for source, reader in (
            ("psutil", self._read_net_psutil),
            ("proc", self._read_net_proc),
            ("sysfs", self._read_net_sysfs),
        ):
            interfaces, reason = reader()
            if interfaces:
                selected = self._select_net_interfaces(interfaces)
                debug.append(f"{source}: ok {len(selected)}/{len(interfaces)} interfaces")
                return selected, debug
            debug.append(f"{source}: {reason}")
        hints = self._android_interface_hints()
        if hints:
            debug.append(f"android-hints: {','.join(hints)}")
        return {}, debug

    def network_debug_snapshot(self) -> NetworkStats:
        return self._network()

    def _read_net_psutil(self) -> tuple[dict[str, tuple[int, int, bool, str]], str]:
        if _psutil is None:
            return {}, "psutil not installed"
        try:
            counters = _psutil.net_io_counters(pernic=True)
        except Exception as exc:
            return {}, f"{exc.__class__.__name__}: {exc}"
        interfaces: dict[str, tuple[int, int, bool, str]] = {}
        for name, data in counters.items():
            interfaces[name] = (
                int(getattr(data, "bytes_recv", 0)),
                int(getattr(data, "bytes_sent", 0)),
                self._interface_active(name, int(getattr(data, "bytes_recv", 0)), int(getattr(data, "bytes_sent", 0))),
                self._network_source("psutil"),
            )
        return interfaces, "no interfaces returned" if not interfaces else "ok"

    def _android_interface_hints(self) -> list[str]:
        if not self._is_android():
            return []
        names: list[str] = []
        command = shutil.which("getprop")
        if command:
            for prop in ("wifi.interface", "wifi.direct.interface", "vendor.wifi.interface"):
                try:
                    proc = subprocess.run(
                        [command, prop],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=0.4,
                    )
                    value = proc.stdout.strip()
                    if value and value not in names:
                        names.append(value)
                except Exception:
                    continue
        for name in ("wlan0", "rmnet_data0", "ccmni0"):
            if name not in names:
                names.append(name)
        return names[:3]

    def _read_net_proc(self) -> tuple[dict[str, tuple[int, int, bool, str]], str]:
        interfaces: dict[str, tuple[int, int, bool, str]] = {}
        try:
            with open("/proc/net/dev", "r", encoding="utf-8", errors="replace") as handle:
                for line in handle.readlines()[2:]:
                    iface, payload = line.split(":", 1)
                    name = iface.strip()
                    parts = payload.split()
                    rx = int(parts[0])
                    tx = int(parts[8])
                    active = self._interface_active(name, rx, tx)
                    interfaces[name] = (rx, tx, active, self._network_source("proc"))
        except Exception as exc:
            return {}, f"{exc.__class__.__name__}: {exc}"
        return interfaces, "no interfaces returned" if not interfaces else "ok"

    def _read_net_sysfs(self) -> tuple[dict[str, tuple[int, int, bool, str]], str]:
        interfaces: dict[str, tuple[int, int, bool, str]] = {}
        root = Path("/sys/class/net")
        try:
            entries = list(root.iterdir())
        except Exception as exc:
            return interfaces, f"{exc.__class__.__name__}: {exc}"
        for entry in entries:
            name = entry.name
            rx = self._read_int(entry / "statistics" / "rx_bytes")
            tx = self._read_int(entry / "statistics" / "tx_bytes")
            if rx is None or tx is None:
                continue
            interfaces[name] = (rx, tx, self._interface_active(name, rx, tx, entry), self._network_source("sysfs"))
        return interfaces, "no readable statistics files" if not interfaces else "ok"

    def _select_net_interfaces(self, interfaces: dict[str, tuple[int, int, bool, str]]) -> dict[str, tuple[int, int, bool, str]]:
        if not interfaces:
            return {}
        real = {name: data for name, data in interfaces.items() if not self._is_loopback(name) and not self._is_ignored_tunnel(name)}
        if real:
            return real
        loopback = {name: data for name, data in interfaces.items() if self._is_loopback(name)}
        return loopback or interfaces

    def _is_loopback(self, name: str) -> bool:
        return name == "lo" or name.startswith("lo:")

    def _is_ignored_tunnel(self, name: str) -> bool:
        ignored = ("ifb", "sit", "ip6tnl", "tunl")
        return not name or name.startswith(ignored)

    def _is_android_interface(self, name: str) -> bool:
        return name == "wlan0" or name == "rmnet_data0" or name.startswith("ccmni") or name.startswith("dummy")

    def _interface_active(self, name: str, rx: int, tx: int, root: Path | None = None) -> bool:
        root = root or Path("/sys/class/net") / name
        state = self._read_text(str(root / "operstate")).strip().lower()
        carrier = self._read_text(str(root / "carrier")).strip()
        if state in {"up", "unknown"} or carrier == "1":
            return True
        return rx > 0 or tx > 0

    def _network_source(self, source: str) -> str:
        return f"android-{source}" if self._is_android() else source

    def _is_android(self) -> bool:
        markers = (
            os.environ.get("PREFIX", ""),
            os.environ.get("HOME", ""),
            os.getcwd(),
        )
        return Path("/system/build.prop").exists() or any("com.termux" in marker for marker in markers)

    def _read_int(self, path: Path) -> Optional[int]:
        try:
            return int(path.read_text().strip())
        except Exception:
            return None

    def _battery(self) -> BatteryStats:
        termux = self._termux_battery()
        if termux.percent is not None:
            return termux
        sysfs = self._sysfs_battery()
        if sysfs.percent is not None or sysfs.status != "unknown":
            return sysfs
        return BatteryStats()

    def _termux_battery(self) -> BatteryStats:
        command = shutil.which("termux-battery-status")
        if not command:
            return BatteryStats()
        try:
            proc = subprocess.run(
                [command],
                check=False,
                capture_output=True,
                text=True,
                timeout=1.0,
            )
            data = json.loads(proc.stdout or "{}")
            percent = data.get("percentage")
            status = self._normalize_battery_status(data.get("status"))
            plugged = data.get("plugged")
            if plugged is None:
                plugged_state = self._battery_plugged(status)
            else:
                plugged_state = str(plugged).lower() not in {"", "false", "none", "unknown", "unplugged"}
            return BatteryStats(
                percent=int(percent),
                status=status,
                source="termux",
                plugged=plugged_state,
                temperature_c=self._parse_battery_temperature(data.get("temperature")),
            )
        except Exception:
            return BatteryStats()

    def _sysfs_battery(self) -> BatteryStats:
        roots = [Path("/sys/class/power_supply/battery")]
        try:
            roots.extend(path for path in Path("/sys/class/power_supply").iterdir() if path not in roots)
        except Exception:
            pass
        for root in roots:
            capacity = self._read_int(root / "capacity")
            status = self._normalize_battery_status(self._read_text(str(root / "status")))
            temp = self._sysfs_battery_temperature(root)
            if capacity is None and status == "unknown" and temp is None:
                continue
            return BatteryStats(
                percent=capacity,
                status=status,
                source="sysfs",
                plugged=self._battery_plugged(status),
                temperature_c=temp,
            )
        return BatteryStats()

    def _sysfs_battery_temperature(self, root: Path) -> Optional[float]:
        for name in ("temp", "temperature", "batt_temp"):
            raw = self._read_int(root / name)
            if raw is not None:
                return self._parse_battery_temperature(raw)
        return None

    def _parse_battery_temperature(self, value: object) -> Optional[float]:
        try:
            temp = float(value)
        except (TypeError, ValueError):
            return None
        if temp > 1000:
            temp /= 1000.0
        elif temp > 120:
            temp /= 10.0
        return temp if -20.0 <= temp <= 120.0 else None

    def _normalize_battery_status(self, value: object) -> str:
        status = str(value or "").strip().lower()
        if status in {"charging", "discharging", "full"}:
            return status
        if status in {"not charging", "not-charging"}:
            return "not charging"
        return "unknown"

    def _battery_plugged(self, status: str) -> Optional[bool]:
        if status in {"charging", "full"}:
            return True
        if status in {"discharging", "not charging"}:
            return False
        return None

    def _temperature(self, zones: list[ThermalZone]) -> Optional[float]:
        selected = self._select_thermal_zone(zones)
        return None if selected is None else selected.temperature_c

    def _thermal_zones(self) -> list[ThermalZone]:
        zones: list[ThermalZone] = []
        root = Path("/sys/class/thermal")
        try:
            candidates = sorted(root.glob("thermal_zone*"))
        except Exception:
            candidates = []
        for zone_dir in candidates:
            temp_path = zone_dir / "temp"
            try:
                name = self._read_text(str(zone_dir / "type")).strip() or zone_dir.name
                raw = float(temp_path.read_text().strip())
                temp = self._normalize_temperature(raw)
                if temp is None:
                    continue
                zones.append(ThermalZone(name=name, temperature_c=temp, path=str(zone_dir), priority=self._thermal_priority(name)))
            except Exception:
                continue
        zones.sort(key=lambda zone: (zone.priority, -zone.temperature_c, zone.name))
        return zones[:12]

    def thermal_debug_snapshot(self) -> tuple[list[ThermalZone], Optional[ThermalZone], list[str]]:
        zones: list[ThermalZone] = []
        debug: list[str] = []
        root = Path("/sys/class/thermal")
        try:
            candidates = sorted(root.glob("thermal_zone*"))
        except Exception as exc:
            return [], None, [f"{root}: {exc.__class__.__name__}: {exc}"]
        if not candidates:
            debug.append(f"{root}: no thermal_zone* entries")
        for zone_dir in candidates:
            type_path = zone_dir / "type"
            temp_path = zone_dir / "temp"
            name = self._read_text(str(type_path)).strip() or zone_dir.name
            try:
                raw = float(temp_path.read_text().strip())
            except Exception as exc:
                debug.append(f"{zone_dir.name}: unreadable temp: {exc.__class__.__name__}: {exc}")
                continue
            temp = self._normalize_temperature(raw)
            if temp is None:
                debug.append(f"{zone_dir.name}: ignored unrealistic value {raw:g}")
                continue
            zones.append(ThermalZone(name=name, temperature_c=temp, path=str(zone_dir), priority=self._thermal_priority(name)))
        zones.sort(key=lambda zone: (zone.priority, -zone.temperature_c, zone.name))
        return zones, self._select_thermal_zone(zones), debug

    def _select_thermal_zone(self, zones: list[ThermalZone]) -> Optional[ThermalZone]:
        valid = [zone for zone in zones if 0.0 <= zone.temperature_c <= 120.0]
        if not valid:
            return None
        return sorted(valid, key=lambda zone: (zone.priority, -zone.temperature_c, zone.name))[0]

    def _normalize_temperature(self, value: float) -> Optional[float]:
        temp = value / 1000.0 if value > 200 else value
        return temp if 0.0 <= temp <= 120.0 else None

    def _thermal_priority(self, name: str) -> int:
        lowered = name.lower()
        for token in ("cpu", "soc", "ap", "xo"):
            if token in lowered:
                return 0
        for token in ("battery", "batt", "skin"):
            if token in lowered:
                return 1
        return 2

    def _processes(self, limit: int) -> list[ProcessInfo]:
        now = time.monotonic()
        current = self._read_proc_cpu()
        previous = self._last_proc
        elapsed = max(0.001, now - self._last_proc_time)
        self._last_proc = current
        self._last_proc_time = now
        mem_total = max(1, self._meminfo().get("MemTotal", 1))
        cpus = max(1, os.cpu_count() or 1)
        processes: list[ProcessInfo] = []
        psutil_cache: dict[int, Any] = {}
        if _psutil is not None:
            for pid in current:
                try:
                    psutil_cache[pid] = _psutil.Process(pid)
                except Exception:
                    continue
        for pid, (ticks, rss, _name) in current.items():
            prev = previous.get(pid)
            cpu = 0.0 if prev is None else ((ticks - prev[0]) / CLK_TCK) * 100.0 / elapsed / cpus
            mem = rss * PAGE_SIZE * 100.0 / mem_total
            name = format_process_name(pid, psutil_cache.get(pid))
            processes.append(ProcessInfo(pid=pid, cpu_percent=max(0.0, cpu), mem_percent=max(0.0, mem), name=name))
        return sorted(processes, key=lambda item: item.cpu_percent, reverse=True)[:limit]

    def _read_proc_cpu(self) -> dict[int, tuple[int, int, str]]:
        output: dict[int, tuple[int, int, str]] = {}
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                stat = entry.joinpath("stat").read_text(encoding="utf-8", errors="replace")
                right = stat.rfind(")")
                name = stat[stat.find("(") + 1 : right]
                fields = stat[right + 2 :].split()
                utime = int(fields[11])
                stime = int(fields[12])
                rss = int(fields[21])
                output[int(entry.name)] = (utime + stime, rss, name)
            except Exception:
                continue
        return output

    def _read_text(self, path: str) -> str:
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception:
            return ""

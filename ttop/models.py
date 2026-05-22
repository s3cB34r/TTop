from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class CpuCore:
    name: str
    usage: float
    frequency_mhz: Optional[float] = None


@dataclass(frozen=True)
class MemoryStats:
    total: int = 0
    used: int = 0
    free: int = 0
    percent: float = 0.0


@dataclass(frozen=True)
class StorageStats:
    path: str
    total: int = 0
    used: int = 0
    free: int = 0
    percent: float = 0.0


@dataclass(frozen=True)
class NetworkInterface:
    name: str
    rx_total: int = 0
    tx_total: int = 0
    rx_speed: float = 0.0
    tx_speed: float = 0.0
    active: bool = False
    source: str = "fallback"


@dataclass(frozen=True)
class NetworkStats:
    rx_speed: float = 0.0
    tx_speed: float = 0.0
    rx_total: int = 0
    tx_total: int = 0
    interfaces: list[NetworkInterface] = field(default_factory=list)
    source: str = "fallback"
    debug: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BatteryStats:
    percent: Optional[int] = None
    status: str = "unknown"
    source: str = "fallback"
    plugged: Optional[bool] = None
    temperature_c: Optional[float] = None


@dataclass(frozen=True)
class ThermalZone:
    name: str
    temperature_c: float
    path: str = ""
    priority: int = 99
    error: str = ""


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    cpu_percent: float
    mem_percent: float
    name: str


@dataclass(frozen=True)
class Snapshot:
    timestamp: float
    hostname: str
    platform: str
    uptime_seconds: float
    load_avg: tuple[float, float, float]
    cpu_cores: list[CpuCore] = field(default_factory=list)
    ram: MemoryStats = field(default_factory=MemoryStats)
    swap: MemoryStats = field(default_factory=MemoryStats)
    storage: StorageStats = field(default_factory=lambda: StorageStats(path="/"))
    network: NetworkStats = field(default_factory=NetworkStats)
    battery: BatteryStats = field(default_factory=BatteryStats)
    temperature_c: Optional[float] = None
    thermal_zones: list[ThermalZone] = field(default_factory=list)
    processes: list[ProcessInfo] = field(default_factory=list)

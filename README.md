# TTop

TTop is a compact cyberpunk-styled terminal system monitor for Android Termux and Debian proot environments. It is inspired by the dense live layouts of `htop` and `glances`, but tuned for portrait phone screens.

## Features

- Live curses terminal UI with low-flicker refreshes and animated bars
- Adaptive mobile layout with normal, compact, and detailed modes
- CPU usage per core with compact bars and frequency display when available
- RAM, swap, storage, load average, uptime, and network speed
- Battery percentage, charging state, and optional battery temperature through Termux:API or Linux sysfs fallback
- Download/upload speeds, active interface detection, and mini network history graphs
- Multi-source network detection through optional `psutil`, `/proc/net/dev`, sysfs, and Android interface hints
- Android-aware network fallback when counters are restricted
- Android thermal zone monitoring with CPU/SOC preference and debug output
- Scrollable process list with CPU and memory sorting hotkeys
- Android-aware process labels that prefer real commands/scripts over generic `linker64`, `python3`, or `node`
- Configurable terminal themes: `cyber`, `matrix`, `amber`
- Robust fallbacks for missing Android APIs, sensors, and restricted `/proc` data

## Install

```sh
chmod +x install.sh
./install.sh
```

The installer creates a `ttop` launcher in `$PREFIX/bin` on Termux when possible, or `~/.local/bin` elsewhere.

## Run

```sh
ttop
```

Useful startup options:

```sh
ttop --mode compact
ttop --mode detailed --theme matrix
ttop --ascii --theme amber
ttop --debug-net
ttop --debug-temp
```

From the project directory you can also run:

```sh
python3 -m ttop
```

If the project is stored on Android shared storage and direct script execution is blocked, use:

```sh
sh install.sh
sh bin/ttop
```

## Controls

- `q` or `Esc`: quit
- `h` or `?`: show help in the status bar
- `c`: compact mode
- `d`: detailed mode
- `p`: sort processes by CPU
- `m`: sort processes by memory
- `Up` / `Down` or `k` / `j`: scroll process list
- `+`: faster refresh
- `-`: slower refresh

## Test

Use smoke-test mode when curses is unavailable or when checking runtime behavior in automation:

```sh
python3 -m ttop --smoke-test --frames 2
```

## Notes

TTop does not require third-party Python packages or Termux:API. If `termux-battery-status` is available, TTop uses it first; otherwise it tries `/sys/class/power_supply/battery/capacity`, `status`, and temperature files. If battery data is unavailable, the UI shows `--%`. For richer Android battery data, install Termux:API:

```sh
pkg install termux-api
```

If `psutil` is installed, TTop uses it first for process command lines, then falls back to `/proc` reads. Permission errors are ignored so restricted Android processes do not crash the monitor.

On recent Android builds, network byte counters may be restricted by the OS. In that case TTop shows `restricted` with likely interface hints instead of crashing. Use `ttop --debug-net` to see which source was used and why other sources failed.

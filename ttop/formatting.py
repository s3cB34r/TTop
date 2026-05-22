from __future__ import annotations


UNITS = ("B", "K", "M", "G", "T", "P")


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def human_bytes(value: float) -> str:
    size = float(max(0, value))
    unit = UNITS[0]
    for unit in UNITS:
        if size < 1024.0 or unit == UNITS[-1]:
            break
        size /= 1024.0
    if unit == "B":
        return f"{int(size)}{unit}"
    return f"{size:.1f}{unit}"


def human_rate(value: float) -> str:
    return f"{human_bytes(value)}/s"


def format_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    if days:
        return f"{days}d {hours:02d}h {minutes:02d}m"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def bar(percent: float, width: int, unicode: bool = True) -> str:
    width = max(1, width)
    percent = clamp(percent)
    filled = int(round(width * percent / 100.0))
    if unicode:
        return "█" * filled + "░" * (width - filled)
    return "#" * filled + "-" * (width - filled)


def trim(text: object, width: int) -> str:
    value = str(text)
    if width <= 0:
        return ""
    if len(value) <= width:
        return value
    if width == 1:
        return value[:1]
    return value[: width - 1] + "…"

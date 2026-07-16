from __future__ import annotations

from datetime import datetime, timezone


def human_bytes(size: int) -> str:
    if size < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def human_date(iso_value: str | None) -> str:
    if not iso_value:
        return ""
    try:
        if iso_value.endswith("Z"):
            dt = datetime.strptime(iso_value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(iso_value)
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_value[:16]

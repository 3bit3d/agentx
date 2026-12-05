"""Dependency-free 5-field cron (minute hour day month weekday) plus friendly presets."""
from __future__ import annotations

from datetime import datetime, timedelta

PRESETS = {
    "@hourly": "0 * * * *",
    "@daily": "0 8 * * *",
    "@weekdays": "0 8 * * 1-5",
    "@weekly": "0 8 * * 1",
    "@monthly": "0 8 1 * *",
}
RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)]


class CronError(ValueError):
    pass


def _field(spec: str, lo: int, hi: int) -> set[int]:
    out: set[int] = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
            if step <= 0:
                raise CronError("step must be positive")
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = b = int(part)
        if a < lo or b > hi or a > b:
            raise CronError(f"value out of range {lo}-{hi}: {part}")
        out.update(range(a, b + 1, step))
    return out


def parse(expr: str) -> list[set[int]]:
    expr = PRESETS.get(expr.strip(), expr.strip())
    parts = expr.split()
    if len(parts) != 5:
        raise CronError("cron needs 5 fields: minute hour day month weekday")
    try:
        fields = [_field(p, lo, hi) for p, (lo, hi) in zip(parts, RANGES)]
    except ValueError as exc:
        raise CronError(str(exc)) from exc
    if 7 in fields[4]:
        fields[4].add(0)
    return fields


def next_run(expr: str, after: datetime | None = None) -> datetime:
    minute, hour, day, month, weekday = parse(expr)
    t = (after or datetime.now()).replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        if (t.month in month and t.day in day and t.hour in hour and t.minute in minute
                and (t.weekday() + 1) % 7 in weekday):
            return t
        t += timedelta(minutes=1)
    raise CronError("expression never fires")


def describe(expr: str) -> str:
    expr = PRESETS.get(expr.strip(), expr.strip())
    m, h, d, mo, w = expr.split()
    if d == mo == "*" and m.isdigit() and h.isdigit():
        when = f"{int(h):02d}:{int(m):02d}"
        if w == "*":
            return f"Hằng ngày lúc {when}"
        if w == "1-5":
            return f"Thứ 2 đến thứ 6 lúc {when}"
        return f"Lúc {when}, thứ trong tuần: {_weekdays(w)}"
    if expr == "0 * * * *":
        return "Mỗi giờ"
    if m.startswith("*/") and h == d == mo == w == "*":
        return f"Mỗi {m[2:]} phút"
    return expr


def _weekdays(field: str) -> str:
    names = {"0": "CN", "7": "CN", "1": "T2", "2": "T3", "3": "T4", "4": "T5", "5": "T6", "6": "T7"}
    return ", ".join(names.get(x, x) for x in field.split(","))

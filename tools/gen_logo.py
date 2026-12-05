"""Generate the AgentX "X" mark as SVG path data.

The mark is three rounded polygons measured from the reference artwork: a ">" chevron on
the left and two blade-shaped bars on the right whose inner ends swell into a rounded bulb.
Corners are rounded with quadratic curves; each vertex carries its own cut distance.
Run: python tools/gen_logo.py  (prints the path data used in frontend/src/components/logo).
"""
from __future__ import annotations

import math

W, H = 680, 540  # artboard; vertices may sit up to 4 units outside to absorb anti-aliasing


def rounded(points: list[tuple[float, float, float]]) -> str:
    n = len(points)
    segs: list[str] = []
    for i in range(n):
        px, py, _ = points[i - 1]
        x, y, r = points[i]
        nx, ny, _ = points[(i + 1) % n]
        d1 = math.hypot(px - x, py - y)
        d2 = math.hypot(nx - x, ny - y)
        a = (x + (px - x) * r / d1, y + (py - y) * r / d1)
        b = (x + (nx - x) * r / d2, y + (ny - y) * r / d2)
        segs.append(f"{'M' if i == 0 else 'L'}{a[0]:.1f} {a[1]:.1f}Q{x:.1f} {y:.1f} {b[0]:.1f} {b[1]:.1f}")
    return "".join(segs) + "Z"


CHEVRON = [(-2, -1, 8), (162, -1, 16), (419, 270, 76), (162, 541, 16), (-2, 541, 8), (252, 270, 14)]
BLADE_TOP = [(523, -1, 7), (684, -1, 10), (482, 217, 72), (378, 150, 12)]
BLADE_BOTTOM = [(x, H - y, r) for x, y, r in reversed(BLADE_TOP)]


def paths() -> list[str]:
    return [rounded(CHEVRON), rounded(BLADE_TOP), rounded(BLADE_BOTTOM)]


def svg(fill: str = "url(#agentx-g)") -> str:
    body = "".join(f'<path d="{d}" fill="{fill}"/>' for d in paths())
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">'
        '<defs><linearGradient id="agentx-g" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#B36AF7"/><stop offset="1" stop-color="#5B6CFF"/>'
        f"</linearGradient></defs>{body}</svg>"
    )


if __name__ == "__main__":
    for p in paths():
        print(p)

"""Task icons and icon colours for the settings window, kept identical to wol_app/static/js/task_icons.js.
Icons are 24-unit stroke drawings; render() rasterises one into an anti-aliased Tk PhotoImage without extra packages."""
import math
import re

ICONS = {
    "window": ("프로그램", '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9h17"/>'),
    "folder": ("폴더", '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
    "terminal": ("스크립트", '<path d="m5 8 4 4-4 4M12 17h7"/>'),
    "server": ("서버", '<rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/><path d="M8 7.5h.01M8 16.5h.01"/>'),
    "browser": ("브라우저", '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.6 3.5 5.4 3.5 8.5s-1.1 5.9-3.5 8.5c-2.4-2.6-3.5-5.4-3.5-8.5s1.1-5.9 3.5-8.5z"/>'),
    "code": ("코드", '<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>'),
    "remote": ("원격 접속", '<rect x="3.5" y="4.5" width="17" height="11" rx="2"/><path d="M9 19.5h6M12 15.5v4M10.5 8l3 2-3 2"/>'),
    "chat": ("메신저", '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-9l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 5 5.5z"/>'),
    "mail": ("메일", '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7 8 6 8-6"/>'),
    "music": ("음악", '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>'),
    "video": ("영상", '<rect x="3.5" y="6" width="12" height="12" rx="2"/><path d="m15.5 10.5 5-3v9l-5-3"/>'),
    "game": ("게임", '<path d="M7 8h10a4 4 0 0 1 3.9 4.8l-.8 3.7a2 2 0 0 1-3.4.9L14.5 15h-5l-2.2 2.4a2 2 0 0 1-3.4-.9l-.8-3.7A4 4 0 0 1 7 8z"/><path d="M8 11v3M6.5 12.5h3M15.5 12h.01M17.5 13.5h.01"/>'),
    "download": ("다운로드", '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>'),
    "cloud": ("클라우드", '<path d="M7 18.5h10a4 4 0 0 0 .6-8A5.5 5.5 0 0 0 7 9.6a4.5 4.5 0 0 0 0 8.9z"/>'),
    "backup": ("백업", '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9M10 13h4"/>'),
    "database": ("데이터베이스", '<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>'),
    "document": ("문서", '<path d="M7 3.5h7l4.5 4.5v12.5H7a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 7 3.5z"/><path d="M13.5 3.5v5h5M9 13h6M9 16.5h6"/>'),
    "note": ("메모", '<path d="m15.5 4.5 4 4L9 19l-4.5 1 1-4.5z"/>'),
    "image": ("이미지", '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="9.5" r="1.8"/><path d="m4 17 5-5 4 4 2.5-2.5L20 18"/>'),
    "calendar": ("일정", '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>'),
    "chart": ("차트", '<path d="M4 20h16M7 16v-4M12 16V8M17 16V9"/>'),
    "lock": ("보안·VPN", '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5v-3a3.5 3.5 0 0 1 7 0v3"/>'),
    "settings": ("설정", '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>'),
    "bolt": ("빠른 실행", '<path d="M13 3 5.5 13.5H12L11 21l7.5-10.5H12z"/>'),
}
# id: (label, colour on white, colour on an ink-filled surface)
COLORS = {
    "slate": ("회색", "#4b5563", "#b6bec9"),
    "blue": ("파랑", "#2563c9", "#8fb3f5"),
    "teal": ("청록", "#0f7c7a", "#6fd0cc"),
    "green": ("초록", "#2f7d3a", "#8fd19a"),
    "amber": ("호박", "#a15c00", "#f0bd6b"),
    "rose": ("장미", "#b8325a", "#f29ab3"),
}
KIND_DEFAULT = {"program": "window", "folder": "folder", "script": "terminal"}

_NUMBER = r"-?(?:\d+\.?\d*|\.\d+)"


def _arc(start, rx, ry, rotation, large, sweep, end):
    """SVG endpoint arc to points (SVG 1.1 F.6.5)."""
    (x1, y1), (x2, y2) = start, end
    if rx == 0 or ry == 0 or start == end:
        return [end]
    phi = math.radians(rotation)
    cos, sin = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    xp, yp = cos * dx + sin * dy, -sin * dx + cos * dy
    rx, ry = abs(rx), abs(ry)
    scale = xp * xp / (rx * rx) + yp * yp / (ry * ry)
    if scale > 1:
        rx, ry = rx * math.sqrt(scale), ry * math.sqrt(scale)
    num = rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp
    root = math.sqrt(max(0, num / (rx * rx * yp * yp + ry * ry * xp * xp)))
    if large == sweep:
        root = -root
    cxp, cyp = root * rx * yp / ry, -root * ry * xp / rx
    cx, cy = cos * cxp - sin * cyp + (x1 + x2) / 2, sin * cxp + cos * cyp + (y1 + y2) / 2
    def angle(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    theta = angle(1, 0, (xp - cxp) / rx, (yp - cyp) / ry)
    delta = angle((xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry)
    if not sweep and delta > 0:
        delta -= 2 * math.pi
    elif sweep and delta < 0:
        delta += 2 * math.pi
    steps = max(4, int(abs(delta) / (math.pi / 16)))
    points = []
    for step in range(1, steps + 1):
        t = theta + delta * step / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        points.append((cos * x - sin * y + cx, sin * x + cos * y + cy))
    return points


def _path(d):
    tokens = re.findall(r"[MmLlHhVvCcSsAaZz]|" + _NUMBER, d)
    lines, line, current, start, command, i = [], [], (0.0, 0.0), (0.0, 0.0), "", 0
    control = None  # last cubic control point, for S/s
    def take(n):
        nonlocal i
        values = [float(v) for v in tokens[i:i + n]]
        i += n
        return values
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
            if command in "Zz":
                line.append(start)
                current = start
                continue
        relative, kind = command.islower(), command.upper()
        if kind not in "CS":
            control = None
        ox, oy = current if relative else (0.0, 0.0)
        if kind == "M":
            x, y = take(2)
            if len(line) > 1:
                lines.append(line)
            current = start = (ox + x, oy + y)
            line = [current]
            command = "l" if relative else "L"
        elif kind == "L":
            x, y = take(2)
            current = (ox + x, oy + y)
            line.append(current)
        elif kind == "H":
            (x,) = take(1)
            current = ((current[0] if relative else 0) + x, current[1])
            line.append(current)
        elif kind == "V":
            (y,) = take(1)
            current = (current[0], (current[1] if relative else 0) + y)
            line.append(current)
        elif kind in "CS":
            if kind == "C":
                x1, y1, x2, y2, x, y = take(6)
                p1 = (ox + x1, oy + y1)
            else:
                x2, y2, x, y = take(4)
                p1 = (2 * current[0] - control[0], 2 * current[1] - control[1]) if control else current
            p0, p2, p3 = current, (ox + x2, oy + y2), (ox + x, oy + y)
            for step in range(1, 13):
                t = step / 12
                a, b, c, e = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
                line.append((a * p0[0] + b * p1[0] + c * p2[0] + e * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + e * p3[1]))
            current, control = p3, p2
            continue
        elif kind == "A":
            rx, ry, rotation, large, sweep, x, y = take(7)
            end = (ox + x, oy + y)
            line.extend(_arc(current, rx, ry, rotation, int(large), int(sweep), end))
            current = end
    if len(line) > 1:
        lines.append(line)
    return lines


def _ellipse(cx, cy, rx, ry):
    return [[(cx + rx * math.cos(a * math.pi / 24), cy + ry * math.sin(a * math.pi / 24)) for a in range(49)]]


def outlines(svg):
    """Polylines, in the icon's 24-unit space, for the path/rect/circle/ellipse elements of one icon."""
    result = []
    for tag, body in re.findall(r"<(path|rect|circle|ellipse)\s+([^>]*?)/?>", svg):
        a = {k: v for k, v in re.findall(r'([\w-]+)="([^"]*)"', body)}
        f = lambda key, default=0.0: float(a.get(key, default))
        if tag == "path":
            result += _path(a["d"])
        elif tag == "circle":
            result += _ellipse(f("cx"), f("cy"), f("r"), f("r"))
        elif tag == "ellipse":
            result += _ellipse(f("cx"), f("cy"), f("rx"), f("ry"))
        else:
            x, y, w, h, r = f("x"), f("y"), f("width"), f("height"), f("rx")
            result += _path("M%s %sH%sA%s %s 0 0 1 %s %sV%sA%s %s 0 0 1 %s %sH%sA%s %s 0 0 1 %s %sV%sA%s %s 0 0 1 %s %sZ" % (
                x + r, y, x + w - r, r, r, x + w, y + r, y + h - r, r, r, x + w - r, y + h, x + r, r, r, x, y + h - r, y + r, r, r, x + r, y))
    return result


def _mix(fg, bg, alpha):
    return "#%02x%02x%02x" % tuple(round(int(bg[i:i + 2], 16) + (int(fg[i:i + 2], 16) - int(bg[i:i + 2], 16)) * alpha) for i in (1, 3, 5))


_cache = {}


def render(master, icon, size, color, background):
    """A size×size PhotoImage of the icon stroked in `color` over `background` (both #rrggbb), cached."""
    key = (icon, size, color, background)
    if key in _cache:
        return _cache[key]
    import tkinter as tk
    segments = []
    for line in outlines(ICONS.get(icon, ICONS["window"])[1]):
        segments += zip(line, line[1:])
    unit = 24 / size
    half = 0.9
    rows = []
    for py in range(size):
        row = []
        for px in range(size):
            ux, uy = (px + 0.5) * unit, (py + 0.5) * unit
            nearest = 99.0
            for (ax, ay), (bx, by) in segments:
                dx, dy = bx - ax, by - ay
                length = dx * dx + dy * dy
                t = 0.0 if length == 0 else max(0.0, min(1.0, ((ux - ax) * dx + (uy - ay) * dy) / length))
                ex, ey = ax + t * dx - ux, ay + t * dy - uy
                nearest = min(nearest, ex * ex + ey * ey)
            coverage = max(0.0, min(1.0, (half - math.sqrt(nearest)) / unit + 0.5))
            row.append(_mix(color, background, coverage))
        rows.append("{" + " ".join(row) + "}")
    image = tk.PhotoImage(master=master, width=size, height=size)
    image.put(" ".join(rows))
    _cache[key] = image
    return image

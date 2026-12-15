"""Frontline overlay from Project Owl's Ukraine Control Map (uacontrolmap.com).

Project Owl publishes a daily backup of the map as KMZ on GitHub:
https://github.com/owlmaps/UAControlMapBackups (branch `latest`, file latest.kmz).
We keep only the "Frontline" lines and the "Important Areas" polygons, simplify
them, and save docs/data/frontline.geojson for the dashboard. Attribution is shown
on the map. Unit positions and geolocation points are not copied.
"""
import io
import json
import re
import zipfile

KMZ_URL = "https://github.com/owlmaps/UAControlMapBackups/raw/latest/latest.kmz"
PM_RX = re.compile(r"<Placemark>.*?</Placemark>", re.S)
SKIP_AREAS = re.compile(r"Initial Invasion|Counterattack$|Ukrainian (?:Kharkiv|Kherson) Counterattack|Transnistria|Ukrainian Presence", re.I)


def _folder(kml, name, next_names):
    i = kml.find(f"<name>{name}</name>")
    if i < 0:
        return ""
    ends = [kml.find(f"<name>{n}</name>", i + 10) for n in next_names]
    ends = [e for e in ends if e > 0]
    return kml[i:min(ends) if ends else len(kml)]


def _coords(txt):
    pts = []
    for tok in txt.split():
        parts = tok.split(",")
        if len(parts) >= 2:
            try:
                pts.append([float(parts[0]), float(parts[1])])
            except ValueError:
                pass
    return pts


def _dp(pts, tol):
    """Douglas-Peucker, iterative."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy or 1e-12
        dmax, idx = 0.0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
            d = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d > dmax:
                dmax, idx = d, i
        if idx is not None and dmax ** 0.5 > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [[round(x, 4), round(y, 4)] for (x, y), k in zip(pts, keep) if k]


def _color(style):
    m = re.search(r"-([0-9A-Fa-f]{6})-", style or "")
    return "#" + m.group(1).upper() if m else "#A52714"


def kml_to_geojson(kml, tol=0.003):
    feats = []
    names = ["Important Areas", "Ukrainian Unit Positions", "Russian Unit Positions", "Archive Geos"]
    sections = [("frontline", _folder(kml, "Frontline", names)),
                ("area", _folder(kml, "Important Areas", names[1:]))]
    for kind, sec in sections:
        for pm in PM_RX.findall(sec):
            name = re.search(r"<name>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</name>", pm, re.S)
            name = name.group(1).strip() if name else ""
            if kind == "area" and SKIP_AREAS.search(name):
                continue  # 2022-era historical shapes would read as current control
            color = _color((re.search(r"<styleUrl>(.*?)</styleUrl>", pm) or [None, ""])[1])
            for ls in re.findall(r"<LineString>.*?<coordinates>(.*?)</coordinates>", pm, re.S):
                c = _dp(_coords(ls), tol)
                if len(c) >= 2:
                    feats.append({"type": "Feature", "properties": {"kind": kind, "name": name, "color": color},
                                  "geometry": {"type": "LineString", "coordinates": c}})
            for poly in re.findall(r"<Polygon>.*?</Polygon>", pm, re.S):
                rings = [_dp(_coords(r), tol) for r in re.findall(r"<coordinates>(.*?)</coordinates>", poly, re.S)]
                rings = [r for r in rings if len(r) >= 4]
                if rings:
                    feats.append({"type": "Feature", "properties": {"kind": kind, "name": name, "color": color},
                                  "geometry": {"type": "Polygon", "coordinates": rings}})
    return feats


def fetch_frontline(http_get_bytes, when_iso):
    raw = http_get_bytes(KMZ_URL)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.endswith(".kml"))
        kml = z.read(name).decode("utf-8", "replace")
    feats = kml_to_geojson(kml)
    if not any(f["properties"]["kind"] == "frontline" for f in feats):
        raise RuntimeError("frontline: no Frontline lines found in KMZ (format changed?)")
    return {"type": "FeatureCollection", "updated": when_iso,
            "source": "Project Owl, Ukraine Control Map (uacontrolmap.com), daily backup", "features": feats}


if __name__ == "__main__":  # local test: python frontline.py path/to/file.kmz
    import sys
    with zipfile.ZipFile(sys.argv[1]) as z:
        kml = z.read(next(n for n in z.namelist() if n.endswith(".kml"))).decode("utf-8", "replace")
    fc = kml_to_geojson(kml)
    s = json.dumps({"type": "FeatureCollection", "features": fc}, separators=(",", ":"))
    print(len(fc), "features,", len(s) // 1024, "KB")

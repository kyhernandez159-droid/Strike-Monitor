"""Already-geolocated layer from GeoConfirmed (geoconfirmed.org).

GeoConfirmed's public map loads every Ukraine-theatre placemark from
/api/placemark/Ukraine (factions > icons > placemarks {id, date, la, lo}).
We keep only the last N days (id, date, coordinates, faction) so the dashboard
can show what has already been geolocated, and link each point back to its
GeoConfirmed page. Descriptions, sources and media are not copied.
"""
import json
from datetime import datetime, timedelta

URL = "https://geoconfirmed.org/api/placemark/Ukraine"
LINK = "https://geoconfirmed.org/ukraine/{id}"


def parse_geoconfirmed(data, now, days=30):
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    factions, points = [], []
    for f in data:
        fi = None
        for icon in f.get("icons") or []:
            for p in icon.get("placemarks") or []:
                d = (p.get("date") or "")[:10]
                if not d or d < cutoff or p.get("la") is None or p.get("lo") is None:
                    continue
                if fi is None:
                    fi = len(factions)
                    factions.append({"name": f.get("name") or "?", "color": f.get("color") or "#666666"})
                points.append([p["id"], d, round(p["la"], 5), round(p["lo"], 5), fi])
    points.sort(key=lambda p: p[1], reverse=True)
    return {"factions": factions, "points": points, "days": days}


def fetch_geoconfirmed(http_get_bytes, now, days=30):
    raw = http_get_bytes(URL, timeout=90)
    out = parse_geoconfirmed(json.loads(raw), now, days)
    if not out["points"]:
        raise ValueError("no recent placemarks found")
    out["updated"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out["source"] = "GeoConfirmed (geoconfirmed.org)"
    out["link"] = LINK
    return out

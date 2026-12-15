#!/usr/bin/env python3
"""One-off probe of GeoConfirmed endpoints (size, structure, detail URL)."""
import json, urllib.request, collections
UA = "Mozilla/5.0 (X11; Linux x86_64) strike-alert-monitor/1.0"
def get(u):
    req = urllib.request.Request(u, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()
s, t, b = get("https://geoconfirmed.org/robots.txt"); print("robots:", b[:600])
s, t, b = get("https://geoconfirmed.org/api/placemark/Ukraine"); print("size", len(b))
d = json.loads(b)
newest = None
for f in d:
    n = sum(len(i["placemarks"]) for i in f["icons"])
    print("faction", f["factionId"], f["name"], f["color"], "icons", len(f["icons"]), "pm", n)
    for i in f["icons"][:40]:
        print("   icon", i["icon"], i.get("name"), len(i["placemarks"]))
dates = collections.Counter(p["date"][:7] for f in d for i in f["icons"] for p in i["placemarks"])
print("recent months", sorted(dates.items())[-4:])
pm = max((p for f in d for i in f["icons"] for p in i["placemarks"]), key=lambda p: p["date"])
print("newest", pm)
for u in [f"https://geoconfirmed.org/api/placemark/Ukraine/{pm['id']}", f"https://geoconfirmed.org/ukraine/{pm['id']}"]:
    try:
        s, t, b = get(u); print("OK", u, t, b[:1500])
    except Exception as e:
        print("ERR", u, e)

#!/usr/bin/env python3
"""Build fine_places.json (city districts, neighbourhoods, towns and villages) from the project's boundary KMZs.

Usage: python tools/build_fine_places.py Ukraine_Focus_Cities.kmz Ukraine_Villages.kmz Ukraine_Boundaries.kmz
Source: OpenStreetMap contributors (ODbL 1.0) via Overture Maps (divisions theme), built 2026-12-16.
"""
import json, os, re, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from places import CITIES  # noqa: E402

KIND = {"Districts": "district", "Suburbs and neighbourhoods": "neighbourhood", "Quarters": "neighbourhood"}
OBLAST_FIX = {"Zaporizhia": "Zaporizhzhia", "Autonomous Republic of Crimea": "Crimea", "Sevastopol": "Crimea"}
TOWN_REGION = {"Kostiantynivka": "Donetsk", "Pokrovsk": "Donetsk", "Druzhkivka": "Donetsk", "Izium": "Kharkiv", "Kupiansk": "Kharkiv"}


def placemarks(kml):
    stack = []
    for m in re.finditer(r"<Folder><name>([^<]*)</name>|</Folder>|<Placemark>(.*?)</Placemark>", kml, re.S):
        if m.group(1) is not None:
            stack.append(m.group(1))
        elif m.group(0) == "</Folder>":
            if stack:
                stack.pop()
        else:
            b = m.group(2)
            d = re.search(r"CDATA\[(.*?)\]\]", b, re.S)
            d = d.group(1) if d else ""
            g = lambda k: (re.search(k + r":\s*([^<]*)<", d) or [None, None])[1]
            co = re.search(r"<coordinates>([^<]*)</coordinates>", b)
            if not co or not g("UK"):
                continue
            pts = [tuple(map(float, p.split(",")[:2])) for p in co.group(1).split()]
            yield {"path": list(stack), "uk": g("UK").strip(), "ru": (g("RU") or "").strip(), "oblast": g("Oblast"),
                   "pop": int(re.sub(r"\D", "", g(r"Population \(OSM\)") or "0") or 0),
                   "lat": round(sum(p[1] for p in pts) / len(pts), 4), "lon": round(sum(p[0] for p in pts) / len(pts), 4)}


def kml_of(path):
    with zipfile.ZipFile(path) as z:
        return z.read("doc.kml").decode("utf-8")


def main(fc_path, vil_path, bnd_path=None):
    keys = {c[1]: c[0] for c in CITIES}
    city_region = {c[0]: c[3] for c in CITIES}
    sub, towns = [], []
    for p in placemarks(kml_of(fc_path)):
        city = p["path"][0] if p["path"] else None
        folder = re.sub(r"\s*\(\d+\)$", "", p["path"][-1]) if len(p["path"]) > 1 else None
        if city in TOWN_REGION and folder is None:
            towns.append({"uk": re.sub(r"\s*\(.*", "", p["uk"]), "ru": p["ru"], "region": TOWN_REGION[city], "lat": p["lat"], "lon": p["lon"], "kind": "town"})
        if city in keys and folder in KIND:
            sub.append({"city": keys[city], "region": city_region[keys[city]], "uk": p["uk"], "ru": p["ru"],
                        "kind": KIND[folder], "lat": p["lat"], "lon": p["lon"]})
    vil = []
    for p in placemarks(kml_of(vil_path)):
        ob = re.sub(r" Oblast$", "", p["oblast"] or "")
        vil.append({"uk": p["uk"], "ru": p["ru"], "region": OBLAST_FIX.get(ob, ob), "lat": p["lat"], "lon": p["lon"], "pop": p["pop"]})
    if bnd_path:  # OSM place=town limits (Кушугум, Марганець, Білозерка...)
        for p in placemarks(kml_of(bnd_path)):
            if p["path"] and p["path"][0].startswith("6. Towns"):
                ob = re.sub(r" Oblast$", "", p["oblast"] or "")
                towns.append({"uk": p["uk"], "ru": p["ru"], "region": OBLAST_FIX.get(ob, ob), "lat": p["lat"], "lon": p["lon"],
                              "pop": p["pop"], "kind": "town"})
    out = {"source": "© OpenStreetMap contributors (ODbL 1.0), via Overture Maps divisions, built 2026-12-16",
           "subareas": sub, "villages": towns + vil}
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fine_places.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(len(sub), "city sub-areas,", len(towns), "towns,", len(vil), "villages")


if __name__ == "__main__":
    main(*sys.argv[1:4])

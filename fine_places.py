"""Finer locations from post text: city districts, neighbourhoods, towns and villages.

Gazetteer: fine_places.json (© OpenStreetMap contributors, ODbL 1.0, via Overture Maps).
A match needs the name to start with a capital letter in the post. Villages also need a preposition or a
settlement word in front ("у Кушугумі", "село Балабине"), and they must be in the oblast the post is about.
Long comma lists of settlements are skipped, because a list doesn't say which one was hit.
"""
import json, os, re
from places import _CITY_RX

_HERE = os.path.dirname(os.path.abspath(__file__))
try:
    with open(os.path.join(_HERE, "fine_places.json"), encoding="utf-8") as f:
        _G = json.load(f)
except FileNotFoundError:
    _G = {"subareas": [], "villages": []}

_APOS = str.maketrans({"’": "'", "ʼ": "'", "`": "'", "ʹ": "'"})
_VOWEL_END = "аяеєоиіїьйую"
_LEAD = r"(?:в|у|на|по|біля|поблизу|під|до|з|із|село|селі|села|селом|селище|селищі|селища|смт|с\.|сел\.|громад\w*|околиц\w*|районі|в селе|в поселке|поселок|поселке|деревн\w*)"
PRECISION_RANK = {"neighbourhood": 4, "village": 4, "town": 4, "district": 3}


def _norm(s):
    return (s or "").translate(_APOS)


def _stem_word(w, keep=1):
    w = w.lower()
    if len(w) >= 5 and w[-1] in _VOWEL_END:
        w = w[:-1]
        if len(w) >= 6 and w[-1] in _VOWEL_END:
            w = w[:-1]
    return w


def _pattern(name, district=False):
    words = re.findall(r"[\w'-]+", _norm(name).lower())
    if not words:
        return None, None
    if district and words[-1] in ("район", "district"):
        adj = words[0]
        stem = adj[:-2] if adj.endswith(("ий", "ій")) else adj
        if len(stem) < 4:
            return None, None
        return stem, re.compile(r"(?<![\w'-])" + re.escape(stem) + r"\w{0,4}\s+(?:район\w*|р-н\w*)")
    parts, keys = [], []
    for w in words:
        if w.endswith(("ець", "ец")) and len(w) >= 6:  # Марганець -> у Марганці
            base = w[:-3] if w.endswith("ець") else w[:-2]
            parts.append(re.escape(base) + r"(?:ець|ец|ц)[\w'-]{0,4}")
            keys.append(base)
            continue
        st = _stem_word(w)
        alt = {"к": "[кц]", "г": "[гз]", "х": "[хс]"}.get(st[-1:]) if st != w else None  # Білозерка -> у Білозерці
        parts.append(re.escape(st[:-1]) + alt + r"[\w'-]{0,4}" if alt else re.escape(st) + r"[\w'-]{0,4}")
        keys.append(st[:-1] if alt else st)
    if len(keys[0]) < 4:
        return None, None
    return keys[0], re.compile(r"(?<![\w'-])" + r"\s+".join(parts) + r"(?![\w'-])")


def _build():
    subs, vils = {}, {}
    for s in _G["subareas"]:
        for nm in {s["uk"], s.get("ru")} - {None, ""}:
            key, rx = _pattern(nm, district=s["kind"] == "district")
            if rx:
                subs.setdefault(s["city"], []).append((key, rx, s))
    for v in _G["villages"]:
        for nm in {v["uk"], v.get("ru")} - {None, ""}:
            key, rx = _pattern(nm)
            if rx:
                vils.setdefault(v["region"], []).append((key, rx, v))
    return subs, vils


_SUBS, _VILS = _build()
_LEAD_RX = re.compile(_LEAD + r"\s+$")
_ADMIN_NEXT = re.compile(r"\s+(?:район|громад|област|обл\b|округ|напрям|направлен)")


def _capitalised(orig, pos):
    return pos < len(orig) and orig[pos].isupper()


def fine_location(text, place):
    """Best finer location for a post about `place` (a places.py place dict), or None.
    Returns {"precision": district|neighbourhood|village|town, "name", "lat", "lon"}."""
    if not place or (text or "").count(",") >= 5:
        return None
    orig = _norm(text)
    t = orig.lower()
    found = []
    if place.get("city"):
        for key, rx, s in _SUBS.get(place["key"], []):
            if key not in t:
                continue
            m = rx.search(t)
            if m and _capitalised(orig, m.start()):
                found.append((m.start(), s["kind"], s))
    city_spans = [(m.start(), m.end()) for _, crx in _CITY_RX for m in crx.finditer(t)]
    vil = []
    for key, rx, v in _VILS.get(place["region"], []):
        if key not in t:
            continue
        for m in rx.finditer(t):
            if not _capitalised(orig, m.start()) or not _LEAD_RX.search(t[max(0, m.start() - 24):m.start()]):
                continue
            if _ADMIN_NEXT.match(t, m.end()):
                continue  # "у Криворізькому районі": a district adjective, not the village Криворізьке
            if any(a <= m.start() < b for a, b in city_spans):
                continue  # a village that shares a city's name (Запоріжжя, Дніпро): the city wins
            vil.append((m.start(), v.get("kind", "village"), v))
            break
    by_name = {}
    for f in vil:
        by_name.setdefault(f[2]["uk"], set()).add((f[2]["lat"], f[2]["lon"]))
    found += [f for f in vil if len(by_name[f[2]["uk"]]) == 1]  # two villages with one name in the oblast: skip
    if not found:
        return None
    names = {f[2]["uk"] for f in found if f[1] != "district"}
    if len(names) > 2:
        return None  # several settlements named: a list, not one strike site
    found.sort(key=lambda f: (-PRECISION_RANK[f[1]], f[0]))
    kind, g = found[0][1], found[0][2]
    return {"precision": kind, "name": g["uk"], "lat": g["lat"], "lon": g["lon"]}

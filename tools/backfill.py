#!/usr/bin/env python3
"""One-off history backfill, run from GitHub Actions (the bot's own runner can reach Telegram).

- Impacts and warnings from the trigger channels (local / official / Air Force / Russian officials)
  for the last DAYS days, classified with today's rules, so the dashboard can compare "now" with the
  same hours on previous days.
- General Staff 08:00 reports for the last GS_DAYS days.

Posts already stored are skipped. Usage: python tools/backfill.py [DAYS] [GS_DAYS]
"""
import os
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import monitor as m  # noqa: E402
from genstaff import parse_genstaff  # noqa: E402

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 15
GS_DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 35
now = datetime.now(timezone.utc)
import json  # noqa: E402
cfg = json.load(open(os.path.join(m.ROOT, "config.json"), encoding="utf-8"))


def pages(handle, cutoff, query=None, max_pages=150):
    """Yield posts newest-first pages until posts are older than cutoff."""
    before = None
    for _ in range(max_pages):
        url = f"https://t.me/s/{handle}"
        qs = {}
        if query:
            qs["q"] = query
        if before:
            qs["before"] = before
        if qs:
            url += "?" + urllib.parse.urlencode(qs)
        for attempt in range(3):
            try:
                batch = m.parse_preview(m.http_get(url))
                break
            except Exception as e:  # rate limit / transient
                print(f"  retry {handle}: {e}", flush=True)
                time.sleep(10 * (attempt + 1))
        else:
            return
        if not batch:
            return
        yield batch
        oldest = min(batch, key=lambda p: p["id"])
        if not oldest["t"] or m.parse_t(oldest["t"]) < cutoff:
            return
        before = oldest["id"]
        time.sleep(1.2)


events = m.load("events.json", {"events": []})["events"]
threats = m.load("threats.json", {"threats": []})["threats"]
known = {r["url"] for e in events for r in e["reports"]}
known_thr = {(t["url"], t["region"]) for t in threats}
cutoff = now - timedelta(days=DAYS)
new_reports, new_threats = [], []
for ch in cfg["channels"]:
    if ch.get("role") not in m.TRIGGER_ROLES:
        continue
    h = ch["handle"]
    n_posts = 0
    for batch in pages(h, cutoff):
        for p in batch:
            if not p["t"] or m.parse_t(p["t"]) < cutoff:
                continue
            n_posts += 1
            if ch.get("role") == "airforce" and m.parse_tally(p["text"]):
                continue
            kind = m.classify(p["text"], ch.get("role"))
            if not kind:
                continue
            rep = m.report_from_post(p, ch, kind)
            if kind == "impact":
                if rep["url"] not in known:
                    known.add(rep["url"])
                    new_reports.append(rep)
            else:
                avn = m.aviation_kind(p["text"])
                if not avn:
                    continue  # keep the file small: only aviation warnings are backfilled
                for pl in rep["places"][:2]:
                    if (rep["url"], pl["region"]) in known_thr:
                        continue
                    new_threats.append({"t": rep["t"], "region": pl["region"], "country": pl["country"], "city": pl["city"],
                                        "lat": pl["lat"], "lon": pl["lon"], "avn": avn, "weapons": rep["weapons"],
                                        "url": rep["url"], "text": rep["text"][:160]})
    print(f"{h:24s} posts read {n_posts}", flush=True)

# build events for the backfilled reports in time order, then put them before the existing ones
bf = []
for rep in sorted(new_reports, key=lambda r: r["t"]):
    m.add_to_events(bf, rep, cfg["series"]["merge_minutes"], cfg["series"].get("merge_minutes_news", 45))
have_ids = {e["id"] for e in events}
bf = [e for e in bf if e["id"] not in have_ids]
events = sorted(bf + events, key=lambda e: e["first_t"])
threats = sorted(threats + new_threats, key=lambda t: t["t"])
print(f"backfilled {len(new_reports)} impact reports -> {len(bf)} events; {len(new_threats)} warnings")

# General Staff 08:00 reports
gs = m.load("genstaff.json", {})
n_gs = 0
for batch in pages("GeneralStaffZSU", now - timedelta(days=GS_DAYS), query="станом на 08:00", max_pages=40):
    for p in batch:
        g = parse_genstaff(p["text"])
        if g and g["date"] not in gs:
            g["url"] = f"https://t.me/GeneralStaffZSU/{p['id']}"
            gs[g["date"]] = g
            n_gs += 1
print(f"General Staff reports added: {n_gs} (total {len(gs)})")

m.save("events.json", {"updated": m.iso(now), "events": events})
m.save("threats.json", {"updated": m.iso(now), "threats": threats})
m.save("genstaff.json", dict(sorted(gs.items())[-120:]))
st = m.load("state.json", {})
st["history_from"] = m.iso(cutoff)
m.save("state.json", st)

#!/usr/bin/env python3
"""Probe news websites / RSS feeds: HTTP status, type, item count, newest item.
Usage: python tools/check_feeds.py URL [URL ...]"""
import re
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) strike-alert-monitor/1.0"
for url in sys.argv[1:]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read(3_000_000).decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
            final = r.geturl()
        if "json" in ctype or body.lstrip()[:1] in "[{":
            print(f"JSON {url} type={ctype[:40]} bytes={len(body)}")
            print("    head:", body[:1500].replace("\n", " "))
            print("    tail:", body[-400:].replace("\n", " "))
            continue
        items = len(re.findall(r"<item[ >]", body)) or len(re.findall(r"<entry[ >]", body))
        dates = re.findall(r"<pubDate>([^<]+)</pubDate>|<updated>([^<]+)</updated>", body)
        newest = next((a or b for a, b in dates), "")
        feeds = sorted(set(re.findall(r'<link[^>]+type="application/(?:rss|atom)\+xml"[^>]*href="([^"]+)"', body)))
        title = (re.search(r"<title>([^<]{0,80})", body) or [None, ""])[1].strip()
        print(f"OK  {url}\n    final={final} type={ctype[:30]} items={items} newest={newest[:40]} title={title!r}")
        for it in re.findall(r"<item[ >].*?</item>", body, re.S)[:6]:
            g = lambda tag: (re.search(rf"<{tag}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>", it, re.S) or [None, ""])[1].strip()
            print(f"    item: {g('pubDate')[:25]} | {g('link')[:70]} | cat={g('category')[:30]} | {g('title')[:70]}")
        for f in feeds[:5]:
            print(f"    advertised feed: {f}")
    except Exception as e:
        print(f"ERR {url}: {e}")

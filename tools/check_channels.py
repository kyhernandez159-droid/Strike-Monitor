#!/usr/bin/env python3
"""Vet Telegram channels before adding them: is the web preview readable, how fresh,
how often it posts, and how many of its recent posts the bot would count as impacts.
Usage: python tools/check_channels.py handle1 handle2 ...
"""
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import monitor as m  # noqa: E402

TITLE_RX = re.compile(r'<meta property="og:title" content="([^"]*)"')
now = datetime.now(timezone.utc)
print(f"{'handle':28} {'ok':3} {'last post (UTC)':17} {'age h':>6} {'posts/24h':>9} {'impact':>6} {'threat':>6}  title")
for h in sys.argv[1:]:
    try:
        page = m.http_get(f"https://t.me/s/{h}")
        posts = [p for p in m.parse_preview(page) if p["t"]]
        title = (TITLE_RX.search(page) or [None, "?"])[1]
        if not posts:
            print(f"{h:28} NO  (no public preview)  {title}")
            continue
        last = max(m.parse_t(p["t"]) for p in posts)
        day = [p for p in posts if (now - m.parse_t(p["t"])).total_seconds() < 86400]
        kinds = [m.classify(p["text"], "national") for p in posts]
        print(f"{h:28} yes {last:%Y-%m-%d %H:%M} {(now-last).total_seconds()/3600:6.1f} {len(day):>9} "
              f"{kinds.count('impact'):>6} {kinds.count('threat'):>6}  {title[:50]}")
    except Exception as e:
        print(f"{h:28} ERR {e}")

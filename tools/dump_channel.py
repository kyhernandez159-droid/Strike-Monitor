#!/usr/bin/env python3
"""Print recent posts of a public Telegram channel (optionally a search query).
Usage: python tools/dump_channel.py HANDLE [QUERY] [N]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import urllib.parse
from monitor import http_get, parse_preview

h = sys.argv[1]
q = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "-" else ""
n = int(sys.argv[3]) if len(sys.argv) > 3 else 5
url = f"https://t.me/s/{h}" + (f"?q={urllib.parse.quote(q)}" if q else "")
posts = parse_preview(http_get(url))
for p in posts[-n:]:
    print("=" * 80)
    print(p["ch"], p["id"], p["t"])
    print(p["text"][:3000])

# Strike monitor

Telegram alerts when a **series of strikes** starts, plus a live dashboard of launches, impacts, regions,
cities, reported targets and fires. Ukraine first (70%), Ukrainian strikes inside Russia second (30%).
It runs free on GitHub Actions every ~5 minutes. Expect runs to be 5–30 min late at busy times.

## How it decides to alert

1. It reads new posts from the channels in `config.json` through their public `t.me/s/<channel>` preview.
2. Each post is sorted as an **impact** report (вибух, приліт, влучання, взрыв, пожар…), a **threat/track**
   (БпЛА на…, ракета…), or ignored. Air Force (`kpszsu`) posts are only tracks plus the morning tally.
3. A place is found from the text (city, then oblast, in Ukrainian or Russian). Posts with no place name
   use the channel's home city (all of Kyle's local channels: Zaporizhzhia).
4. Reports of the **same blast** are merged into one event: within 5 min for fast local channels,
   or 45 min when a news outlet is involved. A second post from the **same** channel always counts as a new event.
5. **Series alert**: 2 or more impact events in the same region within 3 hours.
   Follow-up "series continues" messages at 5, 10, 20 and 40 events.
   **Wave alert**: impact events in 3 or more regions within 60 minutes.
6. Alerts older than 90 minutes are not sent (so a late or first run doesn't spam you).

Each alert lists the leads in SIERRA order: link | platform | post time | location | text.
Everything is tunable in `config.json` (`series` block), and you can add channels there too.

**Limits to know**
- Keyword matching, not understanding. Expect false alarms (e.g. a post about *repairing* damaged
  houses reads as an impact). Tune keywords in `monitor.py` (`IMPACT_RX`) as you see them.
- X/Twitter accounts (e.g. @DimaZapo) can't be read for free, so they are not included.
- Channel captions are **reported** claims, not established facts. Archive originals before analysis.
- GitHub turns scheduled workflows off after 60 days without repository activity. The bot commits data
  on every run that finds something, which counts as activity.

## Map overlays

- Frontline: Project Owl's daily UA Control Map backup (github.com/owlmaps/UAControlMapBackups), refreshed every 6 hours.
- Already geolocated: GeoConfirmed's public map data (geoconfirmed.org), refreshed every 2 hours. Only the id, date,
  coordinates and side of the last 30 days are kept; each point links back to its GeoConfirmed page. Clicking an impact
  shows how many GeoConfirmed points lie within 5 km since that day, as a quick "already solved?" check.

## One-time setup (about 15 minutes)

1. **Telegram bot.** In Telegram, open @BotFather → `/newbot` → pick a name. Copy the token it gives you.
   Open your new bot and press **Start** (send it any message) so it is allowed to message you.
2. **Repository.** This needs a **public** repository (Actions minutes are free only for public repos).
   Your channel list and the collected data will be visible; the bot token stays secret.
3. **Secrets.** Repo → Settings → Secrets and variables → Actions → *New repository secret*:
   - `TELEGRAM_BOT_TOKEN` = the token from step 1 (required)
   - `TELEGRAM_CHAT_ID` = your chat id (see step 5)
   - `ALERTS_IN_UA_TOKEN` (optional) = token from https://alerts.in.ua/api-request, adds live air-raid alerts
   - `FIRMS_MAP_KEY` (optional) = free key from https://firms.modaps.eosdis.nasa.gov/api/ , adds the fire layer
4. **Dashboard.** Settings → Pages → *Deploy from a branch* → `main` / `/docs`. It will be at
   `https://<your-username>.github.io/<repo-name>/`.
5. **First run and chat id.** Actions tab → *strike-monitor* → *Run workflow*. If `TELEGRAM_CHAT_ID` is
   missing, open the run log: it prints `Chats that messaged the bot: {123456789: 'yourname'}`.
   Save that number as `TELEGRAM_CHAT_ID`.

## Testing locally

```
python -m unittest discover tests -v
DRY_RUN=1 python monitor.py     # prints alerts instead of sending them
```

## Moving to an always-on server later

The same code runs anywhere with Python 3.10+. On an Oracle Always Free VM, run it from cron every
minute (`* * * * * cd ~/strike-monitor && python3 monitor.py`) with the same environment variables.

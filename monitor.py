#!/usr/bin/env python3
"""Strike-series monitor.

One run = read new posts from the configured public Telegram channels
(t.me/s/<channel> web previews), classify them, group impact reports into
events, detect strike series, send Telegram alerts, and write JSON for the
dashboard in docs/data/.

Standard library only. Designed to run every 5 minutes on GitHub Actions.

Environment:
  TELEGRAM_BOT_TOKEN   bot token from @BotFather (required for alerts)
  TELEGRAM_CHAT_ID     your chat id (if missing, the run prints candidates)
  ALERTS_IN_UA_TOKEN   optional, alerts.in.ua API token (live air-raid alerts)
  FIRMS_MAP_KEY        optional, NASA FIRMS map key (fire detections)
  DASHBOARD_URL        optional, link added to alerts
  DRY_RUN=1            don't send Telegram messages, print them instead
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from frontline import fetch_frontline
from geoconfirmed import fetch_geoconfirmed
from genstaff import parse_genstaff
from fine_places import fine_location

# Separate events in one city when posts name different districts or villages.
# Kyle chose the precise map on 24 Dec 2026.
SPLIT_BY_LOC = True
from places import find_places_en, find_places, place_by_key, zp_district

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "docs", "data")
UA = "Mozilla/5.0 (X11; Linux x86_64) strike-alert-monitor/1.0"

# ---------------------------------------------------------------- classify
IMPACT_RX = re.compile(
    r"вибух|взрыв|прил[іе]т|влучан|влучил|попадан|уражен|поражен|пожеж|пожар|загоран|возгоран"
    r"|детонац|руйнуван|разрушен|пошкоджен|поврежд|постраждал|пострадавш|поранен|загинул|загибл|погиб"
    r"|наслідк\w* (?:удар|атак|обстріл)|последстви\w* (?:удар|атак)"
    r"|(?:из-за|через|внаслідок|в результате|после|під час|во время) атак|больниц|госпитализ|шпиталізов"
    r"|удар\w* по\b|удар\w* рф по|атак\w* на\b|атакован|работали по|відпрацювал|отработал"
)
THREAT_RX = re.compile(
    r"бпла|шахед|shahed|герань|гербер|дрон|ракет|реактивн|балістик|баллист|крилат|крылат|\bкаб(?:и|ів|ами|ам|ах|ы|ов|а)?\b|авіабомб|авиабомб|молні|ланцет|\bfpv\b|\bфпв\b"
)
SKIP_RX = re.compile(
    # everyday news that the city channels post: ceremonies, funerals, exchanges, crashes, court, digests, ads
    r"хвилин\w* мовчання|минут\w* молчания|вшанов|попрощают|прощан|прощатимуться|похорон|поховали|обмін\w* полонен|обмен\w* пленн"
    r"|повертаються \d+ наших|\bдтп\b|автопригод|наїхал|сбила|сбил[аи]? (?:пешеход|семью)|чадн|угарн|пауэрбанк|павербанк"
    r"|суд засуд|засудив|приговор|підозр\w* в організац|подали жалоб|дайджест|головні новини|головні події|главные новости"
    r"|конкурс|грант|вифлеєм|вебінар|розклад руху|"
    r"(?:упродовж|протягом|за минулу|минулої) доб[иу]|за добу\b|за сутки|за минувшие сутки|ударів по \d+ населен|#реклама|#ad\b|розіграш|промокод|минуло \d+|днів відтоді|років тому|роковин|річниц|годовщин"
    # requests for tips, suspicious objects, arrests, evacuation plans, ice accidents, outage schedules, demining, traffic news
    r"|надсилайте\s+(?:\S+\s+){0,3}бот|повідомляйте нам|оченята, (?:ваша|ви теж)|підозріл\w*\s+(?:валіз|предмет|сумк|пакунк)"
    r"|сбу\s+(?:затрима|викри)|—\s*сбу\b|затримал\w*\s+(?:агент|колаборант|коригувальник)|підозрюван\w*\s+у\s+підрив"
    r"|готу\w*\s+(?:термінов\w*\s+)?евакуац|під лід|на льоду|графік\w*\s+(?:погодинних\s+)?відключен|відключення (?:світла|електроенергії)"
    r"|розмінован|не пов.язан\w*\s+з\s+(?:\S+\s+)?атак|не связан\w*\s+с\s+(?:\S+\s+)?атак|рух\w*\s+поїзд\w*\s+(?:відновлено|відкрито)|открыт\w* движени|возобновлен\w* движени|запущено движение")
# National statements that regional administrations repost: they mention missiles or cities but report no strike.
STATEMENT_RX = re.compile(
    r"не зафіксовано\s+(?:\S+\s+){0,2}ракетн|наш\w*\s+(?:\S+\s+)?ракет|українськ\w*\s+(?:\S+\s+)?fp-\d|наша балістична"
    r"|говорив із президент|розмов\w* з президент|уряд\w*\s+(?:додатково\s+)?спрямову|ризик масованої атаки|готують нові (?:ракетні )?удари"
    r"|на більшості напрямків фронту")
# Unit self-promotion with no specific strike (no place or time named) is dropped; any post reporting a specific strike stays.
UNIT_PROMO_RX = re.compile(r"^\W*(?:бь[её]м на поражение|работа(?:ют)? (?:наших|расчет))")
# Summaries: governor roundups, morning/weekly summaries, settlement tallies. Counted once, never alert.
SUMMARY_RX = re.compile(
    r"^\W*[а-яіїєґ'’ʼ-]+щина\s+\d{1,2}\s+[а-яіїє]+\s+\d{1,2}[:.]\d{2}"
    r"|на ранок \d|станом на ранок|сводк\w* об оперативной обстановке"
    r"|(?:упродовж|протягом|за)\s+минул\w*\s+тиж|за тиждень|за прошедшую неделю|за неделю"
    r"|(?:понад|майже|близько)\s+\d+\s+раз\w*\s+(?:\S+\s+){0,2}атакува|внаслідок атак на (?:область|[\w'’ʼ-]+щину)"
    r"|від\s?початку доби \d|з початку доби \d"
    r"|(?:протягом|упродовж) дня\s+(?:\S+\s+){0,3}атакува\w*\s+(?:\S+\s+)?(?:райони|громади|населен)"
    r"|\d+\s+удар\w*\s+по\s+\d+\s+населен|порушу\w*\s+(?:\S+\s+)?перемир|нарушает\s+(?:\S+\s+)?перемир", re.M)
# "Explosion heard": a short post that names an explosion but no hit, damage, casualties, target or district.
FOOTER_RX = re.compile(r"(?:надіслати новину|надіслати новину|підписатись|підписатися|підписуйтесь|ми в\s*📲|whatsapp|instagram|@\w+bot).*", re.S)
HIT_DETAIL_RX = re.compile(
    r"влуч|попадан|пошкодж|поврежд|руйн|разруш|пожеж|пожар|горить|горят|горі|загоран|постраждал|пострадав|поранен|ранен"
    r"|загин|загибл|погиб|район|будин|будівл|дом\b|підприєм|предприят|об.єкт|авто|машин|\bкаб|ракет|шахед|герань|fpv|фпв|дрон|бпла|молні")


def is_heard(text):
    t = FOOTER_RX.sub("", (text or "").lower()).strip()
    return len(t) <= 120 and bool(re.search(r"вибух|взрыв|прил[іе]т|бахкає|гучно", t)) and not HIT_DETAIL_RX.search(t)


# Late news about an older strike: deaths in hospital, "yesterday", fire put out, a rising death toll.
LATE_RX = re.compile(
    r"\bвчора\b|\bучора\b|вчорашн|учорашн|напередодні|\bвчера\b|вчерашн"
    r"|помер(?:ла|ли)?\s+(?:\S+\s+){0,3}(?:у|в)\s+лікарн|(?:у|в) лікарні помер|скончал\w*\s+в больниц"
    r"|пожеж\w*\s+(?:\S+\s+){0,8}ліквідовано|ліквідовано пожеж"
    r"|(?:кількість|число) (?:загиблих|погибших)\s+(?:\S+\s+){0,3}(?:зросла|збільшилась|возросло|увеличилось)"
    r"|(?:зросла|збільшилась)\s+кількість загиблих|до \d+ (?:людей )?(?:зросла|збільшилась) кількість загиблих"
    r"|стало відомо про загибель ще|ще (?:одн\w+|\d+) (?:загибл|тіл)")

# An impact must also name an attack: plain fires, accidents and crime news don't count.
ATTACK_RX = re.compile(
    r"атак|удар|обстріл|обстрел|вибух|взрыв|прил[іе]т|влучан|влучил|попадан|обломк|уламк|бпла|дрон|ракет|\bкаб|шахед|герань"
    r"|\bfpv\b|\bфпв\b|авіабомб|авиабомб|снаряд|артил|детонац|окупант|ворог|ворож|\bрф\b|росіян|российск\w* (?:удар|атак)|всу\b"
)
# Long posts (features, commentary) only count as impacts with a strong, concrete keyword.
STRONG_RX = re.compile(r"вибух|взрыв|прил[іе]т|влучан|попадан|пожеж|пожар|поранен|постраждал|пострадавш|загинул|погиб")
LONG_POST = 280

TARGETS = [
    ("energy",      r"енерг|энерг|\bтец\b|\bтэц\b|\bтес\b|\bтэс\b|\bгес\b|\bгэс\b|підстанц|подстанц|електропостач|электроснаб|знеструм|обесточ|блекаут|без світла|без света"),
    ("oil & gas",   r"нафт|нефт|\bнпз\b|паливн|топлив|газов|газотранспорт|газодобув"),
    ("residential", r"житлов|багатоповерх|многоэтаж|квартир|приватн\w* будин|будин|жил\w* дом|частн\w* дом"),
    ("transport",   r"залізн|железн|\bдепо\b|локомотив|потяг|поезд|вокзал|\bміст\b|\bмост\b|\bпорт\b|портов|термінал|терминал"),
    ("industry",    r"завод|підприємств|предприят|виробництв|производств|\bсклад"),
    ("commercial",  r"торгов|\bтц\b|магазин|супермаркет|ринок|рынок"),
    ("civilian",    r"школ|лікарн|больниц|дитяч|детск|садоч|університет|церкв|храм|зупинк|остановк"),
    ("military",    r"аеродром|аэродром|військов\w* (?:об|частин)|воинск|позиці|позици|полігон|полигон|казарм|\bппо\b|\bпво\b|радар|\bрлс\b|пункт управл"),
]
TARGETS = [(n, re.compile(r)) for n, r in TARGETS]

WEAPONS = [
    ("drone",     r"бпла|шахед|shahed|герань|гербер|дрон|молні|ланцет|\bfpv\b|\bфпв\b"),
    ("missile",   r"ракет|балістик|баллист|крилат|крылат|іскандер|искандер|кинджал|кинжал|калібр|калибр|х-101|х-22|циркон"),
    ("glide bomb", r"\bкаб(?:и|ів|ами|ам|ах|ы|ов|а)?\b|авіабомб|авиабомб|\bkabs?\b|glide[- ]?bombs?"),
]
WEAPONS = [(n, re.compile(r)) for n, r in WEAPONS]


def classify(text, role):
    t = text.lower()
    if not t or SKIP_RX.search(t) or STATEMENT_RX.search(t) or UNIT_PROMO_RX.search(t) or len(t) > 1500:
        return None
    impact = bool(IMPACT_RX.search(t))
    threat = bool(THREAT_RX.search(t))
    if role == "aviation":  # flight trackers: warnings only, never impacts
        return "threat" if aviation_kind(t) else None
    if role == "airforce":
        # Air Force posts are tracks ("БпЛА на Харків") and tallies, not impact reports.
        return "threat" if threat else None
    if impact and ATTACK_RX.search(t) and (len(t) <= LONG_POST or STRONG_RX.search(t)):
        return "impact"
    if threat:
        return "threat"
    return None


# Aviation warnings: launches of guided bombs, tactical aviation activity, strategic bombers / MiG-31K.
AVIATION = [
    ("kab_launch", r"пуск\w* каб|скид\w* каб|\bкаб\w* (?:на|в напрямку|курсом|по)\b|каб\w* з-під|запуск\w* каб|пуски кабов|\bкабы?\b на|\bкаб\w*\s*/\s*кар"
                   r"|glide[- ]?bombs?|\bkabs?\b|guided bombs?"),
    ("tactical",   r"тактичн\w* авіац|тактическ\w* авиац|активн\w* (?:ворожої )?авіац|\bсу-(?:34|35|30|25|24)\b|\bsu-(?:34|35|30|25|24)s?\b"
                   r"|tactical aviation"),
    ("strategic",  r"\bту-(?:95|22|160)|\btu-(?:95|22|160)|\bміг-31|\bмиг-31|\bmig-31|стратегічн\w* авіац|стратегическ\w* авиац"
                   r"|strategic (?:aviation|bombers?)"),
]
AVIATION = [(n, re.compile(r)) for n, r in AVIATION]
AFTERMATH_RX = re.compile(r"влуч|наслідк|упав|впав|відео з місця|з місця удару|будинок, в який|hit (?:a|the)|aftermath")


def aviation_kind(text):
    """'kab_launch' / 'tactical' / 'strategic' for a launch or activity warning, else None."""
    t = text.lower()
    if AFTERMATH_RX.search(t):
        return None
    for name, rx in AVIATION:
        if rx.search(t):
            return name
    return None


def tags(text, table):
    t = text.lower()
    return [n for n, rx in table if rx.search(t)]


# ---------------------------------------------------------------- air force tally
NUM_WORDS = {"одній": 1, "одна": 1, "двох": 2, "двох": 2, "трьох": 3, "чотирьох": 4, "п'яти": 5, "п’яти": 5,
             "пʼяти": 5, "шести": 6, "семи": 7, "восьми": 8, "дев'яти": 9, "дев’яти": 9, "десяти": 10,
             "одинадцяти": 11, "дванадцяти": 12,
             # instrumental case, as in "атакував трьома балістичними ракетами"
             "однією": 1, "двома": 2, "трьома": 3, "чотирма": 4, "п'ятьма": 5, "п’ятьма": 5, "шістьма": 6, "сімома": 7,
             "вісьмома": 8, "дев'ятьма": 9, "дев’ятьма": 9, "десятьма": 10}


def _num(s):
    if s is None:
        return None
    s = s.strip().lower()
    return int(s) if s.isdigit() else NUM_WORDS.get(s)


def parse_tally(text):
    """Parse the Air Force morning summary. Returns dict or None."""
    if not re.search(r"противник атакував", text, re.I) or not re.search(r"збито/подавлено", text, re.I):
        return None
    head = re.split(r"Повітряний напад відбивал", text)[0]
    d = {}
    m = re.search(r"(\d+)\s+ударн\w*\s+БпЛА", head, re.I)
    d["drones_launched"] = int(m.group(1)) if m else None
    words = "|".join(sorted(NUM_WORDS, key=len, reverse=True))
    missiles = [_num(x) for x in re.findall(r"(?<![\w\-])(\d+|" + words + r")\s+(?:[^\W\d][\w\-«»\"]*\s+){0,2}ракет", head, re.I)]
    missiles = [x for x in missiles if x]
    d["missiles_launched"] = sum(missiles) if missiles else None
    d["missiles_mentioned"] = bool(re.search(r"ракет", head, re.I))
    m = re.search(r"збито/подавлено\s+(\d+)", text, re.I)
    d["downed_total"] = int(m.group(1)) if m else None
    m = re.search(r"влучання[^.]*?на\s+(\S+)\s+локаці", text, re.I)
    d["hit_locations"] = _num(m.group(1)) if m else None
    m = re.search(r"уламк\w*\)?\s+на\s+(\S+)\s+локаці", text, re.I)
    d["debris_locations"] = _num(m.group(1)) if m else None
    return d


# ---------------------------------------------------------------- telegram preview scraper
MSG_SPLIT = re.compile(r'<div class="tgme_widget_message [^"]*js-widget_message"')
POST_RX = re.compile(r'data-post="([^"/]+)/(\d+)"')
TIME_RX = re.compile(r'<time datetime="([^"]+)" class="time"')
TIME_RX2 = re.compile(r'tgme_widget_message_date[^>]*>\s*<time datetime="([^"]+)"')
TEXT_RX = re.compile(r'<div class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', re.S)
TAG_RX = re.compile(r"<[^>]+>")
# first photo / video poster / link-preview image of the post (reply-quote thumbs and emoji excluded)
THUMB_RX = re.compile(r'class="(?:tgme_widget_message_photo_wrap|tgme_widget_message_video_thumb|'
                      r'tgme_widget_message_roundvideo_thumb|link_preview_image|link_preview_right_image)\b[^"]*"'
                      r'[^>]*?background-image:url\(\'(https?:)?(//[^\']+)\'\)')


def html_to_text(h):
    h = re.sub(r"<br\s*/?>", "\n", h)
    h = re.sub(r"<tg-emoji[^>]*>.*?</tg-emoji>", lambda m: TAG_RX.sub("", m.group(0)), h, flags=re.S)
    return html.unescape(TAG_RX.sub("", h)).strip()


def _thumb(block):
    m = THUMB_RX.search(block)
    return ("https:" + m.group(2)) if m else None


def parse_preview(page):
    out = []
    for block in MSG_SPLIT.split(page)[1:]:
        pm = POST_RX.search(block)
        if not pm:
            continue
        tm = TIME_RX2.search(block) or TIME_RX.search(block)
        texts = TEXT_RX.findall(block)
        media = None
        if re.search(r"tgme_widget_message_video|message_video_player|tgme_widget_message_roundvideo", block):
            media = "video"
        elif "tgme_widget_message_photo" in block:
            media = "photo"
        out.append({
            "ch": pm.group(1), "id": int(pm.group(2)),
            "t": tm.group(1) if tm else None,
            "text": html_to_text(texts[-1]) if texts else "",
            "media": media,
            "thumb": _thumb(block),
        })
    return out


def http_get_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "uk,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


SEEN_THUMBS = {}  # (channel, id) -> current thumbnail URL, from every page read this run


def fetch_channel(handle, last_id, pages):
    """New posts after last_id (oldest first). First run: one page only."""
    posts, before = [], None
    for _ in range(pages if last_id else 1):
        url = f"https://t.me/s/{handle}" + (f"?before={before}" if before else "")
        batch = parse_preview(http_get(url))
        if not batch:
            break
        posts.extend(batch)
        SEEN_THUMBS.update({(p["ch"].lower(), p["id"]): p["thumb"] for p in batch if p.get("thumb")})
        oldest = min(p["id"] for p in batch)
        if not last_id or oldest <= last_id:
            break
        before = oldest
        time.sleep(1)
    uniq = {p["id"]: p for p in posts if p["t"] and (not last_id or p["id"] > last_id)}
    return [uniq[k] for k in sorted(uniq)]


# ---------------------------------------------------------------- helpers
def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def load(name, default):
    p = os.path.join(DATA, name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=0, separators=(",", ":"))


def fmt_times(dt, tzs):
    parts = []
    for tz in tzs:
        z = ZoneInfo(tz)
        label = {"Europe/Kyiv": "Kyiv", "America/New_York": "ET", "UTC": "UTC"}.get(tz, tz.split("/")[-1])
        parts.append(f"{dt.astimezone(z):%H:%M} {label}")
    return " / ".join(parts)


# ---------------------------------------------------------------- events
def report_from_post(post, ch_cfg, kind):
    text = post["text"]
    places = find_places(text)
    home = place_by_key(ch_cfg["default_place"]) if ch_cfg.get("default_place") else None
    if home and text.count(",") >= 5:
        # long comma lists of settlements are the channel's own oblast (a village named Рівне is not Rivne city)
        places = [p for p in places if p["region"] == home["region"]] or [home]
    if not places and home:
        places = [home]
    t = text.lower()
    return {
        "ch": post["ch"], "id": post["id"], "t": post["t"], "kind": kind, "role": ch_cfg.get("role"),
        "url": post.get("url") or f"https://t.me/{post['ch']}/{post['id']}", "media": post.get("media"), "thumb": post.get("thumb"),
        "text": text[:400], "places": places[:3],
        "targets": tags(text, TARGETS), "weapons": tags(text, WEAPONS),
        "district": zp_district(text),
        "summary": bool(SUMMARY_RX.search(t)),
        "late": bool(LATE_RX.search(PENDING_RX.sub(" ", t))),
        "heard": is_heard(text),
        "loc": fine_location(text, places[0]) if places else None,
    }


FAST_ROLES = {"local"}
# Follow-up posts about a strike that was already reported: aftermath photos, clarified details,
# a rising casualty toll, rescue work. "внаслідок" ("as a result of") also contains "наслідк", so it is excluded.
FOLLOWUP_RX = re.compile(
    r"(?<!в)наслідк|последстви|уточнено|уточнили|уточнення|оновлено|оновлення|обновлено|обновление|\bupd\b|"
    r"(?:кількість|число)\s+\w+\s+(?:зросл|збільшил|возросл|выросл|увеличил)|зросл[аио]\s+до|возросл[оа]\s+до|выросл[оа]\s+до|"
    r"рятувальн\w*\s+(?:завершил|продовжу|працюють)|спасател\w*\s+(?:завершил|продолжа|работают)|"
    r"розбор\w*\s+завал|разбор\w*\s+завал|з-під завал|из-под завал|"
    r"пожеж\w*\s+(?:ліквідовано|ліквідували|загасили)|(?:ліквідовано|загасили)\s+пожеж|пожар\w*\s+(?:ликвидир|потушен)|"
    r"\bupdate\b|aftermath|death toll (?:rises|rose|has risen)",
    re.I | re.M)
FOLLOWUP_HOURS = 6
LATE_HOURS = 36     # "died in hospital", "yesterday's attack": join a strike up to 36 h old
SUMMARY_HOURS = 14  # governor roundups cover the last half day


# First reports often say "consequences are being clarified"; that is not a follow-up.
PENDING_RX = re.compile(r"[^.!?\n]*(?:уточню|уточня|з.ясову|встановлю|выясня|устанавлива|(?:усува|ліквіду|ліквідац|устраня|ликвидир|ликвидац)\w*\s+(?:наслідк|последстви))[^.!?\n]*", re.I)


def is_followup(text):
    return bool(FOLLOWUP_RX.search(PENDING_RX.sub(" ", text or "")))
WEB_MERGE_MIN = 180  # website articles trail Telegram by up to a few hours


def text_sig(text):
    """Signature of a post's wording, to spot the same statement reposted by several channels."""
    t = re.sub(r"[^\w]+", "", (text or "").lower())
    return t[:140] if len(t) >= 80 else None


def mark_broadcast(events, sigs, rep, home_region, now, hours=6):
    """True if this post repeats, word for word, a post from a channel in another region (a national statement).
    The earlier copies are marked too, so they stop counting as strikes."""
    sig = text_sig(rep.get("text"))
    if not sig:
        return False
    for k in [k for k, v in sigs.items() if now - parse_t(v["t"]) > timedelta(hours=24)]:
        del sigs[k]
    prev = sigs.get(sig)
    if not prev:
        sigs[sig] = {"ch": rep["ch"], "t": rep["t"], "region": home_region}
        return False
    if prev["ch"] == rep["ch"] or prev.get("region") == home_region or \
            abs((parse_t(rep["t"]) - parse_t(prev["t"])).total_seconds()) > hours * 3600:
        return False
    for ev in events:
        for r in ev["reports"]:
            if text_sig(r.get("text")) == sig:
                r["broadcast"] = True
    return True


def reflag_events(events):
    """One-off after the 24 Dec rules: drop stored posts the new filters skip, flag summaries and late news."""
    out = []
    for e in events:
        keep = []
        for r in e["reports"]:
            if r.get("role") not in ("web", None) and classify(r["text"], r.get("role")) is None:
                continue
            t = r["text"].lower()
            if SUMMARY_RX.search(t):
                r["summary"] = True
            if LATE_RX.search(PENDING_RX.sub(" ", t)):
                r["late"] = True
            if is_heard(r["text"]):
                r["heard"] = True
            keep.append(r)
        if keep:
            e["reports"] = keep
            out.append(e)
    return out


def regroup_followups(events, merge_min, merge_news_min=45):
    """One-off: rebuild stored events so follow-up posts join the strike they describe."""
    old = {r["url"]: e for e in events for r in e["reports"]}
    reps, seen = [], set()
    for e in events:
        pl = {k: e[k] for k in ("city", "region", "country", "lat", "lon")} | {"key": e["place_key"]}
        for r in e["reports"]:
            if (r["url"], pl["key"]) in seen:
                continue
            seen.add((r["url"], pl["key"]))
            reps.append(dict(r, places=[pl], targets=e["targets"], weapons=e["weapons"], district=e.get("district")))
    reps.sort(key=lambda r: r["t"])
    out = []
    for r in reps:
        add_to_events(out, r, merge_min, merge_news_min)
    for e in out:  # keep confirmations that can't be recomputed later (air-raid alert, FIRMS)
        c = {}
        for r in e["reports"]:
            for k, v in (old[r["url"]].get("confirm") or {}).items():
                if k in ("air_alert", "firms"):
                    c[k] = c.get(k) or v
        e["confirm"] = c
        chans = {r["ch"] for r in e["reports"]}
        if any(r.get("role") in OFFICIAL_ROLES for r in e["reports"]):
            c["official"] = sorted({r["ch"] for r in e["reports"] if r.get("role") in OFFICIAL_ROLES})
        if len(chans) >= 2:
            c["sources"] = len(chans)
    return out


def add_to_events(events, rep, merge_min, merge_news_min=45):
    """Attach an impact report to an existing event or create one per place.

    Fast local channels post within a minute or two, so their reports merge only
    within merge_min. News outlets report the same strike later, so a report from
    a non-local channel merges within merge_news_min.
    """
    t = parse_t(rep["t"])
    fu = is_followup(rep.get("text"))
    late, summ = rep.get("late"), rep.get("summary")
    hours = LATE_HOURS if late else SUMMARY_HOURS if summ else FOLLOWUP_HOURS
    for pl in rep["places"]:
        hit = None
        if fu or late or summ:
            # attach to the latest earlier event at this place within the window, any channel
            for ev in reversed(events):
                if ev["place_key"] == pl["key"] and timedelta(0) <= t - parse_t(ev["first_t"]) <= timedelta(hours=hours):
                    hit = ev
                    break
            if hit:
                r = {k: rep.get(k) for k in ("ch", "id", "t", "url", "text", "role", "media", "thumb")}
                r["followup"] = True
                for k in ("late", "summary", "heard"):
                    if rep.get(k):
                        r[k] = True
                if rep.get("loc") and pl is rep["places"][0] and not hit.get("loc"):
                    hit["loc"] = rep["loc"]
                if r["url"] not in {x["url"] for x in hit["reports"]}:
                    hit["reports"].append(r)
                    hit["followups"] = hit.get("followups", 0) + 1
                    hit["targets"] = sorted(set(hit["targets"]) | set(rep["targets"]))
                    hit["weapons"] = sorted(set(hit["weapons"]) | set(rep["weapons"]))
                continue  # never a new strike, never extends the event's time window
        for ev in reversed(events):
            if ev["place_key"] != pl["key"]:
                continue
            roles = {r.get("role") for r in ev["reports"]} | {rep.get("role")}
            window = merge_min if roles <= FAST_ROLES else merge_news_min
            if rep.get("role") == "web":
                window = WEB_MERGE_MIN
            if abs((parse_t(ev["last_t"]) - t).total_seconds()) <= window * 60 and \
                    rep["ch"] not in {r["ch"] for r in ev["reports"]}:
                hit = ev
            break  # only compare with the latest event at that place
        r = {k: rep.get(k) for k in ("ch", "id", "t", "url", "text", "role", "media", "thumb")}
        loc = rep.get("loc") if pl is rep["places"][0] else None
        if loc:
            r["loc"] = loc
        if SPLIT_BY_LOC and hit and loc and hit.get("loc") and hit["loc"]["name"] != loc["name"]:
            hit = None  # same city, different district or village: a separate strike site
        for k in ("late", "summary", "broadcast", "heard"):
            if rep.get(k):
                r[k] = True
        if hit:
            if loc and not hit.get("loc"):
                hit["loc"] = loc
            hit["reports"].append(r)
            hit["last_t"] = max(hit["last_t"], rep["t"])
            hit["first_t"] = min(hit["first_t"], rep["t"])
            hit["targets"] = sorted(set(hit["targets"]) | set(rep["targets"]))
            hit["weapons"] = sorted(set(hit["weapons"]) | set(rep["weapons"]))
            if pl["key"] == "zaporizhzhia" and rep.get("district") and not hit.get("district"):
                hit["district"] = rep["district"]
        else:
            events.append({
                "id": f"{rep['ch']}/{rep['id']}/{pl['key']}",
                "first_t": rep["t"], "last_t": rep["t"],
                "place_key": pl["key"], "city": pl["city"], "region": pl["region"],
                "country": pl["country"], "lat": pl["lat"], "lon": pl["lon"],
                "targets": rep["targets"], "weapons": rep["weapons"], "reports": [r],
                "district": rep.get("district") if pl["key"] == "zaporizhzhia" else None,
                "loc": loc,
            })


# Only these channels can start an alert; national/regional news, Russian media, claims and websites only confirm.
LEAD_WORD_RX = re.compile(r"удар|уражен|поражен|уничтож|знищ|вибух|взрыв|прил[еі]т|атак|влуч|попадан|горит|палає|fpv|фпв|дрон|бпла|каб|ракет|артилер|арт\w* удар|hit|strike")


def frontline_lead(post, ch):
    """A footage post from a vetted front-line or military channel, kept as a geolocation lead.
    Needs a video or photo and a strike word; unit self-promotion with no strike in it is dropped."""
    text = post.get("text") or ""
    t = text.lower()
    if not post.get("media") or SKIP_RX.search(t) or UNIT_PROMO_RX.search(t) or not LEAD_WORD_RX.search(t):
        return None
    places = find_places(text)
    return {"t": post["t"], "ch": ch["handle"], "side": ch.get("side"), "url": post.get("url") or f"https://t.me/{ch['handle']}/{post['id']}",
            "media": post.get("media"), "thumb": post.get("thumb"), "text": text[:300],
            "place": (places[0].get("city") or places[0]["region"]) if places else None,
            "lat": places[0]["lat"] if places else None, "lon": places[0]["lon"] if places else None}


TRIGGER_ROLES = {"local", "official", "airforce", "russia_official"}
CASUALTY_RX = re.compile(r"загин|загибл|погиб|жертв|вбит|убит")  # deaths ping instantly; injuries go to the rollup


# "no dead or injured", "без загиблих": not a death report
NO_CASUALTY_RX = re.compile(r"загибл\w*\s+(?:(?:та|і|й)\s+\S+\s+)?(?:немає|нема|не виявлено)|без (?:жертв|загибл\w*)|обійшлося без|погибш\w*\s+(?:и\s+\S+\s+)?нет")
NOT_ALERTABLE = ("followup", "late", "summary", "broadcast")
# A missile counts as a strike on the city only when the post says it hit or struck something.
MISSILE_HIT_RX = re.compile(
    r"(?:ракет|балістик|баллистик|іскандер|искандер|кинджал|кинжал|х-\d)\w*\s+(?:\S+\s+){0,5}?(?:удар|влуч|атак|прилет|приліт|вибух|поціл|вдари|упал|впал)"
    r"|(?:удар|влуч|атак|вдари|обстріля|обстреля)\w*\s+(?:\S+\s+){0,5}?(?:ракет|балістик|баллистик|іскандер|искандер|кинджал|кинжал)")


def trigger_reports(ev):
    return [r for r in ev["reports"] if r.get("role") in TRIGGER_ROLES]


def alertable_reports(ev):
    """Trigger-channel reports of a NEW strike: not follow-ups, late news, summaries or reposted statements.
    Inside Russia, Russian independent media (Astra) also count, but only toward a series confirmed by a second channel."""
    ru = str(ev.get("country", "")).startswith("RU")
    return [r for r in ev["reports"] if (r.get("role") in TRIGGER_ROLES or (ru and r.get("role") == "russia"))
            and not any(r.get(k) for k in NOT_ALERTABLE)]


def event_major(ev):
    """Why an event deserves an instant ping on its own (empty list = rollup only)."""
    why = []
    reps = [r for r in alertable_reports(ev) if r.get("role") in TRIGGER_ROLES]  # Astra alone never pings
    txt = NO_CASUALTY_RX.sub(" ", " ".join(r["text"].lower() for r in reps))
    if CASUALTY_RX.search(txt):
        why.append("deaths reported")
    if ev.get("city") and any(MISSILE_HIT_RX.search(r["text"].lower()) for r in reps):
        why.append(f"missile / ballistic strike on {ev['city']}")
    return why


def detect(events, state, cfg, now):
    """Return list of alert dicts for new series, series updates and waves."""
    s = cfg["series"]
    win = timedelta(minutes=s["window_minutes"])
    max_age = timedelta(minutes=s.get("alert_max_age_minutes", 90))
    alerts = []
    by_region = {}
    # events need a report of a new strike from a trigger channel (local / official / Air Force / Russian officials)
    events = [e for e in events if alertable_reports(e)]
    for ev in events:
        by_region.setdefault((ev["country"], ev["region"]), []).append(ev)
    series_state = state.setdefault("series", {})
    for (country, region), evs in by_region.items():
        evs.sort(key=lambda e: e["first_t"])
        latest = parse_t(evs[-1]["first_t"])
        if now - latest > max_age:
            continue
        recent = [e for e in evs if latest - parse_t(e["first_t"]) <= win]
        majors = sorted({w for e in recent for w in event_major(e)})
        chans = {r["ch"] for e in recent for r in alertable_reports(e)}
        series_ok = len(recent) >= s.get("region_min_impacts", {}).get(region, s["min_impacts"]) and len(chans) >= 2
        key = f"{country}|{region}"
        st = series_state.get(key)
        if st and latest - parse_t(st["last_t"]) <= win:
            # ongoing series: at most ONE update, when it turns serious or gets big
            ids = set(st["event_ids"]) | {e["id"] for e in recent}
            st["event_ids"] = sorted(ids)
            st["last_t"] = iso(latest)
            n = len(ids)
            new_major = [w for w in majors if w not in st.get("why", [])]
            if not st.get("updates_sent") and ((new_major and not st.get("major"))):
                st["updates_sent"] = [n]
                why = new_major or [f"{n} impact events so far"]
                alerts.append({"type": "update", "country": country, "region": region, "why": why,
                               "events": recent, "count": n, "since": st["first_t"]})
            st["major"] = st.get("major") or bool(majors)
            st["why"] = sorted(set(st.get("why", [])) | set(majors))
            continue
        if not (majors or series_ok):
            continue  # left for the rollup
        why = majors + ([f"{len(recent)} impacts from {len(chans)} independent channels"] if series_ok else [])
        series_state[key] = {"first_t": recent[0]["first_t"], "last_t": iso(latest), "major": bool(majors), "why": majors,
                             "event_ids": [e["id"] for e in recent], "alerted_at": iso(now), "updates_sent": []}
        alerts.append({"type": "series", "country": country, "region": region, "why": why,
                       "events": recent, "count": len(recent), "since": recent[0]["first_t"]})

    # nationwide wave: impacts in many regions within a short window
    wwin = timedelta(minutes=s.get("wave_window_minutes", 60))
    fresh = [e for e in events if now - parse_t(e["first_t"]) <= wwin]
    regions = sorted({e["region"] for e in fresh})
    wave_posts = {r["url"] for e in fresh for r in alertable_reports(e)}
    if len(wave_posts) < 2:
        regions = []  # one post naming many places is not a wave
    last_wave = state.get("wave_last")
    if s.get("wave_alerts", False) and len(regions) >= s.get("wave_min_regions", 3) and \
            (not last_wave or now - parse_t(last_wave) > win):
        state["wave_last"] = iso(now)
        alerts.append({"type": "wave", "regions": regions, "events": fresh, "count": len(fresh),
                       "why": [f"impacts in {len(regions)} regions within {s.get('wave_window_minutes', 60)} min"]})
    return alerts


# ---------------------------------------------------------------- corroboration
import math

OFFICIAL_ROLES = {"official", "russia_official"}
# English region name -> alerts.in.ua oblast title
UA_OBLAST = {
    "Kyiv city": "м. Київ", "Kyiv": "Київська область", "Kharkiv": "Харківська область", "Odesa": "Одеська область",
    "Dnipropetrovsk": "Дніпропетровська область", "Zaporizhzhia": "Запорізька область", "Lviv": "Львівська область",
    "Mykolaiv": "Миколаївська область", "Kherson": "Херсонська область", "Sumy": "Сумська область",
    "Chernihiv": "Чернігівська область", "Poltava": "Полтавська область", "Cherkasy": "Черкаська область",
    "Vinnytsia": "Вінницька область", "Zhytomyr": "Житомирська область", "Rivne": "Рівненська область",
    "Volyn": "Волинська область", "Ternopil": "Тернопільська область", "Khmelnytskyi": "Хмельницька область",
    "Ivano-Frankivsk": "Івано-Франківська область", "Zakarpattia": "Закарпатська область",
    "Chernivtsi": "Чернівецька область", "Kirovohrad": "Кіровоградська область", "Donetsk": "Донецька область",
    "Luhansk": "Луганська область", "Crimea": "Автономна Республіка Крим",
}


def km(a_lat, a_lon, b_lat, b_lon):
    p = math.pi / 180
    h = (math.sin((b_lat - a_lat) * p / 2) ** 2 +
         math.cos(a_lat * p) * math.cos(b_lat * p) * math.sin((b_lon - a_lon) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def corroborate(events, air_alerts, fires, cfg, now):
    """Add ev["confirm"]: official / multi-source / air-raid alert / FIRMS hotspot."""
    active = {a.get("oblast") for a in (air_alerts or [])} | {a.get("title") for a in (air_alerts or [])}
    rkm = cfg.get("firms_match_km", 10)
    rh = cfg.get("firms_match_hours", 12)
    for ev in events:
        c = ev.setdefault("confirm", {})
        t0 = parse_t(ev["first_t"])
        if now - t0 > timedelta(hours=48):
            continue
        chans = {r["ch"] for r in ev["reports"]}
        if any(r.get("role") in OFFICIAL_ROLES for r in ev["reports"]):
            c["official"] = sorted({r["ch"] for r in ev["reports"] if r.get("role") in OFFICIAL_ROLES})
        if len(chans) >= 2:
            c["sources"] = len(chans)
        # air-raid alert: only checkable live, so record it while the event is fresh
        if air_alerts is not None and now - parse_t(ev["last_t"]) <= timedelta(minutes=30):
            ob = UA_OBLAST.get(ev["region"])
            if ob and ob in active:
                c["air_alert"] = True
        if fires and ev.get("city"):  # region centroids are too coarse for a 10 km match
            n = 0
            for lat, lon, ts, *_ in fires:
                dt = (parse_t(ts) - t0).total_seconds() / 3600
                if -1 <= dt <= rh and km(ev["lat"], ev["lon"], lat, lon) <= rkm:
                    n += 1
            if n:
                c["firms"] = n


def confirm_label(c):
    out = []
    if c.get("official"):
        out.append("✓ official (" + ", ".join(c["official"][:2]) + ")")
    if c.get("air_alert"):
        out.append("✓ air-raid alert active")
    if c.get("firms"):
        out.append(f"✓ FIRMS hotspot x{c['firms']}")
    if c.get("sources"):
        out.append(f"{c['sources']} channels")
    return " · ".join(out)


# ---------------------------------------------------------------- alert text
def esc(s):
    return html.escape(s or "", quote=False)


def lead_line(ev, rep):
    t = parse_t(rep["t"])
    loc = ev["city"] or ev["region"]
    if ev.get("district"):
        loc += f" ({ev['district']})"
    snippet = esc(rep["text"].replace("\n", " ")[:90])
    mark = "✓" if ev.get("confirm", {}).get("official") else "•"
    if rep.get("media") == "video":
        mark += "🎥"
    platform = "Web" if rep.get("role") == "web" else "Telegram"
    return f"{mark} <a href=\"{rep['url']}\">{rep['ch']}/{rep['id']}</a> | {platform} | {t:%Y-%m-%d %H:%MZ} | {esc(loc)} | {snippet}"


def render_alert(a, cfg, dash_url):
    tzs = cfg.get("display_timezones", ["Europe/Kyiv"])
    evs = sorted(a["events"], key=lambda e: e["first_t"])
    targets = sorted({x for e in evs for x in e["targets"]})
    weapons = sorted({x for e in evs for x in e["weapons"]})
    first = parse_t(evs[0]["first_t"])
    last = parse_t(evs[-1]["first_t"])
    span = int((last - first).total_seconds() // 60)
    if a["type"] == "wave":
        head = f"🌊 <b>STRIKE WAVE</b>: impacts reported in {len(a['regions'])} regions in the last hour\n{esc(', '.join(a['regions']))}"
    elif a["type"] == "update":
        head = f"🔁 <b>Series continues</b>: {esc(a['region'])} ({a['country']}), {a['count']} impact events since {fmt_times(parse_t(a['since']), tzs)}"
    else:
        head = f"🚨 <b>STRIKE</b>: {esc(a['region'])} ({a['country']})\n{a['count']} impact event(s) in {span} min, first at {fmt_times(first, tzs)}"
    lines = [head]
    if a.get("why"):
        lines.append("Why you're getting this: " + esc("; ".join(a["why"])))
    if targets:
        lines.append("Reported targets: " + esc(", ".join(targets)))
    if weapons:
        lines.append("Weapons mentioned: " + esc(", ".join(weapons)))
    n_off = sum(1 for e in evs if e.get("confirm", {}).get("official"))
    n_air = sum(1 for e in evs if e.get("confirm", {}).get("air_alert"))
    n_fire = sum(1 for e in evs if e.get("confirm", {}).get("firms"))
    conf = [f"official {n_off}/{len(evs)}"] + ([f"air-raid alert {n_air}/{len(evs)}"] if n_air else []) + \
        ([f"FIRMS {n_fire}/{len(evs)}"] if n_fire else [])
    lines.append("Confirmation: " + ", ".join(conf))
    n_vid = sum(1 for e in evs for r in e["reports"] if r.get("media") == "video")
    if n_vid:
        lines.append(f"🎥 {n_vid} post(s) with video")
    lines.append("\n<b>Leads</b> (✓ official, 🎥 video | link | platform | post time | location | text):")
    # one line per post: a post naming several places becomes several events, so merge them back here
    picked, places_of = [], {}
    for ev in evs[-8:]:
        # show video posts first within each event
        for rep in sorted(ev["reports"], key=lambda r: r.get("media") != "video")[:2]:
            loc = ev.get("city") or ev.get("region")
            if rep["url"] not in places_of:
                places_of[rep["url"]] = []
                picked.append((ev, rep))
            if loc not in places_of[rep["url"]]:
                places_of[rep["url"]].append(loc)
    for ev, rep in picked:
        locs = places_of[rep["url"]]
        lines.append(lead_line(dict(ev, city=" / ".join(locs)) if len(locs) > 1 else ev, rep))
    if dash_url:
        lines.append(f"\n<a href=\"{dash_url}\">Dashboard</a>")
    lines.append("Leads are being auto-archived to the Wayback Machine (links on the dashboard).")
    return "\n".join(lines)[:4000]


def tg_send(token, chat_id, text):
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def tg_find_chats(token):
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20) as r:
        upd = json.loads(r.read())
    chats = {}
    for u in upd.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        c = msg.get("chat")
        if c:
            chats[c["id"]] = c.get("username") or c.get("title") or c.get("first_name")
    return chats


# ---------------------------------------------------------------- optional feeds
def fetch_air_alerts(token):
    url = "https://api.alerts.in.ua/v1/alerts/active.json"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    out = []
    for a in data.get("alerts", []):
        out.append({"title": a.get("location_title"), "type": a.get("alert_type"),
                    "location_type": a.get("location_type"), "oblast": a.get("location_oblast"),
                    "started_at": a.get("started_at")})
    return out


def fetch_firms(key, bbox, days=2):
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/VIIRS_NOAA20_NRT/{bbox}/{days}"
    rows = http_get(url, timeout=60).strip().splitlines()
    if not rows or "latitude" not in rows[0]:
        raise RuntimeError("FIRMS: unexpected response: " + (rows[0][:120] if rows else "empty"))
    hdr = rows[0].split(",")
    ix = {k: hdr.index(k) for k in ("latitude", "longitude", "acq_date", "acq_time", "frp", "confidence") if k in hdr}
    pts = []
    for line in rows[1:]:
        c = line.split(",")
        try:
            pts.append([round(float(c[ix["latitude"]]), 4), round(float(c[ix["longitude"]]), 4),
                        f"{c[ix['acq_date']]}T{c[ix['acq_time']].zfill(4)[:2]}:{c[ix['acq_time']].zfill(4)[2:]}Z",
                        float(c[ix["frp"]]) if c[ix["frp"]] else 0.0, c[ix["confidence"]] if "confidence" in ix else ""])
        except (ValueError, IndexError, KeyError):
            continue
    return pts



# ---------------------------------------------------------------- archiving
def wayback_save(url):
    """Ask the Wayback Machine to capture url. Returns the archive URL or None."""
    req = urllib.request.Request("https://web.archive.org/save/" + url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            final = r.geturl()
            loc = r.headers.get("Content-Location")
    except (TimeoutError, OSError) as e:
        if isinstance(e, urllib.error.HTTPError):
            raise
        # Save Page Now keeps working after we hang up; link to the newest capture.
        return "https://web.archive.org/web/2/" + url
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Content-Location") if e.headers else None
        final = None
        if not loc:
            raise
    if loc:
        return "https://web.archive.org" + loc
    if final and "/web/" in final:
        return final
    return None


def archive_queue(state, alerts, limit, errors):
    q = state.setdefault("archive_queue", [])
    done = state.setdefault("archived", {})
    for a in alerts:
        for ev in a["events"]:
            for r in ev["reports"]:
                if r["url"] not in done and r["url"] not in q:
                    q.append(r["url"])
    n = 0
    while q and n < limit:
        url = q.pop(0)
        try:
            arch = wayback_save(url)
            if arch:
                done[url] = arch
        except Exception as e:
            errors.append(f"wayback {url}: {e}")
            break  # likely rate limited; try the rest next run
        n += 1
        time.sleep(3)
    # keep the map small
    if len(done) > 3000:
        for k in list(done)[:-3000]:
            done.pop(k)


# ---------------------------------------------------------------- air force tally (search)
def fetch_tallies(tallies):
    """The morning summary can scroll off the first page; search for it directly."""
    page = http_get("https://t.me/s/kpszsu?q=" + urllib.parse.quote("ЗБИТО/ПОДАВЛЕНО"))
    for p in parse_preview(page):
        tl = parse_tally(p["text"]) if p["t"] else None
        if tl:
            day = parse_t(p["t"]).astimezone(ZoneInfo("Europe/Kyiv")).date().isoformat()
            tl.update({"url": f"https://t.me/kpszsu/{p['id']}", "t": p["t"]})
            tallies[day] = tl


# ---------------------------------------------------------------- morning digest
def _slots(cfg):
    d = cfg.get("digest") or {}
    times = d.get("times") or ([d["time"]] if d.get("time") else [])
    return [tuple(int(x) for x in t.split(":")) for t in times]


def last_slot(cfg, now):
    """Most recent scheduled rollup time (aware datetime) at or before now, or None."""
    d = cfg.get("digest")
    slots = _slots(cfg)
    if not d or not slots:
        return None
    tz = ZoneInfo(d["tz"])
    local = now.astimezone(tz)
    cands = []
    for back in (0, 1):
        day = (local - timedelta(days=back)).date()
        for hh, mm in slots:
            t = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            if t <= local:
                cands.append(t)
    return max(cands) if cands else None


def digest_due(state, cfg, now):
    slot = last_slot(cfg, now)
    if not slot:
        return False
    key = slot.isoformat()
    return state.get("digest_slot") != key and now - slot <= timedelta(hours=3)


def mark_digest(state, cfg, now):
    state["digest_slot"] = last_slot(cfg, now).isoformat()
    state["digest_last_sent"] = iso(now)


def render_digest(events, tallies, history, now, cfg, dash, since=None, gc=None):
    tzname = cfg["digest"]["tz"]
    local = now.astimezone(ZoneInfo(tzname))
    since = since or now - timedelta(hours=8)
    span_h = max(1.0, (now - since).total_seconds() / 3600)
    period = [e for e in events if since < parse_t(e["first_t"]) <= now
              and any(r.get("role") != "web" and classify(r["text"], r.get("role")) == "impact" for r in e["reports"])]
    prev7 = [e for e in events if since - timedelta(days=7) < parse_t(e["first_t"]) <= since]
    scale = span_h / (7 * 24)  # 7-day average for a period this long
    by_reg, by_reg7 = {}, {}
    for e in period:
        by_reg[(e["region"], e["country"])] = by_reg.get((e["region"], e["country"]), 0) + 1
    for e in prev7:
        by_reg7[(e["region"], e["country"])] = by_reg7.get((e["region"], e["country"]), 0) + 1
    lines = [f"🗞 <b>Rollup</b>, {local:%a %d %b %I:%M %p} ET · since {since.astimezone(ZoneInfo(tzname)):%I:%M %p} ({span_h:.0f} h)"]
    if tallies and local.hour < 12:
        k = sorted(tallies)[-1]
        t = tallies[k]
        launched = (t.get("drones_launched") or 0) + (t.get("missiles_launched") or 0)
        miss = " (missiles mentioned, count not given)" if t.get("missiles_mentioned") and not t.get("missiles_launched") else ""
        lines.append(f"Air Force, night of {k}: {launched} launched{miss}, {t.get('downed_total', '?')} shot down/suppressed, "
                     f"hits at {t.get('hit_locations', '?')} locations. <a href=\"{t['url']}\">source</a>")
        prev = [tallies[d] for d in sorted(tallies)[-8:-1]]
        if prev:
            pa = sum((x.get("drones_launched") or 0) + (x.get("missiles_launched") or 0) for x in prev) / len(prev)
            lines.append(f"7-night average launched: {pa:.0f} ({'above' if launched > pa else 'below'} average)")
    # compare with the last 7 days only once the tuned bot has a full week of history
    base_ok = since - timedelta(days=7) >= parse_t(cfg["digest"].get("baseline_from", "2000-01-01T00:00:00Z"))
    exp = len(prev7) * scale
    lines.append(f"\nImpact events: <b>{len(period)}</b>" + (f" (usual for {span_h:.0f} h: {exp:.0f})" if base_ok else ""))
    for (r, c), n in sorted(by_reg.items(), key=lambda x: -x[1])[:8]:
        if base_ok:
            a = by_reg7.get((r, c), 0) * scale
            arrow = "▲" if n > a * 1.5 else ("▼" if n < a * 0.5 else "•")
            lines.append(f"{arrow} {esc(r)} ({c}): {n} (usual {a:.1f})")
        else:
            lines.append(f"• {esc(r)} ({c}): {n}")
    serious = [e for e in period if event_major(e)]
    if serious:
        lines.append("\n<b>Casualties / missile strikes</b>:")
        shown = set()
        for e in reversed(serious):
            r = (trigger_reports(e) or e["reports"])[0]
            if r["url"] in shown:
                continue
            shown.add(r["url"])
            lines.append(lead_line(e, r))
            if len(shown) >= 6:
                break
    vids = [(e, r) for e in period for r in e["reports"] if r.get("media") == "video" and r.get("role") != "web"]
    if vids:
        lines.append(f"\n<b>Leads with video</b> ({len(vids)} total, newest {min(5, len(vids))}):")
        seen = set()
        for e, r in sorted(vids, key=lambda x: x[1]["t"], reverse=True):
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            lines.append(lead_line(e, r))
            if len(seen) >= 5:
                break
    if gc:
        sd = since.strftime("%Y-%m-%d")
        n_gc = sum(1 for p in gc.get("points", []) if p[1] >= sd)
        lines.append(f"\n📍 GeoConfirmed: {n_gc} points dated since {sd} (check before working a lead)")
    sent = [h for h in history if parse_t(h["t"]) > since]
    lines.append(f"🔔 {len(sent)} instant alerts in this period")
    if dash:
        lines.append(f"<a href=\"{dash}\">Dashboard</a>")
    return "\n".join(lines)[:4000]


# ---------------------------------------------------------------- news-site RSS feeds
from email.utils import parsedate_to_datetime

ITEM_RX = re.compile(r"<item[ >].*?</item>", re.S)


def _tag(item, tag):
    m = re.search(rf"<{tag}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>", item, re.S)
    return html.unescape(TAG_RX.sub(" ", m.group(1))).strip() if m else ""


def parse_feed(xml, feed):
    out = []
    for it in ITEM_RX.findall(xml):
        link = _tag(it, "link")
        m = re.search(r"/(\d{5,})-", link)
        if not link or not m:
            continue
        try:
            t = parsedate_to_datetime(_tag(it, "pubDate")).astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        slug = urllib.parse.urlparse(link).path.strip("/").split("/")[0]
        text = (_tag(it, "title") + ". " + _tag(it, "description")).strip()
        out.append({"ch": feed["name"], "id": int(m.group(1)), "t": iso(t), "text": re.sub(r"\s+", " ", text),
                    "url": link, "default_place": feed.get("path_places", {}).get(slug)})
    return sorted(out, key=lambda p: p["id"])


def fetch_feed(feed, last_id):
    items = parse_feed(http_get(feed["url"], timeout=30), feed)
    return [p for p in items if not last_id or p["id"] > last_id] if last_id else items[-40:]


# ---------------------------------------------------------------- main
def main():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    now = datetime.now(timezone.utc)
    keep = timedelta(days=cfg.get("keep_days", 30))
    state = load("state.json", {})
    events = load("events.json", {"events": []})["events"]
    if not state.get("followups_regrouped"):
        n0 = len(events)
        events = regroup_followups(events, cfg["series"]["merge_minutes"], cfg["series"].get("merge_minutes_news", 45))
        state["followups_regrouped"] = True
        print(f"regrouped follow-up posts: {n0} -> {len(events)} events")
    if not state.get("weapons_v2"):  # plural КАБи etc. were missed by the old glide-bomb tag
        for e in events:
            e["weapons"] = sorted(set(e.get("weapons") or []) | {w for r in e["reports"] for w in tags(r.get("text") or "", WEAPONS)})
        state["weapons_v2"] = True
    if not state.get("fine_loc_v1"):
        n = 0
        for e in events:
            if e.get("loc"):
                continue
            pl = {"key": e["place_key"], "city": e["city"], "region": e["region"]}
            for r in e["reports"]:
                loc = fine_location(r["text"], pl)
                if loc:
                    e["loc"] = loc
                    n += 1
                    break
        state["fine_loc_v1"] = True
        print(f"finer locations found for {n} stored events")
    if not state.get("review2_reflagged"):
        n0 = len(events)
        events = reflag_events(events)
        state["review2_reflagged"] = True
        print(f"re-flagged stored events with the 24 Dec rules: {n0} -> {len(events)} events")
    threats = load("threats.json", {"threats": []})["threats"]
    for t in threats:  # tag older warnings too
        if "avn" not in t:
            t["avn"] = aviation_kind(t.get("text", ""))
    tallies = load("tallies.json", {})
    genstaff_days = load("genstaff.json", {})
    leads = load("leads.json", {"leads": []})["leads"]
    last_ids = state.setdefault("last_ids", {})
    errors = []
    prev_run = state.get("last_run")
    gap_min = (now - parse_t(prev_run)).total_seconds() / 60 if prev_run else 0

    for ch in cfg["channels"]:
        h = ch["handle"]
        try:
            posts = fetch_channel(h, last_ids.get(h), cfg.get("pages_per_channel", 5))
        except Exception as e:  # keep going on one bad channel
            errors.append(f"{h}: {e}")
            continue
        for p in posts:
            if ch.get("role") == "genstaff":  # official daily counts, not strike reports
                g = parse_genstaff(p["text"])
                if g:
                    g["url"] = f"https://t.me/{h}/{p['id']}"
                    genstaff_days[g["date"]] = g
                continue
            if ch.get("role") == "airforce":
                tl = parse_tally(p["text"])
                if tl:
                    day = parse_t(p["t"]).astimezone(ZoneInfo("Europe/Kyiv")).date().isoformat()
                    tl.update({"url": f"https://t.me/{h}/{p['id']}", "t": p["t"]})
                    tallies[day] = tl
                    continue
            if ch.get("role") == "frontline":  # footage leads only: never events, alerts or counts
                ld = frontline_lead(p, ch)
                if ld:
                    leads.append(ld)
                continue
            kind = classify(p["text"], ch.get("role"))
            if not kind:
                continue
            rep = report_from_post(p, ch, kind)
            if kind == "impact":
                home = place_by_key(ch["default_place"]) if ch.get("default_place") else None
                if ch.get("role") in TRIGGER_ROLES and \
                        mark_broadcast(events, state.setdefault("sigs", {}), rep, home and home["region"], now):
                    continue  # a national statement reposted across regions, not a strike
                add_to_events(events, rep, cfg["series"]["merge_minutes"],
                              cfg["series"].get("merge_minutes_news", 45))
            else:
                places = rep["places"] or (find_places_en(p["text"]) if ch.get("lang") == "en" else [])
                avn = aviation_kind(p["text"])
                for pl in places[:3]:
                    threats.append({"t": rep["t"], "region": pl["region"], "country": pl["country"],
                                    "city": pl["city"], "lat": pl["lat"], "lon": pl["lon"], "avn": avn,
                                    "weapons": rep["weapons"], "url": rep["url"], "text": rep["text"][:160]})
        if posts:
            last_ids[h] = max(p["id"] for p in posts)

    for ev in events:  # backfill / refresh thumbnails (Telegram CDN links expire)
        for r in ev["reports"]:
            th = SEEN_THUMBS.get((str(r.get("ch", "")).lower(), r.get("id")))
            if th:
                r["thumb"] = th
    today_kyiv = now.astimezone(ZoneInfo("Europe/Kyiv")).date().isoformat()
    if today_kyiv not in tallies:
        try:
            fetch_tallies(tallies)
        except Exception as e:
            errors.append(f"tally search: {e}")

    feed_ids = state.setdefault("last_feed_ids", {})
    for feed in cfg.get("feeds", []):
        try:
            items = fetch_feed(feed, feed_ids.get(feed["name"]))
        except Exception as e:  # sites sometimes block cloud IPs; try again next run
            errors.append(f"{feed['name']}: {e}")
            continue
        for p in items:
            ch_cfg = {"role": feed.get("role", "web"), "default_place": p["default_place"]}
            kind = classify(p["text"], "web")
            if kind != "impact":
                continue
            rep_ = report_from_post(p, ch_cfg, kind)
            if rep_["places"]:
                add_to_events(events, rep_, cfg["series"]["merge_minutes"], cfg["series"].get("merge_minutes_news", 45))
        if items:
            feed_ids[feed["name"]] = max(p["id"] for p in items)

    events = [e for e in events if now - parse_t(e["last_t"]) <= keep]
    events.sort(key=lambda e: e["first_t"])
    threats = [t for t in threats if now - parse_t(t["t"]) <= (keep if t.get("avn") else timedelta(days=7))]

    air = None
    # optional feeds
    if os.environ.get("ALERTS_IN_UA_TOKEN"):
        try:
            air = fetch_air_alerts(os.environ["ALERTS_IN_UA_TOKEN"])
            save("air_alerts.json", {"updated": iso(now), "alerts": air})
        except Exception as e:
            errors.append(f"alerts.in.ua: {e}")
    fk = os.environ.get("FIRMS_MAP_KEY")
    last_f = state.get("firms_last")
    if fk and (not last_f or now - parse_t(last_f) >= timedelta(minutes=cfg.get("firms_every_minutes", 60))):
        try:
            save("fires.json", {"updated": iso(now), "points": fetch_firms(fk, cfg["firms_bbox"])})
            state["firms_last"] = iso(now)
        except Exception as e:
            errors.append(f"FIRMS: {e}")

    fires = load("fires.json", {"points": []}).get("points", [])
    corroborate(events, air, fires, cfg, now)

    alerts = detect(events, state, cfg, now)
    history = load("alerts.json", {"alerts": []})["alerts"]
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    dash = os.environ.get("DASHBOARD_URL", "")
    dry = os.environ.get("DRY_RUN") == "1"
    if token and not chat and not dry:
        try:
            # The repo is public, so print only chat ids (no names/usernames) to the log.
            print("TELEGRAM_CHAT_ID not set. Chat ids that messaged the bot:", sorted(tg_find_chats(token)))
        except Exception as e:
            errors.append(f"getUpdates: {e}")
    if os.environ.get("TEST_ALERT") == "true" and token and chat:
        try:
            n = len([e for e in events if now - parse_t(e["first_t"]) <= timedelta(hours=24)])
            tg_send(token, chat, f"✅ Strike monitor test: alerts reach you.\n{n} impact events logged in the last 24 h."
                                 + (f"\n<a href=\"{dash}\">Dashboard</a>" if dash else ""))
        except Exception as e:
            errors.append(f"test send: {e}")
    notices = []
    if gap_min >= cfg.get("downtime_notice_minutes", 30):
        tzs = cfg.get("display_timezones", ["Europe/Kyiv"])
        notices.append(f"⚠️ Monitor was not running for {gap_min:.0f} min (from {fmt_times(parse_t(prev_run), tzs)}). "
                       "Posts from that gap were read on this run; alerts older than 90 min were not sent, so check the dashboard.")
    if digest_due(state, cfg, now):
        prev = state.get("digest_last_sent")
        since = parse_t(prev) if prev else now - timedelta(hours=8)
        since = max(since, now - timedelta(hours=14))
        notices.append(render_digest(events, tallies, history, now, cfg, dash, since, load("geolocated.json", {})))
        mark_digest(state, cfg, now)
    for text in notices:
        if dry or not (token and chat):
            print("---- NOTICE (not sent) ----\n" + text)
            continue
        try:
            tg_send(token, chat, text)
        except Exception as e:
            errors.append(f"send notice: {e}")
    for a in alerts:
        text = render_alert(a, cfg, dash)
        history.append({"t": iso(now), "type": a["type"], "region": a.get("region"),
                        "regions": a.get("regions"), "count": a["count"], "why": a.get("why", []),
                        "posts": [{"url": r["url"], "ch": r["ch"], "t": r["t"], "place": e.get("city") or e.get("region"),
                                   "text": r["text"][:120]}
                                  for e in a["events"][-6:] for r in alertable_reports(e)[:2]]})
        if dry or not (token and chat):
            print("---- ALERT (not sent) ----\n" + text)
            continue
        try:
            tg_send(token, chat, text)
        except Exception as e:
            errors.append(f"send: {e}")

    if not dry:
        archive_queue(state, alerts, cfg.get("archive_per_run", 6), errors)
    for ev in events:
        for r in ev["reports"]:
            if r["url"] in state.get("archived", {}):
                r["archive"] = state["archived"][r["url"]]
    fl = state.get("frontline_last")
    if not fl or now - parse_t(fl) >= timedelta(hours=cfg.get("frontline_every_hours", 6)):
        try:
            save("frontline.json", fetch_frontline(http_get_bytes, iso(now)))
            state["frontline_last"] = iso(now)
        except Exception as e:
            errors.append(f"frontline: {e}")
    gl = state.get("geoconfirmed_last")
    if not gl or now - parse_t(gl) >= timedelta(hours=cfg.get("geoconfirmed_every_hours", 2)):
        try:
            save("geolocated.json", fetch_geoconfirmed(http_get_bytes, now, cfg.get("geoconfirmed_days", 30)))
            state["geoconfirmed_last"] = iso(now)
        except Exception as e:
            errors.append(f"geoconfirmed: {e}")
    state["last_run"] = iso(now)
    state["errors"] = errors[-20:]
    save("state.json", state)
    save("events.json", {"updated": iso(now), "events": events})
    seen, kept = set(), []
    for ld in sorted(leads, key=lambda x: x["t"], reverse=True):
        if ld["url"] not in seen and (now - parse_t(ld["t"])).days < 7:
            seen.add(ld["url"]); kept.append(ld)
    save("leads.json", {"updated": iso(now), "leads": kept[:400]})
    save("threats.json", {"updated": iso(now), "threats": threats})
    save("tallies.json", dict(sorted(tallies.items())[-120:]))
    save("genstaff.json", dict(sorted(genstaff_days.items())[-120:]))
    save("alerts.json", {"alerts": history[-500:]})
    for e in errors:
        print("WARN", e, file=sys.stderr)
    print(f"ok: {len(events)} events, {len(threats)} threats, {len(alerts)} alerts, {len(errors)} errors")


if __name__ == "__main__":
    main()

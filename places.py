"""Gazetteer: place-name patterns (Ukrainian + Russian spellings) -> place.

Each entry: key, English name, country, region (oblast), lat, lon, regex.
Regexes run on lower-cased text. Coordinates are city centres (approximate),
good enough for a dashboard dot, not for geolocation.
Add places freely; more specific (city) entries are tried before regions.
"""
import re

# fmt: off
CITIES = [
    # ---- Ukraine ----
    ("kyiv",          "Kyiv",          "UA", "Kyiv city",        50.450, 30.523, r"\bки[їє]в|\bкиев|\bстолиц"),
    ("kharkiv",       "Kharkiv",       "UA", "Kharkiv",          49.993, 36.230, r"\bхарк[іо]в|\bхарьков"),
    ("odesa",         "Odesa",         "UA", "Odesa",            46.482, 30.723, r"\bодес"),
    ("dnipro",        "Dnipro",        "UA", "Dnipropetrovsk",   48.465, 35.046, r"\bдн[іе]пр(?:о|а|і|е|у|ом)?\b"),
    ("zaporizhzhia",  "Zaporizhzhia",  "UA", "Zaporizhzhia",     47.838, 35.139, r"\bзапор[іо]жж|\bзапорож(?:ь|ье|ья|ьи|ьем)\b"),
    ("lviv",          "Lviv",          "UA", "Lviv",             49.839, 24.029, r"\bльв[іо]в"),
    ("kryvyi_rih",    "Kryvyi Rih",    "UA", "Dnipropetrovsk",   47.910, 33.391, r"\bкрив(?:ий|ого|ому|ім) р[іо]г|\bкривбас"),
    ("mykolaiv",      "Mykolaiv",      "UA", "Mykolaiv",         46.975, 31.995, r"\bмикола[їє]в|\bнико?лаев"),
    ("kherson",       "Kherson",       "UA", "Kherson",          46.636, 32.617, r"\bхерсон(?!щин|ськ|ск)"),
    ("sumy",          "Sumy",          "UA", "Sumy",             50.907, 34.798, r"\bсум(?:и|ах|ам|ами)\b|\bсумы\b"),
    ("chernihiv",     "Chernihiv",     "UA", "Chernihiv",        51.498, 31.289, r"\bчерн[іи]г[іо]в(?!щин)"),
    ("poltava",       "Poltava",       "UA", "Poltava",          49.588, 34.551, r"\bполтав(?:а|і|у|ою|е)\b"),
    ("kremenchuk",    "Kremenchuk",    "UA", "Poltava",          49.068, 33.420, r"\bкременчу"),
    ("cherkasy",      "Cherkasy",      "UA", "Cherkasy",         49.444, 32.060, r"\bчеркас(?!ьк|ск|щин)"),
    ("vinnytsia",     "Vinnytsia",     "UA", "Vinnytsia",        49.233, 28.468, r"\bв[іи]нниц"),
    ("zhytomyr",      "Zhytomyr",      "UA", "Zhytomyr",         50.254, 28.658, r"\bж[иі]томир(?!щин)"),
    ("korosten",      "Korosten",      "UA", "Zhytomyr",         50.951, 28.639, r"\bкоростен"),
    ("rivne",         "Rivne",         "UA", "Rivne",            50.619, 26.251, r"\bр[іо]вн(?:е|ом|ого|ому)\b|\bровно\b"),
    ("lutsk",         "Lutsk",         "UA", "Volyn",            50.747, 25.325, r"\bлуцьк|\bлуцк"),
    ("ternopil",      "Ternopil",      "UA", "Ternopil",         49.553, 25.594, r"\bтерноп[іо]л"),
    ("khmelnytskyi",  "Khmelnytskyi",  "UA", "Khmelnytskyi",     49.422, 26.987, r"\bхмельницьк(?:ий|ому|ого)\b|\bхмельницк"),
    ("starokostiantyniv","Starokostiantyniv","UA","Khmelnytskyi",49.756, 27.209, r"\bстарокостянтин|\bстароконстантин"),
    ("ivano_frankivsk","Ivano-Frankivsk","UA","Ivano-Frankivsk", 48.922, 24.711, r"\bфранк[іо]вськ|\bфранковск"),
    ("uzhhorod",      "Uzhhorod",      "UA", "Zakarpattia",      48.621, 22.288, r"\bужгород"),
    ("chernivtsi",    "Chernivtsi",    "UA", "Chernivtsi",       48.292, 25.935, r"\bчерн[іо]вц"),
    ("kropyvnytskyi", "Kropyvnytskyi", "UA", "Kirovohrad",       48.508, 32.262, r"\bкропивницьк"),
    ("bila_tserkva",  "Bila Tserkva",  "UA", "Kyiv",             49.796, 30.131, r"\bб[іе]л(?:а|ій|ої|ая) церкв"),
    ("brovary",       "Brovary",       "UA", "Kyiv",             50.511, 30.790, r"\bбровар"),
    ("fastiv",        "Fastiv",        "UA", "Kyiv",             50.076, 29.918, r"\bфаст[іо]в"),
    ("pavlohrad",     "Pavlohrad",     "UA", "Dnipropetrovsk",   48.534, 35.871, r"\bпавлоград"),
    ("nikopol",       "Nikopol",       "UA", "Dnipropetrovsk",   47.567, 34.395, r"\bн[іи]копол"),
    ("kramatorsk",    "Kramatorsk",    "UA", "Donetsk",          48.738, 37.584, r"\bкраматорськ|\bкраматорск"),
    ("sloviansk",     "Sloviansk",     "UA", "Donetsk",          48.852, 37.605, r"\bслов['’ʼ]?янськ|\bславянск"),
    ("lozova",        "Lozova",        "UA", "Kharkiv",          48.889, 36.317, r"\bлозов(?:а|ій|ої|у|ськ)"),
    ("izmail",        "Izmail",        "UA", "Odesa",            45.351, 28.837, r"\b[іи]зма[їи]л"),
    ("chornomorsk",   "Chornomorsk",   "UA", "Odesa",            46.301, 30.655, r"\bчорноморськ|\bчерноморск"),
    ("shostka",       "Shostka",       "UA", "Sumy",             51.866, 33.480, r"\bшостк"),
    ("konotop",       "Konotop",       "UA", "Sumy",             51.240, 33.202, r"\bконотоп"),
    ("nizhyn",        "Nizhyn",        "UA", "Chernihiv",        51.048, 31.886, r"\bн[іе]жин"),
    ("burshtyn",      "Burshtyn",      "UA", "Ivano-Frankivsk",  49.260, 24.630, r"\bбурштин"),
    ("dobropillia",   "Dobropillia",   "UA", "Donetsk",          48.468, 37.085, r"\bдоброп[іо]л"),
    ("orikhiv",       "Orikhiv",       "UA", "Zaporizhzhia",     47.567, 35.784, r"\bор[іе]х[іо]в"),
    # ---- Crimea / occupied ----
    ("sevastopol",    "Sevastopol",    "UA-occ", "Crimea",       44.616, 33.525, r"\bсевастопол"),
    ("simferopol",    "Simferopol",    "UA-occ", "Crimea",       44.952, 34.102, r"\bс[іи]мферопол"),
    ("feodosia",      "Feodosia",      "UA-occ", "Crimea",       45.031, 35.383, r"\bфеодос"),
    ("dzhankoi",      "Dzhankoi",      "UA-occ", "Crimea",       45.709, 34.393, r"\bджанко"),
    ("donetsk",       "Donetsk (occ.)","UA-occ", "Donetsk",      48.016, 37.803, r"\bдонецьк(?!а|ій|у|ої)\b|\bдонецк(?!ая|ой|ую)\b"),
    ("luhansk",       "Luhansk (occ.)","UA-occ", "Luhansk",      48.574, 39.308, r"\bлуганськ(?!а|ій|у|ої)\b|\bлуганск(?!ая|ой|ую)\b"),
    ("melitopol",     "Melitopol",     "UA-occ", "Zaporizhzhia", 46.849, 35.365, r"\bмелітопол|\bмелитопол"),
    ("prymorsk_zp",   "Prymorsk",      "UA-occ", "Zaporizhzhia", 46.734, 36.349, r"\bприморськ(?:а|у|ом)?\b|\bприморск(?:а|у|е|ом)?\b"),
    ("berdiansk",     "Berdiansk",     "UA-occ", "Zaporizhzhia", 46.758, 36.785, r"\bбердянськ|\bбердянск"),
    ("mariupol",      "Mariupol",      "UA-occ", "Donetsk",      47.097, 37.543, r"\bмар[іи]упол"),
    # ---- Russia ----
    ("moscow",        "Moscow",        "RU", "Moscow",           55.756, 37.617, r"\bмоскв|\bподмосков"),
    ("belgorod",      "Belgorod",      "RU", "Belgorod",         50.596, 36.587, r"\bб[єе]лгород(?!щин|ськ|ск)"),
    ("bryansk",       "Bryansk",       "RU", "Bryansk",          53.243, 34.364, r"\bбрянськ(?!а|ій|у|ої)\b|\bбрянск(?!ая|ой|ую)\b"),
    ("kursk",         "Kursk",         "RU", "Kursk",            51.730, 36.193, r"\bкурськ(?!а|ій|у|ої)\b|\bкурск(?!ая|ой|ую)\b"),
    ("voronezh",      "Voronezh",      "RU", "Voronezh",         51.672, 39.184, r"\bворонеж(?!ськ|ск)"),
    ("rostov",        "Rostov-on-Don", "RU", "Rostov",           47.222, 39.720, r"\bростов(?:і|е)? ?-?на-?дону|\bростов(?:і|е)\b"),
    ("taganrog",      "Taganrog",      "RU", "Rostov",           47.209, 38.936, r"\bтаганро"),
    ("novoshakhtinsk","Novoshakhtinsk","RU", "Rostov",           47.757, 39.935, r"\bновошахтинськ|\bновошахтинск"),
    ("millerovo",     "Millerovo",     "RU", "Rostov",           48.922, 40.398, r"\bміллеров|\bмиллеров"),
    ("novorossiysk",  "Novorossiysk",  "RU", "Krasnodar",        44.723, 37.769, r"\bноворосі?ійськ|\bновороссийск"),
    ("tuapse",        "Tuapse",        "RU", "Krasnodar",        44.098, 39.074, r"\bтуапсе"),
    ("krasnodar",     "Krasnodar",     "RU", "Krasnodar",        45.035, 38.975, r"\bкраснодар(?!ськ|ск)"),
    ("sochi",         "Sochi",         "RU", "Krasnodar",        43.585, 39.723, r"\bсоч[іи]\b"),
    ("saratov",       "Saratov",       "RU", "Saratov",          51.533, 46.034, r"\bсаратов(?!ськ|ск)"),
    ("engels",        "Engels",        "RU", "Saratov",          51.485, 46.126, r"\bенгельс|\bэнгельс"),
    ("volgograd",     "Volgograd",     "RU", "Volgograd",        48.708, 44.513, r"\bволгоград(?!ськ|ск)"),
    ("astrakhan",     "Astrakhan",     "RU", "Astrakhan",        46.348, 48.033, r"\bастрахан(?!ськ|ск)"),
    ("tambov",        "Tambov",        "RU", "Tambov",           52.721, 41.452, r"\bтамбов(?!ськ|ск)"),
    ("lipetsk",       "Lipetsk",       "RU", "Lipetsk",          52.603, 39.571, r"\bл[іи]пецьк(?!а|ій|ої)\b|\bлипецк(?!ая|ой)\b"),
    ("oryol",         "Oryol",         "RU", "Oryol",            52.968, 36.069, r"\bорел\b|\bорла\b|\bорлі\b|\bорле\b|\bорёл"),
    ("kaluga",        "Kaluga",        "RU", "Kaluga",           54.513, 36.261, r"\bкалуг"),
    ("tula",          "Tula",          "RU", "Tula",             54.193, 37.617, r"\bтул(?:а|і|е|у|ою|ой)\b"),
    ("ryazan",        "Ryazan",        "RU", "Ryazan",           54.629, 39.736, r"\bрязан(?!ськ|ск)"),
    ("smolensk",      "Smolensk",      "RU", "Smolensk",         54.782, 32.045, r"\bсмоленськ(?!а|ій|ої)\b|\bсмоленск(?!ая|ой)\b"),
    ("yaroslavl",     "Yaroslavl",     "RU", "Yaroslavl",        57.626, 39.894, r"\bярослав(?:ль|лі|ле|ля)\b"),
    ("nizhny",        "Nizhny Novgorod","RU","Nizhny Novgorod",  56.296, 43.936, r"\bнижн(?:ій|ий|ем|ьому|ього|его) новгород"),
    ("kstovo",        "Kstovo",        "RU", "Nizhny Novgorod",  56.150, 44.197, r"\bкстов"),
    ("samara",        "Samara",        "RU", "Samara",           53.195, 50.100, r"\bсамар(?:а|і|е|у|ою|ой)\b"),
    ("syzran",        "Syzran",        "RU", "Samara",           53.155, 48.474, r"\bсизран|\bсызран"),
    ("kazan",         "Kazan",         "RU", "Tatarstan",        55.796, 49.106, r"\bказан(?:ь|і|и)\b"),
    ("cheboksary",    "Cheboksary",    "RU", "Chuvashia",        56.146, 47.251, r"\bчебоксар"),
    ("ufa",           "Ufa",           "RU", "Bashkortostan",    54.735, 55.958, r"\bуф(?:а|і|е|у)\b"),
    ("st_petersburg", "St Petersburg", "RU", "Leningrad",        59.939, 30.316, r"\bпетербург|\bпітер|\bпитер\b"),
    ("ust_luga",      "Ust-Luga",      "RU", "Leningrad",        59.675, 28.300, r"\bусть-луг"),
    # Primorsk (Leningrad oil port) vs Prymorsk (occupied Zaporizhzhia): same name, resolved by context below.
    # Forms only: "Приморське/Приморського" (villages) must not match.
    ("primorsk",      "Primorsk",      "RU", "Leningrad",        60.366, 28.613, r"\bприморськ(?:а|у|ом)?\b|\bприморск(?:а|у|е|ом)?\b"),
    ("pskov",         "Pskov",         "RU", "Pskov",            57.819, 28.332, r"\bпсков"),
]

# Oblast / region patterns (used when no city matched). Centroids approximate.
REGIONS = [
    ("UA", "Kyiv",            50.25, 30.50, r"\bки[їє]вщин|\bки[їє]вськ(?:а|ій|ої) област|\bкиевск(?:ая|ой) област"),
    ("UA", "Kharkiv",         49.60, 36.50, r"\bхарк[іо]вщин|\bхарк[іо]вськ(?:а|ій|ої) област|\bхарьковск"),
    ("UA", "Odesa",           46.80, 30.00, r"\bодещин|\bодеськ(?:а|ій|ої) област|\bодесск(?:ая|ой) област"),
    ("UA", "Dnipropetrovsk",  48.30, 35.00, r"\bдн[іе]пропетровщин|\bдн[іе]пропетровськ|\bднепропетровск|\bдн[іе]про?вщин"),
    ("UA", "Zaporizhzhia",    47.50, 35.50, r"\bзапор[іо]зьк|\bзапорожск"),
    ("UA", "Lviv",            49.70, 24.00, r"\bльв[іо]вщин|\bльв[іо]вськ(?:а|ій|ої) област|\bльвовск"),
    ("UA", "Mykolaiv",        47.20, 32.00, r"\bмиколаївщин|\bмиколаївськ|\bниколаевск"),
    ("UA", "Kherson",         46.80, 33.30, r"\bхерсонщин|\bхерсонськ|\bхерсонск"),
    ("UA", "Sumy",            50.90, 34.00, r"\bсумщин|\bсумськ|\bсумск"),
    ("UA", "Chernihiv",       51.30, 32.00, r"\bчерн[іи]г[іо]вщин|\bчерн[іи]г[іо]вськ|\bчерниговск"),
    ("UA", "Poltava",         49.60, 34.00, r"\bполтавщин|\bполтавськ|\bполтавск"),
    ("UA", "Cherkasy",        49.20, 31.50, r"\bчеркащин|\bчеркаськ|\bчеркасск"),
    ("UA", "Vinnytsia",       49.00, 28.50, r"\bв[іи]нниччин|\bв[іи]нницьк|\bвинницк"),
    ("UA", "Zhytomyr",        50.50, 28.50, r"\bж[иі]томирщин|\bж[иі]томирськ|\bжитомирск"),
    ("UA", "Rivne",           51.00, 26.50, r"\bр[іо]вненщин|\bр[іо]вненськ|\bровенск"),
    ("UA", "Volyn",           51.00, 25.00, r"\bволин|\bволынск"),
    ("UA", "Ternopil",        49.50, 25.50, r"\bтерноп[іо]льщин|\bтерноп[іо]льськ"),
    ("UA", "Khmelnytskyi",    49.50, 27.00, r"\bхмельниччин|\bхмельницьк(?:а|ій|ої) област"),
    ("UA", "Ivano-Frankivsk", 48.70, 24.50, r"\bприкарпатт|\bфранк[іо]вщин|\bівано-франк[іо]вськ(?:а|ій|ої) област"),
    ("UA", "Zakarpattia",     48.40, 23.30, r"\bзакарпатт|\bзакарпатськ"),
    ("UA", "Chernivtsi",      48.30, 25.90, r"\bбуковин|\bчерн[іо]вецьк"),
    ("UA", "Kirovohrad",      48.50, 32.20, r"\bк[іи]р[оі]воградщин|\bк[іи]р[оі]воградськ|\bкропивниччин"),
    ("UA", "Donetsk",         48.20, 37.70, r"\bдонеччин|\bдонецьк(?:а|ій|ої) област|\bдонецк(?:ая|ой) област|\bдонбас"),
    ("UA", "Luhansk",         48.80, 39.00, r"\bлуганщин|\bлуганськ(?:а|ій|ої) област|\bлуганск(?:ая|ой) област"),
    ("UA-occ", "Crimea",      45.30, 34.20, r"\bкрим|\bкрым"),
    ("RU", "Belgorod",        50.70, 37.20, r"\bб[єе]лгородщин|\bб[єе]лгородськ|\bбелгородск"),
    ("RU", "Bryansk",         53.00, 33.50, r"\bбрянщин|\bбрянськ(?:а|ій|ої)\b|\bбрянск(?:ая|ой|ую)\b"),
    ("RU", "Kursk",           51.50, 36.00, r"\bкурщин|\bкурськ(?:а|ій|ої)\b|\bкурск(?:ая|ой|ую)\b"),
    ("RU", "Voronezh",        51.00, 40.00, r"\bворонезьк|\bворонежск"),
    ("RU", "Rostov",          47.80, 40.50, r"\bростовськ|\bростовск"),
    ("RU", "Krasnodar",       45.30, 39.00, r"\bкраснодарськ|\bкраснодарск|\bкубан"),
    ("RU", "Moscow",          55.60, 37.50, r"\bмосковськ(?:а|ій|ої) област|\bмосковск(?:ая|ой) област"),
    ("RU", "Saratov",         51.50, 46.00, r"\bсаратовськ|\bсаратовск"),
    ("RU", "Volgograd",       49.50, 44.00, r"\bволгоградськ|\bволгоградск"),
    ("RU", "Tambov",          52.70, 41.50, r"\bтамбовськ|\bтамбовск"),
    ("RU", "Oryol",           52.80, 36.50, r"\bорловськ|\bорловск"),
    ("RU", "Leningrad",       59.80, 30.50, r"\bленінградськ|\bленинградск"),
    ("RU", "Tatarstan",       55.50, 50.50, r"\bтатарстан"),
    ("RU", "Bashkortostan",   54.50, 56.00, r"\bбашкир|\bбашкортостан"),
]
# fmt: on

_CITY_RX = [(c, re.compile(c[6])) for c in CITIES]
_REGION_RX = [(r, re.compile(r[4])) for r in REGIONS]
BY_KEY = {c[0]: c for c in CITIES}
# Same-name places: the Leningrad port needs Baltic/oil/port context, otherwise it is the Zaporizhzhia town.
_LENINGRAD_CTX = re.compile(r"ленінград|ленинград|балті|балти|порт|нафт|нефт|петербур|усть-луг")
_NEEDS_CTX = {"primorsk": True, "prymorsk_zp": False}


def _place(country, region, lat, lon, city=None, key=None):
    return {"key": key or f"region:{region}", "city": city, "region": region,
            "country": country, "lat": lat, "lon": lon}


_WORD = re.compile(r"[\w'’ʼ-]+")
_ADJ_ENDINGS = ("ська", "ській", "ської", "ську", "ського", "ському", "ський", "ская", "ской", "скую",
                "ского", "ском", "ский")


_ADJ_NEXT = re.compile(r"\s+(?:обл|област|громад|ова\b|ода\b|район|військов|міськ|територ|окол|напрям)")


def _is_region_word(t, start):
    """True if the word at `start` is an oblast form (Київщина, Харківська...), not the city."""
    w = _WORD.match(t, start)
    w = w.group(0) if w else ""
    if "щин" in w:
        return True
    if w.endswith(("ська", "ську")):
        # "Харківська область" (adjective) vs "у Краматорську" / "з Краматорська" (the city itself)
        return bool(_ADJ_NEXT.match(t, start + len(w)))
    return w.endswith(_ADJ_ENDINGS)


# Phrases that name a place without saying it was hit. They are blanked before matching.
_MASK_RX = re.compile(
    # launch points: "з Орла прилетів", "из Курска запустили"
    r"\b(?:з|із|зі|из|с|со)\s+[\w'’ʼ-]+(?=(?:\s+[\w'’ʼ-]+){0,2}\s+(?:прилет|приліт|запущ|запуск|вилет|взлет|злет|летів|летіл|летит))"
    r"|з напрямк\w*:?\s+[\w'’ʼ-]+(?:,\s*[\w'’ʼ-]+)*"
    # front directions: "на Днепропетровском направлении", "на Запорізькому напрямку"
    r"|[\w'’ʼ-]+(?:ському|ськім|ском|ском)\s+(?:напрям\w*|направлени\w*)"
    # villages whose names contain a city or oblast word
    r"|черкаськ\w*\s+лозов\w*|черкасск\w*\s+лозов\w*")
# Samara in Russia vs the Samara river / Samarivskyi district near Dnipro
_DNIPRO_CTX = re.compile(r"дніпр|днепр|самарівськ|самаровск|самарськ\w* (?:район|громад)|новомосковськ")
# an oblast adjective counts only when it is followed by an oblast-type word ("Харківська область", "Сумської ОВА")
_REGION_ADJ_NEXT = re.compile(r"\s+(?:обл|област|громад|ова\b|ода\b|мва\b|район|військов|адміністрац|влад|рад|напрям|кра[йїюяе]|республ|окру|міст|мост|півостр|полуостр|узбереж|побереж)")


def find_places(text):
    """All places named in text, cities first, de-duplicated, in text order."""
    t = _MASK_RX.sub(lambda m: " " * len(m.group(0)), text.lower())
    hits = []
    for c, rx in _CITY_RX:
        if c[0] in _NEEDS_CTX and bool(_LENINGRAD_CTX.search(t)) != _NEEDS_CTX[c[0]]:
            continue
        if c[0] == "samara" and _DNIPRO_CTX.search(t):
            continue
        for m in rx.finditer(t):
            if not _is_region_word(t, m.start()):
                hits.append((m.start(), _place(c[2], c[3], c[4], c[5], city=c[1], key=c[0])))
                break
    city_regions = {h[1]["region"] for h in hits}
    for r, rx in _REGION_RX:
        if r[1] in city_regions:
            continue
        for m in rx.finditer(t):
            w = _WORD.match(t, m.start())
            w = w.group(0) if w else ""
            if "щин" not in w and w.endswith(_ADJ_ENDINGS) and not _REGION_ADJ_NEXT.match(t, m.start() + len(w)):
                continue  # "Черкаська Лозова", "Черкасского" (a village), not the oblast
            hits.append((m.start(), _place(r[0], r[1], r[2], r[3])))
            break
    hits.sort(key=lambda h: h[0])
    seen, out = set(), []
    for _, p in hits:
        if p["key"] not in seen:
            seen.add(p["key"])
            out.append(p)
    return out


_EN_CITY = [(c, re.compile(r"\b" + re.escape(c[1].lower()) + r"\b")) for c in CITIES if not c[0].endswith("_zp")]
_EN_REGION = [(r, re.compile(r"\b" + re.escape(r[1].lower()) + r"\b(?:\s+(?:oblast|region|krai|republic))")) for r in REGIONS]


def find_places_en(text):
    """English place names (for English-language channels). Cities first, then '<Name> Oblast/Region'."""
    t = text.lower()
    hits = [(m.start(), _place(c[2], c[3], c[4], c[5], city=c[1], key=c[0])) for c, rx in _EN_CITY for m in [rx.search(t)] if m]
    regs = {h[1]["region"] for h in hits}
    hits += [(m.start(), _place(r[0], r[1], r[2], r[3])) for r, rx in _EN_REGION if r[1] not in regs for m in [rx.search(t)] if m]
    hits.sort(key=lambda h: h[0])
    seen, out = set(), []
    for _, pl in hits:
        if pl["key"] not in seen:
            seen.add(pl["key"])
            out.append(pl)
    return out


def place_by_key(key):
    c = BY_KEY.get(key)
    return _place(c[2], c[3], c[4], c[5], city=c[1], key=c[0]) if c else None


# Zaporizhzhia city districts (raions). Matched only for events placed in Zaporizhzhia city.
ZP_DISTRICTS = [
    ("Voznesenivskyi", r"вознесенів|вознесенов"),
    ("Dniprovskyi",    r"дніпровськ(?:ий|ому|ого) район|днепровск(?:ий|ом|ого) район|дніпровськ(?:ий|ому) р-н"),
    ("Zavodskyi",      r"заводськ(?:ий|ому|ого)|заводск(?:ой|ом|ого) район"),
    ("Komunarskyi",    r"комунарськ|коммунарск"),
    ("Oleksandrivskyi", r"олександрівськ(?:ий|ому|ого) район|александровск(?:ий|ом|ого) район"),
    ("Khortytskyi",    r"хортицьк(?:ий|ому|ого)|хортицк(?:ий|ом|ого) район"),
    ("Shevchenkivskyi", r"шевченківськ|шевченковск"),
]
_ZP_RX = [(n, re.compile(r)) for n, r in ZP_DISTRICTS]


def zp_district(text):
    t = text.lower()
    for name, rx in _ZP_RX:
        if rx.search(t):
            return name
    return None

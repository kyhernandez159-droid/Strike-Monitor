"""Ukraine General Staff morning report ("Оперативна інформація станом на 08:00 DD.MM.YYYY").

The 08:00 report gives countrywide totals for the previous day: combat clashes, air strikes,
guided aerial bombs (KAB) dropped, kamikaze drones and shelling attacks, plus attacks per front
direction. These are the Ukrainian side's own official counts.
"""
import re

HANDLE = "GeneralStaffZSU"
HEAD_RX = re.compile(r"станом на 08[:.]00\s+(\d{2})\.(\d{2})\.(\d{4})")
NUM_WORDS = {
    "одну": 1, "одна": 1, "один": 1, "одне": 1, "двічі": 2, "дві": 2, "два": 2, "три": 3, "чотири": 4, "п'ять": 5, "п’ять": 5,
    "пʼять": 5, "шість": 6, "сім": 7, "вісім": 8, "дев'ять": 9, "дев’ять": 9, "девʼять": 9, "десять": 10,
    "одинадцять": 11, "дванадцять": 12, "тринадцять": 13, "чотирнадцять": 14, "п’ятнадцять": 15, "п'ятнадцять": 15,
    "шістнадцять": 16, "сімнадцять": 17, "вісімнадцять": 18, "дев’ятнадцять": 19, "дев'ятнадцять": 19, "двадцять": 20, "одного": 1, "двох": 2, "трьох": 3, "чотирьох": 4, "п’яти": 5, "п'яти": 5, "шести": 6, "семи": 7, "восьми": 8,
}
_N = r"(\d[\d\s]*)"
FIELDS = {
    "clashes":   re.compile(_N + r"\s+бойов\w*\s+зіткнен"),
    # "завдав двох ракетних та 65 авіаційних ударів": the missile count sits in front of the air strikes
    "airstrikes": re.compile(r"завда\w*\s+(?:(?:\S+\s+)?ракетн\w*(?:\s+удар\w*)?\s+(?:та|і)\s+)?" + _N + r"\s+авіаційн"),
    "missiles":  re.compile(r"завда\w*\s+(\S+\s+)?ракетн\w*\s+(?:удар|та|і)"),
    "kabs":      re.compile(r"скину\w*\s+" + _N + r"\s+керован"),
    "drones":    re.compile(_N + r"\s+дрон\w*-камікадзе"),
    "shelling":  re.compile(_N + r"\s+обстріл\w*\s+населен"),
}
DIR_RX = re.compile(r"На\s+([А-ЯІЇЄҐ][\w’'ʼ-]+(?:\s+(?:та|і)\s+[А-ЯІЇЄҐ][\w’'ʼ-]+)*)\s+напрям\w*(.*?)(?=\n|$)")
ATT_RX = re.compile(r"(\d+|[а-яіїєґ’'ʼ]+)\s+(?:атак|бойов\w* зіткнен|штурм)", re.I)


DIR_EN = {
    "Північно-Слобожанському": "North Slobozhansky", "Південно-Слобожанському": "South Slobozhansky",
    "Куп’янському": "Kupiansk", "Куп'янському": "Kupiansk", "Лиманському": "Lyman", "Слов’янському": "Sloviansk",
    "Слов'янському": "Sloviansk", "Краматорському": "Kramatorsk", "Костянтинівському": "Kostiantynivka",
    "Покровському": "Pokrovsk", "Олександрівському": "Oleksandrivka", "Гуляйпільському": "Huliaipole",
    "Оріхівському": "Orikhiv", "Придніпровському": "Prydniprovske", "Торецькому": "Toretsk", "Новопавлівському": "Novopavlivka",
    "Курському": "Kursk", "Харківському": "Kharkiv", "Сіверському": "Siversk", "Запорізькому": "Zaporizhzhia",
}


def _num(s):
    return int(re.sub(r"\s", "", s))


def _word_num(w):
    w = w.lower()
    return int(w) if w.isdigit() else NUM_WORDS.get(w)


def parse_genstaff(text):
    """Dict with report date (YYYY-MM-DD, the 08:00 report) and counts, or None if not a morning report."""
    m = HEAD_RX.search(text)
    if not m:
        return None
    d = {"date": f"{m.group(3)}-{m.group(2)}-{m.group(1)}"}
    for k, rx in FIELDS.items():
        mm = rx.search(text)
        d[k] = ((_word_num(mm.group(1).strip()) if mm.group(1) else 1) if k == "missiles" else _num(mm.group(1))) if mm else None
    dirs = {}
    for line in text.split("\n"):
        dm = DIR_RX.search(line)
        if not dm or "," in dm.group(1):
            continue
        am = ATT_RX.search(dm.group(2))
        n = _word_num(am.group(1)) if am else None
        if n is None and re.search(r"не проводив|не зафіксовано|без суттєвих|не відбулося", dm.group(2)):
            n = 0
        if n is not None:
            name = dm.group(1)
            dirs[DIR_EN.get(name, name)] = n
    d["directions"] = dirs
    if d.get("airstrikes") is not None and d.get("missiles") is None:
        d["missiles"] = 0
    if all(d[k] is None for k in FIELDS if k != "missiles"):
        return None
    return d

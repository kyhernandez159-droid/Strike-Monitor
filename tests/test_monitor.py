"""Offline tests built from real posts captured 2026-12-09. Run: python -m unittest discover tests"""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import monitor as m  # noqa: E402
from places import find_places  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"series": {"min_impacts": 2, "window_minutes": 180, "merge_minutes": 5,
                  "wave_min_regions": 3, "wave_window_minutes": 60},
       "display_timezones": ["Europe/Kyiv", "America/New_York"]}
LOCAL = {"role": "local", "default_place": "zaporizhzhia"}
NATIONAL = {"role": "national", "default_place": None}

TALLY = ("⚡️ ЗБИТО/ПОДАВЛЕНО 117 ВОРОЖИХ ЦІЛЕЙ➖➖➖У ніч на 06 грудня (з 18:00 05грудня) противник атакував 127 ударними "
         "БпЛА типу Shahed (54 із них – реактивні), Гербера, дронами-імітаторами типу “Пародія” із напрямків: Орел, Міллерово."
         "Повітряний напад відбивали авіація.💥 За попередніми даними, станом на 07:30 протиповітряною обороною збито/подавлено "
         "117 ворожих БпЛА типу Shahed. Атака триває.Зафіксовано влучання засобів повітряного нападу противника на шести "
         "локаціях, а також падіння збитих (уламки) на п’яти локаціях.")
TALLY2 = ("⚡️ ЗБИТО/ПОДАВЛЕНО 50 ВОРОЖИХ ЦІЛЕЙ У ніч на 09 грудня (з 18:00 08 грудня) противник атакував балістичними "
          "ракетами Іскандер-М/С-400/Циркон із Брянської та Ростовської обл., 76 ударними БпЛА типу Shahed (усі — реактивні). "
          "Повітряний напад відбивали авіація. збито/подавлено 50 ворожих БпЛА. Зафіксовано влучання засобів повітряного "
          "нападу противника на 24 локаціях, а також падіння збитих БпЛА (уламків) на 4 локаціях.")


def post(ch, i, t, text):
    return {"ch": ch, "id": i, "t": t, "text": text}


class TestParse(unittest.TestCase):
    def test_preview(self):
        with open(os.path.join(HERE, "fixture_operatyvnohlep.html"), encoding="utf-8") as f:
            ps = m.parse_preview(f.read())
        self.assertEqual([p["id"] for p in ps], [233527, 233528, 233530])
        self.assertEqual(ps[1]["text"], "Вибух")
        self.assertEqual(ps[1]["t"], "2026-12-09T15:17:40+00:00")
        # reply quote must not leak into the message's own text
        self.assertTrue(ps[2]["text"].startswith("Збиття"))

    def test_tally(self):
        d = m.parse_tally(TALLY)
        self.assertEqual((d["drones_launched"], d["downed_total"], d["hit_locations"], d["debris_locations"]),
                         (127, 117, 6, 5))
        d = m.parse_tally(TALLY2)
        self.assertEqual((d["drones_launched"], d["downed_total"], d["hit_locations"], d["debris_locations"]),
                         (76, 50, 24, 4))
        self.assertIsNone(d["missiles_launched"])
        self.assertTrue(d["missiles_mentioned"])


class TestClassify(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(m.classify("Вибух", "local"), "impact")
        self.assertEqual(m.classify("❗ Вибух", "local"), "impact")
        self.assertEqual(m.classify("У Запоріжжі знов лунають звуки вибухів", "local"), "impact")
        self.assertEqual(m.classify("27 человек доставили в больницы Таганрога из-за атаки ВСУ", "russia"), "impact")
        self.assertEqual(m.classify("🛵 БпЛА на Харків з півночі", "airforce"), "threat")
        self.assertEqual(m.classify("Реактивні БпЛА курсом на Запоріжжя з півдня", "local"), "threat")
        self.assertIsNone(m.classify("🟢 ВІДБІЙ", "local"))
        self.assertIsNone(m.classify("На Кічкас", "local"))
        self.assertIsNone(m.classify("Минуло 40 днів відтоді, як російська авіабомба знищила школу", "local"))
        long_commentary = "Ми щойно почули, як путін говорив про зростання цін та мир. Але найважчий удар по глобальній економіці " * 3
        self.assertIsNone(m.classify(long_commentary, "local"))

    def test_targets(self):
        self.assertIn("commercial", m.tags("В Чернигове попадание по торговому центру", m.TARGETS))
        self.assertIn("oil & gas", m.tags("СБУ уразила нафтобазу «Дінська»", m.TARGETS))
        self.assertIn("residential", m.tags("квартира, яка постраждала внаслідок прильоту", m.TARGETS))


class TestPlaces(unittest.TestCase):
    def test_places(self):
        self.assertEqual(find_places("Вибухи в Києві, повідомляють наші кореспонденти")[0]["city"], "Kyiv")
        self.assertEqual(find_places("27 человек доставили в больницы Таганрога")[0]["city"], "Taganrog")
        self.assertEqual(find_places("В Чернигове попадание по торговому центру")[0]["city"], "Chernihiv")
        self.assertEqual(find_places("🏍 Київщина: реактивні БпЛА на Красятичі, Іванків")[0]["region"], "Kyiv")
        self.assertEqual(find_places("уразила нафтобазу «Дінська» в Краснодарському краї")[0]["region"], "Krasnodar")
        self.assertEqual(find_places("Вибух"), [])


class TestSeries(unittest.TestCase):
    def build(self, posts, cfgs):
        events = []
        for p, c in zip(posts, cfgs):
            k = m.classify(p["text"], c["role"])
            if k == "impact":
                m.add_to_events(events, m.report_from_post(p, c, k), 5)
        return events

    def test_zaporizhzhia_morning(self):
        # Real sequence 2026-12-09 15:17-15:19 UTC: three channels report the same explosion,
        # and operatyvnohlep posts a second "Вибух" 2 min later.
        posts = [post("eyes_everywhere_ua", 197695, "2026-12-09T15:17:10+00:00", "Вибух"),
                 post("operatyvnohlep", 233528, "2026-12-09T15:17:40+00:00", "Вибух"),
                 post("info_zp", 177771, "2026-12-09T15:17:50+00:00", "❗ Вибух"),
                 post("operatyvnohlep", 233530, "2026-12-09T15:19:08+00:00", "Вибух")]
        events = self.build(posts, [LOCAL] * 4)
        self.assertEqual(len(events), 2)            # cross-channel reposts merged
        self.assertEqual(len(events[0]["reports"]), 3)
        state = {}
        now = datetime(2026, 12, 9, 15, 25, tzinfo=timezone.utc)
        alerts = m.detect(events, state, CFG, now)
        self.assertEqual([a["type"] for a in alerts], ["series"])
        self.assertEqual(alerts[0]["region"], "Zaporizhzhia")
        txt = m.render_alert(alerts[0], CFG, "https://example.github.io/x/")
        self.assertIn("STRIKE", txt)
        self.assertIn("independent channels", txt)
        self.assertIn("https://t.me/operatyvnohlep/233528", txt)
        # same series again on next run: no duplicate alert
        self.assertEqual(m.detect(events, state, CFG, now), [])

    def test_single_explosion_no_alert(self):
        events = self.build([post("info_zp", 1, "2026-12-09T15:17:50+00:00", "❗ Вибух")], [LOCAL])
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 9, 15, 20, tzinfo=timezone.utc)), [])

    def test_old_series_not_alerted(self):
        posts = [post("info_zp", 1, "2026-12-09T08:00:00+00:00", "Вибух"),
                 post("info_zp", 2, "2026-12-09T08:30:00+00:00", "Вибух")]
        events = self.build(posts, [LOCAL] * 2)
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)), [])

    def test_news_reports_of_same_strike_merge(self):
        posts = [post("suspilnenews", 80725, "2026-12-09T17:16:00+00:00", "Перші кадри наслідків удару РФ по торговельному об’єкту в Чернігові"),
                 post("astrapress", 133442, "2026-12-09T17:40:00+00:00", "В Чернигове попадание по торговому центру")]
        events = self.build(posts, [NATIONAL, {"role": "russia", "default_place": None}])
        self.assertEqual(len(events), 1)

    def test_wave(self):
        off = {"role": "official", "default_place": None}
        posts = [post("VA_Kyiv", 1, "2026-12-09T13:37:00+00:00", "Вибухи в Києві"),
                 post("opershtab23", 2, "2026-12-09T13:40:00+00:00", "Взрыв в Новороссийске"),
                 post("synegubov", 4, "2026-12-09T13:42:00+00:00", "Вибух у Харкові"),
                 post("info_zp", 3, "2026-12-09T13:45:00+00:00", "Вибух")]
        events = self.build(posts, [off, {"role": "russia_official", "default_place": None}, off, LOCAL])
        wcfg = dict(CFG, series=dict(CFG["series"], wave_alerts=True, wave_min_regions=3))
        alerts = m.detect(events, {}, wcfg, datetime(2026, 12, 9, 13, 50, tzinfo=timezone.utc))
        self.assertEqual([a["type"] for a in alerts], ["wave"])
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 9, 13, 50, tzinfo=timezone.utc)), [])  # off by default
        # news channels alone can't make a wave
        events = self.build(posts[:2], [NATIONAL, {"role": "russia", "default_place": None}])
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 9, 13, 50, tzinfo=timezone.utc)), [])


class TestCorroborate(unittest.TestCase):
    def test_tags(self):
        official = {"role": "official", "default_place": "zaporizhzhia"}
        posts = [post("info_zp", 1, "2026-12-14T16:54:00+00:00", "ВИБУХ"),
                 post("zoda_gov_ua", 2, "2026-12-14T16:56:00+00:00", "Внаслідок удару по Запоріжжю пошкоджено будинок")]
        events = []
        for p, c in zip(posts, [LOCAL, official]):
            m.add_to_events(events, m.report_from_post(p, c, "impact"), 5, 45)
        self.assertEqual(len(events), 1)
        air = [{"title": "Запорізька область", "oblast": "Запорізька область"}]
        fires = [[47.85, 35.15, "2026-12-14T18:00Z", 5.0, "n"], [50.0, 30.0, "2026-12-14T18:00Z", 5.0, "n"]]
        now = datetime(2026, 12, 14, 17, 0, tzinfo=timezone.utc)
        m.corroborate(events, air, fires, {}, now)
        c = events[0]["confirm"]
        self.assertEqual(c["official"], ["zoda_gov_ua"])
        self.assertTrue(c["air_alert"])
        self.assertEqual(c["firms"], 1)
        self.assertEqual(c["sources"], 2)
        self.assertIn("✓ official", m.confirm_label(c))


class TestUpgrades(unittest.TestCase):
    def test_video_flag(self):
        html = ('<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="x/5">'
                '<a class="tgme_widget_message_video_player blured js-message_video_player" href="https://t.me/x/5"></a>'
                '<div class="tgme_widget_message_text js-message_text" dir="auto">Вибух</div>'
                '<a class="tgme_widget_message_date"><time datetime="2026-12-14T10:00:00+00:00" class="time">10:00</time></a></div>')
        p = m.parse_preview(html)[0]
        self.assertEqual(p["media"], "video")
        rep = m.report_from_post(p, LOCAL, "impact")
        ev = []
        m.add_to_events(ev, rep, 5, 45)
        self.assertIn("🎥", m.lead_line(ev[0], ev[0]["reports"][0]))

    def test_region_threshold(self):
        cfg = {"series": dict(CFG["series"], region_min_impacts={"Zaporizhzhia": 3}), "display_timezones": ["UTC"]}
        events = []
        for i, t in enumerate(["2026-12-14T10:00:00+00:00", "2026-12-14T10:30:00+00:00"]):
            m.add_to_events(events, m.report_from_post(post("info_zp", i, t, "Вибух"), LOCAL, "impact"), 5, 45)
        now = datetime(2026, 12, 14, 10, 35, tzinfo=timezone.utc)
        self.assertEqual(m.detect(events, {}, cfg, now), [])
        m.add_to_events(events, m.report_from_post(post("info_zp", 9, "2026-12-14T10:33:00+00:00", "Вибух"), LOCAL, "impact"), 5, 45)
        self.assertEqual(m.detect(events, {}, cfg, now), [])  # one channel only: rollup
        m.add_to_events(events, m.report_from_post(post("operatyvnohlep", 9, "2026-12-14T10:34:00+00:00", "Вибух"), LOCAL, "impact"), 5, 45)
        self.assertEqual([a["type"] for a in m.detect(events, {}, cfg, now)], ["series"])

    def test_digest(self):
        cfg = {"digest": {"times": ["08:00", "14:00", "20:00"], "tz": "America/New_York"}}
        st = {"digest_slot": m.last_slot(cfg, datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc)).isoformat()}  # 8 PM slot sent
        self.assertFalse(m.digest_due(st, cfg, datetime(2026, 12, 14, 12, 59, tzinfo=timezone.utc)))
        self.assertTrue(m.digest_due(st, cfg, datetime(2026, 12, 14, 13, 5, tzinfo=timezone.utc)))   # 8:05 AM ET
        m.mark_digest(st, cfg, datetime(2026, 12, 14, 13, 5, tzinfo=timezone.utc))
        self.assertFalse(m.digest_due(st, cfg, datetime(2026, 12, 14, 13, 10, tzinfo=timezone.utc)))
        self.assertTrue(m.digest_due(st, cfg, datetime(2026, 12, 14, 19, 1, tzinfo=timezone.utc)))   # 2:01 PM ET
        events = []
        m.add_to_events(events, m.report_from_post(post("info_zp", 1, "2026-12-14T03:00:00+00:00", "Вибух"), LOCAL, "impact"), 5, 45)
        tallies = {"2026-12-14": dict(m.parse_tally(TALLY2), url="https://t.me/kpszsu/1", t="x")}
        txt = m.render_digest(events, tallies, [], datetime(2026, 12, 14, 13, 5, tzinfo=timezone.utc), cfg, "",
                              datetime(2026, 12, 14, 1, 0, tzinfo=timezone.utc))
        self.assertIn("Rollup", txt)
        self.assertIn("76 launched", txt)
        self.assertIn("Zaporizhzhia", txt)


class TestFeeds(unittest.TestCase):
    XML = """<rss><channel>
<item><title>Внаслідок атаки на Київ пошкоджено житловий будинок</title>
<link>https://suspilne.media/kyiv/1465600-vnaslidok-ataki/</link><pubDate>Tue, 15 Dec 2026 02:47:28 +0200</pubDate>
<description><![CDATA[<p>Є постраждалі.</p>]]></description></item>
<item><title>Трубін та Судаков вирвали перемогу</title>
<link>https://suspilne.media/sport/1465484-trubin/</link><pubDate>Tue, 15 Dec 2026 00:14:43 +0200</pubDate></item>
</channel></rss>"""

    def test_parse_and_merge(self):
        feed = {"name": "suspilne.media", "path_places": {"kyiv": "kyiv"}}
        items = m.parse_feed(self.XML, feed)
        self.assertEqual([i["id"] for i in items], [1465484, 1465600])
        it = items[1]
        self.assertEqual(it["t"], "2026-12-15T00:47:28Z")
        self.assertEqual(it["default_place"], "kyiv")
        self.assertEqual(m.classify(it["text"], "web"), "impact")
        # a Telegram report 2 h earlier at the same place absorbs the website article
        events = []
        m.add_to_events(events, m.report_from_post(post("VA_Kyiv", 1, "2026-12-14T22:50:00+00:00", "Вибухи в Києві"),
                                                   {"role": "official", "default_place": "kyiv"}, "impact"), 5, 45)
        rep = m.report_from_post(it, {"role": "web", "default_place": "kyiv"}, "impact")
        m.add_to_events(events, rep, 5, 45)
        self.assertEqual(len(events), 1)
        self.assertIn("| Web |", m.lead_line(events[0], events[0]["reports"][1]))

    def test_web_only_events_do_not_alert(self):
        events = []
        for i, t in enumerate(["2026-12-15T00:00:00+00:00", "2026-12-15T04:00:00+00:00"]):
            rep = m.report_from_post({"ch": "suspilne.media", "id": i, "t": t, "text": "Вибух у Києві"},
                                     {"role": "web", "default_place": "kyiv"}, "impact")
            m.add_to_events(events, rep, 5, 45)
        self.assertEqual(len(events), 2)
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 15, 4, 5, tzinfo=timezone.utc)), [])


class TestDistrictAndFrontline(unittest.TestCase):
    def test_district(self):
        events = []
        m.add_to_events(events, m.report_from_post(post("info_zp", 1, "2026-12-14T16:54:00+00:00", "ВИБУХ"), LOCAL, "impact"), 5, 45)
        m.add_to_events(events, m.report_from_post(
            post("zoda_gov_ua", 2, "2026-12-14T17:20:00+00:00", "Внаслідок атаки на Шевченківський район Запоріжжя пошкоджено будинок"),
            {"role": "official", "default_place": "zaporizhzhia"}, "impact"), 5, 45)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["district"], "Shevchenkivskyi")
        self.assertIn("Zaporizhzhia (Shevchenkivskyi)", m.lead_line(events[0], events[0]["reports"][0]))

    def test_frontline(self):
        import frontline
        kml = ("<Folder><name>Frontline</name><Placemark><name>Frontline</name><styleUrl>#line-A52714-2163</styleUrl>"
               "<LineString><coordinates>35.0,47.0,0 35.5,47.2,0 36.0,47.5,0</coordinates></LineString></Placemark></Folder>"
               "<Folder><name>Important Areas</name><Placemark><name>Initial Invasion Kyiv Axis</name><styleUrl>#poly-01579B-1-3</styleUrl>"
               "<Polygon><outerBoundaryIs><LinearRing><coordinates>30,50 31,50 31,51 30,51 30,50</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>"
               "<Placemark><name>Crimea</name><styleUrl>#poly-A52714-1901-41-nodesc</styleUrl>"
               "<Polygon><outerBoundaryIs><LinearRing><coordinates>33,45 34,45 34,46 33,46 33,45</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>"
               "</Folder><Folder><name>Ukrainian Unit Positions</name></Folder>")
        fc = frontline.kml_to_geojson(kml)
        self.assertEqual([f["properties"]["name"] for f in fc], ["Frontline", "Crimea"])
        self.assertEqual(fc[0]["properties"]["color"], "#A52714")


class TestGeoConfirmed(unittest.TestCase):
    def test_parse_recent_only(self):
        from datetime import datetime, timezone
        import geoconfirmed
        data = [{"name": "Russia", "color": "#E00000", "icons": [{"placemarks": [
                    {"id": "a", "date": "2026-12-14T00:00:00", "la": 47.8, "lo": 35.1},
                    {"id": "b", "date": "2026-10-01T00:00:00", "la": 47.8, "lo": 35.1},
                    {"id": "c", "date": None, "la": 47.8, "lo": 35.1}]}]},
                {"name": "Belarus", "color": "#400080", "icons": [{"placemarks": [
                    {"id": "d", "date": "2023-01-01T00:00:00", "la": 53.0, "lo": 27.0}]}]}]
        out = geoconfirmed.parse_geoconfirmed(data, datetime(2026, 12, 15, tzinfo=timezone.utc), 30)
        self.assertEqual([p[0] for p in out["points"]], ["a"])
        self.assertEqual(out["factions"], [{"name": "Russia", "color": "#E00000"}])


class TestThumb(unittest.TestCase):
    def test_photo_and_video_thumbs(self):
        def blk(inner, pid):
            return (f'<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="x/{pid}">'
                    '<a class="tgme_widget_message_reply" href="#"><i class="tgme_widget_message_reply_thumb" '
                    "style=\"background-image:url('https://cdn.example/reply.jpg')\"></i></a>"
                    + inner + '<div class="tgme_widget_message_text js-message_text">Вибух</div>'
                    '<a class="tgme_widget_message_date"><time datetime="2026-12-14T10:00:00+00:00" class="time"></time></a>')
        page = (blk('<a class="tgme_widget_message_photo_wrap 1 2" href="https://t.me/x/1?single" '
                    "style=\"width:800px;background-image:url('https://cdn4.telesco.pe/file/p.jpg')\"></a>", 1)
                + blk('<a class="tgme_widget_message_video_player" href="#"><i class="tgme_widget_message_video_thumb" '
                      "style=\"background-image:url('//cdn4.telesco.pe/file/v.jpg')\"></i></a>", 2)
                + blk("", 3))
        posts = m.parse_preview(page)
        self.assertEqual([(p["media"], p["thumb"]) for p in posts],
                         [("photo", "https://cdn4.telesco.pe/file/p.jpg"), ("video", "https://cdn4.telesco.pe/file/v.jpg"), (None, None)])


class TestFalseWaveFixes(unittest.TestCase):
    def test_daily_roundup_skipped(self):
        t = ("❗️Тринадцять людей поранені внаслідок ворожих атак на Запоріжжя. Загалом упродовж доби окупанти "
             "завдали 698 ударів по 41 населеному пункту Запорізької області.")
        self.assertIsNone(m.classify(t, "official"))

    def test_primorsk_disambiguation(self):
        from places import find_places
        self.assertEqual([p["key"] for p in find_places("Удар по Приморському районі, вибух у Приморське")], [])
        self.assertEqual(find_places("Вибухи: Приморськ")[0]["region"], "Zaporizhzhia")
        self.assertEqual(find_places("Дрони атакували порт Приморськ")[0]["region"], "Leningrad")

    def test_one_post_listed_once(self):
        rep = {"ch": "x", "id": 1, "t": "2026-12-15T05:00:00Z", "url": "https://t.me/x/1", "text": "Вибух", "role": "official"}
        evs = [{"city": c, "region": "Zaporizhzhia", "country": "UA", "first_t": rep["t"], "last_t": rep["t"],
                "reports": [rep], "targets": [], "weapons": [], "confirm": {}} for c in ("Zaporizhzhia", "Orikhiv")]
        msg = m.render_alert({"type": "wave", "regions": ["Zaporizhzhia"], "events": evs, "count": 2}, {}, "")
        self.assertEqual(msg.count("x/1</a>"), 1)
        self.assertIn("Zaporizhzhia / Orikhiv", msg)


class TestTightAlerts(unittest.TestCase):
    def test_junk_not_impacts(self):
        for t in ["Щоранку о 9:00 країна вшановує загиблих у війні хвилиною мовчання.",
                  "Перший етап великого обміну полоненими. Додому повертаються 500 наших захисників.",
                  "Одна людина загинула, двоє травмувались: на Миколаївщині сталася ДТП.",
                  "Крупный пожар на юго-западе Москвы — загорелся строящийся корпус гостиницы. Есть пострадавшие.",
                  "У Полтаві попрощаються із трьома військовими, які загинули на фронті"]:
            self.assertIsNone(m.classify(t, "regional"), t)
        self.assertEqual(m.classify("У Полтаві пролунав вибух", "regional"), "impact")

    def test_single_casualty_strike_pings(self):
        off = {"role": "official", "default_place": "kharkiv"}
        events = []
        m.add_to_events(events, m.report_from_post(
            post("synegubov", 1, "2026-12-15T15:20:00+00:00", "Дрон влучив у Київський район Харкова. Загинула людина."), off, "impact"), 5, 45)
        alerts = m.detect(events, {}, CFG, datetime(2026, 12, 15, 15, 25, tzinfo=timezone.utc))
        self.assertEqual([a["type"] for a in alerts], ["series"])
        self.assertIn("deaths", " ".join(alerts[0]["why"]))

    def test_news_channel_alone_never_pings(self):
        events = []
        m.add_to_events(events, m.report_from_post(
            post("suspilnenews", 1, "2026-12-15T15:20:00+00:00", "Вибух у Харкові, є поранені"), NATIONAL, "impact"), 5, 45)
        self.assertEqual(m.detect(events, {}, CFG, datetime(2026, 12, 15, 15, 25, tzinfo=timezone.utc)), [])


class TestAviation(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(m.aviation_kind("Пуски КАБ з-під Пришибу !"), "kab_launch")
        self.assertEqual(m.aviation_kind("Активність тактичної авіації на південному напрямку"), "tactical")
        self.assertEqual(m.aviation_kind("Зліт Ту-95 з Оленьї"), "strategic")
        self.assertIsNone(m.aviation_kind("Будинок, в який влучив КАБ"))
        self.assertEqual(m.classify("The Su-35 is flying east again, back to Kursk Oblast.", "aviation"), "threat")
        self.assertIsNone(m.classify("Map update for the Pokrovsk direction", "aviation"))

    def test_english_places(self):
        from places import find_places_en
        self.assertEqual([p["key"] for p in find_places_en("Su-34s launching glide bombs toward Kramatorsk")], ["kramatorsk"])
        self.assertEqual(find_places_en("back to Kursk Oblast")[0]["region"], "Kursk")


class TestGenStaff(unittest.TestCase):
    def test_parse(self):
        from genstaff import parse_genstaff
        t = ("Оперативна інформація станом на 08:00 15.12.2026 щодо відбиття російського вторгнення\n"
             "Протягом минулої доби зафіксовано 152 бойові зіткнення.\n"
             "Учора противник завдав 21 авіаційного удару, під час цих ударів скинув 65 керованих авіабомб. Крім того, "
             "загарбники застосували 6210 дронів-камікадзе та здійснили 1612 обстрілів населених пунктів і позицій наших військ.\n"
             "На Покровському напрямку наші оборонці зупинили 38 атак.\n"
             "На Оріхівському напрямку минулої доби ворог штурмових дій не проводив.")
        g = parse_genstaff(t)
        self.assertEqual((g["date"], g["clashes"], g["airstrikes"], g["kabs"], g["drones"], g["shelling"]),
                         ("2026-12-15", 152, 21, 65, 6210, 1612))
        self.assertEqual(g["directions"], {"Pokrovsk": 38, "Orikhiv": 0})
        self.assertIsNone(parse_genstaff("Оперативна інформація станом на 22:00 14.12.2026"))


if __name__ == "__main__":
    unittest.main()


class TestFollowups(unittest.TestCase):
    def test_detect(self):
        self.assertTrue(m.is_followup("Ще наслідки атаки по центру Запоріжжя"))
        self.assertTrue(m.is_followup("Кількість поранених зросла до 11 людей."))
        self.assertFalse(m.is_followup("Внаслідок удару пошкоджено будинок"))
        self.assertFalse(m.is_followup("Удар по Салтівському району. Наслідки ураження уточнюємо."))
        self.assertFalse(m.is_followup("Профільні служби усувають наслідки."))

    def test_attach(self):
        pl = {"key": "zaporizhzhia", "city": "Zaporizhzhia", "region": "Zaporizhzhia", "country": "UA", "lat": 0, "lon": 0}
        base = {"places": [pl], "targets": [], "weapons": [], "role": "local", "media": None, "thumb": None}
        ev = []
        m.add_to_events(ev, dict(base, ch="a", id=1, t="2026-12-15T14:32:00Z", url="u1", text="Вибух"), 5)
        m.add_to_events(ev, dict(base, ch="a", id=2, t="2026-12-15T15:20:00Z", url="u2", text="Ще наслідки атаки"), 5)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["last_t"], "2026-12-15T14:32:00Z")
        self.assertTrue(ev[0]["reports"][1]["followup"])
        m.add_to_events(ev, dict(base, ch="a", id=3, t="2026-12-15T15:40:00Z", url="u3", text="Вибух"), 5)
        self.assertEqual(len(ev), 2)


class TestGenStaffMissiles(unittest.TestCase):
    def test_airstrikes_after_missiles(self):
        import genstaff
        base = "Оперативна інформація станом на 08:00 10.12.2026\n"
        for txt, air, mis in [("Учора противник завдав двох ракетних та 65 авіаційних ударів, скинув 191 керовану авіабомбу.", 65, 2),
                              ("Учора противник завдав ракетного та 71 авіаційного удару, скинув 215 керованих авіабомб.", 71, 1),
                              ("Учора противник завдав двох ракетних ударів та 61 авіаційного удару, скинув 199 керованих авіабомб.", 61, 2),
                              ("Учора противник завдав 44 авіаційних ударів, зокрема скинув 141 керовану авіабомбу.", 44, 0)]:
            g = genstaff.parse_genstaff(base + txt)
            self.assertEqual((g["airstrikes"], g["missiles"]), (air, mis), txt)


class TestTallyMissileWords(unittest.TestCase):
    def test_words(self):
        t = ("противник атакував трьома балістичними ракетами із Воронезької області, а також 155 ударними БпЛА. "
             "Повітряний напад відбивали зенітні ракетні війська. збито/подавлено 126 ворожих БпЛА")
        self.assertEqual(m.parse_tally(t)["missiles_launched"], 3)
        t2 = "противник атакував 2 крилатими ракетами Х-101 та 5 ракетами, 90 ударними БпЛА. збито/подавлено 80"
        self.assertEqual(m.parse_tally(t2)["missiles_launched"], 7)


class TestReview2Rules(unittest.TestCase):
    pl = {"key": "kyiv", "city": "Kyiv", "region": "Kyiv city", "country": "UA", "lat": 0, "lon": 0}

    def ev(self, text, **flags):
        r = dict({"ch": "VA_Kyiv", "role": "official", "text": text, "url": "u", "t": "2026-12-22T08:00:00Z"}, **flags)
        return {"city": "Kyiv", "region": "Kyiv city", "weapons": ["missile"], "reports": [r]}

    def test_statements_dropped(self):
        self.assertIsNone(m.classify("Українська FP-7 – наша балістична ракета – сьогодні була застосована проти російської військової цілі.", "official"))
        self.assertIsNone(m.classify("Станом на цей час від початку доби не зафіксовано російських ракетних ударів, застосування авіабомб.", "official"))
        self.assertIsNone(m.classify("Вибух не пов'язаний з атакою росії на Запоріжжя", "local"))

    def test_missile_needs_hit(self):
        self.assertEqual(m.event_major(self.ev("Росіяни готують нові удари, можливий удар по столиці")), [])
        self.assertTrue(m.event_major(self.ev("Вибухи в столиці. Київ під атакою балістики.")))
        self.assertEqual(m.event_major(self.ev("Пошкоджено гуртожиток. Загиблих та постраждалих немає.")), [])

    def test_flags(self):
        rep = m.report_from_post({"ch": "x", "id": 1, "t": "2026-12-22T05:30:00Z",
                                  "text": "Дніпропетровщина 22 грудня 7:30  Загинула людина, одна травмована."}, {"role": "official"}, "impact")
        self.assertTrue(rep["summary"])
        rep = m.report_from_post({"ch": "x", "id": 2, "t": "2026-12-23T19:00:00Z",
                                  "text": "У лікарні померла 52-річна херсонка, яку сьогодні атакували дроном."}, {"role": "official"}, "impact")
        self.assertTrue(rep["late"])
        self.assertEqual(m.event_major(self.ev("Помер ще один постраждалий внаслідок вчорашньої атаки", late=True)), [])

    def test_broadcast(self):
        sigs, events = {}, []
        txt = "Уряд повідомляє про важливе рішення щодо підтримки громад у двадцяти областях країни сьогодні вранці, пошкоджено"
        now = m.parse_t("2026-12-22T09:00:00Z")
        a = {"ch": "VA_Kyiv", "t": "2026-12-22T08:17:00Z", "text": txt}
        b = {"ch": "poltavskaoda", "t": "2026-12-22T08:42:00Z", "text": txt}
        self.assertFalse(m.mark_broadcast(events, sigs, a, "Kyiv city", now))
        self.assertTrue(m.mark_broadcast(events, sigs, b, "Poltava", now))

    def test_places(self):
        self.assertEqual(find_places("У селі Черкаська Лозова Харківського району"), [])
        self.assertEqual([p["key"] for p in find_places("цей з Орла прилетів")], [])
        self.assertEqual(find_places("арка Кримського мосту деформована")[0]["region"], "Crimea")


class TestFineLocation(unittest.TestCase):
    def setUp(self):
        from fine_places import fine_location
        self.f = fine_location
        self.zp = {"key": "zaporizhzhia", "city": "Zaporizhzhia", "region": "Zaporizhzhia"}

    def test_district(self):
        l = self.f("Ворог атакував безпілотником багатоповерхівку у Хортицькому районі Запоріжжя.", self.zp)
        self.assertEqual((l["precision"], l["name"]), ("district", "Хортицький район"))

    def test_city_only(self):
        self.assertIsNone(self.f("Вибух у Запоріжжі. Будьте в укритті.", self.zp))

    def test_district_adjective_is_not_village(self):
        dn = {"key": "kryvyi_rih", "city": "Kryvyi Rih", "region": "Dnipropetrovsk"}
        l = self.f("Ворог атакував шахедами у Криворізькому районі.", dn)
        self.assertTrue(l is None or l["precision"] != "village")

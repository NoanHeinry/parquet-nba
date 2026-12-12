"""Tests des contenus complémentaires : page d'un match, faits marquants, YouTube,
rapport des blessures, transactions, réglages. Aucun accès réseau."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from parquet import access, demo, extras, nba, net, photos, settings
from parquet.cache import Cache
from parquet.server import make_server

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class InjuryReportTests(unittest.TestCase):
    """La mise en page est celle d'un vrai rapport de la NBA ; les noms des joueurs sont inventés."""

    @classmethod
    def setUpClass(cls):
        pages = json.loads((FIXTURES / "injury_report_words.json").read_text(encoding="utf-8"))
        cls.games = extras.parse_report_words([[tuple(w) for w in page] for page in pages])

    def test_games_and_teams_across_pages(self):
        self.assertEqual(len(self.games), 11)
        self.assertEqual(self.games[0]["matchup"], "ORL@PHX")
        self.assertEqual(self.games[0]["date"], "11/05/2026")
        self.assertEqual(self.games[0]["time"], "09:00 (ET)")
        # La page 2 commence par un match sans date : la date de la page 1 continue de valoir.
        self.assertEqual(self.games[3]["matchup"], "WAS@ATL")
        self.assertEqual(self.games[3]["date"], "11/06/2026")
        self.assertEqual([t["name"] for t in self.games[-1]["teams"]], ["San Antonio Spurs", "Sacramento Kings"])

    def test_multiline_reasons_and_names(self):
        magic = self.games[0]["teams"][0]
        self.assertEqual(magic["name"], "Orlando Magic")
        self.assertEqual(len(magic["players"]), 5)
        first = magic["players"][0]
        self.assertEqual((first["name"], first["status"]), ("Cyril Arnaud", "Out"))
        self.assertEqual(first["reason"], "Injury/Illness - Right High Ankle Sprain")
        self.assertEqual(magic["players"][4]["reason"], "Injury/Illness - Right Knee Contusion / Bone Bruise")
        warriors = self.games[1]["teams"][1]
        self.assertEqual(warriors["players"][0]["name"], "Ilan Hugo III")
        self.assertEqual(warriors["players"][2]["reason"], "Not With Team")

    def test_not_yet_submitted(self):
        suns = self.games[0]["teams"][1]
        self.assertFalse(suns["submitted"])
        self.assertEqual(suns["players"], [])

    def test_reason_translation(self):
        cases = {
            "Injury/Illness - Right High Ankle Sprain": "Cheville droite : entorse haute",
            "Injury/Illness - Right Knee Contusion / Bone Bruise": "Genou droit : contusion, contusion osseuse",
            "Injury/Illness - Right Partially Torn Hamstring": "Ischio-jambiers droits : déchirure partielle",
            "Injury/Illness - Left Third Metatarsal Fracture": "3e métatarse gauche : fracture",
            "Injury/Illness - Low Back; Spasms": "Bas du dos : spasmes",
            "G League - Two-Way": "G League (contrat two-way)",
            "Not With Team": "Absent du groupe",
        }
        for raw, expected in cases.items():
            self.assertEqual(extras.injury_fr(raw), expected, raw)
        # Mot inconnu : pas de traduction approximative, l'anglais sera affiché.
        self.assertEqual(extras.injury_fr("Injury/Illness - Left Zygomatic Arch Thing"), "")

    def test_report_file_names(self):
        url = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-11-05_12_15PM.pdf"
        when = extras.report_time(url)
        self.assertEqual((when.hour, when.minute), (12, 15))
        self.assertEqual(extras.report_url(when), url)
        self.assertEqual(extras.report_time("Injury-Report_2026-11-05_12_00AM.pdf").hour, 0)


class GamePageTests(unittest.TestCase):
    def page(self, **report):
        return {
            "props": {
                "pageProps": {
                    "game": {"gameRecap": {"title": "Game Recap: Celtics 109, Bucks 102", "permalink": "https://www.nba.com/watch/video/x", "videoDuration": "03:04", "featuredImage": "javascript:alert(1)"}},
                    "highlightVideos": [{"title": "4th Quarter Highlights", "permalink": "https://www.nba.com/watch/video/y", "videoDuration": "01:22"}],
                    "blueprintReport": report,
                    "story": {"header": {"headline": "Celtics turn back Bucks", "byline": "By X", "bytitle": "Associated Press"}},
                }
            }
        }

    def test_recap_moments_and_safe_urls(self):
        moment = {"rank": 2, "title": "Big Three", "summary": "s", "category": "Scoring", "eventNum": 708, "playerId": 202331,
                  "largeDuration": 8900, "mediumUrl": "https://videos.nba.com/a_960x540.mp4", "largeUrl": "https://evil.example/x.mp4"}
        data = extras.parse_game_page(self.page(defining_moments={"definingMoments": [moment, {**moment, "rank": 1, "mediumUrl": ""}]}))
        self.assertEqual(data["recap"]["duration"], "03:04")
        self.assertIsNone(data["recap"]["image"], "lien non https vers la NBA refusé")
        self.assertEqual([m["rank"] for m in data["moments"]], [1, 2])
        self.assertEqual(data["moments"][1]["video"], "https://videos.nba.com/a_960x540.mp4")
        self.assertIsNone(data["moments"][1]["videoHd"])
        self.assertEqual(data["moments"][1]["category"], "Panier")
        self.assertEqual(data["moments"][1]["seconds"], 9)
        self.assertEqual(data["story"]["agency"], "Associated Press")
        self.assertEqual(len(data["highlights"]), 1)

    def test_keys_of_the_game(self):
        report = {
            "defensive_spotlight": {"homeDefensiveSpotlight": {"defPlayerId": "1", "defPlayerName": "A", "defTeamId": "2", "defTeamAbbreviation": "BOS",
                                                               "offPlayerId": "3", "offPlayerName": "B", "offTeamAbbreviation": "MIL", "fieldGoalMakes": "1",
                                                               "fieldGoalAttempts": "6", "threePointMakes": "1", "threePointAttempts": "2", "matchupTime": "4:32"}},
            "shot_difficulty": {"shotDifficulty": [
                {"success": True, "expFieldGoalPct": "0.41", "shooter": {"playerId": 9, "firstName": "C", "lastName": "D"}, "shotType": "3PT"},
                {"success": False, "expFieldGoalPct": "0.05", "shooter": {}},
                {"success": True, "expFieldGoalPct": "0.12", "shooter": {"id": 8, "name": "E F"}, "shotType": "2PT"},
            ]},
        }
        data = extras.parse_game_page(self.page(**report))
        self.assertEqual(data["defense"][0]["fga"], 6)
        self.assertEqual([s["shooter"]["name"] for s in data["hardest"]], ["E F", "C D"], "tirs réussis, du plus difficile au plus facile")
        self.assertTrue(data["hardest"][1]["three"])

    def test_next_data_extraction(self):
        html = '<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{}}}</script></html>'
        self.assertEqual(extras.next_data(html), {"props": {"pageProps": {}}})
        with self.assertRaises(net.SourceError):
            extras.next_data("<html></html>")


class EventsTests(unittest.TestCase):
    def test_notable_events(self):
        actions = [
            {"type": "foul", "sub": "technical", "descr": "flopping", "desc": "H. González flopping technical FOUL (1 Tech)", "period": 3, "clock": "10:28", "player": "H. González"},
            {"type": "foul", "sub": "technical", "descr": "defensive-3-second", "desc": "Defense 3 Second", "period": 1, "clock": "5:00"},
            {"type": "foul", "sub": "personal", "descr": "flagrant-type-1", "desc": "M. Wagner flagrant-type-1 personal FOUL (2 PF)", "period": 1, "clock": "3:47"},
            {"type": "timeout", "sub": "challenge", "desc": "MIL Timeout", "period": 1, "clock": "3:55", "tri": "MIL"},
            {"type": "ejection", "sub": "", "desc": "X ejection", "period": 4, "clock": "1:00"},
            {"type": "2pt", "sub": "Jump Shot", "desc": "made shot", "period": 1, "clock": "1:00"},
        ]
        events = extras.notable_events(actions)
        self.assertEqual([e["kind"] for e in events], ["technical", "flagrant", "challenge", "ejection"])
        self.assertEqual(events[0]["detail"], "simulation")
        self.assertEqual(events[1]["label"], "Faute flagrante 1")


class YoutubeTests(unittest.TestCase):
    def test_title_matching(self):
        title = "HEAT at CLIPPERS | FULL GAME HIGHLIGHTS | November 4, 2026"
        self.assertTrue(extras.title_matches_game(title, "Heat", "Clippers", "2026-11-04"))
        self.assertFalse(extras.title_matches_game(title, "Clippers", "Heat", "2026-11-04"))
        self.assertFalse(extras.title_matches_game(title, "Heat", "Clippers", "2026-12-04"), "autre rencontre entre les mêmes équipes")
        self.assertFalse(extras.title_matches_game("Klay hits the game-winner vs Clippers", "Heat", "Clippers", "2026-11-04"))
        self.assertTrue(extras.title_matches_game("TRAIL BLAZERS at 76ERS | FULL GAME HIGHLIGHTS | January 2, 2027", "Trail Blazers", "76ers", "2027-01-02"))
        self.assertTrue(extras.title_matches_night("NBA's Nightly Recap | November 4, 2026", "2026-11-04", "recap"))
        self.assertTrue(extras.title_matches_night("NBA's Top 10 Plays of the Night | November 4, 2026", "2026-11-04", "top10"))
        self.assertFalse(extras.title_matches_night("NBA's Top 10 Plays of the Night | November 3, 2026", "2026-11-04", "top10"))

    def test_feed_parsing(self):
        xml = ('<?xml version="1.0"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">'
               "<entry><yt:videoId>qz1LM3gsHNw</yt:videoId><title>HEAT at CLIPPERS | FULL GAME HIGHLIGHTS | November 4, 2026</title>"
               "<published>2026-11-05T06:37:49+00:00</published></entry>"
               "<entry><yt:videoId>bad id</yt:videoId><title>x</title></entry></feed>")
        self.assertEqual([e["id"] for e in extras.parse_feed(xml)], ["qz1LM3gsHNw"])
        self.assertEqual(extras.parse_feed("pas du xml"), [])


class BlockedVideoTests(unittest.TestCase):
    """Résumé de la NBA bloqué en France : on le repère et on cherche celui d'un diffuseur français."""

    BOX = {"game": {"status": 3, "etDate": "2026-11-04", "start": "2026-11-05T03:30:00Z",
                    "away": {"id": 1610612748}, "home": {"id": 1610612746}}}  # Heat à Clippers
    OFFICIAL = "qz1LM3gsHNw"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = nba.CACHE
        nba.init(Cache(Path(self.tmp.name) / "c.sqlite3"))
        self.calls = []
        for patcher in (
            mock.patch.object(nba, "game_box", return_value=(self.BOX, {})),
            mock.patch.object(extras, "_feed", return_value=[
                {"id": self.OFFICIAL, "title": "HEAT at CLIPPERS | FULL GAME HIGHLIGHTS | November 4, 2026", "published": ""}]),
            mock.patch.dict(os.environ, {"PARQUET_REGION": ""}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        nba.CACHE._db.close()
        nba.CACHE = self.saved
        self.tmp.cleanup()

    def fake_youtube(self, details, search_items=()):
        def fake(url, params=None):
            self.calls.append((url, dict(params or {})))
            if url == extras.VIDEOS_URL:
                return {"items": [{"id": i, **details[i]} for i in params["id"].split(",") if i in details]}
            if url == extras.SEARCH_URL:
                return {"items": [{"id": {"videoId": v}, "snippet": {"title": t, "channelTitle": c}} for v, t, c in search_items]}
            return {}
        return fake

    @staticmethod
    def detail(blocked=(), seconds="PT9M30S", embeddable=True, live="none", allowed=None):
        rr = {"blocked": list(blocked)} if blocked else {}
        if allowed is not None:
            rr = {"allowed": list(allowed)}
        return {"contentDetails": {"duration": seconds, **({"regionRestriction": rr} if rr else {})},
                "status": {"embeddable": embeddable}, "snippet": {"liveBroadcastContent": live, "channelTitle": "X"}}

    def test_helpers(self):
        self.assertTrue(extras.blocked_in({"regionRestriction": {"blocked": ["FR", "BE"]}}, "FR"))
        self.assertTrue(extras.blocked_in({"regionRestriction": {"allowed": ["US", "CA"]}}, "FR"))
        self.assertFalse(extras.blocked_in({"regionRestriction": {"allowed": ["US", "FR"]}}, "FR"))
        self.assertFalse(extras.blocked_in({}, "FR"))
        self.assertEqual(extras.duration_seconds("PT9M58S"), 598)
        self.assertEqual(extras.duration_seconds("PT1H2M"), 3720)
        self.assertIsNone(extras.duration_seconds("n'importe quoi"))
        heat, clippers = (extras.teams_meta.team(1610612748), extras.teams_meta.team(1610612746))
        self.assertTrue(extras.title_matches_fr("Le résumé de Heat - Clippers | NBA", heat, clippers))
        self.assertFalse(extras.title_matches_fr("Heat vs Clippers NBA 2K27 simulation", heat, clippers))
        self.assertFalse(extras.title_matches_fr("Heat - Clippers EN DIRECT", heat, clippers))
        self.assertFalse(extras.title_matches_fr("Le résumé de Heat - Lakers", heat, clippers))
        sixers, blazers = (extras.teams_meta.team(1610612755), extras.teams_meta.team(1610612757))
        self.assertTrue(extras.title_matches_fr("Sixers - Blazers : les temps forts", sixers, blazers))

    def test_official_video_playable_here(self):
        with mock.patch.object(settings, "youtube_key", return_value=("AIzaKEY", "file")), \
                mock.patch.object(net, "youtube_json", side_effect=self.fake_youtube({self.OFFICIAL: self.detail(blocked=["DE"])})):
            data, _ = extras.game_video("0022600100")
        self.assertTrue(data["found"])
        self.assertEqual(data["videoId"], self.OFFICIAL)
        self.assertFalse(data.get("blocked"))
        self.assertNotIn(extras.SEARCH_URL, [c[0] for c in self.calls], "pas de recherche (100 unités) quand la vidéo passe")

    def test_blocked_official_video_replaced_by_french_broadcaster(self):
        search = [
            ("AAAAAAAAAA1", "Heat - Clippers | NBA 2K27 simulation", "beIN SPORTS France"),
            ("AAAAAAAAAA2", "Résumé Heat - Clippers", "Une chaîne de fan"),
            ("AAAAAAAAAA3", "Heat - Clippers : le résumé", "beIN SPORTS France"),
            ("AAAAAAAAAA4", "Heat - Clippers : le résumé", "Prime Video Sport France"),
        ]
        details = {
            self.OFFICIAL: self.detail(blocked=["FR"]),
            "AAAAAAAAAA3": self.detail(allowed=["QA"]),  # pas visible en France non plus
            "AAAAAAAAAA4": self.detail(seconds="PT7M12S"),
        }
        with mock.patch.object(settings, "youtube_key", return_value=("AIzaKEY", "file")), \
                mock.patch.object(net, "youtube_json", side_effect=self.fake_youtube(details, search)):
            data, _ = extras.game_video("0022600100")
            again, _ = extras.game_video("0022600100")
        self.assertTrue(data["blocked"])
        self.assertTrue(data["alternative"])
        self.assertEqual(data["videoId"], "AAAAAAAAAA4")
        self.assertEqual(data["channel"], "Prime Video Sport France")
        self.assertEqual(data["official"]["videoId"], self.OFFICIAL)
        self.assertIn("r%C3%A9sum%C3%A9", data["frSearchUrl"])
        search_call = next(p for u, p in self.calls if u == extras.SEARCH_URL)
        self.assertEqual(search_call["regionCode"], "FR")
        self.assertNotIn("channelId", search_call)
        self.assertEqual(again["videoId"], "AAAAAAAAAA4")
        self.assertEqual(sum(1 for u, _ in self.calls if u == extras.SEARCH_URL), 1, "la recherche est gardée en cache")

    def test_blocked_without_any_french_version(self):
        with mock.patch.object(settings, "youtube_key", return_value=("AIzaKEY", "file")), \
                mock.patch.object(net, "youtube_json", side_effect=self.fake_youtube({self.OFFICIAL: self.detail(blocked=["FR"])})):
            data, _ = extras.game_video("0022600100")
        self.assertTrue(data["blocked"])
        self.assertNotIn("alternative", data)
        self.assertEqual(data["videoId"], self.OFFICIAL)

    def test_reported_by_the_browser_without_key(self):
        with mock.patch.object(settings, "youtube_key", return_value=("", "")), \
                mock.patch.object(extras, "_embeddable", return_value=True):
            before, _ = extras.game_video("0022600100")
            self.assertFalse(before.get("blocked"))
            self.assertFalse(extras.report_blocked("pas un id"))
            self.assertTrue(extras.report_blocked(self.OFFICIAL))
            after, _ = extras.game_video("0022600100")
        self.assertTrue(after["blocked"])
        self.assertFalse(after["configured"])


class TransactionTests(unittest.TestCase):
    def test_french_sentences(self):
        cases = [
            ("Signing", "Oklahoma City Thunder signed forward Dalen Terry to a Rest-of-Season Contract.", "Signe Dalen Terry (ailier), contrat jusqu'à la fin de la saison"),
            ("Waive", "Minnesota Timberwolves waived forward Enrique Freeman.", "Libère Enrique Freeman (ailier)"),
            ("AwardOnWaivers", "Phoenix Suns claimed forward Drew Timme off waivers.", "Récupère Drew Timme (ailier) via les waivers"),
            ("ContractConverted", "Phoenix Suns converted the contract of center Duop Reath to a Two-Way Contract.", "Change le contrat de Duop Reath (pivot) en contrat two-way"),
            ("Trade", "Chicago Bulls received guard Buddy Hield from Charlotte Hornets.", "Reçoit Buddy Hield (arrière) des Hornets"),
            ("Trade", "Utah Jazz received 2028 second round draft pick from Charlotte Hornets.", "Reçoit un choix de 2e tour de draft 2028 des Hornets"),
        ]
        for kind, desc, expected in cases:
            self.assertEqual(extras.transaction_fr(kind, desc), expected)
        self.assertEqual(extras.transaction_fr("Signing", "Something unusual happened"), "")
        self.assertEqual(extras.contract_fr("a three-year contract"), "contrat de 3 ans")


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        settings.init(Path(self.tmp.name) / "settings.json")

    def tearDown(self):
        settings.init(None)
        self.tmp.cleanup()

    def test_save_and_environment_priority(self):
        with mock.patch.dict(os.environ, {settings.ENV_YOUTUBE: ""}):
            self.assertEqual(settings.youtube_key(), ("", ""))
            settings.save({"youtubeKey": "AIzaSyTESTKEY1234567890abcdef"})
            self.assertEqual(settings.youtube_key(), ("AIzaSyTESTKEY1234567890abcdef", "file"))
            self.assertEqual(settings.youtube_status()["hint"], "…cdef")
        with mock.patch.dict(os.environ, {settings.ENV_YOUTUBE: "AIzaENVKEY000000000000000"}):
            self.assertEqual(settings.youtube_key()[1], "env")
        settings.save({"youtubeKey": ""})
        with mock.patch.dict(os.environ, {settings.ENV_YOUTUBE: ""}):
            self.assertFalse(settings.youtube_status()["configured"])


class InvitationAccessTests(unittest.TestCase):
    """Accès sur invitation : tout est fermé, chaque personne reçoit un lien valable une fois."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved_get = net._get
        demo.install()
        nba.init(Cache(Path(cls.tmp.name) / "c.sqlite3"))
        settings.init(Path(cls.tmp.name) / "settings.json")
        cls.key = Path(cls.tmp.name) / "acces.key"
        access.init("protege", cls.key)
        cls.server = make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        cls.opener = urllib.request.build_opener(NoRedirect)

    @classmethod
    def tearDownClass(cls):
        access.init(None, None)
        cls.server.shutdown()
        cls.server.server_close()
        net._get = cls.saved_get
        net.DEMO = False
        settings.init(None)
        nba.CACHE._db.close()
        cls.tmp.cleanup()

    def setUp(self):
        for f in Path(self.tmp.name).glob("acces*"):
            f.unlink()
        access.init("protege", self.key)

    def request(self, path, data=None, cookie=None, headers=None, ua="Mozilla/5.0 (Linux; Android 14) Chrome/131.0 Mobile Safari/537.36"):
        req = urllib.request.Request(self.base + path, data=data, headers={"User-Agent": ua, **(headers or {})})
        if cookie:
            req.add_header("Cookie", cookie)
        try:
            with self.opener.open(req) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def open_link(self, token, **kw):
        """Ouvre le lien (la page d'invitation), puis touche le bouton : seul ce dernier l'utilise."""
        status, headers, body = self.request(f"/acces/{token}", **kw)
        if status != 200:
            return status, None, body
        self.assertIn(b"Ouvrir Parquet sur cet appareil", body)
        status, headers, body = self.request(f"/acces/{token}", data=b"", headers={"Origin": self.base}, **kw)
        cookie = headers.get("Set-Cookie", "").split(";")[0] if status == 303 else None
        return status, cookie, body

    def owner(self):
        status, cookie, _ = self.open_link(access.admin_link_token())
        self.assertEqual(status, 303)
        return cookie

    def admin(self, cookie, payload, origin=None):
        return self.request("/api/acces", data=json.dumps(payload).encode(), cookie=cookie,
                            headers={"Content-Type": "application/json", "Origin": origin or self.base})

    def test_everything_is_closed_and_shows_the_contact(self):
        status, _, body = self.request("/")
        self.assertEqual(status, 401)
        self.assertIn("Accès sur invitation", body.decode())
        self.assertNotIn("password", body.decode(), "plus de champ de code")
        status, _, body = self.request("/api/status")
        self.assertEqual(status, 401)
        self.assertTrue(json.loads(body)["access"])
        self.assertEqual(self.request("/js/app.js")[0], 401)
        self.assertEqual(self.request("/img/icon.svg")[0], 200)
        # L'ancien code partagé ne sert plus à rien.
        self.assertEqual(self.request("/acces", data=b"code=protege", headers={"Content-Type": "application/x-www-form-urlencoded"})[0], 303)
        self.assertEqual(self.request("/api/status", cookie="parquet_acces=nimportequoi")[0], 401)
        # L'adresse de contact choisie par le propriétaire apparaît sur la page fermée.
        owner = self.owner()
        self.assertEqual(self.admin(owner, {"action": "contact", "email": "moi@exemple.fr"})[0], 200)
        body = self.request("/")[2].decode()
        self.assertIn('href="mailto:moi@exemple.fr', body)
        self.assertEqual(self.admin(owner, {"action": "contact", "email": "pas une adresse"})[0], 400)

    def test_owner_link_once_and_owner_only_management(self):
        token = access.admin_link_token()
        status, owner, _ = self.open_link(token, ua="Mozilla/5.0 (Windows NT 10.0) Firefox/133.0")
        self.assertEqual(status, 303)
        self.assertTrue(owner.startswith("parquet_session="))
        self.assertEqual(self.request("/api/status", cookie=owner)[0], 200)
        self.assertEqual(self.open_link(token)[0], 410, "le lien du propriétaire ne marche qu'une fois")
        me = json.loads(self.request("/api/moi", cookie=owner)[2])["data"]
        self.assertTrue(me["admin"])
        over = json.loads(self.request("/api/acces", cookie=owner)[2])["data"]
        self.assertEqual(over["people"][0]["devices"][0]["label"], "Firefox sur Windows")
        self.assertTrue(over["people"][0]["devices"][0]["current"])
        # Un lien de propriétaire trop vieux est refusé.
        old = access.admin_link_token()
        past = time.time() - 31 * 60
        os.utime(Path(self.tmp.name) / "acces-admin.jeton", (past, past))
        self.assertEqual(self.open_link(old)[0], 410)

    def test_invitation_works_once_on_one_device_and_can_be_revoked(self):
        owner = self.owner()
        status, _, body = self.admin(owner, {"action": "add", "name": "  Marie   Curie "})
        self.assertEqual(status, 200)
        data = json.loads(body)["data"]
        link = data["link"]
        self.assertTrue(link.startswith(self.base + "/acces/"))
        token = link.rsplit("/", 1)[1]
        status, marie, _ = self.open_link(token)
        self.assertEqual(status, 303)
        self.assertEqual(self.request("/api/status", cookie=marie)[0], 200)
        # Transmis à quelqu'un d'autre après usage : il ne marche plus.
        status, _, body = self.open_link(token)
        self.assertEqual(status, 410)
        self.assertIn("déjà été utilisé", body.decode())
        # Une invitée ne gère pas les accès, ne change ni la clé YouTube ni les photos de tous.
        self.assertFalse(json.loads(self.request("/api/moi", cookie=marie)[2])["data"]["admin"])
        self.assertEqual(self.admin(marie, {"action": "add", "name": "Copain"})[0], 403)
        self.assertEqual(self.request("/api/acces", cookie=marie)[0], 403)
        key = self.request("/api/settings/youtube", data=json.dumps({"key": ""}).encode(), cookie=marie,
                           headers={"Content-Type": "application/json", "Origin": self.base})
        self.assertEqual(key[0], 403)
        # Le propriétaire retire l'appareil : l'accès est coupé.
        over = json.loads(self.request("/api/acces", cookie=owner)[2])["data"]
        person = next(p for p in over["people"] if p["name"] == "Marie Curie")
        self.assertEqual(len(person["devices"]), 1)
        self.admin(owner, {"action": "remove-device", "person": person["id"], "device": person["devices"][0]["id"]})
        self.assertEqual(self.request("/api/status", cookie=marie)[0], 401)
        # Nouveau lien pour un autre appareil, puis on retire la personne entière.
        token2 = json.loads(self.admin(owner, {"action": "invite", "person": person["id"]})[2])["data"]["link"].rsplit("/", 1)[1]
        _, marie2, _ = self.open_link(token2)
        self.assertEqual(self.request("/api/status", cookie=marie2)[0], 200)
        self.admin(owner, {"action": "remove-person", "person": person["id"]})
        self.assertEqual(self.request("/api/status", cookie=marie2)[0], 401)
        self.assertEqual(self.admin(owner, {"action": "remove-person", "person": over["people"][0]["id"]})[0], 400, "pas le propriétaire")

    def test_expired_and_cancelled_links_and_cross_site_requests(self):
        owner = self.owner()
        data = json.loads(self.admin(owner, {"action": "add", "name": "Paul"})[2])["data"]
        person = next(p for p in data["people"] if p["name"] == "Paul")
        with mock.patch.object(access, "_now", return_value=int(time.time()) + 49 * 3600):
            status, _, body = self.open_link(data["link"].rsplit("/", 1)[1])
        self.assertEqual(status, 410)
        self.assertIn("expiré", body.decode())
        link = json.loads(self.admin(owner, {"action": "invite", "person": person["id"]})[2])["data"]
        pending = next(p for p in link["people"] if p["id"] == person["id"])["invites"][-1]
        self.admin(owner, {"action": "cancel-invite", "person": person["id"], "invite": pending["id"]})
        self.assertEqual(self.open_link(link["link"].rsplit("/", 1)[1])[0], 410)
        self.assertEqual(self.admin(owner, {"action": "add", "name": "Pirate"}, origin="https://autre-site.fr")[0], 403)
        self.assertEqual(self.open_link("../../etc/passwd")[0], 410)

    def test_link_previews_do_not_use_the_invitation(self):
        """Discord, WhatsApp… ouvrent le lien pour l'aperçu : ça ne doit pas le consommer."""
        owner = self.owner()
        link = json.loads(self.admin(owner, {"action": "add", "name": "Hugo Martin"})[2])["data"]["link"]
        token = link.rsplit("/", 1)[1]
        for bot in ("Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)", "WhatsApp/2.23", "facebookexternalhit/1.1"):
            status, headers, body = self.request(f"/acces/{token}", ua=bot)
            self.assertEqual(status, 200)
            self.assertNotIn("Set-Cookie", headers)
            self.assertIn("no-store", headers.get("Cache-Control", ""))
            self.assertIn(b"Bienvenue Hugo", body)
        # Un formulaire envoyé depuis un autre site ne l'utilise pas non plus.
        self.assertEqual(self.request(f"/acces/{token}", data=b"", headers={"Origin": "https://autre-site.fr"})[0], 403)
        status, cookie, _ = self.open_link(token)
        self.assertEqual(status, 303)
        self.assertEqual(self.request("/api/status", cookie=cookie)[0], 200)
        self.assertEqual(self.open_link(token)[0], 410)
        # Le lien du propriétaire aussi.
        admin = access.admin_link_token()
        self.assertEqual(self.request(f"/acces/{admin}", ua="Discordbot/2.0")[0], 200)
        self.assertEqual(self.open_link(admin)[0], 303)

    def test_logout_and_device_labels(self):
        status, headers, _ = self.request("/acces/sortie")
        self.assertEqual(status, 303)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(access.device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) AppleWebKit Version/18.0 Mobile Safari/604.1"), "Safari sur iPhone")
        self.assertEqual(access.device_label("Mozilla/5.0 (Macintosh) Chrome/131.0 Safari/537.36 Edg/131.0"), "Edge sur Mac")
        self.assertEqual(access.device_label(""), "Appareil")

    def test_each_guest_has_their_own_pronostics(self):
        from parquet import pronos

        pronos.init(Path(self.tmp.name) / "pronos.json")
        try:
            owner = self.owner()
            link = json.loads(self.admin(owner, {"action": "add", "name": "Léa"})[2])["data"]["link"]
            _, lea, _ = self.open_link(link.rsplit("/", 1)[1])
            access.allowed("/api/pronos", owner)
            self.assertEqual(pronos._file(), Path(self.tmp.name) / "pronos.json")
            access.allowed("/api/pronos", lea)
            self.assertNotEqual(pronos._file(), Path(self.tmp.name) / "pronos.json")
            self.assertTrue(pronos._file().name.startswith("pronos-"))
        finally:
            pronos.init(None)


def tiny_png(width=4, height=5):
    """Petite image PNG valide, fabriquée sans bibliothèque d'images."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\xff\x7a\x1a" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class PhotoRulesTests(unittest.TestCase):
    def test_who_may_change_photos(self):
        self.assertTrue(photos.may_edit("127.0.0.1", {}, False))
        self.assertTrue(photos.may_edit("192.168.1.30", {}, False))
        self.assertFalse(photos.may_edit("8.8.8.8", {}, False))
        self.assertFalse(photos.may_edit("127.0.0.1", {"CF-Connecting-IP": "203.0.113.9"}, False))
        # Avec un code d'accès, celui qui l'a tapé peut le faire de partout.
        self.assertTrue(photos.may_edit("127.0.0.1", {"CF-Connecting-IP": "203.0.113.9"}, True, True))
        self.assertFalse(photos.may_edit("127.0.0.1", {}, True, False), "accès sur invitation : seulement le propriétaire")

    def test_image_kind_comes_from_content(self):
        self.assertEqual(photos.kind_of(tiny_png()), "png")
        self.assertEqual(photos.kind_of(b"\xff\xd8\xff\xe0rest"), "jpg")
        self.assertEqual(photos.kind_of(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "webp")
        self.assertIsNone(photos.kind_of(b"GIF89a"))


class ServerTests(unittest.TestCase):
    """Les nouvelles routes, en mode démo, dans un vrai serveur."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved_get = net._get
        demo.install()
        nba.init(Cache(Path(cls.tmp.name) / "c.sqlite3"))
        settings.init(Path(cls.tmp.name) / "settings.json")
        photos.init(Path(cls.tmp.name) / "photos")
        cls.server = make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        net._get = cls.saved_get
        net.DEMO = False
        settings.init(None)
        nba.CACHE._db.close()
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.load(r)["data"]

    def post(self, body, origin=None):
        req = urllib.request.Request(self.base + "/api/settings/youtube", data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
        if origin:
            req.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_static_files_revalidate_with_etag_and_skip_cdn_cache(self):
        # Une mise à jour doit se voir au rechargement, même sur téléphone et derrière Cloudflare.
        with urllib.request.urlopen(self.base + "/js/app.js") as r:
            etag = r.headers["ETag"]
            self.assertEqual(r.headers["Cache-Control"], "no-cache")
            self.assertEqual(r.headers["Cloudflare-CDN-Cache-Control"], "no-store")
            self.assertTrue(r.read())
        self.assertTrue(etag.startswith('W/"'))
        req = urllib.request.Request(self.base + "/js/app.js", headers={"If-None-Match": etag})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 304)
        req = urllib.request.Request(self.base + "/js/app.js", headers={"If-None-Match": 'W/"ancienne"'})
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.status, 200)

    def test_custom_player_photo_upload_serve_and_remove(self):
        png = tiny_png()

        def post(path, body=b"", headers=None):
            req = urllib.request.Request(self.base + path, data=body, method="POST", headers={"Content-Type": "image/png", **(headers or {})})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as exc:
                return exc.code, json.load(exc)

        # Depuis la machine elle-même : la photo est enregistrée puis servie.
        status, data = post("/api/photos/77", png)
        self.assertEqual(status, 200)
        self.assertIn("77", data["data"]["photos"])
        with urllib.request.urlopen(self.base + "/api/photos") as r:
            self.assertIn("77", json.load(r)["data"]["photos"])
        with urllib.request.urlopen(self.base + "/photos/77") as r:
            self.assertEqual(r.headers["Content-Type"], "image/png")
            self.assertEqual(r.read(), png)
        # Ce qui n'est pas une image est refusé, quel que soit le type annoncé.
        status, data = post("/api/photos/77", b"<script>alert(1)</script>")
        self.assertEqual(status, 400)
        # Venu d'Internet (tunnel) sans code d'accès : interdit, la photo reste.
        status, data = post("/api/photos/77", png, {"X-Forwarded-Proto": "https", "CF-Connecting-IP": "203.0.113.9"})
        self.assertEqual(status, 403)
        self.assertIn("code", data["error"])
        # Un autre site ne peut pas changer les photos.
        status, _ = post("/api/photos/77", png, {"Origin": "https://ailleurs.example"})
        self.assertEqual(status, 403)
        # Retour à la photo officielle.
        status, data = post("/api/photos/77/supprimer")
        self.assertEqual(status, 200)
        self.assertNotIn("77", data["data"]["photos"])
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + "/photos/77")
        self.assertEqual(ctx.exception.code, 404)

    def test_public_address_is_always_https(self):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(NoRedirect)

        def fetch(path, headers, method="GET"):
            req = urllib.request.Request(self.base + path, headers=headers, method=method, data=b"{}" if method == "POST" else None)
            try:
                with opener.open(req) as r:
                    return r.status, r.headers
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers

        # Ouvert en http:// via Cloudflare : renvoi permanent vers la même page en https://.
        status, headers = fetch("/#/match/1?x=1", {"Host": "parquet-nba.fr", "X-Forwarded-Proto": "http"})
        self.assertEqual(status, 301)
        self.assertEqual(headers["Location"], "https://parquet-nba.fr/")
        status, headers = fetch("/api/sante?a=b", {"Host": "parquet-nba.fr", "CF-Visitor": '{"scheme":"http"}'})
        self.assertEqual((status, headers["Location"]), (301, "https://parquet-nba.fr/api/sante?a=b"))
        status, headers = fetch("/api/push/test", {"Host": "parquet-nba.fr", "X-Forwarded-Proto": "http"}, "POST")
        self.assertEqual(status, 308)
        # En https : la page, avec l'ordre de ne plus passer par http.
        status, headers = fetch("/api/sante", {"Host": "parquet-nba.fr", "X-Forwarded-Proto": "https"})
        self.assertEqual(status, 200)
        self.assertIn("max-age=", headers["Strict-Transport-Security"])
        # Réseau local (pas de tunnel) ou adresse IP : rien ne change.
        status, headers = fetch("/api/sante", {})
        self.assertEqual(status, 200)
        self.assertIsNone(headers["Strict-Transport-Security"])
        status, _ = fetch("/api/sante", {"Host": "192.168.1.20:8765", "X-Forwarded-Proto": "http"})
        self.assertEqual(status, 200)

    def test_game_extras_and_events(self):
        data = self.get("/api/game/0012600050/extras")
        self.assertTrue(data["page"]["recap"]["title"].startswith("Game Recap"))
        self.assertEqual(len(data["page"]["moments"]), 5)
        self.assertEqual({e["kind"] for e in data["events"]}, {"technical", "challenge", "flagrant"})

    def test_video_search_without_key(self):
        data = self.get("/api/game/0012600050/video")
        self.assertFalse(data["found"])
        self.assertFalse(data["configured"])
        self.assertIn("youtube.com/results", data["searchUrl"])

    def test_injuries_and_transactions(self):
        inj = self.get("/api/injuries")
        self.assertTrue(inj["games"])
        player = next(p for g in inj["games"] for t in g["teams"] for p in t["players"])
        self.assertIn(player["statusFr"], ("Forfait", "Peu probable", "Incertain", "Probable"))
        game = next(g for g in inj["games"] if g["gameId"])
        self.assertEqual([g["gameId"] for g in self.get(f"/api/injuries?game={game['gameId']}")["games"]], [game["gameId"]])
        moves = self.get("/api/transactions?days=0&type=Trade")
        self.assertTrue(moves["items"])
        self.assertTrue(all(m["type"] == "Trade" for m in moves["items"]))

    def test_settings_post_is_protected(self):
        status, body = self.post({"key": "AIzaSyTESTKEY1234567890abcdef"}, origin="http://evil.example")
        self.assertEqual(status, 403)
        status, body = self.post({"key": "pas une clé !"})
        self.assertEqual(status, 400)
        status, body = self.post({"key": ""})
        self.assertEqual(status, 200)
        self.assertFalse(body["data"]["youtube"]["configured"])


    def test_blocked_video_report(self):
        def send(body, origin=None):
            headers = {"Content-Type": "application/json"}
            if origin:
                headers["Origin"] = origin
            req = urllib.request.Request(self.base + "/api/video/bloquee", data=json.dumps(body).encode(), method="POST", headers=headers)
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status
            except urllib.error.HTTPError as exc:
                return exc.code

        self.assertEqual(send({"videoId": "qz1LM3gsHNw"}, origin="http://evil.example"), 403)
        self.assertEqual(send({"videoId": "../etc"}), 400)
        self.assertEqual(send({"videoId": "qz1LM3gsHNw"}), 200)
        self.assertIn("qz1LM3gsHNw", extras.reported_blocked())

    def test_agenda_subscription_for_several_teams(self):
        link = self.get("/api/agenda/lien?equipes=1610612747,1610612759,999")
        self.assertEqual(link["teams"], [1610612747, 1610612759])
        with urllib.request.urlopen(self.base + link["path"]) as r:
            self.assertTrue(r.headers["Content-Type"].startswith("text/calendar"))
            body = r.read().decode()
        self.assertIn("X-WR-CALNAME:NBA · Lakers\\, Spurs", body)
        self.assertIn("REFRESH-INTERVAL", body)
        self.assertTrue(any(x in body for x in ("LAL @", "@ LAL")) and any(x in body for x in ("SAS @", "@ SAS")))
        self.assertIn(self.base.split("//")[1], body, "lien vers ce Parquet, pas localhost")
        # Jeton faux, ou jeton d'une autre liste d'équipes : refusé.
        bad = link["path"].replace(link["path"].split("/")[2], "0" * 20)
        other = link["path"].replace("1610612759", "1610612738")
        for path in (bad, other):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(self.base + path)
            self.assertEqual(ctx.exception.code, 404)

if __name__ == "__main__":
    unittest.main()


class InjuryDetailsTests(unittest.TestCase):
    """Détails des blessures (ESPN / RotoWire) : lecture, traduction, rattachement au joueur."""

    PAYLOAD = {"injuries": [{"displayName": "Atlanta Hawks", "injuries": [
        {"status": "Out", "date": "2026-12-07T16:08Z", "athlete": {"displayName": "Luguentz Dort"},
         "shortComment": "Dort (shoulder) will be re-evaluated in 7-to-10 days.", "longComment": "Dort sprained the AC joint in his left shoulder.",
         "details": {"type": "Shoulder", "location": "Arm", "side": "Left", "detail": "Sprain", "returnDate": "2026-12-17"}},
        {"status": "Day-To-Day", "date": "2026-12-06T10:00Z", "athlete": {"displayName": "Inconnu Total"}, "details": {}},
        {"status": "Out", "date": "2026-11-17T21:16Z", "athlete": {"displayName": "Asa Newell"},
         "shortComment": "Newell underwent surgery and will be re-evaluated in approximately four months.",
         "details": {"type": "Toe", "side": "Left", "returnDate": "2027-03-17"}},
    ]}]}

    def test_parse_translate_and_match(self):
        lookup = {"luguentz dort": (1629652, 1610612760), "asa newell": (1642851, 1610612737)}
        out = extras.parse_espn_injuries(self.PAYLOAD, lookup)
        self.assertEqual(set(out), {"1629652", "1642851"}, "joueur inconnu de l'index ignoré")
        dort = out["1629652"]
        self.assertEqual(dort["teamId"], 1610612737, "équipe d'après ESPN (la plus récente)")
        self.assertEqual((dort["statusFr"], dort["level"]), ("Forfait", 0))
        self.assertEqual(dort["injury"], "Épaule gauche : entorse")
        self.assertEqual(dort["returnDate"], "2026-12-17")
        self.assertEqual(dort["commentFr"], "Sera réévalué dans 7 à 10 jours.")
        self.assertEqual(dort["updated"], "2026-12-07")
        newell = out["1642851"]
        self.assertEqual(newell["injury"], "Orteil gauche")
        self.assertEqual(newell["commentFr"], "Il a été opéré. Sera réévalué dans 4 mois.")

    def test_comment_fr_patterns(self):
        self.assertEqual(extras.comment_fr("Tatum (Achilles) is out for the season."), "Saison terminée.")
        self.assertEqual(extras.comment_fr("He is expected to miss two to three weeks."), "Absence prévue : 2 à 3 semaines.")
        self.assertEqual(extras.comment_fr("X (ankle) is day-to-day."), "Au jour le jour.")
        self.assertEqual(extras.comment_fr("Y will be a game-time decision."), "Décision au dernier moment.")
        self.assertEqual(extras.comment_fr("Nothing useful here."), "")

    def test_player_status_without_official_report(self):
        from parquet import player_news

        detail = {"id": 7, "name": "X", "teamId": 1, "status": "Out", "statusFr": "Forfait", "level": 0, "injury": "Genou droit : déchirure", "returnDate": "2027-03-01"}
        with mock.patch.object(extras, "injury_details", return_value={"7": detail}), mock.patch.object(player_news, "_official_status", return_value=None):
            st = player_news.injury_status(7)
        self.assertEqual((st["statusFr"], st["reason"], st["details"]["returnDate"]), ("Forfait", "Genou droit : déchirure", "2027-03-01"))
        with mock.patch.object(extras, "injury_details", return_value={}), mock.patch.object(player_news, "_official_status", return_value=None):
            self.assertIsNone(player_news.injury_status(7))

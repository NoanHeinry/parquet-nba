"""Tests d'interface : un vrai navigateur (Chromium, via Playwright) parcourt l'application en mode démo.

Prérequis : pip install playwright && python -m playwright install chromium
Lancer : python -m unittest tests.test_ui -v
Les tests sont ignorés si Playwright n'est pas installé.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - dépend de l'environnement
    sync_playwright = None

from parquet import demo, games, nba, net, photos, pronos
from parquet.cache import Cache
from parquet.server import make_server
from tests.test_extras import tiny_png

STAR = demo.STAR
PLACEHOLDER = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="5" fill="#8592a6"/></svg>'
# Photo en pied de remplacement, aux dimensions des photos « silos » (440 × 700).
FULL_BODY = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="440" height="700" viewBox="0 0 440 700">'
    '<circle cx="220" cy="80" r="56" fill="#8592a6"/><rect x="150" y="150" width="140" height="300" fill="#8592a6"/>'
    '<rect x="160" y="440" width="50" height="250" fill="#8592a6"/><rect x="230" y="440" width="50" height="250" fill="#8592a6"/></svg>'
)
BUST = '<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="760" viewBox="0 0 1040 760"><circle cx="520" cy="300" r="200" fill="#8592a6"/></svg>'


@unittest.skipIf(sync_playwright is None, "Playwright n'est pas installé")
class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved_get = net._get
        demo.install()
        nba.init(Cache(Path(cls.tmp.name) / "ui.sqlite3"))
        photos.init(Path(cls.tmp.name) / "photos")
        pronos.init(Path(cls.tmp.name) / "pronos.json")
        games.reset()
        games.franchises_by_player(wait=True)  # les jeux trouvent les données prêtes
        cls.server = make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

        cls.pw = sync_playwright().start()
        executable = os.environ.get("PARQUET_CHROMIUM") or None
        cls.browser = cls.pw.chromium.launch(executable_path=executable, args=["--no-sandbox"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()
        net._get = cls.saved_get
        net.DEMO = False
        nba.CACHE._db.close()
        cls.tmp.cleanup()

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        # Pas d'accès à NBA.com pendant les tests : logos et photos remplacés par une pastille.
        self.context.route("https://cdn.nba.com/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=PLACEHOLDER))
        # Photos en pied : un seul joueur (Zacharie Weiss en démo) en a une.
        self.context.route(
            "https://ak-static.cms.nba.com/**",
            lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=PLACEHOLDER)
            if route.request.url.endswith("/1722532.png")
            else route.fulfill(status=404, body=""),
        )
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [], "erreurs JavaScript dans la page")

    def get_json(self, path):
        with urllib.request.urlopen(self.base.rstrip("/") + path) as r:
            return json.load(r)["data"]

    def fav_key(self):
        import re as _re

        src = (Path(__file__).resolve().parent.parent / "web" / "js" / "components.js").read_text(encoding="utf-8")
        return _re.search(r'const FAV_KEY = "([^"]+)"', src).group(1)

    def open(self, hash_: str):
        self.page.goto(self.base + hash_)
        self.page.wait_for_load_state("networkidle")
        self.page.wait_for_selector("main > :not(.state):not(.visually-hidden)", timeout=10000)

    def test_home_shows_games_recap_and_demo_banner(self):
        self.open("#/")
        self.assertEqual(self.page.locator(".game-tile").count(), 5)
        self.assertEqual(self.page.locator(".recap").get_attribute("aria-label"), "Cette nuit en NBA")
        self.page.wait_for_selector(".night-num")
        # Accueil sans en-tête : la scène du joueur du match ouvre la page.
        self.assertFalse(self.page.locator(".topbar").is_visible())
        self.assertIn("Jolivet", self.page.text_content(".stage-name"))
        self.assertTrue(self.page.locator(".demo-banner").is_visible())
        self.assertTrue(self.page.locator("a[href='#/multi']").is_visible())

    def test_share_result_card_and_push_options(self):
        self.open("#/match/0012600050")
        self.page.click("text=Partager le résultat")
        self.page.wait_for_selector(".share-preview", timeout=15000)
        size = self.page.evaluate("new Promise(r => { const i = document.querySelector('.share-preview'); const go = () => r([i.naturalWidth, i.naturalHeight]); i.complete ? go() : i.onload = go; })")
        self.assertEqual(size, [1080, 1350])
        self.assertTrue(self.page.locator(".share-actions a[download]").get_attribute("download").startswith("parquet-MIA-BKN-"))
        self.page.keyboard.press("Escape")
        self.assertEqual(self.page.locator(".share-overlay").count(), 0)
        # Le panneau des alertes (dans le menu) propose les nouvelles alertes (performances, serveur).
        self.page.click(".menu-fab")
        self.page.click("#notif-toggle")
        panel = self.page.text_content(".notif-panel")
        self.assertIn("Grosses performances", panel)
        with urllib.request.urlopen(self.base + "api/push/cle") as r:
            self.assertIn("available", json.load(r)["data"])

    def test_push_subscription_flow_end_to_end(self):
        """App → serveur → service de notification : l'abonnement et l'envoi de test, de bout en bout.
        Le navigateur de test n'a pas de vrai service de notification : son abonnement est simulé avec
        les clés d'un faux appareil, et le message reçu est déchiffré avec la clé privée de cet appareil."""
        from parquet import push
        from tests.test_push import Device, FakePushService

        service = FakePushService()
        push.STORE = push.Store(Path(self.tmp.name) / "push-ui")
        try:
            device = Device(f"{service.base}/navigateur")
            self.page.add_init_script(
                """
                (() => {
                  const sub = SUB;
                  let current = null;
                  Object.defineProperty(Notification, "permission", { get: () => "granted" });
                  Notification.requestPermission = async () => "granted";
                  const pushManager = {
                    getSubscription: async () => current,
                    subscribe: async (opts) => (current = {
                      endpoint: sub.endpoint,
                      options: opts,
                      toJSON: () => sub,
                      unsubscribe: async () => { current = null; return true; },
                    }),
                  };
                  Object.defineProperty(navigator, "serviceWorker", { value: { ready: Promise.resolve({ pushManager, showNotification: async () => {} }), register: async () => ({}), controller: null, addEventListener() {} } });
                  window.PushManager = window.PushManager || function () {};
                  localStorage.setItem("parquet-favorites", JSON.stringify([1610612748]));
                })();
                """.replace("SUB", json.dumps(device.subscription))
            )
            self.open("#/classement")
            self.page.click(".menu-fab")
            self.page.click("#notif-toggle")
            self.page.click(".notif-panel .main-opt input")
            self.page.wait_for_function("document.querySelector('.notif-panel [role=status]')?.textContent.includes('même quand Parquet est fermé')", timeout=15000)
            subs = list(push.STORE.subs.values())
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0]["prefs"]["teams"], [1610612748])
            self.assertFalse(subs[0]["prefs"]["finalAll"])
            # Option « score final de tous les matchs » : transmise au serveur dès qu'on la coche.
            self.page.click(".notif-panel label:has-text('Score final de tous les matchs') input")
            self.page.wait_for_function("1", timeout=1000)
            for _ in range(50):
                if list(push.STORE.subs.values())[0]["prefs"]["finalAll"]:
                    break
                self.page.wait_for_timeout(100)
            self.assertTrue(list(push.STORE.subs.values())[0]["prefs"]["finalAll"])
            self.page.click("text=Envoyer une notification test")
            self.page.wait_for_function("document.querySelector('.notif-panel [role=status]')?.textContent.includes('Envoyée par le serveur')", timeout=15000)
            _path, _headers, body = service.received[-1]
            self.assertEqual(device.decrypt(body)["title"], "Parquet : notifications activées")
            # Désactiver les alertes désabonne l'appareil côté serveur.
            self.page.click(".notif-panel .main-opt input")
            self.page.wait_for_function("document.querySelector('.notif-panel .main-opt input').checked === false")
            self.page.wait_for_timeout(500)
            self.assertEqual(push.STORE.subs, {})
        finally:
            push.STORE = None
            service.close()

    def test_phone_layout_of_home_tiles_match_header_and_titles(self):
        """Téléphone (390 px) : tuiles à venir sur une ligne, en-tête de match sans chevauchement,
        titre d'affiche sur une seule ligne, bouton du menu qui s'efface en descendant."""
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.open("#/")
        tops = self.page.evaluate("""() => { const t = document.querySelector('.home-games .game-tile.is-upcoming');
            return ['.tile-team.away', '.tile-time', '.tile-team.home'].map((s) => Math.round(t.querySelector(s).getBoundingClientRect().top)); }""")
        self.assertLess(max(tops) - min(tops), 30, f"tuile à venir en désordre : {tops}")
        self.page.evaluate("window.scrollTo(0, 1500)")
        self.page.wait_for_timeout(500)
        self.assertTrue(self.page.evaluate("document.documentElement.classList.contains('fab-away')"))
        self.page.evaluate("window.scrollTo(0, 1000)")
        self.page.wait_for_timeout(500)
        self.assertFalse(self.page.evaluate("document.documentElement.classList.contains('fab-away')"))

        self.open("#/match/0012600051")
        # Score ou heure du coup d'envoi selon l'heure du jour (démo) : on vérifie le bloc central présent.
        self.page.wait_for_selector(".sb-team.away .nick")
        self.page.wait_for_selector(".sb-scores, .sb-time")
        overlap = self.page.evaluate("""() => { const a = document.querySelector('.sb-team.away .nick').getBoundingClientRect();
            const s = document.querySelector('.sb-scores, .sb-time').getBoundingClientRect();
            return !(a.bottom <= s.top || a.top >= s.bottom || a.right <= s.left || a.left >= s.right); }""")
        self.assertFalse(overlap, "le nom de l'équipe chevauche le score")

        self.open("#/jeu")
        self.page.wait_for_timeout(600)
        lines = self.page.evaluate("""() => { const t = document.querySelector('.poster-title .sn-in'); return t.getClientRects().length; }""")
        self.assertEqual(lines, 1, "« Qui est-ce ? » passe à la ligne")

    def test_phone_box_score_cards_team_switch_and_table(self):
        """Téléphone : box score en lignes lisibles, une équipe à la fois, tableau complet au choix."""
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.open("#/match/0012600050")
        self.page.click('[role="tab"][data-tab="box"]')
        self.page.wait_for_selector(".box-side[data-side='away'] .bc-row")
        visible = lambda sel: self.page.locator(sel).first.is_visible()  # noqa: E731
        self.assertGreaterEqual(self.page.locator(".box-side[data-side='away'] .bc-row").count(), 5)
        self.assertFalse(visible(".box-side[data-side='home']"))
        self.assertFalse(visible(".box-side[data-side='away'] .stat-table"))
        # Rien ne déborde de l'écran en largeur.
        width = self.page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(width, 390)
        # Autre équipe.
        self.page.locator(".box-switch .segmented").nth(0).locator("button").nth(1).click()
        self.assertTrue(visible(".box-side[data-side='home'] .bc-row"))
        self.assertFalse(visible(".box-side[data-side='away']"))
        # Vue tableau, retenue pour la prochaine fois.
        self.page.locator(".box-switch .segmented").nth(1).locator("button").nth(1).click()
        self.assertTrue(visible(".box-side[data-side='home'] .stat-table"))
        self.assertFalse(visible(".box-side[data-side='home'] .box-cards"))
        self.assertEqual(self.page.evaluate("localStorage.getItem('parquet-box-vue')"), "tableau")

    def test_phone_alerts_panel_is_a_full_width_sheet_over_the_menu(self):
        """Téléphone : le panneau des alertes prend toute la largeur, au-dessus du menu, sans dépasser l'écran."""
        for width, height in ((390, 844), (360, 640)):
            self.page.set_viewport_size({"width": width, "height": height})
            self.open("#/")
            self.page.reload()  # repart d'une page neuve à chaque taille
            self.page.wait_for_selector(".menu-fab")
            self.page.click(".menu-fab")
            self.page.click("#notif-toggle")
            self.page.wait_for_selector(".notif-panel")
            self.page.wait_for_timeout(300)
            box = self.page.evaluate("""() => { const r = document.querySelector('.notif-panel').getBoundingClientRect();
                return { top: r.top, bottom: r.bottom, w: r.width, page: document.documentElement.clientWidth }; }""")
            self.assertGreaterEqual(box["w"], width * 0.85)  # il faisait 66 px de large
            self.assertGreaterEqual(box["top"], 0)
            self.assertLessEqual(box["bottom"], height)
            # Rien du menu ne passe par-dessus : chaque option est bien le premier plan à son endroit.
            covered = self.page.evaluate("""() => [...document.querySelectorAll('.notif-panel .notif-opt')].filter((el) => {
                const r = el.getBoundingClientRect(); if (r.bottom > innerHeight || r.top < 0) return false;
                const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                return !el.closest('.notif-panel').contains(hit); }).length""")
            self.assertEqual(covered, 0)

    def test_video_blocked_in_france_offers_a_french_search(self):
        """Résumé de la NBA bloqué en France : le lecteur le signale, Parquet propose une version française."""
        reports = []
        video = {"found": True, "configured": False, "status": 3, "region": "FR", "videoId": "qz1LM3gsHNw", "title": "HEAT at CLIPPERS | FULL GAME HIGHLIGHTS",
                 "url": "https://www.youtube.com/watch?v=qz1LM3gsHNw", "embeddable": True, "searchUrl": "https://www.youtube.com/results?search_query=x",
                 "frSearchUrl": "https://www.youtube.com/results?search_query=r%C3%A9sum%C3%A9+Heat+Clippers+NBA"}
        self.page.route("**/api/game/0012600050/video", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": video, "meta": {}})))
        self.page.route("**/api/video/bloquee", lambda route: (reports.append(route.request.post_data_json), route.fulfill(status=200, content_type="application/json", body='{"data":{"ok":true}}')))
        self.page.route("https://i.ytimg.com/**", lambda route: route.fulfill(status=404, body=""))
        # Faux lecteur YouTube qui répond comme le vrai à une vidéo bloquée dans le pays (erreur 150).
        player = """<script>addEventListener('message', (e) => { const d = JSON.parse(e.data);
          if (d.event === 'listening') parent.postMessage(JSON.stringify({event: 'onError', info: 150, channel: 'widget'}), '*'); });</script>"""
        self.page.route("https://www.youtube-nocookie.com/embed/**", lambda route: route.fulfill(status=200, content_type="text/html", body=player))
        self.open("#/match/0012600050")
        self.page.click('[role="tab"][data-tab="videos"]')
        self.page.click(".video-main .yt-lite")
        self.page.wait_for_selector(".video-main .yt-blocked")
        self.assertIn("bloqué en France", self.page.inner_text(".video-main .yt-blocked"))
        # Le résumé officiel de NBA.com passe en premier, une seule fois sur la page.
        self.assertIn("nba.com", self.page.get_attribute(".video-main .yt-blocked a.btn.primary", "href"))
        self.assertIn("r%C3%A9sum%C3%A9", self.page.locator(".video-main .yt-blocked a.btn", has_text="français").get_attribute("href"))

        self.assertIn("#/etat", self.page.get_attribute(".video-main .yt-hint a", "href"))
        self.page.wait_for_timeout(300)
        self.assertEqual(reports, [{"videoId": "qz1LM3gsHNw"}])
        # Déjà connue comme bloquée : plus de lecteur, directement l'explication.
        video["blocked"] = True
        self.page.reload()
        self.page.click('[role="tab"][data-tab="videos"]')
        self.page.wait_for_selector(".video-main .yt-blocked.has-recap")
        self.assertEqual(self.page.locator(".video-main .yt-lite").count(), 0)
        self.page.wait_for_selector(".moments")
        self.assertEqual(self.page.locator(".nba-recap").count(), 0, "le résumé NBA.com n'apparaît qu'une fois")

    def test_pronostics_pick_margin_lock_and_summary(self):
        """Pronostics : choisir un vainqueur et l'écart avant le coup d'envoi, retrouvés après rechargement."""
        self.open("#/pronos")
        self.page.wait_for_selector(".pr-game")
        # Match terminé ou en cours : verrouillé.
        self.assertTrue(self.page.locator(".pr-game.is-locked .pr-team").first.is_disabled())
        card = self.page.locator(".pr-game.is-open").first
        card.locator(".pr-team").nth(1).click()
        card.locator(".pr-margins .chip").nth(2).click()
        self.page.wait_for_timeout(500)
        self.assertEqual(card.locator(".pr-team.is-picked").count(), 1)
        self.page.reload()
        self.page.wait_for_selector(".pr-game.has-pick")
        card = self.page.locator(".pr-game.is-open").first
        self.assertEqual(card.locator(".pr-team").nth(1).get_attribute("aria-pressed"), "true")
        self.assertEqual(card.locator(".pr-margins .chip").nth(2).get_attribute("aria-pressed"), "true")
        self.page.wait_for_selector(".pr-summary")
        self.assertIn("attend son résultat", self.page.inner_text(".pr-sum-sec"))
        # Changer de jour : la veille s'affiche bien (et pas encore aujourd'hui).
        today = self.page.inner_text(".pr-nav strong")
        self.page.click(".pr-nav a >> nth=0")
        self.page.wait_for_function(f"document.querySelector('.pr-nav strong')?.textContent !== {json.dumps(today)}")
        self.assertRegex(self.page.url, r"#/pronos/\d{4}-\d{2}-\d{2}$")
        self.page.go_back()
        self.page.wait_for_function(f"document.querySelector('.pr-nav strong')?.textContent === {json.dumps(today)}")
        card = self.page.locator(".pr-game.is-open").first
        # Retirer le pronostic : on touche à nouveau l'équipe choisie.
        card.locator(".pr-team").nth(1).click()
        self.page.wait_for_timeout(400)
        self.assertEqual(self.page.locator(".pr-game.has-pick").count(), 0)
        self.assertEqual(self.errors, [])

    def test_games_grid_mystery_draft(self):
        """Jeux : la grille (bonne et mauvaise réponse), le parcours (trouvé), la draft (note finale)."""
        self.open("#/jeux")
        self.assertEqual(self.page.locator(".gm-card").count(), 6)
        api = lambda path: self.page.evaluate(f"async () => (await (await fetch('/api{path}')).json()).data")  # noqa: E731
        idx = api("/players/index")
        names = {r[0]: f"{r[1]} {r[2]}" for r in idx["rows"]}

        # La grille : une bonne réponse remplit la case, une mauvaise coûte un essai.
        self.open("#/jeux/grille")
        self.page.wait_for_selector(".gr-board")
        g = api("/jeux/grille")
        good = g["cells"][0][0][0][0]  # (la démo a beaucoup d'homonymes : la grille accepte le nom)
        self.page.locator(".gr-cell").first.click()
        self.page.fill(".gm-input", names[good])
        self.page.wait_for_selector(".gm-suggest li")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".gr-cell.is-ok")
        self.assertEqual(self.page.locator(".gm-sheet").count(), 0)
        valid = {names.get(pid) for pid, _ in g["cells"][0][1]}
        wrong = next(pid for pid in names if names[pid] not in valid and names[pid] != names[good])
        self.page.locator("button.gr-cell").first.click()
        self.page.fill(".gm-input", names[wrong])
        self.page.wait_for_selector(".gm-suggest li")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".gr-miss")
        self.assertIn("16 essais restants", self.page.inner_text(".gm-sheet"))  # mode Normal par défaut : 18 essais
        # Indices : carrière, puis origine, puis initiales ; le compteur baisse.
        self.page.get_by_role("button", name="Un indice").click()
        self.page.wait_for_selector(".gr-hint")
        self.page.get_by_role("button", name="Un autre indice").click()
        self.page.get_by_role("button", name="Un autre indice").click()
        self.assertEqual(self.page.locator(".gr-hint").count(), 3)
        self.assertIn("lettres", self.page.inner_text(".gr-hint >> nth=2"))
        self.assertIn("3 indices en réserve", self.page.inner_text(".gm-sheet"))
        self.assertEqual(self.page.get_by_role("button", name="Un autre indice").count(), 0)
        self.assertEqual(self.page.get_by_role("button", name="Révéler la case").count(), 0, "pas de révélation en Normal")
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector(".gr-cell.has-hint")
        self.page.reload()
        self.page.wait_for_selector(".gr-cell.is-ok")  # la partie du jour est retenue
        # Changer de mode en cours de partie : il faut recommencer. En Facile, on peut révéler une case.
        self.page.locator(".gr-mode .segmented button", has_text="Facile").click()
        self.page.get_by_role("button", name="Recommencer en Facile").click()
        self.assertEqual(self.page.locator(".gr-cell.is-ok").count(), 0)
        self.assertIn("erreur", self.page.inner_text(".gr-status"))
        self.page.locator("button.gr-cell").first.click()
        self.page.get_by_role("button", name="Révéler la case").click()
        self.page.wait_for_selector(".gr-cell.is-revealed")
        self.page.get_by_role("button", name="Abandonner et voir les réponses").click()
        self.page.wait_for_selector(".gr-end")
        self.assertEqual(self.page.locator(".gr-cell.is-ok").count(), 9)
        self.page.locator(".gr-mode .segmented button", has_text="Expert").click()
        self.page.get_by_role("button", name="Recommencer en Expert").click()
        self.assertIn("9 essais restants", self.page.inner_text(".gr-status"))
        self.assertNotIn("indice", self.page.inner_text(".gr-status"))
        self.assertNotIn("null", self.page.inner_text(".gr-status"))
        # Abandon en Expert : la grille se remplit des réponses les plus évidentes, toutes différentes.
        self.page.locator("button.gr-cell").first.click()
        self.page.fill(".gm-input", names[good])
        self.page.wait_for_selector(".gm-suggest li")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".gr-cell.is-ok")
        self.page.get_by_role("button", name="Abandonner et voir les réponses").click()
        self.page.wait_for_selector(".gr-end")
        self.assertEqual(self.page.locator(".gr-cell.is-ok").count(), 1)
        self.assertEqual(self.page.locator(".gr-cell.is-answer").count(), 8)
        hrefs = [a.get_attribute("href") for a in self.page.locator("a.gr-cell").all()]
        self.assertEqual(len(set(hrefs)), 9, "un joueur différent par case")
        # Partie libre : une autre grille, vierge.
        self.page.get_by_role("link", name="Nouvelle grille").click()
        self.page.wait_for_function("/libre/i.test(document.querySelector('.poster')?.textContent || '')")
        self.assertEqual(self.page.locator(".gr-cell.is-ok").count(), 0)

        # Le parcours : trouvé du premier coup.
        self.open("#/jeux/parcours")
        self.page.wait_for_selector(".my-path li")
        m = api("/jeux/parcours")
        self.assertEqual(self.page.locator(".my-path li").count(), len(m["stints"]))
        self.page.fill(".gm-input", m["name"])
        self.page.wait_for_selector(".gm-suggest li")
        self.page.locator(".gm-suggest li", has_text=m["name"]).first.dispatch_event("pointerdown")
        self.page.wait_for_selector(".my-answer.is-won")

        # La draft : 5 choix, puis la note.
        self.open("#/jeux/draft/test")
        for _ in range(5):
            self.page.locator(".dg-player").first.click()
        self.page.wait_for_selector(".dg-grade")
        self.assertEqual(self.page.locator(".dg-line").count(), 5)
        self.assertEqual(self.errors, [])

    def test_race_projection_and_my_team_goal(self):
        """Course aux playoffs en cours de saison : chances simulées et objectif de l'équipe favorite."""
        def patch(route):
            body = route.fetch().json()
            d = body["data"]
            d["fallback"], d["projection"], d["runs"] = False, True, 2000
            for i, r in enumerate(d["conferences"]["East"]):
                r["left"] = 30
                r["proj"] = {"p6": max(0.0, 1 - i * 0.12), "p10": max(0.0, 1 - i * 0.07), "expW": 40 - i, "need6": 47, "need10": 41,
                             "need6More": 47 - r["w"] if 47 - r["w"] > 0 else 0, "need10More": max(0, 41 - r["w"])}
            route.fulfill(json=body)

        self.page.route("**/api/race", patch)
        fav = next(r for r in self.get_json("/api/race")["conferences"]["East"] if r["rank"] == 8)
        self.page.goto(self.base)
        self.page.evaluate(f"localStorage.setItem('{self.fav_key()}', JSON.stringify([{fav['teamId']}]))")
        self.open("#/classement/course")
        self.page.wait_for_selector(".rm-card")
        text = self.page.inner_text(".rm-card")
        self.assertIn("de chances de finir dans le top 6", text)
        self.assertIn("Pour le top 6", text)
        self.assertGreater(self.page.locator(".rr-proj").count(), 10)
        self.assertEqual(self.errors, [])

    def test_injury_details_everywhere(self):
        """Blessures : nature, retour estimé et dernier point médical sur la fiche, la page Infos et l'équipe."""
        all_ = self.get_json("/api/injuries/all")
        self.assertTrue(all_["available"])
        first = all_["teams"][0]["players"][0]
        self.open(f"#/joueur/{first['id']}")
        self.page.wait_for_selector(".inj-banner .inj-details")
        banner = self.page.inner_text(".inj-banner")
        self.assertIn("Retour estimé", banner)
        self.assertIn("RotoWire", banner)
        self.page.click(".inj-en summary")
        self.assertTrue(self.page.locator(".inj-en p[lang=en]").first.is_visible())
        # Infos : la liste de tous les blessés, détails dépliables.
        self.open("#/infos")
        self.page.wait_for_selector(".inj-game")
        self.page.get_by_role("button", name="Tous les blessés (retour estimé)").click()
        self.page.wait_for_selector(".inf-row")
        self.assertEqual(self.page.locator(".inf-row").count(), all_["count"])
        self.page.locator(".inf-more summary").first.click()
        self.assertEqual(self.page.locator(".inf-more[open] .inj-return").count(), 0, "date de retour pas répétée")
        # Équipe : l'infirmerie.
        self.open(f"#/equipe/{all_['teams'][0]['id']}")
        self.page.click('[role="tab"][data-tab="news"]')
        self.page.wait_for_selector(".inf-row")
        self.assertIn("Infirmerie", self.page.inner_text(".team-page, main") if self.page.locator(".team-page").count() else self.page.inner_text("main"))
        self.assertEqual(self.errors, [])

    def test_invitation_access_end_to_end(self):
        """Accès sur invitation : page fermée, lien du propriétaire, invitation d'une personne, lien à usage unique."""
        from parquet import access

        access.init("protege", Path(self.tmp.name) / "acces.key")
        try:
            visitor = self.browser.new_context(service_workers="block")
            v = visitor.new_page()
            v.goto(self.base)
            self.assertIn("ACCÈS SUR INVITATION", v.inner_text("body").upper())
            self.assertEqual(v.locator(".menu-fab").count(), 0, "aucun contenu de l'appli")
            # Le propriétaire ouvre son lien, ajoute son adresse de contact et invite quelqu'un.
            owner = self.browser.new_context(service_workers="block")
            o = owner.new_page()
            o.on("pageerror", lambda e: self.errors.append(str(e)))
            o.goto(self.base + "acces/" + access.admin_link_token())
            o.get_by_role("button", name="Ouvrir Parquet sur cet appareil").click()
            o.wait_for_selector(".menu-fab")
            o.goto(self.base + "#/acces-gestion")
            o.wait_for_selector(".ac-person.is-owner")
            o.fill(".ac-add input[type=email]", "proprio@exemple.fr")
            o.get_by_role("button", name="Enregistrer").click()
            o.wait_for_timeout(300)
            o.fill(".ac-add input[placeholder='Prénom et nom']", "Marie")
            o.get_by_role("button", name="Inviter").click()
            o.wait_for_selector(".ac-link-input")
            link = o.input_value(".ac-link-input")
            self.assertIn("/acces/", link)
            o.click(".menu-fab")
            self.assertTrue(o.get_by_role("link", name="Gérer les accès").is_visible())
            # La page fermée affiche maintenant l'adresse ; le lien ouvre l'appli pour Marie, une seule fois.
            v.reload()
            self.assertIn("proprio@exemple.fr", v.inner_text("body"))
            other_preview = self.browser.new_context(service_workers="block").new_page()
            other_preview.goto(link)  # comme l'aperçu d'une messagerie : rien n'est consommé
            self.assertIn("BIENVENUE MARIE", other_preview.inner_text("body").upper())
            v.goto(link)
            v.get_by_role("button", name="Ouvrir Parquet sur cet appareil").click()
            v.wait_for_selector(".menu-fab")
            v.click(".menu-fab")
            self.assertFalse(v.get_by_role("link", name="Gérer les accès").is_visible())
            other_preview.goto(link)
            self.assertIn("déjà été utilisé", other_preview.inner_text("body"))
            # Le propriétaire voit l'appareil de Marie et peut le retirer.
            o.goto(self.base + "#/acces-gestion")
            o.reload()
            marie = o.locator(".ac-person", has_text="Marie")
            marie.wait_for()
            self.assertEqual(marie.locator(".ac-devices li").count(), 1)
            marie.get_by_role("button", name="Retirer", exact=True).click()
            o.wait_for_timeout(400)
            v.reload()
            self.assertIn("ACCÈS SUR INVITATION", v.inner_text("body").upper())
            self.assertEqual(self.errors, [])
        finally:
            access.init(None, None)

    def test_game_page_tabs_and_flow_chart(self):
        self.open("#/match/0012600050")
        self.page.wait_for_selector(".flow-chart")
        self.page.click('[role="tab"][data-tab="box"]')
        self.assertGreater(self.page.locator(".stat-table tbody tr").count(), 10)
        self.page.click('[role="tab"][data-tab="pbp"]')
        self.page.wait_for_selector(".pbp-row")
        self.page.click('[role="tab"][data-tab="shots"]')
        self.page.wait_for_selector(".court")

    def test_spoiler_mode_hides_scores_and_remembers_reveals(self):
        self.open("#/")
        self.page.click(".menu-fab")
        self.page.click("#spoiler-toggle")
        self.page.wait_for_selector(".recap .spoiler-gate")
        self.assertTrue(self.page.locator(".stage-reveal").is_visible())
        self.assertEqual(self.page.locator(".stage-cutout").count(), 0)
        first = self.page.locator(".game-tile", has=self.page.locator(".tile-reveal-btn")).first
        game_id = first.get_attribute("data-game-id")
        first.locator(".tile-reveal-btn").click()
        # La page est redessinée (comme lors d'une actualisation automatique) : le score reste révélé.
        self.page.evaluate("window.dispatchEvent(new HashChangeEvent('hashchange'))")
        self.page.wait_for_selector(f".game-tile[data-game-id='{game_id}'].is-revealed")
        # Le détail du match reste masqué tant qu'il n'est pas révélé.
        other = "0012600051" if game_id != "0012600051" else "0012600052"
        self.open(f"#/match/{other}")
        self.page.wait_for_selector(".spoiler-gate")
        self.assertEqual(self.page.locator(".stat-table").count(), 0)

    def test_home_stage_and_menu(self):
        self.open("#/matchs/2026-10-13")
        self.page.wait_for_selector(".stage-tab.is-active")
        self.assertEqual(self.page.locator(".stage-tab").count(), 4)
        first = self.page.inner_text(".stage-tab.is-active .st-name")
        # Bandeau des scores : chaque match deux fois, pour boucler sans raccord.
        self.assertEqual(self.page.locator(".ticker .tk-item").count(), 8)
        self.page.click(".stage-arrows .stage-round >> nth=1")
        self.assertNotEqual(self.page.inner_text(".stage-tab.is-active .st-name"), first)
        # L'ancien joueur sort en animation, puis disparaît de la page.
        self.assertEqual(self.page.locator(".stage .slide.is-leaving").count(), 1)
        self.page.wait_for_function("document.querySelectorAll('.stage .slide').length === 1")
        self.assertTrue(self.page.locator(".stage").evaluate("el => el.classList.contains('no-auto')"))
        # Le menu déroulant contient la recherche et les liens ; l'en-tête revient sur les autres pages.
        self.page.click(".menu-fab")
        self.page.wait_for_selector(".menu-panel.is-open #global-search")
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector(".menu-panel", state="hidden")
        self.page.click(".menu-fab")
        self.page.click('.menu-link:has-text("Classement")')
        # Même grammaire sur tout le site : pas de barre, une affiche en tête, le menu flottant.
        self.page.wait_for_selector(".poster .poster-title")
        self.assertIn("Classement", self.page.text_content(".poster-title"))
        self.assertFalse(self.page.locator(".topbar").is_visible())
        self.assertEqual(self.page.locator(".menu-fab").count(), 1)
        self.assertEqual(self.page.locator(".section-index").count(), 0)

    def test_stage_uses_full_body_photo_with_portrait_fallback(self):
        self.open("#/matchs/2026-10-13")
        self.page.wait_for_selector(".stage-tab.is-active")
        layer = ".stage .slide:not(.is-leaving) .cut-layer"
        img = layer + " img"
        # Chaque joueur : la photo en pied s'il en a une, sinon son portrait (jamais de vide).
        seen = set()
        for _ in range(self.page.locator(".stage-tab").count()):
            self.page.wait_for_function(f"document.querySelector('{img}')?.complete")
            src = self.page.get_attribute(img, "src")
            cls = self.page.get_attribute(layer, "class")
            seen.add("full" if "/silos/" in src else "bust")
            if "/silos/" in src:
                self.assertIn("is-full", cls)
            else:
                self.assertIn("/headshots/", src)
                self.assertIn("is-bust", cls)
            self.page.click(".stage-arrows .stage-round >> nth=1")
            self.page.wait_for_function("document.querySelectorAll('.stage .slide').length === 1")
        self.assertEqual(seen, {"full", "bust"})

    def test_player_page_shows_portrait_and_full_body_side_by_side(self):
        self.open("#/matchs/2026-10-13")
        self.page.wait_for_selector(".stage-tab.is-active")
        # Fiche du joueur qui a une photo en pied (voir setUp) : portrait et joueur en pied.
        self.open("#/joueur/1722532")
        self.page.wait_for_selector(".player-poster .pp-face")
        self.page.wait_for_function("document.querySelector('.player-poster .pp-full')?.complete")
        self.assertEqual(self.page.locator(".player-poster .pp-full").count(), 1)
        title = self.page.locator(".player-poster .poster-title").bounding_box()
        card = self.page.locator(".player-poster .pp-card").bounding_box()
        self.assertLessEqual(title["x"] + title["width"], card["x"])  # le nom ne passe pas sous les photos
        # Un joueur sans photo en pied garde son portrait, agrandi.
        self.open("#/joueur/1722981")
        self.page.wait_for_selector(".player-poster .poster-visual.no-full")
        self.assertEqual(self.page.locator(".player-poster .pp-full").count(), 0)
        self.assertTrue(self.page.locator(".player-poster .pp-face").is_visible())

    def test_draft_page_lists_picks_filters_and_switches_view(self):
        self.open("#/draft/2003")
        self.page.wait_for_selector(".draft-row")
        rows = self.page.locator(".draft-row")
        self.assertEqual(rows.count(), 60)
        self.assertEqual(rows.first.locator(".dr-pick").text_content(), "1")
        self.assertEqual([g.text_content().split("30")[0].strip() for g in self.page.locator(".draft-group").all()], ["1er tour", "2e tour"])
        self.assertIn("2003", self.page.locator(".poster-kicker").text_content())
        # Le lien Draft figure dans le menu.
        self.assertEqual(self.page.locator(".menu-link[href='#/draft']").count(), 1)
        # Filtre par tour, puis recherche.
        self.page.click(".draft-tools .chip:text-is('2e tour')")
        self.assertEqual(rows.count(), 30)
        self.assertTrue(all(int(n) > 30 for n in rows.locator(".dr-pick").all_text_contents()))
        self.page.click(".draft-tools .chip:text-is('Tous les tours')")
        name = rows.nth(2).locator(".dr-name").text_content()
        self.page.fill(".dr-search", name.lower())
        self.page.wait_for_function("document.querySelectorAll('.draft-row').length < 60")
        self.assertIn(name, rows.locator(".dr-name").all_text_contents())
        # Année suivante, puis tous les choix d'une équipe depuis une rangée.
        self.page.fill(".dr-search", "")
        self.page.click(".dr-step:has-text('2004')")
        self.page.wait_for_function("document.querySelector('.poster-kicker')?.textContent.includes('2004')")
        self.page.locator(".draft-row a.dr-team").first.click()
        self.page.wait_for_selector(".draft-row .dr-team.is-year")
        self.assertIn("#/draft/equipe/", self.page.url)
        years = [int(g.text_content()[:4]) for g in self.page.locator(".draft-group").all()]
        self.assertEqual(years, sorted(years, reverse=True))
        # Une draft sans joueur passé en NBA s'affiche quand même.
        self.open("#/draft/2026")
        self.page.wait_for_selector(".draft-row")
        self.assertEqual(self.page.locator(".dr-future.is-none").count(), 60)
        self.assertEqual(self.errors, [])

    def test_playoff_race_page(self):
        self.open("#/classement")
        self.page.click(".poster-actions a[href='#/classement/course']")
        self.page.wait_for_selector(".race-row")
        self.assertEqual(self.page.locator(".race-row").count(), 30)
        self.assertEqual(self.page.locator(".race-cut").count(), 4)
        # Saison de démonstration terminée : tout est joué.
        self.assertEqual(self.page.locator(".rr-badge.is-in").count(), 12)
        self.assertEqual(self.page.locator(".rr-badge.is-out").count(), 10)
        self.page.click(".segmented button:has-text('Ouest')")
        self.assertEqual(self.page.locator(".race-row").count(), 15)
        self.assertIn("Conférence Ouest", self.page.text_content(".race-title"))
        self.assertEqual(self.page.locator(".menu-link[href='#/trophees']").count(), 1)

    def test_awards_race_page(self):
        self.open("#/trophees")
        self.page.wait_for_selector(".aw-block")
        self.assertEqual(self.page.locator(".aw-block").count(), 5)
        for key in ("mvp", "roy", "dpoy", "smoy", "mip"):
            self.assertGreater(self.page.locator(f"#trophee-{key} .aw-row").count(), 0, key)
        first = self.page.locator("#trophee-mvp .aw-row").first
        self.assertEqual(first.locator(".aw-share small").text_content(), "100")
        self.assertIn("Favori pour le MVP", self.page.text_content(".poster-meta"))
        self.assertIn("→", self.page.text_content("#trophee-mip .aw-row"))

    def test_records_page(self):
        self.open("#/records")
        self.page.wait_for_selector(".rc-step")
        self.assertEqual(self.page.locator(".rc-step").count(), 3)
        self.assertEqual(self.page.locator(".rc-row").count(), 47)
        self.page.click(".chip:has-text('Contres')")
        self.page.wait_for_function("document.querySelector('.rc-step-val small')?.textContent.includes('contres')")
        self.page.click(".segmented button:has-text('Playoffs')")
        self.page.wait_for_function("document.querySelector('.poster-kicker')?.textContent.includes('playoffs')")
        self.assertEqual(self.page.locator(".menu-link[href='#/records']").count(), 1)

    def test_palmares_page(self):
        self.open("#/trophees")
        self.page.click(".seg-links a[href='#/trophees/palmares']")
        self.page.wait_for_selector(".pl-season")
        # Les saisons arrivent par paquets (la page ne se fige pas) : toutes finissent par être là.
        self.page.wait_for_function("document.querySelectorAll('.pl-season').length >= 80")
        first = self.page.locator(".pl-season").first
        self.assertIn("New York Knicks", first.text_content())
        self.assertIn("Shai Gilgeous-Alexander", first.text_content())
        # Chaque trophée a son icône ; la dernière saison est mise en avant.
        self.assertEqual(first.locator(".pl-aw .trophy-ico").count(), 6)
        self.assertIn("is-latest", first.get_attribute("class"))
        # Saut direct vers une décennie.
        self.page.click(".pl-jump a:text-is('1980s')")
        # Défilement doux : on attend qu'il soit arrivé (plus lent sur les machines de test).
        self.page.wait_for_function("Math.abs(document.getElementById('pl-1980').getBoundingClientRect().top) < 200", timeout=8000)
        self.page.click(".chip:has-text('Titres par franchise')")
        self.page.wait_for_selector(".pl-title-row")
        self.assertIn("18", self.page.locator(".pl-title-row").first.text_content())
        self.assertEqual(self.page.locator(".pl-title-row").first.locator(".pl-cups .trophy-ico").count(), 18)
        self.page.click(".chip:text-is('MVP')")
        self.page.wait_for_selector(".pl-card")
        self.assertIn("6×", self.page.text_content(".pl-most-list"))

    def test_player_season_tab_shot_chart_and_splits(self):
        self.open("#/joueur/1722532")
        self.page.click('[role="tab"][data-tab="season"]')
        self.page.wait_for_selector(".court.heat polygon")
        self.assertGreater(self.page.locator(".court.heat polygon").count(), 30)
        self.assertEqual(self.page.locator(".ps-zone").count(), 7)
        self.page.click(".chip:has-text('Tous les tirs')")
        self.page.wait_for_selector(".court .made")
        groups = self.page.locator(".stat-table tr.group").all_text_contents()
        self.assertEqual(groups[:3], ["Forme", "Lieu", "Résultat"])
        self.assertIn("Par adversaire", groups)
        self.assertIn("2025-26", self.page.locator(".ps-tools select").input_value())

    def test_menu_fits_on_one_screen_and_marks_current_page(self):
        for width, height in ((1366, 768), (390, 740)):
            self.page.set_viewport_size({"width": width, "height": height})
            self.open("#/classement/course")
            self.page.click(".menu-fab")
            self.page.wait_for_selector(".menu-panel.is-open")
            self.page.wait_for_timeout(600)
            overflow = self.page.evaluate("(() => { const p = document.querySelector('.menu-panel'); return p.scrollHeight - p.clientHeight; })()")
            self.assertLessEqual(overflow, 0, f"le menu défile en {width}×{height}")
            self.assertEqual(self.page.locator(".menu-group").count(), 4)
            current = self.page.locator(".menu-link[aria-current]")
            self.assertEqual(current.count(), 1)
            self.assertEqual(current.get_attribute("href"), "#/classement/course")
            # Chaque lien de la barre principale figure dans le menu.
            for href in self.page.locator(".mainnav a").evaluate_all("els => els.map(a => a.getAttribute('href'))"):
                self.assertEqual(self.page.locator(f".menu-panel .menu-link[href='{href}']").count(), 1, href)
            self.page.click("label[for='theme-toggle']")
            self.assertIn(self.page.evaluate("document.documentElement.dataset.theme"), ("light", "dark"))
            self.page.keyboard.press("Escape")

    def test_team_advanced_stats_profile_and_head_to_head(self):
        self.open("#/equipes")
        self.page.click(".seg-links a[href='#/equipes/stats']")
        self.page.wait_for_selector(".eff-map .eff-team")
        self.assertEqual(self.page.locator(".eff-team").count(), 30)
        self.assertEqual(self.page.locator(".stat-table tbody tr").count(), 30)
        self.page.click(".stat-table th[data-sort='def']")
        self.assertIn("1e", self.page.locator(".stat-table tbody tr").first.locator("td").nth(4).text_content())
        self.open("#/equipe/1610612738")
        self.page.click('[role="tab"][data-tab="profile"]')
        self.page.wait_for_selector(".tp-item")
        self.assertEqual(self.page.locator(".tp-item").count(), 8)
        self.assertGreater(self.page.locator(".tp-lineup").count(), 0)
        self.page.select_option(".toolbar select", "1610612747")
        self.page.wait_for_selector(".h2h-game")
        self.assertIn("#/face-a-face/1610612738/1610612747", self.page.url)
        self.assertIn("Celtics", self.page.text_content(".poster-title"))
        self.assertGreater(self.page.locator(".h2h-game").count(), 5)
        self.page.click(".h2h-pick .btn.square")
        self.page.wait_for_function("location.hash === '#/face-a-face/1610612747/1610612738'")


        self.open("#/etat")
        self.page.wait_for_selector("#navigateur .verify-row")
        self.assertGreaterEqual(self.page.locator("#navigateur .verify-row").count(), 8)
        self.page.click("#verification .btn.primary")
        self.page.wait_for_selector("#verification .verify-row", timeout=90000)
        self.assertEqual(self.page.locator("#verification .verify-row").count(), 19)
        self.assertGreaterEqual(self.page.locator("#verification .verify-row.is-ok").count(), 18)
        self.assertTrue(self.page.locator("#verification button:has-text('Copier le rapport')").is_visible())

    # ------------------------------------------------------------ jeu « Qui est-ce ? »

    def quiz_photos(self, full=True):
        """Toutes les photos en pied répondent (ou aucune), portraits aux bonnes dimensions."""
        self.page.route(
            "https://ak-static.cms.nba.com/**",
            lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=FULL_BODY) if full else route.fulfill(status=404, body=""),
        )
        self.page.route("https://cdn.nba.com/headshots/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=BUST))

    def quiz_state(self):
        return self.page.evaluate("JSON.parse(localStorage.getItem('parquet-quiz') || 'null')")

    def test_quiz_engine_rules(self):
        self.open("#/jeu")
        res = self.page.evaluate(
            """async () => {
              const Q = await import('/js/quiz.js');
              const a = Q.rng('parquet-defi-2026-11-06'), b = Q.rng('parquet-defi-2026-11-06'), c = Q.rng('autre');
              const seqA = [a(), a(), a()], seqB = [b(), b(), b()], seqC = [c(), c(), c()];
              const pool = Array.from({length: 40}, (_, i) => ({id: i + 1, first: 'P', last: 'N' + i, pos: i % 2 ? 'G' : 'C', height: '6-' + (i % 12), pts: 40 - i}));
              const d = Q.distractors(pool[3], pool, Q.rng('x'));
              return {
                same: JSON.stringify(seqA) === JSON.stringify(seqB), differs: JSON.stringify(seqA) !== JSON.stringify(seqC),
                fast: Q.roundPoints({correct: true, hintsUsed: 0, ms: 1500}),
                slow: Q.roundPoints({correct: true, hintsUsed: 2, ms: 30000}),
                wrong: Q.roundPoints({correct: false, ms: 1000}),
                serie: Q.roundPoints({correct: true, ms: 1000, mode: 'serie'}),
                distractors: d.map((p) => p.id), samePos: d.every((p) => p.pos === pool[3].pos),
                hints: Q.hints({pos: 'G', height: '6-3', weight: '200', country: 'France', draftYear: 2019, draftNumber: 1, from: 2019, pts: 20, reb: 5, ast: 7, jersey: '7', teamId: 1610612738, statsTf: 'Season'}).map((h) => h.key),
                inches: Q.inches('6-11'),
              };
            }"""
        )
        self.assertTrue(res["same"])
        self.assertTrue(res["differs"])
        self.assertEqual(res["fast"], 150)
        self.assertEqual(res["slow"], 60)
        self.assertEqual(res["wrong"], 0)
        self.assertEqual(res["serie"], 1)
        self.assertEqual(len(res["distractors"]), 3)
        self.assertNotIn(4, res["distractors"])
        self.assertTrue(res["samePos"])
        self.assertEqual(res["hints"], ["gabarit", "parcours", "chiffres", "equipe"])
        self.assertEqual(res["inches"], 83)

    def test_quiz_home_lists_daily_modes_and_album(self):
        self.quiz_photos()
        self.open("#/jeu")
        self.page.wait_for_selector(".qz-daily")
        self.assertEqual(self.page.locator(".qz-mode").count(), 3)
        self.assertEqual(self.page.locator(".qz-team").count(), 30)
        self.assertEqual(self.page.locator(".qz-day").count(), 14)
        self.assertEqual(self.page.locator(".menu-link[href='#/jeux']").count(), 1)
        self.assertEqual(self.page.locator(".menu-link[href='#/jeu']").count(), 0, "pas d'entrée « Jeu » en double dans le menu")
        # Le niveau choisi est retenu.
        self.page.click(".qz-seg-btn:has-text('Expert')")
        self.assertEqual(self.quiz_state()["prefs"]["level"], "expert")
        self.page.wait_for_selector(".poster-visual.is-quiz canvas")

    def test_quiz_full_game_with_keyboard_and_results(self):
        self.quiz_photos()
        self.open("#/jeu/partie")
        for i in range(10):
            self.page.wait_for_selector(".qz-arena:not(.is-revealed) .qz-choice:not([disabled])")
            self.assertIn(f"{i + 1}/10", self.page.text_content(".qz-kicker"))
            self.page.keyboard.press("1")
            self.page.wait_for_selector(".qz-arena.is-revealed")
            # La bonne réponse est toujours montrée ; le nom révélé est le sien.
            right = self.page.locator(".qz-choice.is-right")
            self.assertEqual(right.count(), 1)
            self.assertIn(self.page.text_content(".qz-name").strip(), right.text_content())
            self.assertIn(f"{i + 1}/10", self.page.text_content(".qz-kicker"))
            self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".qz-results")
        self.assertEqual(self.page.locator(".qz-card").count(), 10)
        state = self.quiz_state()
        self.assertEqual(state["rounds"], 10)
        self.assertEqual(state["games"], 1)
        hits = self.page.locator(".qz-card.is-hit").count()
        self.assertEqual(state["correct"], hits)
        self.assertEqual(len(state["found"]), hits)

    def test_quiz_daily_is_identical_and_played_once(self):
        def first_round(ctx_page):
            ctx_page.wait_for_selector(".qz-choice:not([disabled])")
            names = ctx_page.locator(".qz-choice span").all_text_contents()
            ctx_page.click(".qz-choice >> nth=0")
            ctx_page.wait_for_selector(".qz-arena.is-revealed")
            return names, ctx_page.text_content(".qz-name")

        self.quiz_photos()
        self.open("#/jeu/defi")
        mine = first_round(self.page)
        # Un autre navigateur, sans historique : même joueur, mêmes choix, dans le même ordre.
        other_ctx = self.browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        other_ctx.route("https://ak-static.cms.nba.com/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=FULL_BODY))
        other_ctx.route("https://cdn.nba.com/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=BUST))
        other = other_ctx.new_page()
        other.goto(self.base + "#/jeu/defi")
        self.assertEqual(first_round(other), mine)
        other_ctx.close()
        for _ in range(4):
            self.page.click(".qz-next")
            self.page.wait_for_selector(".qz-arena:not(.is-revealed) .qz-choice:not([disabled])")
            self.page.click(".qz-choice >> nth=1")
            self.page.wait_for_selector(".qz-arena.is-revealed")
        self.assertEqual(self.page.text_content(".qz-next"), "Voir le bilan")
        self.page.click(".qz-next")
        self.page.wait_for_selector(".qz-results")
        self.assertEqual(self.page.locator(".qz-res-marks .qz-mark").count(), 5)
        # Une seule tentative par jour : on retombe sur le bilan.
        self.open("#/jeu")
        self.page.wait_for_selector(".qz-daily.is-done")
        self.open("#/jeu/defi")
        self.page.wait_for_selector(".qz-results")
        self.assertIn("déjà joué", self.page.text_content(".qz-results"))
        self.assertEqual(self.page.locator(".qz-choice").count(), 0)

    def test_quiz_typing_mode_hints_and_skip(self):
        self.context.add_init_script("localStorage.setItem('parquet-quiz', JSON.stringify({v: 1, prefs: {level: 'expert', answer: 'saisie'}}))")
        self.quiz_photos()
        self.open("#/jeu/partie")
        self.page.wait_for_selector(".qz-input")
        self.assertIn("3 essais", self.page.text_content(".qz-tries"))
        # Indice payant à la main.
        self.page.click(".qz-hint-btn")
        self.assertEqual(self.page.locator(".qz-hint").count(), 1)
        # Mauvaise réponse tapée : un essai en moins et un indice offert.
        self.page.fill(".qz-input", "a")
        self.page.fill(".qz-input", "an")
        self.page.wait_for_selector(".qz-suggest li")
        options = self.page.locator(".qz-suggest li").all_text_contents()
        revealed_name = None
        for idx, _ in enumerate(options):
            self.page.fill(".qz-input", "an")
            self.page.wait_for_selector(".qz-suggest li")
            for _ in range(idx):
                self.page.keyboard.press("ArrowDown")
            self.page.keyboard.press("Enter")
            if self.page.locator(".qz-arena.is-revealed").count():
                revealed_name = True
                break
            if self.page.locator(".qz-tries").text_content().startswith("2"):
                break
        if not revealed_name:
            self.assertIn("2 essais", self.page.text_content(".qz-tries"))
            self.assertEqual(self.page.locator(".qz-hint").count(), 2)
            self.page.click(".qz-skip")
            self.page.wait_for_selector(".qz-arena.is-wrong")
            self.assertIn("Passé", self.page.text_content(".qz-points"))
            self.assertIn("C'était", self.page.text_content(".qz-verdict"))

    def test_quiz_falls_back_to_portraits_without_full_body_photos(self):
        self.quiz_photos(full=False)
        self.open("#/jeu/partie")
        self.page.wait_for_selector(".qz-frame.is-bust", timeout=20000)
        self.page.wait_for_selector(".qz-choice:not([disabled])")

    def test_quiz_without_any_photo_reports_error_instead_of_freezing(self):
        # Hors ligne : aucune photo ne répond. Le paquet ne doit pas reboucler sans fin.
        self.page.route("https://ak-static.cms.nba.com/**", lambda route: route.abort())
        self.page.route("https://cdn.nba.com/**", lambda route: route.abort())
        self.open("#/jeu/partie")
        self.page.wait_for_selector("text=Impossible de charger les photos", timeout=20000)
        self.open("#/")
        self.page.wait_for_timeout(1500)
        self.assertGreater(self.page.evaluate("document.querySelectorAll('*').length"), 50)

    def test_quiz_chrono_runs_clock_and_chains_players(self):
        self.quiz_photos()
        self.open("#/jeu/chrono")
        self.page.wait_for_selector(".qz-choice:not([disabled])")
        self.assertTrue(self.page.locator(".qz-clock").is_visible())
        self.assertFalse(self.page.locator(".qz-hint-btn").is_visible())
        first = self.page.locator(".qz-choice span").all_text_contents()
        self.page.keyboard.press("2")
        # Pas de bouton « suivant » : le joueur suivant arrive tout seul.
        self.page.wait_for_function(
            "(prev) => { const n = [...document.querySelectorAll('.qz-arena:not(.is-revealed) .qz-choice span')].map(e => e.textContent); return n.length === 4 && n.join() !== prev; }",
            arg=",".join(first),
            timeout=5000,
        )
        self.assertTrue(self.page.locator(".qz-next").is_hidden())

    def test_outdated_server_shows_restart_notice(self):
        # Fenêtre de Parquet jamais refermée après une mise à jour : le serveur répond encore
        # avec l'ancienne version, l'interface le signale.
        def old_status(route):
            route.fulfill(status=200, content_type="application/json", body='{"data":{"version":"1.5.0","demo":true},"meta":{}}')

        self.page.route("**/api/status", old_status)
        self.open("#/draft")
        notice = self.page.wait_for_selector(".update-notice")
        self.assertIn("1.5.0", notice.text_content())
        self.assertIn("relance", notice.text_content())
        self.page.click(".update-close")
        self.assertEqual(self.page.locator(".update-notice").count(), 0)

    def test_menu_search_suggestions_are_drawn_above_everything(self):
        # Les suggestions de la recherche du menu ne doivent pas passer sous les liens et boutons.
        for size in ({"width": 390, "height": 844}, {"width": 1366, "height": 800}):
            self.page.set_viewport_size(size)
            self.open("#/")
            self.page.click(".menu-fab")
            self.page.wait_for_timeout(800)
            self.page.fill("#global-search", "jo")
            self.page.wait_for_selector("#search-results .search-item")
            hidden = self.page.evaluate(
                """() => {
                  const r = document.querySelector('#search-results').getBoundingClientRect();
                  const out = [];
                  for (let y = r.top + 20; y < r.bottom - 5; y += 40)
                    for (const x of [r.left + 30, r.left + r.width / 2, r.right - 20]) {
                      const el = document.elementFromPoint(x, y);
                      if (el && !el.closest('#search-results')) out.push(el.className || el.tagName);
                    }
                  return out;
                }"""
            )
            self.assertEqual(hidden, [], size)
            self.page.fill("#global-search", "")
            self.page.click(".menu-fab")  # referme le menu avant la taille suivante
            self.page.wait_for_timeout(600)

    def test_tables_fit_phone_and_keep_header_visible(self):
        # Téléphone : colonnes essentielles seulement, le tableau tient en largeur ; un bouton
        # affiche toutes les colonnes (nom épinglé) et le choix est retenu.
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.open("#/classement")
        wrap = self.page.wait_for_selector(".table-wrap.is-compact")
        fits = wrap.evaluate("e => e.querySelector('table').offsetWidth <= e.clientWidth + 1")
        self.assertTrue(fits)
        visible = [t.strip() for t in wrap.evaluate("e => [...e.querySelectorAll('thead th')].filter(th => th.offsetParent).map(th => th.textContent)")]
        self.assertEqual(visible[1:5], ["Équipe", "V", "D", "%"])
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        toggle = self.page.locator(".tbl-toggle").first
        self.assertIn("autres colonnes", toggle.text_content())
        toggle.click()
        self.page.wait_for_selector(".table-wrap.is-overflow")
        self.assertEqual(self.page.locator("thead th.c-off").count(), 0)
        self.assertEqual(self.page.evaluate("localStorage.getItem('parquet-colonnes')"), "toutes")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.page.locator(".tbl-toggle").first.click()
        self.page.wait_for_selector(".table-wrap.is-compact")

        # Ordinateur : tout tient, et l'en-tête reste visible quand on descend dans le tableau.
        self.page.set_viewport_size({"width": 1366, "height": 800})
        self.open("#/equipes/stats")
        self.page.wait_for_selector(".table-wrap[data-enhanced] tbody tr")
        self.assertEqual(self.page.locator("thead th.c-off").count(), 0)
        self.page.evaluate("window.scrollTo(0, document.querySelector('.stat-table tbody tr:nth-child(20)').getBoundingClientRect().top + scrollY - 300)")
        self.page.wait_for_timeout(300)
        top = self.page.evaluate("document.querySelector('.stat-table thead th').getBoundingClientRect().top")
        self.assertGreaterEqual(top, 0)
        self.assertLess(top, 80)

    def test_desktop_home_hint_clear_and_menu_does_not_shift_page(self):
        # « Défiler » ne recouvre plus « Sa fiche » ni le match ; la place de la barre de
        # défilement est réservée, donc ouvrir le menu ne fait plus glisser la page.
        self.page.set_viewport_size({"width": 1366, "height": 768})
        self.open("#/")
        self.page.wait_for_selector(".stage-bio")
        overlap = self.page.evaluate(
            """() => {
              const hint = document.querySelector('.stage-hint').getBoundingClientRect();
              return [...document.querySelectorAll('.stage-bio, .stage-match, .stage-stats')].some((el) => {
                const r = el.getBoundingClientRect();
                return r.width && hint.width && r.left < hint.right && r.right > hint.left && r.top < hint.bottom && r.bottom > hint.top;
              });
            }"""
        )
        self.assertFalse(overlap)
        self.assertEqual(self.page.evaluate("getComputedStyle(document.documentElement).scrollbarGutter"), "stable")

    def test_favorite_players_page_home_strip_and_custom_photo(self):
        # Étoile sur la fiche → le joueur apparaît dans « Mes joueurs » et sur l'accueil.
        self.open("#/joueur/1722115")
        self.page.wait_for_selector(".fav-btn")
        self.page.click(".fav-btn")
        self.assertEqual(self.page.get_attribute(".fav-btn", "aria-pressed"), "true")
        self.open("#/mes-joueurs")
        card = self.page.wait_for_selector(".mp-card:not(.is-loading)")
        self.assertIn("Ugo Sabatier", card.text_content())
        self.assertTrue(self.page.locator(".mp-card .mp-avg").count())
        self.assertTrue(self.page.locator(".mp-card .mp-bars .mp-bar").count())
        self.open("#/")
        self.page.wait_for_selector(".home-favs .home-fav")
        self.assertIn("Ugo Sabatier", self.page.text_content(".home-favs"))
        # Photo choisie : elle remplace la photo officielle sur la fiche, puis on revient à l'origine.
        png = Path(self.tmp.name) / "photo.png"
        png.write_bytes(tiny_png(30, 40))
        self.open("#/joueur/1722115")
        self.page.wait_for_selector(".photo-btn")
        self.page.set_input_files(".poster input[type=file]", str(png))
        self.page.wait_for_selector(".poster-visual.has-custom .pp-face.is-custom")
        self.assertIn("/photos/1722115", self.page.get_attribute(".pp-face", "src"))
        self.page.click(".photo-reset-btn")
        self.page.wait_for_function("!document.querySelector('.poster-visual.has-custom') && document.querySelector('.pp-face')")
        self.assertNotIn("/photos/", self.page.get_attribute(".pp-face", "src"))
        # Retirer des favoris depuis « Mes joueurs ».
        self.open("#/mes-joueurs")
        self.page.click(".mp-remove")
        self.page.wait_for_function("!document.querySelector('.mp-card')")
        self.assertEqual(self.page.evaluate("localStorage.getItem('parquet-joueurs-favoris')"), "[]")

    def test_retired_favorite_player_card(self):
        # Joueur retraité (comme Dennis Rodman) : moyennes « en carrière », rien d'autre, aucun « null ».
        payload = json.loads(urllib.request.urlopen(self.base + "api/player/1722115").read())
        payload["data"].update({"active": False, "teamId": None, "from": 1986, "to": 1999})
        payload["data"]["headline"]["season"] = "career"
        self.page.route("**/api/player/1722115", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(payload)))
        self.page.goto(self.base)
        self.page.evaluate("localStorage.setItem('parquet-joueurs-favoris', JSON.stringify([{id: 1722115, name: 'Ugo Sabatier', teamId: null}]))")
        self.open("#/mes-joueurs")
        card = self.page.wait_for_selector(".mp-card:not(.is-loading)")
        text = card.text_content()
        self.assertNotIn("null", text)
        self.assertNotIn("undefined", text)
        self.assertIn("En carrière", text)
        self.assertIn("Carrière 1986–1999", text)
        self.assertEqual(self.page.locator(".mp-card .mp-bars").count(), 0)

    def test_phone_match_scores_sit_under_their_teams(self):
        # Téléphone : chaque score est centré sous son équipe (il restait collé à gauche).
        for width in (360, 390, 430):
            self.page.set_viewport_size({"width": width, "height": 844})
            self.open("#/match/0012600050")
            self.page.wait_for_selector(".sb-scores span")
            pos = self.page.evaluate(
                """() => {
                  const mid = (el) => { const r = el.getBoundingClientRect(); return r.left + r.width / 2; };
                  const s = document.querySelectorAll('.sb-scores > span:not(.dash)');
                  return [mid(document.querySelector('.sb-team.away .nick')), mid(s[0]), mid(document.querySelector('.sb-team.home .nick')), mid(s[1])];
                }"""
            )
            self.assertLess(abs(pos[0] - pos[1]), 6, (width, pos))
            self.assertLess(abs(pos[2] - pos[3]), 6, (width, pos))

    def test_match_hero_image_is_dimmed_behind_score(self):
        # Image du résumé en fond : voile opaque (le score reste lisible).
        self.page.route("**/api/game/*/extras", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": {"page": {"recap": {"image": "/img/icon-192.png"}}}, "meta": {}})))
        self.open("#/match/0012600050")
        self.page.wait_for_selector(".game-page.has-hero")
        bg = self.page.evaluate("getComputedStyle(document.querySelector('.game-page .scoreboard')).backgroundImage")
        self.assertTrue(bg.startswith("radial-gradient"), bg)
        self.assertIn("icon-192.png", bg)

    def test_fullscreen_video_turns_phone_to_landscape(self):
        # Téléphone (écran tactile) : une vidéo en plein écran verrouille l'écran en paysage,
        # et la sortie du plein écran rend la rotation normale.
        ctx = self.browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, service_workers="block")
        try:
            page = ctx.new_page()
            page.add_init_script(
                """
                window.__orient = [];
                Object.defineProperty(screen, 'orientation', { configurable: true, value: {
                  type: 'portrait-primary',
                  lock: (o) => { window.__orient.push('lock:' + o); return Promise.resolve(); },
                  unlock: () => { window.__orient.push('unlock'); },
                  addEventListener() {}, removeEventListener() {},
                }});
                """
            )
            page.goto(self.base + "#/")
            page.wait_for_selector("main > :not(.state)")
            page.evaluate(
                """() => {
                  const v = document.createElement('video');
                  v.id = 'test-video';
                  document.body.append(v);
                  const b = document.createElement('button');
                  b.id = 'go-fs';
                  b.textContent = 'plein écran';
                  b.style.cssText = 'position:fixed;top:200px;left:20px;z-index:9999';
                  b.onclick = () => v.requestFullscreen();
                  document.body.append(b);
                }"""
            )
            page.tap("#go-fs")
            page.wait_for_function("window.__orient.includes('lock:landscape')")
            page.evaluate("document.exitFullscreen()")
            page.wait_for_function("window.__orient.includes('unlock')")
        finally:
            ctx.close()

    def test_home_player_opens_his_line_in_box_score(self):
        # Scène de l'accueil : les stats du joueur mènent à sa ligne dans le box score du match
        # (la fiche reste accessible par « Sa fiche »).
        for size in ({"width": 390, "height": 844}, {"width": 1366, "height": 800}):
            self.page.set_viewport_size(size)
            self.open("#/")
            self.page.wait_for_selector(".stage-stats")
            href = self.page.get_attribute(".stage-stats", "href")
            self.assertRegex(href, r"^#/match/\d{10}/joueur/\d+$")
            self.assertRegex(self.page.get_attribute(".stage-bio", "href"), r"^#/joueur/\d+$")
            self.page.click(".stage-stats")
            self.page.wait_for_function("[...document.querySelectorAll('.is-focus')].some((e) => e.offsetParent)")
            self.assertEqual(self.page.locator("[role=tab][aria-selected=true]").text_content().strip(), "Box score")
            self.page.wait_for_function(
                "(() => { const r = [...document.querySelectorAll('.is-focus')].find((e) => e.offsetParent).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()",
                timeout=8000,
            )

    def test_day_strip_and_month_calendar(self):
        # Matchs du jour : bande des 7 jours (nombre de matchs) et calendrier du mois.
        cal = json.loads(urllib.request.urlopen(self.base + "api/calendar").read())["data"]
        self.assertTrue(cal["days"])
        day = sorted(cal["days"])[len(cal["days"]) // 2]
        self.open(f"#/matchs/{day}")
        self.page.wait_for_selector(".day-strip .ds-n:not(:empty)")
        self.assertEqual(self.page.locator(".ds-day").count(), 7)
        current = self.page.locator(".ds-day.is-current")
        self.assertEqual(current.locator(".ds-n").text_content().strip(), str(len(cal["days"][day])))
        self.page.click(".dp-btn")
        self.page.wait_for_selector(".dp-pop:not([hidden]) .dp-day.has-games")
        self.page.keyboard.press("Escape")
        self.assertTrue(self.page.locator(".dp-pop").is_hidden())
        # Mois suivant, puis choix d'un jour de match.
        self.page.click(".dp-btn")
        self.page.click(".dp-pop button[aria-label='Mois suivant']")
        target = self.page.locator(".dp-day.has-games:not(.is-out)").first
        href = target.get_attribute("href")
        target.click()
        self.page.wait_for_function(f"location.hash === {json.dumps(href)}")
        self.assertTrue(self.page.locator(".dp-pop").is_hidden())

    def test_players_filters_sorts_and_table(self):
        self.open("#/joueurs")
        self.page.wait_for_selector(".player-card")
        total = int(self.page.text_content(".players-grid ~ p, p.note[aria-live]").split()[0].replace("\u202f", "").replace(" ", ""))
        self.page.select_option("select[aria-label='Draft']", "r1")
        self.page.wait_for_timeout(200)
        self.assertIn("1 filtre actif", self.page.text_content("p.note[aria-live]"))
        firsts = self.page.locator(".player-card").count()
        self.assertLess(firsts, total)
        # Tableau : tri par la colonne Taille, puis inversion du sens avec le bouton.
        self.page.click(".players-view .segmented button:has-text('Tableau')")
        self.page.wait_for_selector(".players-table .stat-table tbody tr")
        if self.page.locator(".players-table .tbl-toggle").is_visible():
            self.page.click(".players-table .tbl-toggle")  # toutes les colonnes
        self.page.click(".players-table th[data-sort='height']")
        heights = self.page.locator(".players-table tbody tr td:nth-child(4)").all_text_contents()
        values = [float(h.replace(" m", "").replace(",", ".")) for h in heights if h != "–"]
        self.assertEqual(values, sorted(values, reverse=True))
        self.page.click(".sort-dir")
        heights = self.page.locator(".players-table tbody tr td:nth-child(4)").all_text_contents()
        values = [float(h.replace(" m", "").replace(",", ".")) for h in heights if h != "–"]
        self.assertEqual(values, sorted(values))
        # Réinitialiser retire le filtre.
        self.page.click(".players-reset")
        self.assertTrue(self.page.locator(".players-reset").is_hidden())

    def test_teams_page_cards_and_orders(self):
        self.open("#/equipes")
        self.page.wait_for_selector(".tcard")
        self.assertEqual(self.page.locator(".tcard").count(), 30)
        self.assertEqual(self.page.locator(".tdiv").count(), 6)
        self.assertTrue(self.page.locator(".tcard .tc-meta").count())
        self.page.click(".segmented button:has-text('Par bilan')")
        self.assertEqual(self.page.locator(".tcard .tc-rank").first.text_content(), "1")
        recs = [tuple(map(int, r.split("-"))) for r in self.page.locator(".tc-rec b").all_text_contents()]
        pcts = [w / (w + l) for w, l in recs]
        self.assertEqual(pcts, sorted(pcts, reverse=True))
        self.open("#/equipes")  # le choix est retenu
        self.page.wait_for_selector(".tcard .tc-rank")

    def test_sorting_keeps_totals_last_and_box_score_sorts(self):
        # Box score : trier par points retire les intertitres, le total reste en bas.
        self.open("#/match/0012600050")
        self.page.click('[role="tab"][data-tab="box"]')
        table = self.page.locator(".box-side[data-side='away'] .stat-table")
        table.locator("th[data-sort='pts']").click()
        rows = table.locator("tbody tr")
        self.assertEqual(table.locator("tbody tr.group").count(), 0)
        self.assertIn("total", rows.last.get_attribute("class"))
        pts = [int(t) for t in table.locator("tbody tr:not(.total) td:nth-child(3)").all_text_contents()]
        self.assertEqual(pts, sorted(pts, reverse=True))

    def test_player_news_block_and_favorite_card(self):
        # Joueur du rapport des blessures (démo) : bandeau d'état, rubrique Actualité, badge sur sa carte.
        report = json.loads(urllib.request.urlopen(self.base + "api/injuries").read())["data"]
        hurt = next(p for g in report["games"] for t in g["teams"] for p in t["players"] if p["id"])
        news = json.loads(urllib.request.urlopen(self.base + f"api/player/{hurt['id']}/actu").read())["data"]
        self.assertEqual(news["status"]["statusFr"], hurt["statusFr"])
        self.open(f"#/joueur/{hurt['id']}")
        self.page.wait_for_selector(".inj-banner .inj-status")
        self.assertIn(hurt["statusFr"], self.page.text_content(".inj-banner"))
        self.page.wait_for_selector(".news-block")
        # Faits récents : un record lié à son match.
        rich = {"data": {"status": None, "items": [{"kind": "career-high", "date": "2026-11-11", "title": "Record en carrière : 52 points", "text": "Meilleur total de sa carrière contre PHX.", "gameId": "0012600050", "tone": "good"}]}, "meta": {}}
        self.page.route("**/api/player/1722115/actu", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(rich)))
        self.open("#/joueur/1722115")
        item = self.page.wait_for_selector(".news-item a")
        self.assertIn("Record en carrière : 52 points", item.text_content())
        self.assertEqual(item.get_attribute("href"), "#/match/0012600050")
        # Mes joueurs : badge d'état pour le blessé, dernier fait pour l'autre.
        self.page.evaluate(f"localStorage.setItem('parquet-joueurs-favoris', JSON.stringify([{{id: 1722115, name: 'A'}}, {{id: {hurt['id']}, name: 'B'}}]))")
        self.open("#/mes-joueurs")
        self.page.wait_for_selector(".mp-card .mp-status .inj-status")
        self.page.wait_for_selector(".mp-card .mp-news:has-text('Record en carrière : 52 points')")

    def test_back_arrow_returns_to_previous_page(self):
        # Accueil sans page précédente : pas de flèche. Ensuite elle ramène page après page.
        self.open("#/")
        self.page.wait_for_selector(".stage-bio")
        self.assertTrue(self.page.locator(".back-fab").is_hidden())
        self.page.click(".stage-bio")
        self.page.wait_for_function("location.hash.startsWith('#/joueur/')")
        player = self.page.evaluate("location.hash")
        self.page.click(".back-fab")
        self.page.wait_for_function("location.hash === '#/' || location.hash === ''")
        self.page.go_forward()
        self.page.wait_for_function(f"location.hash === {json.dumps(player)}")
        self.open("#/equipes")
        self.page.wait_for_selector(".tcard")
        self.page.click(".back-fab")
        self.page.wait_for_function(f"location.hash === {json.dumps(player)}")
        # Page ouverte directement dans un nouvel onglet (lien, notification) : la flèche mène à l'accueil.
        ctx = self.browser.new_context(service_workers="block")
        try:
            page = ctx.new_page()
            page.goto(self.base + "#/classement")
            page.wait_for_selector(".back-fab:not([hidden])")
            self.assertEqual(page.get_attribute(".back-fab", "aria-label"), "Revenir à l'accueil")
            page.click(".back-fab")
            page.wait_for_function("location.hash === '#/'")
            page.wait_for_selector(".back-fab", state="hidden")
        finally:
            ctx.close()

    def test_single_game_and_single_season_records(self):
        self.open("#/records")
        self.page.wait_for_selector(".rc-board")
        # En un match : record de tous les temps (100 points) et meilleurs matchs de la saison.
        self.page.click(".segmented button:has-text('En un match')")
        first = self.page.wait_for_selector(".rs-col:not(.is-current) .rs-row.is-first")
        self.assertIn("Wilt Chamberlain", first.text_content())
        self.assertIn("100", first.text_content())
        current = self.page.locator(".rs-col.is-current .rs-row")
        self.assertEqual(current.count(), 10)
        self.assertRegex(current.first.get_attribute("href"), r"^#/match/")
        # Sur une saison, paniers à 3 points : 402 de Stephen Curry en 2015-16.
        self.page.click(".segmented button:has-text('Sur une saison')")
        self.page.wait_for_selector(".rs-board")
        self.page.click(".chip:has-text('Paniers à 3 points')")
        first = self.page.locator(".rs-col:not(.is-current) .rs-row.is-first")
        self.assertIn("402", first.text_content())
        self.assertIn("2015-16", first.text_content())
        # Retour à la carrière : le choix playoffs réapparaît.
        self.page.click(".segmented button:has-text('Carrière')")
        self.page.wait_for_selector(".rc-board")
        self.assertTrue(self.page.locator(".segmented button:has-text('Playoffs')").is_visible())

    def test_newer_server_offers_one_tap_update(self):
        # Nouvelle version installée sur le serveur : un bouton met à jour (pas de Ctrl+F5 sur
        # téléphone). Si le rechargement n'a rien changé, l'encart explique quoi faire.
        def new_status(route):
            route.fulfill(status=200, content_type="application/json", body='{"data":{"version":"99.0.0","demo":true},"meta":{}}')

        self.page.route("**/api/status", new_status)
        self.open("#/draft")
        notice = self.page.wait_for_selector(".update-notice")
        self.assertIn("99.0.0", notice.text_content())
        self.assertNotIn("Ctrl", notice.text_content())
        with self.page.expect_navigation():
            self.page.click(".update-action")
        notice = self.page.wait_for_selector(".update-notice")
        self.assertIn("Ferme complètement", notice.text_content())
        self.assertEqual(self.page.locator(".update-action").text_content(), "Réessayer")

    def test_current_server_shows_no_notice(self):
        self.open("#/")
        self.page.wait_for_timeout(400)
        self.assertEqual(self.page.locator(".update-notice").count(), 0)

    def test_motion_toggle_overrides_system_setting(self):
        # Windows peut demander aux sites de limiter les animations : le bouton passe outre.
        self.page.emulate_media(reduced_motion="reduce")
        try:
            self.open("#/equipes")
            root = "document.documentElement.dataset.motion"
            self.assertEqual(self.page.evaluate(root), "reduce")
            self.page.click(".menu-fab")
            self.page.click("#motion-toggle")
            self.assertEqual(self.page.evaluate(root), "full")
            self.open("#/equipes")  # le choix est retenu au rechargement
            self.assertEqual(self.page.evaluate(root), "full")
            self.page.click(".menu-fab")
            self.page.click("#motion-toggle")
            self.assertEqual(self.page.evaluate(root), "reduce")
        finally:
            self.page.evaluate("localStorage.removeItem('parquet-motion')")
            self.page.emulate_media(reduced_motion="no-preference")

    def test_playoff_series_are_collapsed(self):
        self.open("#/playoffs")
        lists = self.page.locator(".bracket-tree .matchup-games")
        self.assertGreater(lists.count(), 10)
        self.assertFalse(lists.first.is_visible())
        self.page.locator(".bracket-tree .matchup-expand-btn").first.click()
        self.assertTrue(lists.first.is_visible())

    def test_player_advanced_stats_and_comparison(self):
        self.open(f"#/joueur/{STAR}")
        self.page.click('[role="tab"][data-tab="stats"]')
        self.page.click('.segmented button:has-text("Sur 36 min")')
        self.assertIn("Adresse réelle", self.page.locator(".section").first.inner_text() + self.page.inner_text("main"))
        requests = []
        self.page.on("request", lambda r: requests.append(r.url) if "/api/player/" in r.url else None)
        self.open(f"#/comparer/{STAR}/{demo.STAR2}")
        self.page.wait_for_selector(".compare-row")
        self.assertLessEqual(len(requests), 6, "chaque fiche ne doit être chargée qu'une fois")

    def test_team_calendar_export(self):
        self.open("#/equipe/1610612738")
        self.page.click('[role="tab"][data-tab="schedule"]')
        href = self.page.locator("a[download]").get_attribute("href")
        response = self.page.request.get(self.base + href.lstrip("/"))
        self.assertEqual(response.status, 200)
        self.assertIn("text/calendar", response.headers["content-type"])
        self.assertTrue(response.text().startswith("BEGIN:VCALENDAR"))

    def test_team_agenda_subscription_sheet(self):
        """Agenda : abonnement aux matchs de toutes les équipes favorites, plus celle de la page."""
        self.page.goto(self.base)
        self.page.evaluate(f"localStorage.setItem('{self.fav_key()}', JSON.stringify([1610612747]))")
        self.open("#/equipe/1610612738")
        self.page.click('[role="tab"][data-tab="schedule"]')
        self.page.get_by_role("button", name="M'abonner (mes équipes favorites)").click()
        self.page.wait_for_selector(".gm-sheet .ag-actions")
        self.assertIn("Lakers", self.page.inner_text(".gm-sheet"))
        self.assertIn("Celtics", self.page.inner_text(".gm-sheet"))
        google = self.page.get_by_role("link", name="Google Agenda (Android)").get_attribute("href")
        self.assertIn("cid=webcal%3A%2F%2F", google)
        webcal = self.page.get_by_role("link", name="Agenda de l'iPhone ou du Mac").get_attribute("href")
        response = self.page.request.get(webcal.replace("webcal:", "http:"))
        self.assertEqual(response.status, 200)
        self.assertIn("BEGIN:VCALENDAR", response.text())

    def test_team_month_calendar(self):
        self.open("#/equipe/1610612738")
        self.page.click('[role="tab"][data-tab="schedule"]')
        self.page.wait_for_selector(".cal-grid")
        self.assertEqual(self.page.locator(".cal-head [role=columnheader]").count(), 7)
        self.assertGreater(self.page.locator(".cal-game").count(), 0)
        # Chaque match terminé affiche un V (victoire) ou un D (défaite) et le score.
        for badge in self.page.locator(".cal-game.is-w .cal-wl, .cal-game.is-l .cal-wl").all():
            self.assertIn(badge.inner_text(), ("V", "D"))
        first = self.page.inner_text(".cal-title")
        self.page.locator(".cal-months .chip").last.click()
        self.assertNotEqual(self.page.inner_text(".cal-title"), first)
        self.assertTrue(self.page.locator(".cal-nav[aria-label='Mois suivant']").is_disabled())
        self.page.click('.segmented button:has-text("À venir")')
        self.page.wait_for_selector(".sched-row")

    def test_game_videos_events_and_keys(self):
        self.open("#/match/0012600050")
        self.page.wait_for_selector(".events")
        self.assertEqual(self.page.locator(".events .event").count(), 3)
        self.assertGreaterEqual(self.page.locator(".key-line").count(), 2)
        self.page.click('[role="tab"][data-tab="videos"]')
        self.page.wait_for_selector(".moments")
        self.assertEqual(self.page.locator(".moment").count(), 5)
        self.assertTrue(self.page.locator(".nba-recap").is_visible())
        self.assertEqual(self.page.locator(".nba-recap").count(), 1, "résumé NBA.com en haut, une seule fois")
        href = self.page.locator("a", has_text="Chercher aussi sur YouTube").get_attribute("href")
        self.assertTrue(href.startswith("https://www.youtube.com/results?search_query="))

    def test_pregame_injuries(self):
        self.open("#/match/0012600053")
        self.page.wait_for_selector(".pregame-team")
        self.assertGreater(self.page.locator(".inj-status").count(), 0)

    def test_infos_injuries_and_transactions(self):
        self.open("#/infos")
        self.page.wait_for_selector(".inj-game")
        self.page.click('.segmented button:has-text("Transactions")')
        self.page.wait_for_selector(".move-row")
        self.assertIn("#/infos/mouvements", self.page.url)
        self.page.click('.chips button:has-text("Échanges")')
        self.page.wait_for_selector(".move-type.trade")
        self.assertEqual(self.page.locator(".move-type").count(), self.page.locator(".move-type.trade").count())

    def test_team_tabs_do_not_mix(self):
        self.page.goto(self.base + "#/equipe/1610612741")
        # Changement d'onglet immédiat, avant la fin du chargement de l'effectif.
        self.page.click('[role="tab"][data-tab="news"]')
        self.page.wait_for_selector(".move-row")
        self.page.wait_for_load_state("networkidle")
        self.assertEqual(self.page.locator("main .stat-table").count(), 0, "l'effectif ne doit pas s'afficher dans l'onglet Infirmerie")

    def test_youtube_key_form(self):
        self.open("#/etat")
        self.page.wait_for_selector(".key-form")
        self.page.fill(".key-form input", "pas une clé")
        self.page.click(".key-form button")
        self.page.wait_for_function("document.querySelector('.form-msg').textContent.includes('format')")

    def test_multi_game_view(self):
        self.open("#/multi")
        self.page.wait_for_selector(".multi-panel")
        self.assertEqual(self.page.locator(".multi-panel").count(), 2)

    def test_no_horizontal_scroll_on_phone(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        for hash_ in ("#/", "#/playoffs", "#/multi", "#/infos", "#/infos/mouvements", f"#/joueur/{STAR}", "#/match/0012600050", "#/classement"):
            self.open(hash_)
            width = self.page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(width, 390, f"la page {hash_} déborde sur téléphone")
        self.open("#/equipe/1610612738")
        self.page.click('[role="tab"][data-tab="schedule"]')
        self.page.wait_for_selector(".cal-grid")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390, "le calendrier déborde sur téléphone")


if __name__ == "__main__":
    unittest.main()

"""Régénère les captures d'écran de la documentation (docs/captures/) à partir du mode démo.

    pip install playwright && python -m playwright install chromium
    python scripts/captures.py              # toutes les captures
    python scripts/captures.py 27 28        # seulement celles dont le nom commence ainsi

Les logos et photos de NBA.com ne sont pas utilisés : ils sont remplacés par des pastilles
aux couleurs des équipes, pour que le dépôt ne contienne aucune image appartenant à la NBA.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from parquet import demo, games, nba, pronos, teams_meta  # noqa: E402
from parquet.cache import Cache  # noqa: E402
from parquet.server import make_server  # noqa: E402

OUT = ROOT / "docs" / "captures"
SILHOUETTE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 190">'
    '<circle cx="130" cy="78" r="44" fill="#7b8799"/><path d="M40 190c8-52 46-74 90-74s82 22 90 74z" fill="#7b8799"/></svg>'
)


FULL_BODY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 700">'
    '<g fill="#8a8f98"><circle cx="220" cy="78" r="46"/>'
    '<path d="M150 140h140l38 190-30 8-26-120v170l24 290h-48l-28-250-28 250h-48l24-290V218l-26 120-30-8z"/></g></svg>'
)


def placeholder(route):
    url = route.request.url
    if "/silos/" in url:
        route.fulfill(status=200, content_type="image/svg+xml", body=FULL_BODY)
        return
    if "/logos/nba/" in url:
        t = teams_meta.team(url.split("/logos/nba/")[1].split("/")[0]) or {"colors": ["#888", "#ccc"], "tri": "?"}
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 150">'
            f'<circle cx="75" cy="75" r="70" fill="{t["colors"][0]}"/>'
            f'<circle cx="75" cy="75" r="58" fill="none" stroke="{t["colors"][1]}" stroke-width="6"/>'
            f'<text x="75" y="88" text-anchor="middle" font-family="Arial" font-weight="700" font-size="38" fill="#fff">{t["tri"]}</text></svg>'
        )
        route.fulfill(status=200, content_type="image/svg+xml", body=svg)
    else:
        route.fulfill(status=200, content_type="image/svg+xml", body=SILHOUETTE)


def main() -> None:
    tmp = tempfile.TemporaryDirectory()
    demo.install()
    nba.init(Cache(Path(tmp.name) / "captures.sqlite3"))
    server = make_server("127.0.0.1", 0)
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:]
    if not wanted:
        for old in OUT.glob("*.png"):
            old.unlink()
    pronos.init(Path(tmp.name) / "pronos.json")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("PARQUET_CHROMIUM") or None, args=["--no-sandbox"])

        def context(width=1360, height=860, scheme="dark", scale=1):
            ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme, device_scale_factor=scale, service_workers="block")
            ctx.route("https://cdn.nba.com/**", placeholder)
            ctx.route("https://ak-static.cms.nba.com/wp-content/uploads/silos/**", placeholder)
            return ctx

        def shot(page, name, hash_, *, before=None, scroll=0, full=False, clip=None, element=None):
            if wanted and not any(name.startswith(w) for w in wanted):
                return
            page.goto(base + hash_)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1600)  # fin des animations d'entrée
            if before:
                before(page)
                page.wait_for_timeout(700)
            if scroll:
                page.evaluate(f"window.scrollTo(0, {scroll})")
                page.wait_for_timeout(900)
            if not (before and getattr(before, "keeps_pointer", False)):
                page.mouse.move(2, 2)
            if element:
                page.locator(element).screenshot(path=str(OUT / name))
                print("capture", name)
                return
            page.screenshot(path=str(OUT / name), full_page=full, clip=clip)
            print("capture", name)

        def go_to(selector, offset=0):
            def run(p):
                p.wait_for_selector(selector)
                top = p.evaluate(f"document.querySelector('{selector}').getBoundingClientRect().top + window.scrollY")
                p.evaluate(f"window.scrollTo(0, {top} - {offset})")
                p.wait_for_timeout(1400)  # apparition de la section
            return run

        page = context().new_page()
        shot(page, "01-accueil.png", "#/matchs/2026-10-13", before=lambda p: p.wait_for_timeout(1200))
        shot(page, "02-matchs.png", "#/", before=go_to("#matchs", -20))
        shot(page, "16-chiffres-de-la-nuit.png", "#/matchs/2026-10-13", before=go_to("#chiffres", -20))
        shot(page, "17-menu.png", "#/", before=lambda p: p.click(".menu-fab"))

        def hover_flow(p):
            p.wait_for_selector(".flow-chart")
            top = p.evaluate("(e => (e.closest('.section') || e).getBoundingClientRect())(document.querySelector('.flow-chart')).top + window.scrollY")
            p.evaluate(f"window.scrollTo(0, {top} - 90)")
            p.wait_for_timeout(300)
            box = p.locator(".flow-chart").bounding_box()
            p.mouse.move(box["x"] + box["width"] * 0.47, box["y"] + box["height"] * 0.45)

        hover_flow.keeps_pointer = True
        shot(page, "03-scenario-du-match.png", "#/match/0012600050", before=hover_flow)
        shot(page, "04-carte-des-tirs.png", "#/match/0012600050", before=lambda p: p.click('[role="tab"][data-tab="shots"]'), scroll=330)
        shot(page, "05-multi-matchs.png", "#/multi")
        shot(page, "06-playoffs.png", "#/playoffs")
        shot(page, "07-fiche-joueur.png", f"#/joueur/{demo.STAR}", before=lambda p: p.click('[role="tab"][data-tab="stats"]'), scroll=640)
        shot(page, "08-comparateur.png", f"#/comparer/{demo.STAR}/{demo.STAR2}", scroll=380)

        spoiler = context().new_page()
        spoiler.goto(base + "#/")
        spoiler.wait_for_load_state("networkidle")
        spoiler.click(".menu-fab")
        spoiler.click("#spoiler-toggle")
        shot(spoiler, "09-anti-spoiler.png", "#/", before=go_to("#matchs", -20))

        light = context(scheme="light").new_page()
        shot(light, "10-equipe-theme-clair.png", "#/equipe/1610612738")

        phone = context(390, 844, scale=2).new_page()
        shot(phone, "11-mobile.png", "#/matchs/2026-10-13", before=lambda p: p.wait_for_timeout(1200))

        def videos_tab(p):
            p.click('[role="tab"][data-tab="videos"]')
            p.wait_for_selector(".moments")
            top = p.evaluate("(e => (e.closest('.section') || e).getBoundingClientRect())(document.querySelector('.nba-recap')).top + window.scrollY")
            p.evaluate(f"window.scrollTo(0, {top} - 80)")

        def keys(p):
            p.click('[role="tab"][data-tab="resume"]')
            p.wait_for_selector(".events")
            top = p.evaluate("(e => (e.closest('.section') || e).getBoundingClientRect())(document.querySelector('.events')).top + window.scrollY")
            p.evaluate(f"window.scrollTo(0, {top} - 80)")

        page = context().new_page()
        shot(page, "12-videos-du-match.png", "#/match/0012600050", before=videos_tab)
        shot(page, "13-cles-du-match.png", "#/match/0012600050", before=keys)
        shot(page, "14-blessures.png", "#/infos", before=lambda p: p.wait_for_selector(".inj-game"))
        shot(page, "18-draft.png", "#/draft/2003", before=lambda p: p.wait_for_selector(".draft-row"), scroll=300)
        def quiz_hints(p):
            p.wait_for_selector(".qz-choice:not([disabled])")
            p.wait_for_timeout(700)
            p.click(".qz-hint-btn")
            p.click(".qz-hint-btn")
            p.wait_for_timeout(500)

        shot(page, "19-qui-est-ce.png", "#/jeu/partie", before=quiz_hints)
        shot(page, "20-trophees.png", "#/trophees", before=lambda p: p.wait_for_selector(".aw-row"), scroll=620)
        # La saison de démonstration est terminée : pour montrer une course encore ouverte, le
        # classement est ramené à une trentaine de matchs le temps de cette capture.
        real_standings = nba.standings

        def mid_season(season=None):
            data, meta = real_standings(season)
            rows = []
            for r in data["rows"]:
                w = round(r["w"] * 0.37)
                l = max(0, 31 - w - (r["rank"] % 3))
                rows.append({**r, "w": w, "l": l, "pct": w / max(1, w + l), "clinch": ""})
            return {**data, "rows": rows, "fallback": False, "requested": data["season"]}, meta

        nba.standings = mid_season
        try:
            shot(page, "21-course-aux-playoffs.png", "#/classement/course", before=lambda p: p.wait_for_selector(".race-row"), scroll=460)
        finally:
            nba.standings = real_standings
        shot(page, "22-palmares.png", "#/trophees/palmares", before=lambda p: p.wait_for_selector(".pl-season"), scroll=520)
        shot(page, "23-records.png", "#/records", before=lambda p: p.wait_for_selector(".rc-step"), scroll=430)
        def season_tab(p):
            p.click('[role="tab"][data-tab="season"]')
            p.wait_for_selector(".ps-zone")
            p.wait_for_timeout(500)
            top = p.evaluate("document.querySelector('.ps-shots').getBoundingClientRect().top + window.scrollY")
            p.evaluate(f"window.scrollTo(0, {top} - 110)")

        shot(page, "24-saison-joueur.png", "#/joueur/1722532", before=season_tab)
        shot(page, "25-equipes-attaque-defense.png", "#/equipes/stats", before=lambda p: p.wait_for_selector(".eff-team"), scroll=430)
        shot(page, "26-face-a-face.png", "#/face-a-face/1610612738/1610612747", before=lambda p: p.wait_for_selector(".h2h-game"))
        shot(page, "15-transactions.png", "#/infos/mouvements", before=lambda p: p.wait_for_selector(".move-row"))

        # Pronostics : un match choisi, avec l'écart en bonus.
        def pick(p):
            p.wait_for_selector(".pr-game.is-open")
            card = p.locator(".pr-game.is-open").first
            card.locator(".pr-team").nth(1).click()
            p.wait_for_timeout(300)
            card.locator(".pr-margins .chip").nth(1).click()
            p.wait_for_timeout(500)

        shot(page, "27-pronostics.png", "#/pronos", before=pick, scroll=330)

        # Jeux : les données des franchises sont préparées une fois pour toutes.
        if not wanted or any(w[:2] in ("28", "29", "30") for w in wanted):
            games.franchises_by_player(wait=True)

        def api(p, path):
            return p.evaluate(f"async () => (await (await fetch('/api{path}')).json()).data")

        def answer(p, text):
            p.fill(".gm-input", text)
            p.wait_for_selector(".gm-suggest li")
            p.keyboard.press("Enter")
            p.wait_for_timeout(400)

        def grid_game(p):
            p.wait_for_selector(".gr-board")
            g = api(p, "/jeux/grille?graine=docs")
            idx = api(p, "/players/index")
            names = {r[0]: f"{r[1]} {r[2]}" for r in idx["rows"]}
            for i, j in ((0, 0), (1, 2), (2, 1)):
                p.locator(".gr-board > *").nth(5 + i * 4 + j).click()
                answer(p, names[g["cells"][i][j][-1][0]])
            p.locator("button.gr-cell").first.click()
            p.get_by_role("button", name="Un indice").click()
            p.get_by_role("button", name="Un autre indice").click()
            p.wait_for_timeout(300)
            p.keyboard.press("Escape")
            p.wait_for_timeout(300)

        grid_game.keeps_pointer = True
        shot(page, "28-grille.png", "#/jeux/grille/docs", before=grid_game)

        def mystery_game(p):
            p.wait_for_selector(".my-path li")
            idx = api(p, "/players/index")
            m = api(p, "/jeux/parcours?graine=docs")
            others = [f"{r[1]} {r[2]}" for r in idx["rows"] if f"{r[1]} {r[2]}" != m["name"]][:3]
            for name in others:
                answer(p, name)

        shot(page, "29-parcours.png", "#/jeux/parcours/docs", before=mystery_game)

        def draft_game(p):
            p.wait_for_selector(".dg-player")
            d = api(p, "/jeux/draft?graine=docs")
            for rd in d["rounds"]:
                best = max(range(len(rd["players"])), key=lambda k: rd["players"][k]["impact"] - (k % 3))
                p.locator(".dg-player").nth(best).click()
                p.wait_for_timeout(250)

        shot(page, "30-draft-ton-5.png", "#/jeux/draft/docs", before=draft_game)

        def all_injuries(p):
            p.wait_for_selector(".inj-game")
            p.get_by_role("button", name="Tous les blessés (retour estimé)").click()
            p.wait_for_selector(".inf-row")
            p.locator(".inf-more summary").first.click()
            p.wait_for_timeout(300)

        # Les dates de retour de la démo sont calculées pour le 14 octobre 2026 : on fige l'horloge à ce jour-là.
        if not wanted or any(w.startswith("31") for w in wanted):
            frozen = context().new_page()
            frozen.clock.set_fixed_time("2026-10-14T20:00:00")
            shot(frozen, "31-blessures-details.png", "#/infos", before=all_injuries, scroll=380)
        browser.close()
    server.shutdown()
    tmp.cleanup()


if __name__ == "__main__":
    main()

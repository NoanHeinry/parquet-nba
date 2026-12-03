"""Jeux : grille, parcours, draft (données de la démo). Aucun accès réseau."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from parquet import demo, games, nba, net
from parquet.cache import Cache


class GamesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved_get = net._get
        demo.install()
        nba.init(Cache(Path(cls.tmp.name) / "g.sqlite3"))
        games.reset()
        cls.mapping = games.franchises_by_player(wait=True)

    @classmethod
    def tearDownClass(cls):
        net._get = cls.saved_get
        net.DEMO = False
        games.reset()
        nba.CACHE._db.close()
        cls.tmp.cleanup()

    def test_mapping_ready(self):
        self.assertTrue(self.mapping)
        self.assertEqual(games.progress()["status"], "ready")
        self.assertIs(games.franchises_by_player(), self.mapping, "gardée en mémoire")

    def test_grid_every_cell_is_solvable_and_daily_grid_is_stable(self):
        a = games.grid("2026-12-03")
        b = games.grid("2026-12-03")
        self.assertEqual(a, b)
        self.assertNotEqual(a["rows"] + a["cols"], games.grid("2026-12-04")["rows"] + games.grid("2026-12-04")["cols"])
        specs = a["rows"] + a["cols"]
        self.assertEqual(len({(s["kind"], s.get("id"), s.get("key")) for s in specs}), 6, "pas deux fois la même équipe")
        self.assertTrue(all(s["kind"] == "team" for s in a["rows"]), "les critères vont en colonne")
        for i, row in enumerate(a["rows"]):
            for j, col in enumerate(a["cols"]):
                cell = a["cells"][i][j]
                self.assertGreaterEqual(len(cell), games.MIN_ANSWERS)
                for pid, _ in cell:
                    teams = self.mapping[pid]
                    self.assertIn(row["id"], teams)
                    if col["kind"] == "team":
                        self.assertIn(col["id"], teams)
                self.assertEqual([x[1] for x in cell], sorted((x[1] for x in cell), reverse=True), "du plus évident au plus rare")

    def test_stints_merge_seasons_and_skip_totals(self):
        career = {"regular": [
            {"season": "2003-04", "teamId": 1, "tri": "CLE", "gp": 79}, {"season": "2004-05", "teamId": 1, "tri": "CLE", "gp": 80},
            {"season": "2005-06", "teamId": 0, "tri": "TOT", "gp": 70}, {"season": "2005-06", "teamId": 2, "tri": "MIA", "gp": 40},
            {"season": "2005-06", "teamId": 3, "tri": "LAL", "gp": 30}, {"season": "2006-07", "teamId": 3, "tri": "LAL", "gp": 82},
        ]}
        self.assertEqual(games.stints(career), [
            {"teamId": 1, "tri": "CLE", "from": 2003, "to": 2004, "gp": 159},
            {"teamId": 2, "tri": "MIA", "from": 2005, "to": 2005, "gp": 40},
            {"teamId": 3, "tri": "LAL", "from": 2005, "to": 2006, "gp": 112},
        ])

    def test_mystery_has_three_teams_at_least(self):
        m = games.mystery("2026-12-03")
        self.assertTrue(m["ready"])
        self.assertGreaterEqual(len({s["teamId"] for s in m["stints"]}), 3)
        self.assertTrue(m["name"])
        self.assertEqual(m, games.mystery("2026-12-03"))

    def test_draft_rounds_and_best_score(self):
        d = games.draft("abc")
        self.assertEqual(len(d["rounds"]), 5)
        self.assertEqual(len({r["teamId"] for r in d["rounds"]}), 5)
        for r in d["rounds"]:
            self.assertEqual(len(r["players"]), 6)
            self.assertTrue(all(p["gp"] >= 120 for p in r["players"]))
        self.assertAlmostEqual(d["best"], sum(max(p["impact"] for p in r["players"]) for r in d["rounds"]), places=1)
        self.assertEqual(games.impact([1, "x", 10, 250, 100, 50, 10, 10]), round((250 + 120 + 75 + 40) / 10, 1))


if __name__ == "__main__":
    unittest.main()

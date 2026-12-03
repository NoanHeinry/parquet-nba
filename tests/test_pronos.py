"""Pronostics : verrouillage au coup d'envoi, barème, bilan de la saison. Aucun accès réseau."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from parquet import nba, pronos

LAL, BOS, NYK, MIA = 1610612747, 1610612738, 1610612752, 1610612748


def side(tid, tri, score=None):
    return {"id": tid, "tri": tri, "name": tri, "score": score, "wins": 1, "losses": 1}


def game(gid, status, away, home, start, a=None, hm=None, **extra):
    return {"id": gid, "status": status, "start": start, "away": side(away, "A", a), "home": side(home, "H", hm), "postponed": False, **extra}


class PronosTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pronos.init(Path(self.tmp.name) / "pronos.json")
        later = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        earlier = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.boards = {
            "2026-12-02": [game("0022600301", 3, LAL, BOS, "2026-12-03T00:30:00Z", 112, 104), game("0022600302", 3, NYK, MIA, "2026-12-03T00:30:00Z", 99, 101)],
            "2026-12-03": [game("0022600310", 1, LAL, NYK, later), game("0022600311", 1, BOS, MIA, earlier), game("0022600312", 2, MIA, LAL, earlier)],
        }
        self.state = {"day": "2026-12-03"}
        patch = mock.patch.object(nba, "scoreboard", side_effect=self.board)
        patch.start()
        self.addCleanup(patch.stop)
        for p in (mock.patch.object(nba, "current_season", return_value="2026-27"),
                  mock.patch.object(nba, "game_day_et", return_value=datetime(2026, 12, 3).date())):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        pronos.init(None)
        self.tmp.cleanup()

    def board(self, day):
        day = day or "2026-12-03"
        return {"date": day, "today": "2026-12-03", "prev": None, "next": None, "games": self.boards[day]}, {}

    def stored(self):
        return json.loads((Path(self.tmp.name) / "pronos.json").read_text())["picks"]

    def test_open_only_before_tip_off(self):
        pronos.save_pick("0022600310", "2026-12-03", LAL, "6-10")
        self.assertEqual(self.stored()["0022600310"]["team"], LAL)
        with self.assertRaisesRegex(ValueError, "commencé"):
            pronos.save_pick("0022600311", "2026-12-03", BOS, None)  # heure passée, statut pas encore mis à jour
        with self.assertRaisesRegex(ValueError, "commencé"):
            pronos.save_pick("0022600312", "2026-12-03", MIA, None)
        with self.assertRaisesRegex(ValueError, "ne joue pas"):
            pronos.save_pick("0022600310", "2026-12-03", MIA, None)
        with self.assertRaisesRegex(ValueError, "Écart"):
            pronos.save_pick("0022600310", "2026-12-03", LAL, "énorme")
        with self.assertRaisesRegex(ValueError, "programme"):
            pronos.save_pick("0022600399", "2026-12-03", LAL, None)
        pronos.save_pick("0022600310", "2026-12-03", None, None)
        self.assertNotIn("0022600310", self.stored())
        view, _ = pronos.day_view(None)
        self.assertEqual([g["open"] for g in view["games"]], [True, False, False])

    def test_scoring(self):
        res = {"winner": LAL, "margin": 8, "slot": "6-10"}
        self.assertEqual(pronos.points({"team": LAL, "margin": "6-10"}, res), 2)
        self.assertEqual(pronos.points({"team": LAL, "margin": "1-5"}, res), 1)
        self.assertEqual(pronos.points({"team": LAL}, res), 1)
        self.assertEqual(pronos.points({"team": BOS, "margin": "6-10"}, res), 0)
        self.assertEqual(pronos.margin_slot(5), "1-5")
        self.assertEqual(pronos.margin_slot(6), "6-10")
        self.assertEqual(pronos.margin_slot(31), "11+")
        self.assertEqual(pronos.season_of("0022600301"), "2026-27")

    def test_summary_settles_past_nights(self):
        # Pronostics faits la veille, avant les matchs (écrits directement : la veille est passée).
        (Path(self.tmp.name) / "pronos.json").write_text(json.dumps({"picks": {
            "0022600301": {"team": LAL, "margin": "6-10", "day": "2026-12-02", "home": BOS},  # bon vainqueur, bon écart : 2
            "0022600302": {"team": NYK, "margin": None, "day": "2026-12-02", "home": MIA},  # raté : 0
        }}))
        s = pronos.summary()
        self.assertEqual((s["points"], s["settled"], s["good"], s["exact"]), (2, 2, 1, 1))
        self.assertEqual(s["rate"], 0.5)
        self.assertEqual(s["homeRate"], 0.5)  # Boston perd à domicile, Miami gagne à domicile
        self.assertEqual(s["streak"], 0)
        self.assertEqual(s["bestStreak"], 1)
        self.assertEqual(s["months"], [{"month": "2026-12", "picks": 2, "good": 1, "points": 2}])
        self.assertEqual(self.stored()["0022600301"]["points"], 2, "le résultat est gardé")


if __name__ == "__main__":
    unittest.main()

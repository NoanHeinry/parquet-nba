"""Données des jeux : qui a joué pour quelle franchise, la grille du jour, le parcours mystère, la draft.

Tout part de la liste des joueurs de chaque franchise publiée par stats.nba.com
(« franchiseplayers » : matchs et totaux de chaque joueur passé par l'équipe, toutes époques).
Les 30 listes sont demandées une fois en arrière-plan (une trentaine de secondes la première fois),
puis gardées une semaine : pendant ce temps, les jeux qui en ont besoin affichent « préparation ».

Les tirages sont faits à partir d'une graine : la date pour les défis du jour (les mêmes toute la
journée), un nombre au hasard pour les parties libres.
"""

from __future__ import annotations

import random
import threading
import time
from datetime import datetime, timezone

from . import history, nba, palmares, teams_meta
from .net import SourceError, result_sets, stats_json

WEEK = 7 * 24 * 3600

# ---------------------------------------------------------------------------
# Joueurs de chaque franchise
# ---------------------------------------------------------------------------


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def franchise_players(team_id: int) -> list[dict]:
    def fetch() -> list[dict]:
        rows = result_sets(stats_json("franchiseplayers", {"LeagueID": "00", "PerMode": "Totals", "SeasonType": "Regular Season", "TeamID": team_id}))
        out = []
        for r in rows.get("FranchisePlayers") or []:
            pid = int(_num(r.get("PERSON_ID")))
            gp = int(_num(r.get("GP")))
            if pid and gp:
                out.append([pid, r.get("PLAYER") or "", gp, int(_num(r.get("PTS"))), int(_num(r.get("REB"))), int(_num(r.get("AST"))),
                            int(_num(r.get("STL"))), int(_num(r.get("BLK"))), 1 if str(r.get("ACTIVE_WITH_TEAM") or "") in ("1", "Y", "True") else 0])
        if not out:
            raise SourceError("liste des joueurs de la franchise vide", source="stats.nba.com")
        return out

    data, _ = nba._cache().get(f"games:fp:{team_id}", WEEK, fetch)
    return data


FP_FIELDS = ("id", "name", "gp", "pts", "reb", "ast", "stl", "blk", "active")

_state = {"status": "idle", "done": 0, "error": "", "started": 0.0}
_lock = threading.Lock()
_mapping: dict | None = None
_mapping_at = 0.0


def _build() -> None:
    global _mapping, _mapping_at
    by_player: dict[int, dict[int, list]] = {}
    try:
        for i, t in enumerate(teams_meta.TEAMS):
            for row in franchise_players(t["id"]):
                by_player.setdefault(row[0], {})[t["id"]] = row
            _state["done"] = i + 1
        _mapping, _mapping_at = by_player, time.time()
        _state["status"] = "ready"
    except SourceError as exc:
        _state.update(status="error", error=str(exc))


def franchises_by_player(wait: bool = False) -> dict | None:
    """{joueur: {franchise: ligne}} ; None tant que les 30 listes ne sont pas prêtes (la préparation démarre)."""
    with _lock:
        if _mapping is not None and time.time() - _mapping_at < WEEK:
            return _mapping
        if _state["status"] != "building":
            _state.update(status="building", done=0, error="", started=time.time())
            thread = threading.Thread(target=_build, name="parquet-jeux", daemon=True)
            thread.start()
        else:
            thread = None
    if wait and thread:
        thread.join()
        return _mapping
    return None


def progress() -> dict:
    return {"ready": False, "status": _state["status"], "done": _state["done"], "total": len(teams_meta.TEAMS), "error": _state["error"]}


def reset() -> None:
    """Pour les tests : oublie la correspondance en mémoire."""
    global _mapping
    with _lock:
        _mapping = None
        _state.update(status="idle", done=0, error="")


# ---------------------------------------------------------------------------
# Critères (autres que les équipes)
# ---------------------------------------------------------------------------


def _index() -> list[dict]:
    idx, _ = nba.player_index()
    pos = {k: i for i, k in enumerate(idx["fields"])}
    return [{k: row[i] for k, i in pos.items()} for row in idx["rows"]]


def criteria() -> dict[str, dict]:
    """Critères de la grille : {clé: {label, ids}}."""
    def fetch() -> dict:
        players = _index()
        out: dict[str, dict] = {}

        def add(key, label, ids):
            out[key] = {"label": label, "ids": sorted(ids)}

        def years(p):
            try:
                return int(p["to"] or 0) - int(p["from"] or 0) + 1
            except (TypeError, ValueError):
                return 0

        add("intl", "Né hors des États-Unis", {p["id"] for p in players if p.get("country") and p["country"] not in ("USA", "United States")})
        add("pick1", "Choisi n°1 de la draft", {p["id"] for p in players if p.get("draftNumber") == 1})
        add("top3", "Choisi dans les 3 premiers de la draft", {p["id"] for p in players if p.get("draftNumber") in (1, 2, 3)})
        add("undrafted", "Jamais drafté", {p["id"] for p in players if not p.get("draftYear") and int(p.get("from") or 0) >= 1970})
        add("long", "15 saisons ou plus en NBA", {p["id"] for p in players if years(p) >= 15})
        add("pts20", "20 points de moyenne en carrière", {p["id"] for p in players if p.get("statsTf") == "Career" and (p.get("pts") or 0) >= 20})
        by_name = history._name_index()
        for key, label in (("mvp", "MVP de la saison"), ("roy", "Rookie de l'année"), ("dpoy", "Défenseur de l'année"), ("smoy", "Sixième homme de l'année")):
            block = next((b for k, _, _, b in palmares.AWARDS if k == key), "")
            ids = set()
            for season, name, _team in (line.split("|") for line in block.strip().splitlines() if line.strip()):
                pid = history._player_id(by_name, name, int(season[:4]))
                if pid:
                    ids.add(pid)
            add(key, label, ids)
        return out

    data, _ = nba._cache().get("games:criteria", 24 * 3600, fetch)
    return data


# ---------------------------------------------------------------------------
# La grille
# ---------------------------------------------------------------------------

MIN_ANSWERS = 3


def _rng(seed: str) -> random.Random:
    return random.Random(f"parquet:{seed}")


def _members(spec: dict, mapping: dict, crit: dict) -> set[int]:
    if spec["kind"] == "team":
        return {pid for pid, teams in mapping.items() if spec["id"] in teams}
    return set(crit[spec["key"]]["ids"]) & set(mapping)


def make_grid(seed: str, mapping: dict, crit: dict) -> dict | None:
    r = _rng(f"grille:{seed}")
    team_ids = [t["id"] for t in teams_meta.TEAMS]
    crit_keys = [k for k, c in crit.items() if len(set(c["ids"]) & set(mapping)) >= 12]
    team_sets = {tid: {pid for pid, teams in mapping.items() if tid in teams} for tid in team_ids}
    for _ in range(600):
        n_crit = r.choice((0, 1, 1, 2)) if crit_keys else 0
        teams = r.sample(team_ids, 6 - n_crit)
        specs = [{"kind": "team", "id": t} for t in teams] + [{"kind": "crit", "key": k} for k in r.sample(crit_keys, min(n_crit, len(crit_keys)))]
        # Les critères vont en colonne : jamais un critère croisé avec un autre critère.
        rows, cols = specs[:3], specs[3:]
        sets = {}
        for s in specs:
            sets[id(s)] = team_sets[s["id"]] if s["kind"] == "team" else set(crit[s["key"]]["ids"]) & set(mapping)
        cells = [[sets[id(a)] & sets[id(b)] for b in cols] for a in rows]
        if all(len(c) >= MIN_ANSWERS for row in cells for c in row):
            def label(s):
                if s["kind"] == "team":
                    t = teams_meta.team(s["id"])
                    return {"kind": "team", "id": s["id"], "label": t["fullName"], "tri": t["tri"]}
                return {"kind": "crit", "key": s["key"], "label": crit[s["key"]]["label"]}

            def answers(cell: set, a: dict, b: dict) -> list:
                # Popularité : matchs joués avec les équipes de la case (plus c'est bas, plus la réponse est rare).
                def gp(pid):
                    teams = mapping[pid]
                    keys = [s["id"] for s in (a, b) if s["kind"] == "team"]
                    return sum(teams[k][2] for k in keys) if keys else sum(v[2] for v in teams.values())
                return sorted(([pid, gp(pid)] for pid in cell), key=lambda x: -x[1])

            return {
                "seed": seed,
                "rows": [label(s) for s in rows],
                "cols": [label(s) for s in cols],
                "cells": [[answers(cells[i][j], rows[i], cols[j]) for j in range(3)] for i in range(3)],
            }
    return None


def grid(seed: str) -> dict:
    mapping = franchises_by_player()
    if mapping is None:
        return progress()
    try:
        crit = criteria()
    except SourceError:
        crit = {}
    g = make_grid(seed, mapping, crit)
    if g is None:
        raise SourceError("impossible de composer une grille avec ces données", source="Parquet")
    return {"ready": True, **g}


# ---------------------------------------------------------------------------
# Le parcours mystère : deviner un joueur d'après la suite de ses équipes
# ---------------------------------------------------------------------------


def stints(career: dict) -> list[dict]:
    """Étapes d'une carrière dans l'ordre : [{teamId, from, to, gp}], une saison partagée compte pour chaque équipe."""
    out: list[dict] = []
    for row in career.get("regular") or []:
        tid = row.get("teamId")
        season = row.get("season") or ""
        if not tid or not season[:4].isdigit():
            continue  # ligne « TOT » d'une saison partagée
        year = int(season[:4])
        if out and out[-1]["teamId"] == tid:
            out[-1]["to"] = year
            out[-1]["gp"] += row.get("gp") or 0
        else:
            out.append({"teamId": tid, "tri": row.get("tri") or "", "from": year, "to": year, "gp": row.get("gp") or 0})
    return out


def mystery(seed: str) -> dict:
    mapping = franchises_by_player()
    if mapping is None:
        return progress()
    idx = {p["id"]: p for p in _index()}
    # Des joueurs connus : au moins 3 franchises et 500 matchs, dont l'index connaît le nom.
    pool = sorted(pid for pid, teams in mapping.items() if len(teams) >= 3 and sum(v[2] for v in teams.values()) >= 500 and pid in idx)
    if not pool:
        raise SourceError("pas assez de joueurs pour le parcours", source="Parquet")
    r = _rng(f"parcours:{seed}")
    r.shuffle(pool)
    for pid in pool[:12]:
        try:
            career, _ = nba.player_career(pid)
        except SourceError:
            continue
        path = stints(career)
        if len({s["teamId"] for s in path}) >= 3:
            p = idx[pid]
            return {
                "ready": True, "seed": seed, "id": pid, "name": f"{p['first']} {p['last']}".strip(),
                "stints": path,
                "hints": {
                    "pos": p.get("pos") or "", "country": p.get("country") or "", "college": p.get("college") or "",
                    "draftYear": p.get("draftYear"), "draftNumber": p.get("draftNumber"), "from": p.get("from"), "to": p.get("to"),
                    "pts": p.get("pts") if p.get("statsTf") == "Career" else None,
                },
            }
    raise SourceError("aucun parcours trouvé pour aujourd'hui", source="Parquet")


# ---------------------------------------------------------------------------
# Draft : 5 tours, une franchise par tour, un joueur de son histoire à choisir
# ---------------------------------------------------------------------------


def impact(row: list) -> float:
    """Note d'un joueur avec une franchise : sa production par match (points, rebonds, passes, interceptions, contres)."""
    gp = max(1, row[2])
    return round((row[3] + 1.2 * row[4] + 1.5 * row[5] + 2 * (row[6] + row[7])) / gp, 1)


def draft(seed: str, rounds: int = 5, choices: int = 6) -> dict:
    mapping = franchises_by_player()
    if mapping is None:
        return progress()
    idx = {p["id"]: p for p in _index()}
    r = _rng(f"draft:{seed}")
    teams = r.sample([t["id"] for t in teams_meta.TEAMS], rounds)
    out = []
    for tid in teams:
        rows = [row for row in franchise_players(tid) if row[2] >= 120]
        # Les 60 joueurs qui ont le plus joué pour la franchise : des noms qu'on peut reconnaître.
        rows.sort(key=lambda x: -x[2])
        picks = r.sample(rows[:60], min(choices, len(rows[:60])))
        cands = []
        for row in picks:
            p = idx.get(row[0]) or {}
            gp = max(1, row[2])
            cands.append({
                "id": row[0], "name": row[1] or f"{p.get('first', '')} {p.get('last', '')}".strip(), "pos": p.get("pos") or "",
                "from": p.get("from"), "to": p.get("to"), "gp": row[2],
                "pts": round(row[3] / gp, 1), "reb": round(row[4] / gp, 1), "ast": round(row[5] / gp, 1),
                "stl": round(row[6] / gp, 1), "blk": round(row[7] / gp, 1), "impact": impact(row),
            })
        out.append({"teamId": tid, "players": cands})
    best = round(sum(max(c["impact"] for c in rd["players"]) for rd in out if rd["players"]), 1)
    return {"ready": True, "seed": seed, "rounds": out, "best": best}


def today_seed() -> str:
    """Date du jour à Paris (les défis changent à minuit, heure française)."""
    now = datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        return now.astimezone(ZoneInfo("Europe/Paris")).date().isoformat()
    except Exception:  # noqa: BLE001 - pas de base des fuseaux : UTC+1 suffit
        return datetime.fromtimestamp(now.timestamp() + 3600, timezone.utc).date().isoformat()

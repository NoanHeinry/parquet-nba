"""Pronostics : choisir le vainqueur des matchs avant le coup d'envoi, et compter ses points.

Les pronostics restent sur le serveur (data/pronos.json) pour être les mêmes sur le téléphone et
l'ordinateur. Un pronostic n'est accepté que tant que le match n'a pas commencé (le serveur le
vérifie, pas seulement la page).

Barème : 1 point pour le bon vainqueur, 1 point de plus si l'écart final est aussi dans la bonne
tranche (1 à 5 points, 6 à 10, 11 ou plus). Un match reporté ne compte pas.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import nba, net
from .net import SourceError

MARGINS = {"1-5": (1, 5), "6-10": (6, 10), "11+": (11, 999)}
MARGIN_LABELS = {"1-5": "1 à 5 pts", "6-10": "6 à 10 pts", "11+": "11 pts ou plus"}
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GAME = re.compile(r"^\d{10}$")

PATH: Path | None = None
_lock = threading.Lock()


def init(path: Path | None) -> None:
    global PATH
    PATH = Path(path) if path else None


def _file() -> Path | None:
    """Les pronostics de la personne connectée : chacun les siens quand l'accès est sur invitation
    (le propriétaire garde pronos.json)."""
    if PATH is None:
        return None
    from . import access

    me = access.current()
    if not access.enabled() or not me or me["admin"]:
        return PATH
    return PATH.with_name(f"pronos-{re.sub(r'[^0-9a-f]', '', me['id'])}.json")


def _load() -> dict:
    path = _file()
    if path is None:
        return {"picks": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data.get("picks"), dict) else {"picks": {}}
    except (OSError, ValueError, AttributeError):
        return {"picks": {}}


def _save(data: dict) -> None:
    path = _file()
    if path is None:
        raise RuntimeError("stockage des pronostics non configuré")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _now() -> datetime:
    if net.DEMO:  # la démo vit à une heure figée
        from . import demo
        return _parse(demo.NOW_UTC) or datetime.now(timezone.utc)
    return datetime.now(timezone.utc)


def _parse(value: str) -> datetime | None:
    try:
        return datetime.strptime((value or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def is_open(game: dict) -> bool:
    """On peut encore pronostiquer : match pas commencé, coup d'envoi pas encore passé."""
    if game.get("status") != 1 or game.get("postponed"):
        return False
    start = _parse(game.get("start") or "")
    return start is None or _now() < start


def margin_slot(margin: int) -> str:
    return next((k for k, (lo, hi) in MARGINS.items() if lo <= margin <= hi), "11+")


def outcome(game: dict) -> dict | None:
    """Résultat d'un match terminé : vainqueur et tranche d'écart."""
    if game.get("status") != 3:
        return None
    a, h = game.get("away") or {}, game.get("home") or {}
    if a.get("score") is None or h.get("score") is None or a["score"] == h["score"]:
        return None
    win = a if a["score"] > h["score"] else h
    margin = abs(a["score"] - h["score"])
    return {"winner": win.get("id"), "margin": margin, "slot": margin_slot(margin), "homeWon": win is h}


def points(pick: dict, result: dict | None) -> int | None:
    if not result or not pick:
        return None
    if pick.get("team") != result["winner"]:
        return 0
    return 2 if pick.get("margin") == result["slot"] else 1


def _settle(pick: dict, game: dict) -> bool:
    """Enregistre le résultat dans le pronostic une fois le match fini. Renvoie True si ça a changé."""
    if pick.get("result") or game.get("postponed"):
        if game.get("postponed") and not pick.get("void"):
            pick["void"] = True
            return True
        return False
    res = outcome(game)
    if not res:
        return False
    pick["result"] = res
    pick["points"] = points(pick, res)
    return True


def day_view(day: str | None) -> tuple[dict, dict]:
    """Les matchs d'une journée avec le pronostic de chacun, ce qu'il a rapporté et ce qui est encore ouvert."""
    board, meta = nba.scoreboard(day)
    with _lock:
        data = _load()
        changed = False
        games = []
        for g in board["games"]:
            if not GAME.match(g.get("id") or "") or not (g.get("away") or {}).get("id") or not (g.get("home") or {}).get("id"):
                continue
            pick = data["picks"].get(g["id"])
            if pick:
                changed |= _settle(pick, g)
            res = outcome(g)
            games.append({
                "id": g["id"], "kind": g.get("kind"), "status": g["status"], "statusText": g.get("statusText"), "start": g.get("start"),
                "postponed": g.get("postponed"), "away": g["away"], "home": g["home"], "open": is_open(g), "label": g.get("label"),
                "pick": {k: pick.get(k) for k in ("team", "margin")} if pick else None,
                "result": res, "points": points(pick, res) if pick else None,
            })
        if changed:
            _save(data)
    return {
        "date": board["date"], "today": board["today"], "prev": board.get("prev"), "next": board.get("next"),
        "games": games, "margins": [{"id": k, "label": v} for k, v in MARGIN_LABELS.items()],
    }, meta


def save_pick(game_id: str, day: str, team: int | None, margin: str | None) -> dict:
    """Enregistre (ou retire, team=None) un pronostic. Lève ValueError avec un message lisible."""
    if not GAME.match(game_id or "") or not DAY.match(day or ""):
        raise ValueError("Match inconnu.")
    if margin is not None and margin not in MARGINS:
        raise ValueError("Écart inconnu.")
    board, _ = nba.scoreboard(day)
    game = next((g for g in board["games"] if g.get("id") == game_id), None)
    if not game:
        raise ValueError("Ce match n'est pas au programme de ce jour-là.")
    if not is_open(game):
        raise ValueError("Trop tard : le match a commencé.")
    ids = {(game.get("away") or {}).get("id"), (game.get("home") or {}).get("id")}
    if team is not None and team not in ids:
        raise ValueError("Cette équipe ne joue pas ce match.")
    with _lock:
        data = _load()
        if team is None:
            data["picks"].pop(game_id, None)
        else:
            data["picks"][game_id] = {"team": team, "margin": margin, "day": day, "at": _now().isoformat(timespec="seconds"),
                                      "home": (game.get("home") or {}).get("id")}
        _save(data)
    return {"gameId": game_id, "pick": None if team is None else {"team": team, "margin": margin}}


def season_of(game_id: str) -> str:
    """'0022600123' -> '2026-27'."""
    try:
        y = 2000 + int(game_id[3:5])
    except (TypeError, ValueError):
        return ""
    return f"{y}-{str(y + 1)[-2:]}"


def summary(season: str | None = None, settle_days: int = 40) -> dict:
    """Bilan d'une saison : points, réussite, séries, mois par mois, et la référence « toujours l'équipe à domicile »."""
    season = season or nba.current_season()
    with _lock:
        data = _load()
    picks = {gid: p for gid, p in data["picks"].items() if season_of(gid) == season}

    # Résultats pas encore relevés : on repasse sur les journées terminées (au plus settle_days).
    today = nba.game_day_et().isoformat()
    pending_days = sorted({p.get("day") for p in picks.values() if not p.get("result") and not p.get("void") and (p.get("day") or "9") < today})
    updates: dict[str, dict] = {}
    for day in pending_days[-settle_days:]:
        try:
            board, _ = nba.scoreboard(day)
        except SourceError:
            continue
        for g in board["games"]:
            if g.get("id") in picks:
                p = dict(picks[g["id"]])
                if _settle(p, g):
                    updates[g["id"]] = p
    if updates:
        with _lock:
            data = _load()
            for gid, p in updates.items():
                if gid in data["picks"]:
                    data["picks"][gid] = p
            _save(data)
        picks.update(updates)

    settled = sorted((p for p in picks.values() if p.get("result")), key=lambda p: (p.get("day") or "", p.get("at") or ""))
    total = sum(p.get("points") or 0 for p in settled)
    good = sum(1 for p in settled if (p.get("points") or 0) > 0)
    exact = sum(1 for p in settled if p.get("points") == 2)
    home_good = sum(1 for p in settled if p["result"].get("homeWon"))
    streak = best = 0
    for p in settled:
        streak = streak + 1 if (p.get("points") or 0) > 0 else 0
        best = max(best, streak)
    months: dict[str, dict] = {}
    for p in settled:
        m = months.setdefault((p.get("day") or "")[:7], {"month": (p.get("day") or "")[:7], "picks": 0, "good": 0, "points": 0})
        m["picks"] += 1
        m["good"] += 1 if (p.get("points") or 0) > 0 else 0
        m["points"] += p.get("points") or 0
    days: dict[str, dict] = {}
    for p in settled:
        d = days.setdefault(p.get("day") or "", {"day": p.get("day") or "", "picks": 0, "good": 0, "points": 0})
        d["picks"] += 1
        d["good"] += 1 if (p.get("points") or 0) > 0 else 0
        d["points"] += p.get("points") or 0
    perfect = [d for d in days.values() if d["picks"] >= 3 and d["good"] == d["picks"]]
    return {
        "season": season,
        "picks": len(picks),
        "settled": len(settled),
        "waiting": sum(1 for p in picks.values() if not p.get("result") and not p.get("void")),
        "points": total,
        "good": good,
        "exact": exact,
        "rate": good / len(settled) if settled else None,
        "homeRate": home_good / len(settled) if settled else None,
        "streak": streak,
        "bestStreak": best,
        "perfectNights": len(perfect),
        "bestNight": max(days.values(), key=lambda d: (d["points"], d["good"]), default=None),
        "months": sorted(months.values(), key=lambda m: m["month"]),
        "last": [
            {"gameId": gid, "day": p.get("day"), "team": p.get("team"), "margin": p.get("margin"), "points": p.get("points"), "result": p.get("result")}
            for gid, p in sorted(((g, p) for g, p in picks.items() if p.get("result")), key=lambda x: (x[1].get("day") or "", x[0]), reverse=True)[:10]
        ],
    }

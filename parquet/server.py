"""Petit serveur HTTP local : sert l'interface (dossier web/) et l'API JSON (/api/...)."""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import os
import re
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from . import __version__, access, extras, games, history, nba, net, photos, player_news, player_season, pronos, season, settings, teams_meta, teamstats, verify
from .net import SourceError

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"

# Types MIME fixés à la main : sous Windows, le registre renvoie parfois text/plain
# pour les .js, ce qui empêche le navigateur de charger les modules.
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".txt": "text/plain; charset=utf-8",
}

Route = tuple[re.Pattern, Callable[..., tuple[Any, dict]]]
ROUTES: list[Route] = []


def route(pattern: str):
    def register(fn):
        ROUTES.append((re.compile(f"^{pattern}$"), fn))
        return fn

    return register


class Raw:
    """Réponse qui n'est pas du JSON (fichier à télécharger)."""

    def __init__(self, body: str, content_type: str, filename: str | None = None):
        self.body = body.encode("utf-8")
        self.content_type = content_type
        self.filename = filename


def _no_meta(data: Any) -> tuple[Any, dict]:
    return data, {"fetchedAt": time.time(), "stale": False}


@route(r"/api/status")
def api_status(q):
    return _no_meta(
        {"version": __version__, "season": nba.current_season(), "gameDay": nba.game_day_et().isoformat(), "demo": net.DEMO}
    )


@route(r"/api/sante")
def api_sante(q):
    # Contrôle de santé du déploiement automatique : accessible sans code d'accès, ne dit que la version.
    return _no_meta({"ok": True, "version": __version__})


@route(r"/api/push/cle")
def api_push_key(q):
    from . import push

    if push.STORE is None:
        return _no_meta({"available": False})
    return _no_meta({"available": True, "publicKey": push.STORE.vapid.public_b64, "subscribers": len(push.STORE.subs)})


@route(r"/api/photos")
def api_photos(q):
    # Photos de joueurs choisies par l'utilisateur : {identifiant: version}.
    return _no_meta({"photos": photos.listing()})


@route(r"/api/deploiement")
def api_deploiement(q):
    from . import autodeploy

    return _no_meta(autodeploy.public_state())


@route(r"/api/diagnostic")
def api_diagnostic(q):
    return _no_meta(nba.diagnostic())


@route(r"/api/verify")
def api_verify(q):
    return _no_meta(verify.run_all())


@route(r"/api/scoreboard")
def api_scoreboard(q):
    day = q.get("date")
    if day and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = None
    return nba.scoreboard(day)


@route(r"/api/calendar")
def api_calendar(q):
    return nba.calendar()


@route(r"/api/game/(\d{10})")
def api_game(q, game_id):
    return nba.game_box(game_id)


@route(r"/api/game/(\d{10})/pbp")
def api_pbp(q, game_id):
    return nba.game_pbp(game_id)


@route(r"/api/game/(\d{10})/extras")
def api_game_extras(q, game_id):
    return extras.game_extras(game_id)


@route(r"/api/game/(\d{10})/video")
def api_game_video(q, game_id):
    return extras.game_video(game_id)


@route(r"/api/videos/night")
def api_night_videos(q):
    day = q.get("date") or ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = nba.game_day_et().isoformat()
    return extras.night_videos(day)


def _int_param(q: dict, name: str) -> int | None:
    value = q.get(name) or ""
    return int(value) if value.isdigit() else None


@route(r"/api/injuries/all")
def api_injuries_all(q):
    return _no_meta(extras.all_injuries(_int_param(q, "team")))


@route(r"/api/injuries")
def api_injuries(q):
    game = q.get("game") if re.fullmatch(r"\d{10}", q.get("game") or "") else None
    return extras.injuries_for(team_id=_int_param(q, "team"), game_id=game)


@route(r"/api/transactions")
def api_transactions(q):
    kind = q.get("type") if q.get("type") in extras.TYPE_FR else None
    days = _int_param(q, "days")
    return extras.transactions(
        team_id=_int_param(q, "team"), player_id=_int_param(q, "player"), kind=kind,
        days=120 if days is None else days, limit=min(_int_param(q, "limit") or 300, 2000),
    )


@route(r"/api/pronos")
def api_pronos(q):
    day = q.get("date") or None
    if day and not pronos.DAY.match(day):
        day = None
    return pronos.day_view(day)


@route(r"/api/pronos/bilan")
def api_pronos_summary(q):
    season = q.get("saison") or None
    return _no_meta(pronos.summary(season if season and nba.valid_season(season) else None))


def _seed(q) -> str:
    seed = q.get("graine") or ""
    return seed if re.fullmatch(r"[A-Za-z0-9-]{1,24}", seed) else games.today_seed()


@route(r"/api/jeux/grille")
def api_games_grid(q):
    return _no_meta(games.grid(_seed(q)))


@route(r"/api/jeux/parcours")
def api_games_mystery(q):
    return _no_meta(games.mystery(_seed(q)))


@route(r"/api/jeux/draft")
def api_games_draft(q):
    return _no_meta(games.draft(_seed(q)))


def _team_list(value: str) -> list[int]:
    ids = sorted({int(x) for x in (value or "").split(",") if x.strip().isdigit() and teams_meta.team(int(x))})
    return ids[:30]


@route(r"/api/agenda/lien")
def api_agenda_link(q):
    ids = _team_list(q.get("equipes", ""))
    if not ids:
        raise SourceError("Aucune équipe choisie", status=404, source="Parquet")
    ids_text = "-".join(str(i) for i in ids)
    return _no_meta({"path": f"/agenda/{settings.agenda_token(ids)}/{ids_text}.ics", "teams": ids})


@route(r"/api/moi")
def api_me(q):
    """Qui est connecté : le site est-il protégé, et cette personne gère-t-elle les accès ?"""
    me = access.current()
    return _no_meta({"protected": access.enabled(), "name": me["name"] if me else "", "admin": bool(me and me["admin"])})


@route(r"/api/acces")
def api_access(q):
    if not access.enabled() or not access.is_admin():
        raise SourceError("Réservé au propriétaire de ce Parquet", status=403, source="Parquet")
    return _no_meta(access.overview())


@route(r"/api/settings")
def api_settings(q):
    return _no_meta({"youtube": settings.youtube_status()})


@route(r"/api/standings")
def api_standings(q):
    return nba.standings(q.get("season"))


@route(r"/api/playoffs")
def api_playoffs(q):
    return nba.playoffs(q.get("season"))


@route(r"/api/teams")
def api_teams(q):
    if q.get("meta"):
        return _no_meta({"teams": teams_meta.TEAMS})
    return nba.teams_overview()


@route(r"/api/teams/advanced")
def api_teams_advanced(q):
    return teamstats.league_advanced(q.get("season"))


@route(r"/api/team/(\d+)/profile")
def api_team_profile(q, team_id):
    return teamstats.team_profile(int(team_id))


@route(r"/api/h2h/(\d+)/(\d+)")
def api_h2h(q, a, b):
    if a == b:
        raise ValueError("Choisis deux équipes différentes.")
    return teamstats.head_to_head(int(a), int(b))


@route(r"/api/team/(\d+)")
def api_team(q, team_id):
    return nba.team_details(int(team_id))


@route(r"/api/team/(\d+)/roster")
def api_team_roster(q, team_id):
    return nba.team_roster(int(team_id), q.get("season"))


@route(r"/api/team/(\d+)/history")
def api_team_history(q, team_id):
    return nba.team_history(int(team_id))


@route(r"/api/team/(\d+)/schedule")
def api_team_schedule(q, team_id):
    return nba.team_schedule(int(team_id))


@route(r"/api/team/(\d+)/calendar\.ics")
def api_team_calendar(q, team_id):
    body, filename = nba.team_calendar_ics(int(team_id))
    return Raw(body, "text/calendar; charset=utf-8", filename), {}


@route(r"/api/recap")
def api_recap(q):
    day = q.get("date")
    if day and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = None
    return nba.recap(day)


@route(r"/api/team/(\d+)/bio")
def api_team_bio(q, team_id):
    return nba.team_bio(int(team_id))


@route(r"/api/players/index")
def api_player_index(q):
    return nba.player_index()


@route(r"/api/race")
def api_race(q):
    return season.playoff_race()


@route(r"/api/awards/race")
def api_awards_race(q):
    return season.awards_race(q.get("season"))


@route(r"/api/records")
def api_records(q):
    return history.records("Playoffs" if q.get("type") == "playoffs" else "Regular Season")


@route(r"/api/records/match")
def api_records_game(q):
    return history.records_game()


@route(r"/api/records/saison")
def api_records_season(q):
    return history.records_season()


@route(r"/api/palmares")
def api_palmares(q):
    return history.palmares_data()


@route(r"/api/draft")
def api_draft(q):
    year = _int_param(q, "year")
    team = _int_param(q, "team")
    return nba.draft(year=year, team=team)


@route(r"/api/player/(\d+)")
def api_player(q, player_id):
    return nba.player_info(int(player_id))


@route(r"/api/player/(\d+)/season")
def api_player_season(q, player_id):
    return player_season.season_detail(int(player_id), q.get("season"))


@route(r"/api/player/(\d+)/career")
def api_player_career(q, player_id):
    return nba.player_career(int(player_id))


@route(r"/api/player/(\d+)/awards")
def api_player_awards(q, player_id):
    return nba.player_awards(int(player_id))


@route(r"/api/player/(\d+)/actu")
def api_player_news(q, player_id):
    # Actualité : état de santé (rapport officiel) et faits récents (records, absences, transactions…).
    return player_news.player_news(int(player_id))


@route(r"/api/player/(\d+)/gamelog")
def api_player_gamelog(q, player_id):
    return nba.player_gamelog(int(player_id))


@route(r"/api/player/(\d+)/bio")
def api_player_bio(q, player_id):
    return nba.player_bio(int(player_id))


@route(r"/api/leaders")
def api_leaders(q):
    return nba.leaders(q.get("season"))


class Handler(BaseHTTPRequestHandler):
    server_version = f"Parquet/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # silence : pas de ligne par requête
        return

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        accepts_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "")
        compressible = content_type.startswith(("application/json", "text/"))
        if accepts_gzip and compressible and len(body) > 1400:
            body = gzip.compress(body, compresslevel=5)
            extra = {**(extra or {}), "Content-Encoding": "gzip"}
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json") else "no-cache")
        self._send_cdn_headers()
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_cdn_headers(self) -> None:
        # Derrière Cloudflare (tunnel) : rien n'est gardé dans le cache du CDN, sinon une mise à jour
        # du code pourrait rester invisible sur les téléphones.
        self.send_header("CDN-Cache-Control", "no-store")
        self.send_header("Cloudflare-CDN-Cache-Control", "no-store")
        # Ouvert en https par l'adresse publique : le navigateur retient de ne plus jamais passer
        # par http (même si on tape l'adresse sans « https:// »).
        if self._public_scheme() == "https":
            self.send_header("Strict-Transport-Security", "max-age=15552000")

    def _public_scheme(self) -> str:
        """Protocole utilisé par le visiteur quand Parquet est derrière un tunnel (Cloudflare…), sinon ""."""
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        if proto in ("http", "https"):
            return proto
        visitor = self.headers.get("CF-Visitor") or ""
        match = re.search(r'"scheme"\s*:\s*"(https?)"', visitor)
        return match.group(1) if match else ""

    def _force_https(self) -> bool:
        """Adresse publique ouverte en http:// : renvoie vers la même page en https://.
        Vrai si la redirection est envoyée. Le réseau local (http://192.168…:8765) n'est pas concerné."""
        if self._public_scheme() != "http":
            return False
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) or re.fullmatch(r"[0-9.]+", host):
            return False
        target = "https://" + host + (self.path if self.path.startswith("/") else "/")
        self._send(301 if self.command in ("GET", "HEAD") else 308, b"", "text/plain; charset=utf-8", {"Location": target, "Connection": "close"})
        self.close_connection = True  # un éventuel contenu envoyé (POST) n'a pas été lu
        return True

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _same_origin(self) -> bool:
        """Refuse les envois venant d'un autre site (une page web ne doit pas pouvoir modifier les réglages)."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        # Derrière un tunnel (Cloudflare, Tailscale), l'adresse publique peut arriver dans X-Forwarded-Host.
        hosts = {self.headers.get("Host") or "", self.headers.get("X-Forwarded-Host") or ""} - {""}
        return urlsplit(origin).netloc in hosts

    # -- Code d'accès (facultatif, voir access.py) ----------------------------------------

    def _https(self) -> bool:
        return self._public_scheme() == "https"

    def _gate(self, path: str) -> bool:
        """Vrai si la requête peut continuer ; sinon la page « accès sur invitation » est déjà envoyée."""
        if access.allowed(path, self.headers.get("Cookie")):
            return True
        if path.startswith("/api/"):
            self._json(401, {"error": "Parquet est accessible sur invitation : recharge la page.", "access": True})
        elif path in ("", "/") or path.endswith(".html") or "." not in path.rsplit("/", 1)[-1]:
            self._send(401, access.locked_page(), "text/html; charset=utf-8")
        else:
            self._send(401, "Accès sur invitation".encode("utf-8"), "text/plain; charset=utf-8")
        return False

    def _redirect(self, location: str, cookie: str | None = None) -> None:
        extra = {"Location": location}
        if cookie:
            extra["Set-Cookie"] = cookie
        self._send(303, b"", "text/plain; charset=utf-8", extra)

    def _invitation(self, token: str, use: bool) -> None:
        """/acces/<jeton> : GET montre la page d'invitation sans rien consommer (les aperçus de liens
        des messageries l'ouvrent d'eux-mêmes) ; POST (le bouton) ouvre l'accès à cet appareil."""
        no_store = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Referrer-Policy": "same-origin"}
        if not use:
            name, result = access.peek(token)
            if name is None:
                self._send(410, access.invite_error_page(result), "text/html; charset=utf-8", no_store)
            else:
                self._send(200, access.invite_page(name), "text/html; charset=utf-8", no_store)
            return
        if not self._same_origin():
            self._send(403, "Requête refusée".encode("utf-8"), "text/plain; charset=utf-8")
            return
        session, result = access.redeem(token, self.headers.get("User-Agent") or "")
        if not session:
            self._send(410, access.invite_error_page(result), "text/html; charset=utf-8", no_store)
            return
        self._redirect("/#/", access.set_cookie(session, self._https()))

    def _access_admin(self) -> None:
        """POST /api/acces {"action", ...} : gestion des accès, réservée au propriétaire."""
        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        if not access.enabled() or not access.is_admin():
            self._json(403, {"error": "Réservé au propriétaire de ce Parquet."})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(length, 4096)) or b"{}") if 0 < length <= 4096 else {}
            action = str(body.get("action") or "")
            pid = str(body.get("person") or "")
            out = {}
            if action == "add":
                person = access.add_person(str(body.get("name") or ""))
                out["link"] = self._invite_url(access.create_invite(person["id"]))
                out["person"] = person["id"]
            elif action == "invite":
                out["link"] = self._invite_url(access.create_invite(pid))
            elif action == "remove-device":
                access.remove_device(pid, str(body.get("device") or ""))
            elif action == "cancel-invite":
                access.cancel_invite(pid, str(body.get("invite") or ""))
            elif action == "remove-person":
                access.remove_person(pid)
            elif action == "rename":
                access.rename_person(pid, str(body.get("name") or ""))
            elif action == "contact":
                access.set_contact(str(body.get("email") or ""))
            else:
                raise ValueError("Action inconnue.")
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        except (OSError, AttributeError, TypeError) as exc:
            self._json(500, {"error": f"Impossible d'enregistrer ({exc.__class__.__name__})"})
            return
        self._json(200, {"data": {**out, **access.overview()}, "meta": {}})

    def _invite_url(self, token: str) -> str:
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost:8765"
        return f"{self._public_scheme() or 'http'}://{host}/acces/{token}"

    def do_POST(self) -> None:
        if self._force_https():
            return
        path = urlsplit(self.path).path
        if path == "/acces":
            self._redirect("/")  # ancien formulaire du code partagé : il n'existe plus
            return
        if path.startswith("/acces/") and path != "/acces/sortie":
            self._invitation(path[len("/acces/"):], use=True)
            return
        if not self._gate(path):
            return
        if path == "/api/acces":
            self._access_admin()
            return
        if path.startswith("/api/push/"):
            self._push(path)
            return
        if path.startswith("/api/photos/"):
            self._photo_upload(path)
            return
        if path == "/api/video/bloquee":
            self._video_blocked()
            return
        if path == "/api/pronos":
            self._prono()
            return
        if path != "/api/settings/youtube":
            self._json(404, {"error": "Adresse d'API inconnue"})
            return
        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        if access.enabled() and not access.is_admin():
            self._json(403, {"error": "Seul le propriétaire de ce Parquet peut changer la clé YouTube."})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(min(length, 4096)) or b"{}") if 0 < length <= 4096 else {}
            key = str(payload.get("key") or "").strip()
        except (ValueError, AttributeError):
            self._json(400, {"error": "Requête illisible"})
            return
        if key and not re.fullmatch(r"[A-Za-z0-9_\-]{20,80}", key):
            self._json(400, {"error": "Cette clé n'a pas le bon format : une clé d'API YouTube ressemble à « AIza… » (39 caractères)."})
            return
        if key:
            problem = extras.verify_key(key)
            if problem:
                self._json(400, {"error": problem})
                return
        try:
            settings.save({"youtubeKey": key})
        except (OSError, RuntimeError) as exc:
            self._json(500, {"error": f"Impossible d'enregistrer la clé ({exc.__class__.__name__})"})
            return
        self._json(200, {"data": {"youtube": settings.youtube_status()}, "meta": {}})

    def _prono(self) -> None:
        """POST /api/pronos {"gameId", "date", "team" (ou null pour retirer), "margin"}."""
        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(length, 2048)) or b"{}") if 0 < length <= 2048 else {}
            team = body.get("team")
            team = int(team) if team is not None else None
            margin = body.get("margin") or None
            result = pronos.save_pick(str(body.get("gameId") or ""), str(body.get("date") or ""), team, margin)
        except (ValueError, TypeError, AttributeError) as exc:
            self._json(400, {"error": str(exc) if isinstance(exc, ValueError) and str(exc).endswith(".") else "Requête illisible"})
            return
        except SourceError as exc:
            self._json(502, {"error": f"Programme du jour indisponible ({exc})"})
            return
        except (OSError, RuntimeError) as exc:
            self._json(500, {"error": f"Impossible d'enregistrer le pronostic ({exc.__class__.__name__})"})
            return
        self._json(200, {"data": result, "meta": {}})

    def _video_blocked(self) -> None:
        """POST /api/video/bloquee {"videoId"} : le lecteur YouTube a refusé la vidéo dans ce pays."""
        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(min(length, 1024)) or b"{}") if 0 < length <= 1024 else {}
            video_id = str(payload.get("videoId") or "")
        except (ValueError, AttributeError):
            video_id = ""
        if not extras.report_blocked(video_id):
            self._json(400, {"error": "Identifiant de vidéo invalide"})
            return
        self._json(200, {"data": {"ok": True}, "meta": {}})

    def _photo_upload(self, path: str) -> None:
        """POST /api/photos/<joueur> (image en corps de requête) ou /api/photos/<joueur>/supprimer."""
        m = re.fullmatch(r"/api/photos/(\d{1,12})(/supprimer)?", path)
        if not m:
            self._json(404, {"error": "Adresse d'API inconnue"})
            return
        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        if not photos.may_edit(self.client_address[0], self.headers, access.enabled(), access.is_admin()):
            self._json(
                403,
                {"error": "Depuis Internet, changer une photo demande un code d'accès sur le site (commande « parquet code »), pour que personne d'autre ne puisse le faire. Sinon, fais-le depuis le Wi-Fi de la maison."},
            )
            return
        player_id, delete = m.group(1), bool(m.group(2))
        if delete:
            photos.remove(player_id)
            self._json(200, {"data": {"photos": photos.listing()}, "meta": {}})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > photos.MAX_BYTES:
            self.close_connection = True
            self._json(413, {"error": "La photo doit peser moins de 3 Mo."})
            return
        body = self.rfile.read(length)
        try:
            photos.save(player_id, body)
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        except (OSError, RuntimeError) as exc:
            self._json(500, {"error": f"Impossible d'enregistrer la photo ({exc.__class__.__name__})"})
            return
        self._json(200, {"data": {"photos": photos.listing()}, "meta": {}})

    def _push(self, path: str) -> None:
        """Abonnement aux notifications push (voir push.py)."""
        from . import push

        if not self._same_origin():
            self._json(403, {"error": "Requête refusée"})
            return
        if push.STORE is None:
            self._json(503, {"error": "Notifications indisponibles sur ce serveur."})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(min(length, 8192)) or b"{}") if 0 < length <= 8192 else {}
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError:
            self._json(400, {"error": "Requête illisible"})
            return
        sub = payload.get("subscription") or {}
        endpoint = str(sub.get("endpoint") or payload.get("endpoint") or "")
        try:
            if path == "/api/push/abonnement":
                origin = self.headers.get("Origin") or ""
                sid = push.STORE.subscribe(sub, payload.get("prefs") or {}, origin)
                self._json(200, {"data": {"id": sid, "prefs": push.STORE.subs[sid]["prefs"]}, "meta": {}})
            elif path == "/api/push/desabonnement":
                self._json(200, {"data": {"removed": push.STORE.unsubscribe(endpoint)}, "meta": {}})
            elif path == "/api/push/test":
                sid = push._sub_id(endpoint)
                if sid not in push.STORE.subs:
                    self._json(404, {"error": "Cet appareil n'est pas abonné."})
                    return
                ok = push.STORE.deliver(sid, push.test_message(), ttl=600)
                self._json(200 if ok else 502, {"data": {"sent": ok}, "meta": {}} if ok else {"error": "Le service de notification de ton navigateur a refusé l'envoi."})
            else:
                self._json(404, {"error": "Adresse d'API inconnue"})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if self._force_https():
            return
        parts = urlsplit(self.path)
        path = parts.path
        if path == "/acces/sortie":
            self._redirect("/", access.clear_cookie())
            return
        if path == "/acces":
            if access.allowed(path, self.headers.get("Cookie")):
                self._redirect("/")
            else:
                self._send(401, access.locked_page(), "text/html; charset=utf-8")
            return
        if path.startswith("/acces/"):
            self._invitation(path[len("/acces/"):], use=False)
            return
        if path.startswith("/agenda/"):
            self._agenda(path)  # lu par l'application d'agenda, sans le code d'accès : protégé par son jeton
            return
        if not self._gate(path):
            return
        if path.startswith("/api/"):
            self._api(path, {k: v[0] for k, v in parse_qs(parts.query).items()})
        elif path.startswith("/photos/"):
            self._photo(path)
        else:
            self._static(path)

    def _agenda(self, path: str) -> None:
        """GET /agenda/<jeton>/<équipes>.ics : agenda des matchs auquel le téléphone s'abonne."""
        m = re.fullmatch(r"/agenda/([0-9a-f]{20})/([\d-]{10,400})\.ics", path)
        ids = _team_list(m.group(2).replace("-", ",")) if m else []
        if not m or not ids or not hmac.compare_digest(m.group(1), settings.agenda_token(ids)):
            self._send(404, b"Agenda introuvable", "text/plain; charset=utf-8")
            return
        names = ", ".join(teams_meta.team(i)["name"] for i in ids)
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost:8765"
        try:
            body = nba.calendar_ics(ids, f"NBA · {names}", f"{self._public_scheme() or 'http'}://{host}")
        except SourceError as exc:
            self._send(502, f"Calendrier indisponible ({exc})".encode(), "text/plain; charset=utf-8")
            return
        self._send(200, body.encode("utf-8"), "text/calendar; charset=utf-8")

    def _api(self, path: str, query: dict) -> None:
        for pattern, fn in ROUTES:
            m = pattern.match(path)
            if not m:
                continue
            try:
                data, meta = fn(query, *m.groups())
                if isinstance(data, Raw):
                    extra = {"Content-Disposition": f'attachment; filename="{data.filename}"'} if data.filename else None
                    self._send(200, data.body, data.content_type, extra)
                else:
                    self._json(200, {"data": data, "meta": meta})
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return  # la page a été fermée avant la fin de la réponse
            except SourceError as exc:
                status = 404 if exc.status == 404 else 403 if (exc.status == 403 and exc.source == "Parquet") else 502
                self._json(status, {"error": str(exc), "source": exc.source})
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc(file=sys.stderr)
                self._json(500, {"error": f"Erreur interne : {exc.__class__.__name__}"})
            return
        self._json(404, {"error": "Adresse d'API inconnue"})

    def _photo(self, path: str) -> None:
        m = re.fullmatch(r"/photos/(\d{1,12})", path)
        found = photos.read(m.group(1)) if m else None
        if not found:
            self._send(404, "Photo introuvable".encode("utf-8"), "text/plain; charset=utf-8")
            return
        body, content_type = found
        etag = 'W/"' + hashlib.sha1(body).hexdigest()[:20] + '"'
        if etag in [t.strip() for t in (self.headers.get("If-None-Match") or "").split(",")]:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self._send_cdn_headers()
            self.end_headers()
            return
        self._send(200, body, content_type, {"ETag": etag})

    def _static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        target = (WEB_ROOT / path.lstrip("/")).resolve()
        if WEB_ROOT not in target.parents or not target.is_file():
            self._send(404, "Page introuvable".encode("utf-8"), "text/plain; charset=utf-8")
            return
        content_type = MIME.get(target.suffix.lower(), "application/octet-stream")
        body = target.read_bytes()
        # Étiquette du contenu : le navigateur revérifie chaque fichier à chaque ouverture ; s'il n'a pas
        # changé, le serveur répond « 304 » sans le renvoyer (rapide), sinon il envoie la nouvelle version.
        etag = 'W/"' + hashlib.sha1(body).hexdigest()[:20] + '"'
        asked = [t.strip() for t in (self.headers.get("If-None-Match") or "").split(",")]
        if etag in asked or etag[2:] in asked:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self._send_cdn_headers()
            self.end_headers()
            return
        self._send(200, body, content_type, {"ETag": etag})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Linux, Mac, Android : relancer juste après un arrêt doit reprendre le même port (même adresse,
    # donc mêmes favoris et réglages). Sous Windows, cette option permettrait au contraire à deux
    # programmes d'écouter le même port : elle y reste désactivée.
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        # Un onglet fermé ou un téléphone qui se met en veille coupe la connexion en cours :
        # ce n'est pas une erreur de Parquet, inutile d'afficher une trace dans la fenêtre.
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def make_server(host: str, port: int) -> Server:
    return Server((host, port), Handler)

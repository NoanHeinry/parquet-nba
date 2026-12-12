"""Accès sur invitation, pour un Parquet joignable depuis Internet.

Sans protection (le cas normal), rien ne change : Parquet n'est ouvert qu'à cet appareil ou au
Wi-Fi de la maison. Protégé (variable PARQUET_ACCES ou option --code-acces, qui ne sert plus que
d'interrupteur), Parquet est fermé à tous, et c'est le propriétaire qui ouvre, personne par personne :

- il ajoute une personne et lui envoie un lien d'invitation personnel ;
- un lien ne marche qu'une fois, sur un seul appareil, pendant 48 heures : transmis à quelqu'un
  d'autre après usage, il ne sert plus à rien ;
- l'appareil qui l'a ouvert reçoit une clé de session (cookie HttpOnly, gardée seulement sous forme
  d'empreinte SHA-256 côté serveur) ; le propriétaire voit chaque appareil et peut le retirer.

Le propriétaire obtient son propre accès avec un lien à usage unique créé sur le serveur même
(« parquet admin » sur le téléphone, ou « python run.py --lien-admin ») : il faut avoir la main sur
la machine, un code partagé ne suffit plus.

Les personnes et leurs appareils sont dans data/acces.json.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ENV = "PARQUET_ACCES"
COOKIE = "parquet_session"
OLD_COOKIE = "parquet_acces"  # ancien cookie du code partagé : il ne donne plus accès
COOKIE_AGE = 400 * 24 * 3600  # le maximum accepté par les navigateurs
INVITE_HOURS = 48
ADMIN_LINK_MINUTES = 30
SEEN_EVERY = 10 * 60  # « vu la dernière fois » mis à jour au plus toutes les 10 minutes

# Fichiers visibles sans accès : polices et icônes de la page d'accueil fermée, de l'onglet et de l'écran d'accueil.
PUBLIC = {"/api/sante", "/fonts/oswald.woff", "/fonts/barlow-400.woff", "/fonts/barlow-600.woff", "/img/icon.svg", "/img/logo.svg", "/img/logo-complet.svg", "/img/icon-maskable-512.png", "/img/icon-192.png", "/img/icon-512.png", "/img/apple-touch-icon.png", "/manifest.webmanifest"}

_enabled = False
_dir: Path | None = None
_data: dict | None = None
_mtime = 0.0
_lock = threading.RLock()
_local = threading.local()


def init(code: str | None, key_path: Path | None) -> None:
    """Active (code non vide) ou désactive la protection. key_path : dossier des données (data/acces.key)."""
    global _enabled, _dir, _data, _mtime
    _enabled = bool((code or "").strip())
    _dir = key_path.parent if key_path else None
    _data, _mtime = None, 0.0


def enabled() -> bool:
    return _enabled


# --- Stockage ------------------------------------------------------------------------------


def _path() -> Path | None:
    return _dir / "acces.json" if _dir else None


def _admin_token_path() -> Path | None:
    return _dir / "acces-admin.jeton" if _dir else None


def _empty() -> dict:
    return {"contact": "", "people": []}


def _load() -> dict:
    """Relit le fichier s'il a changé (une commande peut l'avoir modifié)."""
    global _data, _mtime
    path = _path()
    if path is None:
        if _data is None:
            _data = _empty()
        return _data
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _data is None or mtime != _mtime:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            _data = data if isinstance(data.get("people"), list) else _empty()
        except (OSError, ValueError, AttributeError):
            _data = _empty()
        _data.setdefault("contact", "")
        _mtime = mtime
    return _data


def _save() -> None:
    global _mtime
    path = _path()
    if path is None or _data is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    _mtime = path.stat().st_mtime


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> int:
    return int(time.time())


def _new_id() -> str:
    return secrets.token_hex(6)


# --- Session de la requête en cours -------------------------------------------------------


def _cookies(header: str | None) -> dict[str, str]:
    out = {}
    for part in (header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name:
            out[name] = value
    return out


def _find_device(token: str) -> tuple[dict, dict] | None:
    if not token or len(token) > 100:
        return None
    h = _hash(token)
    for person in _load()["people"]:
        for device in person.get("devices") or []:
            if secrets.compare_digest(device.get("hash", ""), h):
                return person, device
    return None


def identify(cookie_header: str | None) -> dict | None:
    """La personne de cette requête (et note son passage), ou None."""
    token = _cookies(cookie_header).get(COOKIE, "")
    with _lock:
        found = _find_device(token)
        if not found:
            return None
        person, device = found
        if _now() - int(device.get("seen") or 0) > SEEN_EVERY:
            device["seen"] = _now()
            _save()
        return {"id": person["id"], "name": person["name"], "admin": bool(person.get("admin")), "device": device["id"]}


def allowed(path: str, cookie_header: str | None) -> bool:
    """Vrai si la requête peut continuer. Retient la personne pour current()."""
    _local.person = None
    if not _enabled:
        return True
    person = identify(cookie_header)
    _local.person = person
    return person is not None or path in PUBLIC


def current() -> dict | None:
    """La personne de la requête en cours (après allowed), None sans protection ou sans accès."""
    return getattr(_local, "person", None)


def is_admin() -> bool:
    """Peut gérer les accès (et ce qui touche tout le monde : photos, clé YouTube) ?"""
    p = current()
    return bool(p and p["admin"])


def set_cookie(token: str, secure: bool) -> str:
    flags = f"Max-Age={COOKIE_AGE}; Path=/; HttpOnly; SameSite=Lax"
    return f"{COOKIE}={token}; {flags}{'; Secure' if secure else ''}"


def clear_cookie() -> str:
    return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"


# --- Invitations ----------------------------------------------------------------------------

AGENTS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"), ("Macintosh", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux"))
BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"), ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))


def device_label(user_agent: str) -> str:
    ua = user_agent or ""
    system = next((label for key, label in AGENTS if key in ua), "Appareil")
    browser = next((label for key, label in BROWSERS if key in ua), "")
    return f"{browser} sur {system}" if browser else system


def _person(pid: str) -> dict | None:
    return next((p for p in _load()["people"] if p["id"] == pid), None)


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", (name or "")).strip()
    return name[:60]


def add_person(name: str, admin: bool = False) -> dict:
    name = _clean_name(name)
    if not name:
        raise ValueError("Donne un nom à la personne.")
    with _lock:
        data = _load()
        person = {"id": _new_id(), "name": name, "admin": admin, "created": _now(), "devices": [], "invites": []}
        data["people"].append(person)
        _save()
        return person


def create_invite(pid: str, hours: int = INVITE_HOURS) -> str:
    """Nouveau lien pour un appareil de cette personne. Renvoie le jeton (gardé seulement en empreinte)."""
    with _lock:
        person = _person(pid)
        if not person:
            raise ValueError("Personne inconnue.")
        token = secrets.token_urlsafe(24)
        now = _now()
        person["invites"] = [i for i in person.get("invites") or [] if i["expires"] > now][-9:]
        person["invites"].append({"id": _new_id(), "hash": _hash(token), "created": now, "expires": now + hours * 3600})
        _save()
        return token


def admin_link_token() -> str:
    """Lien propriétaire à usage unique (30 minutes), écrit dans un fichier à part : la commande qui le
    crée ne touche pas à acces.json pendant que le serveur tourne."""
    path = _admin_token_path()
    if path is None:
        raise RuntimeError("Dossier des données inconnu.")
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_hash(token), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def _admin_token_ok(token: str) -> bool:
    """Le lien du propriétaire est-il encore bon ? (sans le consommer)"""
    path = _admin_token_path()
    if path is None or not token:
        return False
    try:
        stored = path.read_text(encoding="utf-8").strip()
        fresh = time.time() - path.stat().st_mtime < ADMIN_LINK_MINUTES * 60
    except OSError:
        return False
    return fresh and secrets.compare_digest(stored, _hash(token))


def peek(token: str) -> tuple[str | None, str]:
    """Regarde un lien d'invitation sans le consommer : (prénom, "ok") ou (None, raison du refus).

    Ouvrir le lien (GET) ne fait que ça : les messageries (Discord, WhatsApp, iMessage…) ouvrent les
    liens d'elles-mêmes pour en faire un aperçu, et ne doivent pas brûler l'invitation. Seul le bouton
    de la page (POST) l'utilise."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,64}", token or ""):
        return None, "invalid"
    with _lock:
        if _admin_token_ok(token):
            owner = next((p for p in _load()["people"] if p.get("admin")), None)
            return (owner["name"] if owner else "Propriétaire"), "ok"
        h = _hash(token)
        now = _now()
        for person in _load()["people"]:
            for inv in person.get("invites") or []:
                if secrets.compare_digest(inv["hash"], h):
                    return (person["name"], "ok") if inv["expires"] >= now else (None, "expired")
    return None, "used"


def _take_admin_token(token: str) -> bool:
    path = _admin_token_path()
    if path is None or not token:
        return False
    try:
        stored = path.read_text(encoding="utf-8").strip()
        fresh = time.time() - path.stat().st_mtime < ADMIN_LINK_MINUTES * 60
    except OSError:
        return False
    if not secrets.compare_digest(stored, _hash(token)):
        return False
    try:
        path.unlink()
    except OSError:
        pass
    return fresh


def redeem(token: str, user_agent: str) -> tuple[str | None, str]:
    """Ouvre un lien d'invitation : (jeton de session, prénom) ou (None, raison du refus)."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,64}", token or ""):
        return None, "invalid"
    with _lock:
        data = _load()
        now = _now()
        target = None
        if _take_admin_token(token):
            target = next((p for p in data["people"] if p.get("admin")), None)
            if target is None:
                target = {"id": _new_id(), "name": "Propriétaire", "admin": True, "created": now, "devices": [], "invites": []}
                data["people"].insert(0, target)
        else:
            h = _hash(token)
            for person in data["people"]:
                for inv in person.get("invites") or []:
                    if secrets.compare_digest(inv["hash"], h):
                        if inv["expires"] < now:
                            person["invites"].remove(inv)
                            _save()
                            return None, "expired"
                        person["invites"].remove(inv)  # un seul usage
                        target = person
                        break
                if target:
                    break
        if target is None:
            return None, "used"
        session = secrets.token_urlsafe(32)
        target.setdefault("devices", []).append({"id": _new_id(), "hash": _hash(session), "label": device_label(user_agent), "created": now, "seen": now})
        _save()
        return session, target["name"]


# --- Gestion (propriétaire) -----------------------------------------------------------------


def has_admin() -> bool:
    with _lock:
        return any(p.get("admin") for p in _load()["people"])


def overview() -> dict:
    """Ce que voit le propriétaire : chaque personne, ses appareils, ses liens en attente."""
    now = _now()
    me = current() or {}
    with _lock:
        data = _load()
        people = []
        for p in data["people"]:
            people.append({
                "id": p["id"], "name": p["name"], "admin": bool(p.get("admin")), "created": p.get("created"),
                "devices": [{"id": d["id"], "label": d.get("label") or "Appareil", "created": d.get("created"), "seen": d.get("seen"), "current": d["id"] == me.get("device")} for d in p.get("devices") or []],
                "invites": [{"id": i["id"], "created": i["created"], "expires": i["expires"]} for i in p.get("invites") or [] if i["expires"] > now],
            })
        return {"contact": data.get("contact", ""), "people": people, "inviteHours": INVITE_HOURS}


def remove_device(pid: str, did: str) -> None:
    with _lock:
        person = _person(pid)
        if not person:
            raise ValueError("Personne inconnue.")
        person["devices"] = [d for d in person.get("devices") or [] if d["id"] != did]
        _save()


def cancel_invite(pid: str, iid: str) -> None:
    with _lock:
        person = _person(pid)
        if not person:
            raise ValueError("Personne inconnue.")
        person["invites"] = [i for i in person.get("invites") or [] if i["id"] != iid]
        _save()


def remove_person(pid: str) -> None:
    with _lock:
        data = _load()
        person = _person(pid)
        if not person:
            raise ValueError("Personne inconnue.")
        if person.get("admin") and sum(1 for p in data["people"] if p.get("admin")) <= 1:
            raise ValueError("Impossible de retirer le propriétaire.")
        data["people"] = [p for p in data["people"] if p["id"] != pid]
        _save()


def rename_person(pid: str, name: str) -> None:
    name = _clean_name(name)
    if not name:
        raise ValueError("Donne un nom à la personne.")
    with _lock:
        person = _person(pid)
        if not person:
            raise ValueError("Personne inconnue.")
        person["name"] = name
        _save()


EMAIL = re.compile(r"^[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[A-Za-z]{2,}$")


def set_contact(email: str) -> None:
    email = (email or "").strip()
    if email and not EMAIL.match(email):
        raise ValueError("Cette adresse e-mail n'a pas l'air valide.")
    with _lock:
        _load()["contact"] = email
        _save()


def contact() -> str:
    with _lock:
        return _load().get("contact", "")


# --- Pages ----------------------------------------------------------------------------------


def safe_next(target: str | None) -> str:
    """Page où revenir : seulement une adresse de Parquet, jamais un autre site."""
    target = target or "/"
    if not target.startswith("/") or target.startswith("//") or "\\" in target or target.startswith("/acces") or any(ord(c) < 33 or ord(c) == 127 for c in target):
        return "/"
    return target


STYLE = """
  :root { color-scheme: dark; --bg: #0d0f12; --ink: #f2efe8; --mute: #9a968d; --line: #2a2d33; --accent: #f26b1d; --err: #ff6b5b; }
  @media (prefers-color-scheme: light) { :root { color-scheme: light; --bg: #f4f1ea; --ink: #15171a; --mute: #6b675f; --line: #d8d3c8; --err: #c8321f; } }
  @font-face { font-family: "Oswald"; src: url("/fonts/oswald.woff") format("woff"); font-weight: 200 700; font-display: swap; }
  @font-face { font-family: "Barlow"; src: url("/fonts/barlow-400.woff") format("woff"); font-weight: 400; font-display: swap; }
  @font-face { font-family: "Barlow"; src: url("/fonts/barlow-600.woff") format("woff"); font-weight: 600; font-display: swap; }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 16px; background: var(--bg); color: var(--ink);
         font: 17px/1.55 "Barlow", system-ui, sans-serif; }
  main { width: min(440px, 100%); text-align: center; }
  .brand img { width: min(300px, 90%); height: auto; margin: 0 0 28px; }
  h1 { font: 600 26px/1.2 "Oswald", sans-serif; letter-spacing: .02em; text-transform: uppercase; margin: 0 0 14px; }
  p { margin: 0 0 16px; color: var(--mute); }
  .mail { display: inline-block; margin: 4px 0 22px; padding: 13px 20px; font: 600 15px/1 "Oswald", sans-serif; letter-spacing: .06em;
          color: #fff; background: var(--accent); text-decoration: none;
          clip-path: polygon(9px 0, 100% 0, 100% calc(100% - 9px), calc(100% - 9px) 100%, 0 100%, 0 9px); word-break: break-all; }
  .small { font-size: 14px; border-top: 1px solid var(--line); padding-top: 16px; }
  .err { color: var(--err); }
"""


def _page(title: str, body: str, status_title: str = "Parquet") -> bytes:
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{html.escape(status_title)}</title>
<link rel="icon" href="/img/icon.svg" type="image/svg+xml">
<style>{STYLE}</style>
</head>
<body>
<main>
  <div class="brand"><img src="/img/logo-complet.svg" alt="Parquet"></div>
  <h1>{html.escape(title)}</h1>
  {body}
</main>
</body>
</html>
""".encode("utf-8")


def _contact_block() -> str:
    email = contact()
    if not email:
        return "<p>Pour y accéder, demande un lien d'invitation à la personne qui t'a parlé de Parquet.</p>"
    safe = html.escape(email)
    return (f"<p>Pour y accéder, écris-moi à cette adresse : je t'enverrai un lien d'invitation personnel.</p>"
            f'<a class="mail" href="mailto:{safe}?subject={html.escape("Accès à Parquet")}">{safe}</a>')


def locked_page() -> bytes:
    return _page(
        "Accès sur invitation",
        "<p>Parquet est un espace privé : l'accès se fait sur invitation, personne par personne.</p>"
        + _contact_block()
        + '<p class="small">Tu as reçu un lien d\'invitation ? Ouvre-le directement sur l\'appareil (et le navigateur) avec lequel tu veux utiliser Parquet : il ne marche qu\'une fois.</p>',
        "Parquet · accès sur invitation",
    )


def invite_page(name: str) -> bytes:
    """Page du lien d'invitation : le bouton (et lui seul) ouvre l'accès sur cet appareil."""
    first = html.escape((name or "").split(" ")[0])
    return _page(
        f"Bienvenue {first}" if first else "Bienvenue",
        "<p>Ce lien t'ouvre Parquet sur <b>cet appareil</b>, dans ce navigateur. Il ne marche qu'une fois : "
        "ouvre-le bien là où tu veux utiliser Parquet.</p>"
        '<form method="post"><button class="mail" type="submit">Ouvrir Parquet sur cet appareil</button></form>'
        '<p class="small">Pas le bon appareil ? Ne touche pas le bouton : envoie-toi le lien et ouvre-le sur le bon.</p>',
        "Parquet · invitation",
    ).replace(b".mail {", b"button.mail { border: 0; cursor: pointer; font-size: 16px; }\n  .mail {", 1)


def invite_error_page(reason: str) -> bytes:
    text = {
        "expired": "Ce lien d'invitation a expiré : il n'était valable que 48 heures.",
        "used": "Ce lien d'invitation a déjà été utilisé, ou il a été annulé. Chaque lien ne marche qu'une fois, sur un seul appareil.",
        "invalid": "Ce lien d'invitation n'est pas valable.",
    }.get(reason, "Ce lien d'invitation n'est pas valable.")
    return _page("Lien plus valable", f'<p class="err">{html.escape(text)}</p>' + _contact_block().replace("un lien d'invitation personnel", "un nouveau lien"), "Parquet · lien plus valable")

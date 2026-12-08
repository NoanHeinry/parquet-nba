// Affichage du rapport des blessures et des transactions, partagé par plusieurs pages.

import { h } from "./dom.js";
import * as f from "./format.js";
import { teamLogo } from "./components.js";
import { team } from "./teams.js";

const LEVEL_CLASS = ["out", "doubtful", "questionable", "probable", "available"];

export function statusBadge(p) {
  return h("span", { class: `inj-status ${LEVEL_CLASS[p.level] || "other"}`, title: p.status }, p.statusFr || p.status);
}

// --- Détails d'une blessure (ESPN, d'après RotoWire) : retour estimé, commentaire -----------

function daysUntil(iso) {
  const target = new Date(`${iso}T12:00:00`);
  const now = new Date();
  now.setHours(12, 0, 0, 0);
  return Math.round((target - now) / 86400000);
}

// « Retour estimé : mer. 17 déc. (dans 9 jours) ».
export function returnText(d) {
  if (!d?.returnDate) return "";
  const n = daysUntil(d.returnDate);
  const day = new Date(`${d.returnDate}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short", year: n > 300 ? "numeric" : undefined });
  if (n < 0) return `Retour estimé au ${day} (date dépassée, à confirmer)`;
  if (n === 0) return "Retour estimé : aujourd'hui";
  if (n === 1) return "Retour estimé : demain";
  const span = n >= 60 ? `dans environ ${Math.round(n / 30)} mois` : n >= 14 ? `dans environ ${Math.round(n / 7)} semaines` : `dans ${n} jours`;
  return `Retour estimé : ${day} (${span})`;
}

// Bloc complet : nature de la blessure, retour estimé, ce qu'on sait en français, et le
// commentaire d'origine (anglais) à déplier. compact : une seule ligne (listes).
export function injuryDetails(d, { compact = false, showInjury = true, showReturn = true } = {}) {
  if (!d) return null;
  const ret = returnText(d);
  if (compact) {
    const bits = [ret, d.commentFr].filter(Boolean).join(" · ");
    return bits ? h("span", { class: "inj-more" }, bits) : null;
  }
  const updated = d.updated ? new Date(`${d.updated}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long" }) : "";
  return h(
    "div",
    { class: "inj-details" },
    showInjury && d.injury ? h("p", { class: "inj-what" }, h("b", null, d.injury), d.injuryEn ? h("small", { lang: "en" }, ` (${d.injuryEn})`) : null) : null,
    ret && showReturn ? h("p", { class: "inj-return" }, ret) : null,
    d.commentFr ? h("p", { class: "inj-fr" }, d.commentFr) : null,
    d.comment || d.long
      ? h(
          "details",
          { class: "inj-en" },
          h("summary", null, "Le dernier point médical (en anglais)"),
          d.comment ? h("p", { lang: "en" }, d.comment) : null,
          d.long ? h("p", { lang: "en" }, d.long) : null
        )
      : null,
    h("p", { class: "note" }, [updated ? `Mis à jour le ${updated}` : "", `source : ${d.source || "RotoWire"}`, "date de retour indicative"].filter(Boolean).join(" · "))
  );
}

export function injuryRow(p, { showTeam = null } = {}) {
  const name = p.id ? h("a", { class: "link", href: `#/joueur/${p.id}` }, p.name) : h("span", null, p.name);
  return h(
    "li",
    { class: "inj-row" },
    statusBadge(p),
    h(
      "span",
      { class: "inj-who" },
      showTeam ? teamLogo(showTeam, 18) : null,
      name
    ),
    h(
      "span",
      { class: "inj-why", title: p.reasonFr ? p.reason : null, lang: p.reasonFr ? null : "en" },
      p.reasonFr || p.reason,
      injuryDetails(p.details, { compact: true })
    )
  );
}

// Un blessé de la liste complète (ESPN) : nom, statut, blessure, puis les détails dépliables.
export function infirmaryRow(d, { showTeam = false } = {}) {
  const name = h("a", { class: "link", href: `#/joueur/${d.id}` }, d.name);
  const more = h("details", { class: "inf-more" }, h("summary", null, "Détails"), injuryDetails(d, { showInjury: false, showReturn: false }));
  return h(
    "li",
    { class: "inj-row inf-row" },
    statusBadge(d),
    h("span", { class: "inj-who" }, showTeam ? teamLogo(d.teamId, 18) : null, name),
    h("span", { class: "inj-why" }, d.injury || "Blessure non précisée", returnText(d) ? h("span", { class: "inj-more" }, returnText(d)) : null, more)
  );
}

export function infirmaryList(players, opts = {}) {
  return h("ul", { class: "inj-list" }, players.map((d) => infirmaryRow(d, opts)));
}

export function injuryTeamBlock(t) {
  const meta = team(t.id);
  return h(
    "div",
    { class: "inj-team" },
    h("h4", null, teamLogo(t.id, 22), meta?.name || t.name),
    !t.submitted
      ? h("p", { class: "note" }, "Rapport pas encore transmis par l'équipe.")
      : t.players.length
        ? h("ul", { class: "inj-list" }, t.players.map((p) => injuryRow(p)))
        : h("p", { class: "note" }, "Aucun joueur signalé.")
  );
}

export function reportSource(data) {
  if (!data.url) return null;
  const when = data.publishedEt ? new Date(`${data.publishedEt}`) : null;
  const label = when && !Number.isNaN(when.getTime())
    ? `${when.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })} à ${when.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}, heure de New York`
    : "";
  return h(
    "p",
    { class: "note" },
    "Rapport officiel de la NBA",
    label ? ` du ${label}` : "",
    ". ",
    h("a", { class: "link", href: data.url, target: "_blank", rel: "noopener" }, "Voir le PDF"),
    ". Statuts : forfait, peu probable (environ 25 % de chances de jouer), incertain (50 %), probable (75 %)."
  );
}

export function gameInjuries(game) {
  const when = game.start ? `${f.localDayShort(game.start)}, ${f.clockTime(game.start)}` : `${f.dayShort(game.date)}, ${game.timeEt} (heure de New York)`;
  const [away, home] = game.teams;
  const title = h(
    "div",
    { class: "inj-game-head" },
    game.gameId ? h("a", { class: "link", href: `#/match/${game.gameId}` }, `${away?.tri || "?"} à ${home?.tri || "?"}`) : h("span", null, game.matchup.replace("@", " à ")),
    h("span", { class: "note" }, when)
  );
  return h("section", { class: "inj-game" }, title, h("div", { class: "inj-teams" }, game.teams.map(injuryTeamBlock)));
}

// ------------------------------------------------------------ transactions

const TYPE_CLASS = { Signing: "sign", Waive: "waive", AwardOnWaivers: "claim", ContractConverted: "convert", Trade: "trade" };

export function moveRow(m, { showTeam = true } = {}) {
  const meta = team(m.teamId);
  const text = m.text || m.original;
  return h(
    "li",
    { class: "move-row" },
    h("span", { class: `move-type ${TYPE_CLASS[m.type] || ""}` }, m.typeFr),
    showTeam ? h("a", { class: "move-team", href: m.teamId ? `#/equipe/${m.teamId}` : null }, teamLogo(m.teamId, 20), meta?.name || "") : null,
    h(
      "span",
      { class: "move-text", lang: m.text ? null : "en", title: m.text ? m.original : null },
      text,
      m.playerId ? [" ", h("a", { class: "link small", href: `#/joueur/${m.playerId}` }, "fiche")] : null
    )
  );
}

export function movesByDay(items, opts) {
  const days = new Map();
  for (const m of items) {
    if (!days.has(m.date)) days.set(m.date, []);
    days.get(m.date).push(m);
  }
  return [...days.entries()].map(([day, list]) =>
    h("section", { class: "move-day" }, h("h3", { class: "move-date" }, f.dayTitle(day)), h("ul", { class: "move-list" }, list.map((m) => moveRow(m, opts))))
  );
}

// Fiche d'un joueur : identité, biographie, palmarès, parcours, statistiques de carrière, derniers matchs.

import { api } from "../api.js";
import { h } from "../dom.js";
import * as f from "../format.js";
import { lineChart } from "../charts.js";
import { seasonView } from "./player-season.js";
import { chips, errorState, headshot, isFavoritePlayer, loading, section, segmented, statTable, swapIn, tabs, teamLogo, toggleFavoritePlayer, wl } from "../components.js";
import { hasCustomPhoto, silhouetteUrl, team, teamBand, teamByTri } from "../teams.js";
import { photoButtons } from "../photo-edit.js";
import { trophyIcon } from "../trophies.js";
import { iconScale, iconStar } from "../icons.js";
import { injuryDetails, moveRow, statusBadge } from "../news.js";
import { poster } from "../poster.js";

// ---------------------------------------------------------------- palmarès

const AWARDS = [
  ["NBA Champion", "Champion NBA"],
  ["NBA Finals Most Valuable Player", "MVP des Finales"],
  ["NBA Most Valuable Player", "MVP de la saison régulière"],
  ["NBA Defensive Player of the Year", "Défenseur de l'année"],
  ["NBA Rookie of the Year", "Rookie de l'année"],
  ["NBA Sixth Man of the Year", "Sixième homme de l'année"],
  ["NBA Most Improved Player", "Joueur ayant le plus progressé"],
  ["NBA Clutch Player of the Year", "Joueur décisif de l'année"],
  ["NBA Cup Most Valuable Player", "MVP de la NBA Cup"],
  ["NBA In-Season Tournament Most Valuable Player", "MVP de la NBA Cup"],
  ["NBA All-Star Most Valuable Player", "MVP du All-Star Game"],
  ["NBA All-Star", "Sélections au All-Star Game"],
  ["All-NBA", "Équipes All-NBA"],
  ["All-Defensive Team", "Équipes All-Defensive"],
  ["All-Rookie Team", "Équipe All-Rookie"],
  ["NBA Cup All-Tournament Team", "Équipe-type de la NBA Cup"],
  ["NBA In-Season Tournament All-Tournament", "Équipe-type de la NBA Cup"],
  ["Olympic Gold Medal", "Médaille d'or olympique"],
  ["Olympic Silver Medal", "Médaille d'argent olympique"],
  ["Olympic Bronze Medal", "Médaille de bronze olympique"],
  ["NBA Sporting News Most Valuable Player of the Year", "MVP selon le Sporting News"],
  ["NBA Sporting News Rookie of the Year", "Rookie de l'année selon le Sporting News"],
  ["Hall of Fame Inductee", "Intronisé au Hall of Fame"],
];
const FREQUENT = new Map([
  ["NBA Player of the Week", "Joueur de la semaine"],
  ["NBA Player of the Month", "Joueur du mois"],
  ["NBA Rookie of the Month", "Rookie du mois"],
  ["NBA Defensive Player of the Month", "Défenseur du mois"],
  ["NBA Coach of the Month", "Entraîneur du mois"],
]);

function seasonsText(items) {
  return [...new Set(items.map((i) => i.season))].filter(Boolean).join(", ");
}

function allNbaBreakdown(items) {
  const byNumber = new Map();
  for (const i of items) {
    const n = String(i.number || "").trim();
    byNumber.set(n, (byNumber.get(n) || 0) + 1);
  }
  const ord = { "1": "1re équipe", "2": "2e équipe", "3": "3e équipe" };
  return [...byNumber.entries()]
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([n, c]) => `${ord[n] || "équipe"} ×${c}`)
    .join(", ");
}

function awardsView(awards) {
  if (!awards.length) return h("p", { class: "note" }, "Pas de distinction individuelle enregistrée par la NBA.");
  const byKey = new Map(awards.map((a) => [a.key, a]));
  const used = new Set();
  const rows = [];
  for (const [key, label] of AWARDS) {
    const a = byKey.get(key);
    if (!a || used.has(label)) continue;
    used.add(label);
    used.add(key);
    const isTeam = key === "All-NBA" || key.includes("All-Defensive") || key.includes("All-Rookie");
    const when = isTeam ? `${allNbaBreakdown(a.items)}. Saisons : ${seasonsText(a.items)}` : seasonsText(a.items);
    rows.push(h("div", { class: "award" }, h("div", { class: "times" }, `×${a.count}`), h("div", null, h("div", { class: "what" }, label), h("div", { class: "when" }, when))));
  }
  const frequent = [];
  for (const a of awards) {
    if (used.has(a.key)) continue;
    if (FREQUENT.has(a.key)) {
      frequent.push(`${FREQUENT.get(a.key)} ×${a.count}`);
      continue;
    }
    rows.push(h("div", { class: "award" }, h("div", { class: "times" }, `×${a.count}`), h("div", null, h("div", { class: "what" }, a.key), h("div", { class: "when" }, seasonsText(a.items)))));
  }
  if (frequent.length) rows.push(h("p", { class: "note", style: { margin: "4px 0 0" } }, `Récompenses hebdomadaires et mensuelles : ${frequent.join(", ")}.`));
  return h("div", { class: "awards" }, rows);
}

// ---------------------------------------------------------------- parcours

function stints(regular) {
  const rows = regular.filter((r) => r.tri !== "TOT" && r.teamId);
  const out = [];
  for (const r of rows) {
    const last = out.at(-1);
    if (last && last.teamId === r.teamId) {
      last.to = r.season;
      last.seasons.add(r.season);
      last.gp += r.gp || 0;
      last.pts += r.pts || 0;
    } else {
      out.push({ teamId: r.teamId, tri: r.tri, from: r.season, to: r.season, seasons: new Set([r.season]), gp: r.gp || 0, pts: r.pts || 0 });
    }
  }
  return out;
}

function stintsView(regular) {
  const list = stints(regular);
  if (!list.length) return h("p", { class: "note" }, "Pas encore de match en saison régulière NBA.");
  return h(
    "div",
    { class: "timeline" },
    list.map((s) => {
      const t = team(s.teamId);
      const startYear = Number(s.from.slice(0, 4));
      const endYear = Number(s.to.slice(0, 4)) + 1;
      const name = t ? (t.tri === s.tri || !s.tri ? t.fullName : `${t.fullName} (alors ${s.tri})`) : s.tri;
      return h(
        t ? "a" : "div",
        { class: "stint", href: t ? `#/equipe/${t.id}` : null },
        h("span", { class: "yrs num" }, `${startYear}–${endYear}`),
        teamLogo(s.teamId, 30),
        h(
          "div",
          null,
          h("div", { class: "nm" }, name),
          h("div", { class: "sub" }, `${f.plural(s.seasons.size, "saison", "saisons")}, ${f.plural(s.gp, "match", "matchs")}, ${f.num(s.gp ? s.pts / s.gp : null)} pts par match`)
        )
      );
    })
  );
}

// ---------------------------------------------------------------- records

const HIGHS = [
  ["PTS", "Points"],
  ["REB", "Rebonds"],
  ["AST", "Passes décisives"],
  ["STL", "Interceptions"],
  ["BLK", "Contres"],
  ["FG3M", "Paniers à 3 points"],
];

function highsView(highs) {
  const byStat = new Map(highs.map((x) => [x.stat, x]));
  const tiles = HIGHS.filter(([k]) => byStat.has(k)).map(([k, label]) => {
    const x = byStat.get(k);
    return h(
      x.gameId ? "a" : "div",
      { class: "tile", href: x.gameId ? `#/match/${x.gameId}` : null },
      h("div", { class: "k" }, label),
      h("div", { class: "v" }, x.value),
      h("div", { class: "s" }, `le ${f.dateLong(x.date)}`, x.vsTri ? ` contre ${x.vsTri}` : "")
    );
  });
  if (!tiles.length) return h("p", { class: "note" }, "Pas de record enregistré.");
  return h("div", { class: "highs" }, tiles);
}

// ---------------------------------------------------------------- statistiques

const STAT_CHOICES = [
  { value: "pts", label: "Points" },
  { value: "reb", label: "Rebonds" },
  { value: "ast", label: "Passes" },
  { value: "stl", label: "Interceptions" },
  { value: "blk", label: "Contres" },
  { value: "min", label: "Minutes" },
  { value: "fgPct", label: "% aux tirs" },
  { value: "tpPct", label: "% à 3 points" },
  { value: "ts", label: "Adresse réelle (TS%)" },
];
const PCT_KEYS = new Set(["fgPct", "tpPct", "ftPct", "ts", "efg"]);

function perGame(row, key) {
  const v = row[key];
  if (v === null || v === undefined) return null;
  if (PCT_KEYS.has(key)) return v;
  return row.gp ? v / row.gp : null;
}

// Ramené à 36 minutes de jeu : compare des joueurs au temps de jeu différent.
function per36(row, key) {
  const v = row[key];
  if (v === null || v === undefined) return null;
  if (PCT_KEYS.has(key)) return v;
  if (key === "min") return row.gp ? row.min / row.gp : null;
  return row.min ? (v * 36) / row.min : null;
}

const MODE_LABEL = { avg: " par match", tot: " sur la saison", per36: " sur 36 minutes" };

function advancedTiles(total) {
  if (!total || !total.gp) return null;
  const tile = (k, v, s) => h("div", { class: "tile" }, h("div", { class: "k" }, k), h("div", { class: "v" }, v), s ? h("div", { class: "s" }, s) : null);
  const pct = (v) => (v === null || v === undefined ? "–" : `${f.pct(v)} %`);
  const ratio = total.tov ? total.ast / total.tov : null;
  const threeRate = total.fga ? total.tpa / total.fga : null;
  const ftRate = total.fga ? total.fta / total.fga : null;
  return h(
    "div",
    { class: "section" },
    h("h2", { class: "section-title" }, "Stats avancées en carrière"),
    h(
      "div",
      { class: "tiles" },
      tile("Adresse réelle (TS%)", pct(total.ts), "intègre 3 points et lancers francs"),
      tile("Adresse effective (eFG%)", pct(total.efg), "un tir à 3 pts vaut 1,5 tir"),
      tile("Points sur 36 min", f.num(per36(total, "pts")), `pour ${f.num(per36(total, "min"))} min par match`),
      tile("Passes / balles perdues", ratio === null ? "–" : f.num(ratio, 2), "plus c'est haut, mieux c'est"),
      tile("Part de tirs à 3 pts", pct(threeRate), "des tirs tentés"),
      tile("Lancers francs obtenus", ftRate === null ? "–" : f.num(ftRate, 2), "lancers tentés par tir tenté")
    ),
    h("p", { class: "note", style: { marginTop: "10px" } }, "Repère : la moyenne de la ligue tourne autour de 57 à 58 % d'adresse réelle ces dernières saisons ; au-delà de 62 %, c'est excellent.")
  );
}

function careerSeries(rows) {
  // Une ligne par saison : la ligne « TOT » quand le joueur a changé d'équipe en cours de saison.
  const bySeason = new Map();
  for (const r of rows) {
    const prev = bySeason.get(r.season);
    if (!prev || r.tri === "TOT") bySeason.set(r.season, r);
  }
  return [...bySeason.values()];
}

function statsView(container, career) {
  const state = { type: "regular", mode: "avg", stat: "pts" };
  const chartBox = h("div", { class: "chart-card" });
  const tableBox = h("div");
  const summary = h("p", { class: "note", style: { margin: "0 0 14px" } });
  const advancedBox = h("div");

  const draw = () => {
    const rows = state.type === "regular" ? career.regular : career.playoffs;
    const total = state.type === "regular" ? career.careerRegular : career.careerPlayoffs;
    if (!rows.length) {
      chartBox.replaceChildren(h("p", { class: "note" }, state.type === "regular" ? "Aucune saison régulière jouée." : "Pas encore de match de playoffs."));
      tableBox.replaceChildren();
      summary.textContent = "";
      advancedBox.replaceChildren();
      return;
    }
    const value = (r, key) => (state.mode === "avg" ? perGame(r, key) : state.mode === "per36" ? per36(r, key) : r[key]);
    const fmt = (key, v) => (PCT_KEYS.has(key) ? `${f.pct(v)} %` : state.mode === "tot" ? f.int(v) : f.num(v));
    const series = careerSeries(rows);
    const choice = STAT_CHOICES.find((c) => c.value === state.stat);
    chartBox.replaceChildren(
      h("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "8px", marginBottom: "6px" } },
        h("strong", null, `${choice.label}${PCT_KEYS.has(state.stat) ? "" : MODE_LABEL[state.mode]}`),
        h("span", { class: "note" }, "Survole la courbe pour le détail de chaque saison.")
      ),
      lineChart(
        series.map((r) => ({
          label: r.season.slice(2),
          value: value(r, state.stat),
          tip: [`Saison ${r.season}`, `${r.tri === "TOT" ? "Plusieurs équipes" : team(r.teamId)?.fullName || r.tri}, ${f.plural(r.gp, "match", "matchs")}`],
        })),
        {
          format: (v) => (PCT_KEYS.has(state.stat) ? `${f.pct(v)} %` : state.mode === "tot" ? f.int(v) : f.num(v)),
          tickFormat: (v) => (PCT_KEYS.has(state.stat) ? `${f.pct(v, 0)} %` : Number.isInteger(v) ? f.int(v) : f.num(v)),
        }
      )
    );

    if (total) {
      summary.textContent = `En carrière : ${f.plural(total.gp, "match", "matchs")}, ${f.int(total.pts)} points, ${f.int(total.reb)} rebonds et ${f.int(total.ast)} passes décisives, soit ${f.num(perGame(total, "pts"))} pts, ${f.num(perGame(total, "reb"))} reb et ${f.num(perGame(total, "ast"))} pd par match.`;
      if (state.type === "regular" && career.allStarGames) summary.textContent += ` ${f.plural(career.allStarGames, "participation", "participations")} au All-Star Game.`;
    }

    const cols = [
      { key: "season", label: "Saison", align: "l", cls: "sticky" },
      { key: "tri", label: "Équipe", align: "l", render: (r) => (r.tri === "TOT" ? "2 équipes ou +" : h("span", { style: { display: "inline-flex", gap: "6px", alignItems: "center" } }, r.teamId ? teamLogo(r.teamId, 18) : null, r.tri)) },
      { key: "age", label: "Âge", prio: 3 },
      { key: "gp", label: "MJ", title: "Matchs joués", prio: 1 },
      { key: "gs", label: "TIT", prio: 3, title: "Titularisations", render: (r) => r.gs ?? "–" },
      { key: "min", label: "MIN", title: "Minutes", render: (r) => fmt("min", value(r, "min")), sort: (r) => value(r, "min") },
      { key: "pts", label: "PTS", title: "Points", prio: 1, render: (r) => h("b", null, fmt("pts", value(r, "pts"))), sort: (r) => value(r, "pts") },
      { key: "reb", label: "REB", title: "Rebonds", prio: 1, render: (r) => fmt("reb", value(r, "reb")), sort: (r) => value(r, "reb") },
      { key: "ast", label: "PD", title: "Passes décisives", prio: 1, render: (r) => fmt("ast", value(r, "ast")), sort: (r) => value(r, "ast") },
      { key: "stl", label: "INT", title: "Interceptions", render: (r) => fmt("stl", value(r, "stl")), sort: (r) => value(r, "stl") },
      { key: "blk", label: "CTR", title: "Contres", render: (r) => fmt("blk", value(r, "blk")), sort: (r) => value(r, "blk") },
      { key: "tov", label: "BP", title: "Balles perdues", prio: 3, render: (r) => fmt("tov", value(r, "tov")), sort: (r) => value(r, "tov") },
      { key: "fgPct", label: "% tirs", title: "Adresse aux tirs", render: (r) => f.pct(r.fgPct) },
      { key: "tpPct", label: "% 3 pts", title: "Adresse à 3 points", render: (r) => f.pct(r.tpPct) },
      { key: "ftPct", label: "% LF", title: "Adresse aux lancers francs", render: (r) => f.pct(r.ftPct) },
      { key: "ts", label: "TS%", title: "Adresse réelle : points / (2 × (tirs tentés + 0,44 × lancers tentés))", render: (r) => f.pct(r.ts) },
      { key: "efg", label: "eFG%", title: "Adresse effective : (tirs réussis + 0,5 × tirs à 3 pts réussis) / tirs tentés", render: (r) => f.pct(r.efg) },
    ];
    advancedBox.replaceChildren(advancedTiles(total) || "");
    const hasTot = new Set(rows.filter((r) => r.tri === "TOT").map((r) => r.season));
    const tableRows = rows.map((r) => ({ ...r }));
    if (total) tableRows.push({ ...total, season: "Carrière", tri: "", teamId: null, age: null, __total: true });
    tableBox.replaceChildren(
      statTable(cols.map((c) => (c.key === "tri" ? { ...c, render: (r) => (r.__total ? "" : c.render(r)) } : c)), tableRows, {
        rowClass: (r) => (r.__total ? "total" : hasTot.has(r.season) && r.tri !== "TOT" ? "dim" : ""),
        caption: "Statistiques saison par saison",
        sortable: true,
      })
    );
  };

  container.replaceChildren(
    h(
      "div",
      { class: "toolbar" },
      segmented(
        [
          { value: "regular", label: "Saison régulière" },
          { value: "playoffs", label: "Playoffs" },
        ],
        state.type,
        (v) => {
          state.type = v;
          draw();
        },
        "Type de saison"
      ),
      segmented(
        [
          { value: "avg", label: "Par match" },
          { value: "per36", label: "Sur 36 min" },
          { value: "tot", label: "Totaux" },
        ],
        state.mode,
        (v) => {
          state.mode = v;
          draw();
        },
        "Mode"
      )
    ),
    summary,
    h("div", { style: { marginBottom: "10px" } }, chips(STAT_CHOICES, state.stat, (v) => {
      state.stat = v;
      draw();
    }, "Statistique du graphique")),
    chartBox,
    advancedBox,
    h("div", { class: "section" }, h("h2", { class: "section-title" }, "Saison par saison"), tableBox)
  );
  draw();
}

const SEASON_TYPES = { "Regular Season": "saison régulière", "Pre Season": "présaison", Playoffs: "playoffs" };

function gamelogView(container, id, ctx) {
  section(
    container,
    () => api(`/player/${id}/gamelog`, { signal: ctx.signal }),
    ({ data }) => {
      if (!data.games.length) return h("p", { class: "note" }, "Aucun match récent.");
      const cols = [
        { key: "date", label: "Date", align: "l", cls: "sticky", render: (g) => h("a", { class: "link", href: `#/match/${g.gameId}` }, f.dayShort(g.date)) },
        {
          key: "opp",
          label: "Adversaire",
          align: "l",
          render: (g) => {
            const t = teamByTri(g.opp);
            return h("span", { style: { display: "inline-flex", gap: "8px", alignItems: "center" } }, g.home ? "contre" : "à", t ? teamLogo(t.id, 20) : null, g.opp);
          },
        },
        { key: "wl", label: "Rés.", prio: 1, title: "Victoire ou défaite", render: (g) => wl(g.wl) },
        { key: "min", label: "MIN", prio: 3, render: (g) => f.int(g.min) },
        { key: "pts", label: "PTS", prio: 1, render: (g) => h("b", { class: g.pts >= 30 ? "hi" : "" }, g.pts) },
        { key: "reb", label: "REB", prio: 1 },
        { key: "ast", label: "PD", prio: 1 },
        { key: "stl", label: "INT" },
        { key: "blk", label: "CTR" },
        { key: "tov", label: "BP", prio: 3 },
        { key: "fg", label: "Tirs", render: (g) => f.ratio(g.fgm, g.fga), sort: (g) => (g.fga ? g.fgm / g.fga : null) },
        { key: "tp", label: "3 pts", render: (g) => f.ratio(g.tpm, g.tpa), sort: (g) => (g.tpa ? g.tpm / g.tpa : null) },
        { key: "ft", label: "LF", render: (g) => f.ratio(g.ftm, g.fta), sort: (g) => (g.fta ? g.ftm / g.fta : null) },
        { key: "pm", label: "+/-", render: (g) => f.signed(g.pm) },
      ];
      return [
        h("p", { class: "note", style: { margin: "0 0 12px" } }, `Saison ${data.season}, ${SEASON_TYPES[data.type] || data.type}. ${f.plural(data.games.length, "match", "matchs")}, du plus récent au plus ancien.`),
        statTable(cols, data.games, { caption: "Derniers matchs", sortable: true }),
      ];
    }
  );
}

// ---------------------------------------------------------------- page

function draftText(p) {
  if (p.undrafted) return "Non drafté";
  if (!p.draftYear) return "–";
  if (!p.draftRound) return String(p.draftYear);
  return `${p.draftYear}, ${p.draftRound === 1 ? "1er" : `${p.draftRound}e`} tour, ${p.draftNumber === 1 ? "1er" : `${p.draftNumber}e`} choix`;
}

// Actualité du joueur : un fait par ligne, du plus récent au plus ancien.
const NEWS_ICON = { "season-high": "mvp", "career-high": "champion", milestone: "mip", award: "mvp", "triple-double": "fmvp", streak: "mip", "big-game": "fmvp" };
const NEWS_GLYPH = { absence: "⏸", return: "↩", transaction: "⇄" };

export function newsView(items) {
  return h(
    "section",
    { class: "section news-block", "aria-label": "Actualité du joueur" },
    h("h2", { class: "section-title" }, "Actualité"),
    items.length
      ? h(
          "ul",
          { class: "news-list" },
          items.map((it) => {
            const body = [
              h("span", { class: "news-ico", "aria-hidden": "true" }, NEWS_ICON[it.kind] ? trophyIcon(NEWS_ICON[it.kind], 20) : NEWS_GLYPH[it.kind] || "•"),
              h("span", { class: "news-txt" }, h("b", null, it.title), it.text ? h("span", null, it.text) : null),
              h("time", { class: "news-date num", datetime: it.date }, f.dayShort(it.date)),
            ];
            return h("li", { class: `news-item tone-${it.tone || "info"}` }, it.gameId ? h("a", { href: `#/match/${it.gameId}` }, body) : h("div", null, body));
          })
        )
      : h("p", { class: "note" }, "Rien de particulier ces 30 derniers jours.")
  );
}

// Étoile « joueur favori » : il apparaît dans « Mes joueurs » et sur l'accueil.
function favButton(p) {
  const btn = h("button", { class: "btn fav-btn", type: "button" });
  const sync = () => {
    const on = isFavoritePlayer(p.id);
    btn.replaceChildren(iconStar(on, 14), on ? "Joueur favori" : "Ajouter aux favoris");
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  };
  btn.addEventListener("click", () => {
    toggleFavoritePlayer({ id: p.id, name: p.name, teamId: p.active ? p.teamId : null });
    sync();
  });
  sync();
  return btn;
}

// En-tête de la fiche, comme la scène de l'accueil : prénom et nom en très grand, portrait
// détouré, numéro de maillot en fond et moyennes de la saison.
function heroView(p, ctx) {
  const t = p.teamId ? team(p.teamId) : null;
  const badges = [];
  if (p.greatest75) badges.push(h("span", { class: "badge" }, "Parmi les 75 plus grands joueurs de l'histoire"));
  if (!p.active) badges.push(h("span", { class: "badge" }, p.to ? `Carrière terminée en ${p.to}` : "Retraité"));
  const metaBits = [];
  if (t && p.active) metaBits.push(h("a", { href: `#/equipe/${t.id}`, style: { display: "inline-flex", gap: "8px", alignItems: "center" } }, teamLogo(t.id, 22), t.fullName));
  if (p.jersey && p.active) metaBits.push(h("span", null, `n° ${p.jersey}`));
  if (p.pos) metaBits.push(h("span", null, f.position(p.pos)));
  const hl = p.headline && p.headline.pts !== null ? p.headline : null;
  if (hl) metaBits.push(h("span", null, /career/i.test(hl.season || "") ? "Moyennes en carrière" : `Moyennes ${hl.season}`));
  // Deux photos côte à côte, à droite du nom : le portrait officiel en couleur dans un cadre aux
  // couleurs de l'équipe, et le joueur en pied (photo « silos ») debout à côté. Sans photo en
  // pied, le portrait prend toute la place ; sans portrait, le joueur en pied reste seul.
  const face = headshot(p.id, { size: "big", alt: "", cls: "pp-face" });
  const card = h("div", { class: "pp-card" }, p.jersey && p.active ? h("span", { class: "pp-num num", "aria-hidden": "true" }, p.jersey) : null, face);
  // Photo choisie par l'utilisateur : elle seule, en grand, sans la photo en pied officielle.
  const custom = hasCustomPhoto(p.id);
  const full = custom ? null : h("img", { class: "pp-full", src: silhouetteUrl(p.id), alt: "", decoding: "async", referrerpolicy: "no-referrer" });
  const duo = custom ? [card] : [card, full];
  if (custom) queueMicrotask(() => card.closest(".poster-visual")?.classList.add("no-full", "has-custom"));
  full?.addEventListener("error", () => {
    full.closest(".poster-visual")?.classList.add("no-full");
    full.remove();
  });
  face.addEventListener("error", () => {
    if (face.dataset.fallback) card.closest(".poster-visual")?.classList.add("no-face");
  });
  return poster(ctx, {
    size: "full",
    cls: "player-poster",
    kicker: [t && p.active ? t.fullName : "", p.from ? `${p.from}–${p.active ? "aujourd'hui" : p.to}` : ""].filter(Boolean).join(" · "),
    lines: [p.first, p.last],
    teamId: t && p.active ? t.id : null,
    visual: duo,
    visualKind: "duo",
    ghost: "",
    meta: [...metaBits, ...badges],
    stats: hl
      ? [
          { label: "Points", v: f.num(hl.pts) },
          { label: "Rebonds", v: f.num(hl.reb) },
          { label: "Passes", v: f.num(hl.ast) },
        ]
      : [],
    actions: [favButton(p), h("a", { class: "btn player-compare-btn", href: `#/comparer/${p.id}` }, iconScale(15), "Comparer ce joueur"), ...photoButtons(p.id)],
  }).el;
}

function factsView(p) {
  const years = p.from ? `${p.from}–${p.active ? "aujourd'hui" : p.to}` : "–";
  const item = (k, v) => (v ? h("div", null, h("dt", null, k), h("dd", null, v)) : null);
  const ageNow = f.age(p.birth);
  return h(
    "dl",
    { class: "facts" },
    item("Naissance", p.birth ? `${f.dateLong(p.birth)}${p.active && ageNow !== null ? ` (${ageNow} ans)` : ""}` : ""),
    item("Pays", f.country(p.country)),
    item("Taille", f.heightM(p.height)),
    item("Poids", f.weightKg(p.weight)),
    item("Formation", p.school),
    item("Draft", p.draftYear && !p.undrafted ? h("a", { href: `#/draft/${p.draftYear}`, title: `Voir toute la draft ${p.draftYear}` }, draftText(p)) : draftText(p)),
    item("Carrière NBA", years),
    item("Expérience", p.exp ? f.plural(p.exp, "saison", "saisons") : p.active ? "Rookie" : "")
  );
}

export async function render(ctx) {
  const id = Number(ctx.params[0]);
  ctx.outlet.append(loading("Chargement de la fiche…"));
  let info;
  try {
    info = (await api(`/player/${id}`, { signal: ctx.signal })).data;
  } catch (err) {
    if (err.name === "AbortError") return;
    ctx.outlet.replaceChildren(errorState(err, () => location.reload()));
    return;
  }
  document.title = `${info.name} · Parquet`;
  ctx.onCleanup(() => (document.title = "Parquet"));

  const panel = h("div");
  let tab = "profile";
  let careerPromise = null;
  const career = () => {
    if (!careerPromise) {
      careerPromise = api(`/player/${id}/career`, { signal: ctx.signal })
        .then((r) => r.data)
        .catch((err) => {
          careerPromise = null;
          throw err;
        });
    }
    return careerPromise;
  };

  const drawTab = () => {
    if (tab === "profile") {
      const bio = h("div");
      const highs = h("div");
      const awards = h("div");
      const path = h("div");
      const moves = h("div", { class: "section" });
      panel.replaceChildren(
        h(
          "div",
          { class: "profile-grid" },
          h("div", null, bio, h("div", { class: "section" }, h("h2", { class: "section-title" }, "Records en carrière"), highs)),
          h("div", null, h("h2", { class: "section-title" }, "Palmarès"), awards, h("div", { class: "section" }, h("h2", { class: "section-title" }, "Parcours en NBA"), path), moves)
        )
      );
      api(`/transactions?player=${id}&days=0&limit=40`, { signal: ctx.signal })
        .then(({ data }) => {
          if (!data.items.length) return;
          moves.replaceChildren(
            h("h2", { class: "section-title" }, "Transactions"),
            h("ul", { class: "move-list" }, data.items.map((m) => h("li", { class: "move-dated" }, h("span", { class: "note num" }, f.dateShort(m.date)), moveRow(m))))
          );
        })
        .catch(() => {});
      section(bio, () => api(`/player/${id}/bio`, { signal: ctx.signal }), ({ data }) => {
        if (!data) return h("p", { class: "note" }, "Pas d'article Wikipédia trouvé pour ce joueur.");
        return [
          h("div", { class: "prose" }, data.paragraphs.map((p) => h("p", null, p))),
          h("p", { class: "source" }, "Source : ", h("a", { class: "link", href: data.url, target: "_blank", rel: "noopener" }, `Wikipédia${data.lang === "en" ? " (en anglais)" : ""}, « ${data.title} »`), " (CC BY-SA)."),
        ];
      });
      section(awards, () => api(`/player/${id}/awards`, { signal: ctx.signal }), ({ data }) => awardsView(data.awards));
      section(path, career, (c) => stintsView(c.regular));
      section(highs, career, (c) => highsView(c.careerHighs));
    } else if (tab === "season") {
      const holder = h("div");
      panel.replaceChildren(holder);
      seasonView(holder, id, ctx, career);
    } else if (tab === "stats") {
      const holder = h("div");
      panel.replaceChildren(holder);
      section(holder, career, (c) => {
        const box = h("div");
        statsView(box, c);
        return box;
      });
    } else {
      const holder = h("div");
      panel.replaceChildren(holder);
      gamelogView(holder, id, ctx);
    }
  };

  // Actualité : état de santé (rapport officiel des blessures) sous l'en-tête, puis les faits
  // récents (records, absences, retour au jeu, transactions, récompenses).
  const injury = h("div");
  const news = h("div");
  api(`/player/${id}/actu`, { signal: ctx.signal })
    .then(({ data }) => {
      const st = data.status;
      if (st) {
        const opp = (st.matchup || "").split("@").find((x) => x && x !== info.teamTri) || "";
        const d = st.details;
        injury.replaceChildren(
          h(
            "div",
            { class: "inj-banner" },
            h(
              "div",
              { class: "inj-banner-top" },
              statusBadge(st),
              h(
                "span",
                null,
                st.reason || d?.injury || "Raison non précisée",
                opp ? ` pour le match contre ${opp}` : "",
                st.gameDate ? ` (${f.dayShort(st.gameDate)})` : "",
                "."
              ),
              h("a", { class: "link", href: "#/infos" }, "Toutes les blessures")
            ),
            injuryDetails(d, { showInjury: Boolean(d?.injury && d.injury !== st.reason) })
          )
        );
      }
      if (info.active || data.items.length) news.replaceChildren(newsView(data.items));
    })
    .catch(() => {});

  ctx.outlet.replaceChildren(
    heroView(info, ctx),
    injury,
    news,
    factsView(info),
    tabs(
      [
        { id: "profile", label: "Profil" },
        { id: "season", label: "Saison en détail" },
        { id: "stats", label: "Statistiques" },
        { id: "games", label: "Derniers matchs" },
      ],
      tab,
      (v) => {
        tab = v;
        drawTab();
        swapIn(panel);
      }
    ),
    panel
  );
  drawTab();
}

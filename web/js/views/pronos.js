// Pronostics (#/pronos) : choisir le vainqueur de chaque match avant le coup d'envoi, avec l'écart
// en bonus, et suivre ses points sur la saison. Les pronostics sont gardés par le serveur.

import { api, apiPost } from "../api.js";
import { h } from "../dom.js";
import * as f from "../format.js";
import { errorState, loading, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { team, teamColor } from "../teams.js";
import { gameKey, isHidden, setRevealed } from "../spoiler.js";
import { showToast } from "../notifications.js";

const pts = (n) => f.plural(n, "pt", "pts");

function teamButton(game, side, onPick) {
  const t = game[side];
  const meta = team(t.id);
  const picked = game.pick?.team === t.id;
  const rec = t.wins !== null && t.wins !== undefined ? `${t.wins}-${t.losses}` : "";
  const btn = h(
    "button",
    {
      type: "button",
      class: `pr-team${picked ? " is-picked" : ""}`,
      style: { "--tc": teamColor(t.id) },
      "aria-pressed": picked ? "true" : "false",
      disabled: !game.open,
      title: game.open ? `Pronostiquer une victoire ${meta ? `des ${meta.name}` : ""}` : "",
    },
    teamLogo(t.id, 40),
    h("span", { class: "pr-tname" }, meta?.name || t.name || t.tri, h("small", null, side === "home" ? `À domicile${rec ? ` · ${rec}` : ""}` : `À l'extérieur${rec ? ` · ${rec}` : ""}`))
  );
  btn.addEventListener("click", () => onPick(picked ? null : t.id));
  return btn;
}

function resultLine(game) {
  if (game.postponed) return h("p", { class: "pr-res is-void" }, "Match reporté : il ne compte pas.");
  if (!game.result) {
    if (game.open) return null;
    return h("p", { class: "pr-res is-wait" }, game.status === 2 ? "Match en cours…" : "Verrouillé : le match a commencé.");
  }
  const key = gameKey(game.id);
  const show = () => {
    const a = game.away, hm = game.home;
    const win = team(game.result.winner);
    const p = game.points;
    const verdict = !game.pick
      ? h("span", { class: "pr-badge" }, "Pas de pronostic")
      : p === 2
        ? h("span", { class: "pr-badge is-exact" }, "Bon vainqueur et bon écart · +2")
        : p === 1
          ? h("span", { class: "pr-badge is-good" }, "Bon vainqueur · +1")
          : h("span", { class: "pr-badge is-bad" }, "Raté · 0");
    return h("p", { class: "pr-res" }, h("b", { class: "num" }, `${a.tri} ${a.score} - ${hm.score} ${hm.tri}`), ` Victoire des ${win?.name || ""} de ${pts(game.result.margin)}. `, verdict);
  };
  if (!isHidden(key)) return show();
  const btn = h("button", { type: "button", class: "btn pr-reveal" }, "Voir le résultat (anti-spoiler)");
  const wrap = h("div", { class: "pr-res-wrap" }, btn);
  btn.addEventListener("click", () => {
    setRevealed(key, true);
    wrap.replaceChildren(show());
  });
  return wrap;
}

function gameCard(game, day, margins, onSaved) {
  const el = h("article", { class: `pr-game${game.open ? " is-open" : " is-locked"}${game.pick ? " has-pick" : ""}` });
  const save = async (teamId, margin) => {
    const prev = { ...game.pick };
    game.pick = teamId === null ? null : { team: teamId, margin: margin ?? null };
    draw();
    try {
      await apiPost("/pronos", { gameId: game.id, date: day, team: teamId, margin: margin ?? null });
      onSaved();
    } catch (err) {
      game.pick = prev.team ? prev : null;
      if (/commencé/.test(err.message)) game.open = false;
      draw();
      showToast({ title: "Pronostic non enregistré", body: err.message });
    }
  };
  const draw = () => {
    el.className = `pr-game${game.open ? " is-open" : " is-locked"}${game.pick ? " has-pick" : ""}`;
    const when = game.start ? f.localTime(game.start) : "";
    const head = h(
      "div",
      { class: "pr-head" },
      h("span", null, game.open ? `Coup d'envoi ${when}` : game.status === 3 ? "Terminé" : game.status === 2 ? "En cours" : `Coup d'envoi ${when}`),
      f.gameLabel(game) ? h("span", { class: "pr-label" }, f.gameLabel(game)) : null,
      h("a", { class: "link", href: `#/match/${game.id}` }, "Le match")
    );
    const teamsRow = h(
      "div",
      { class: "pr-teams" },
      teamButton(game, "away", (id) => save(id, game.pick?.margin)),
      h("span", { class: "pr-at", "aria-hidden": "true" }, "@"),
      teamButton(game, "home", (id) => save(id, game.pick?.margin))
    );
    const marginRow =
      game.pick && (game.open || game.pick.margin)
        ? h(
            "div",
            { class: "pr-margins", role: "group", "aria-label": "Écart final (bonus)" },
            h("small", null, game.open ? "Bonus : de combien ?" : "Écart pronostiqué"),
            margins.map((m) => {
              const on = game.pick.margin === m.id;
              const b = h("button", { type: "button", class: `chip${on ? " is-active" : ""}`, "aria-pressed": on ? "true" : "false", disabled: !game.open }, m.label);
              b.addEventListener("click", () => save(game.pick.team, on ? null : m.id));
              return b;
            })
          )
        : null;
    el.replaceChildren(...[head, teamsRow, marginRow, resultLine(game)].filter(Boolean));
  };
  draw();
  return el;
}

function summaryView(s) {
  if (!s.picks) {
    return h("div", { class: "pr-summary is-empty" }, h("p", null, h("b", null, "Aucun pronostic cette saison."), " Choisis le vainqueur des matchs ci-dessus avant le coup d'envoi : 1 point par bon vainqueur, 1 point de plus si tu trouves aussi l'écart."));
  }
  const months = s.months.length
    ? h(
        "div",
        { class: "pr-months" },
        s.months.map((m) => {
          const rate = m.picks ? m.good / m.picks : 0;
          return h(
            "div",
            { class: "pr-month", title: `${m.good} bons sur ${m.picks}, ${pts(m.points)}` },
            h("span", { class: "pr-bar" }, h("i", { style: { height: `${Math.round(rate * 100)}%` } })),
            h("b", { class: "num" }, `${Math.round(rate * 100)} %`),
            h("small", null, f.dateShort(`${m.month}-15`).replace(/^\d+\s/, ""))
          );
        })
      )
    : null;
  const vsHome =
    s.rate !== null && s.homeRate !== null
      ? h(
          "p",
          { class: "pr-vs" },
          s.rate > s.homeRate
            ? `Tu fais mieux que la stratégie « toujours l'équipe à domicile » (${f.pct(s.homeRate, 0)}).`
            : s.rate < s.homeRate
              ? `Attention : choisir à chaque fois l'équipe à domicile t'aurait donné ${f.pct(s.homeRate, 0)} de réussite.`
              : `Autant que la stratégie « toujours l'équipe à domicile ».`
        )
      : null;
  const cell = (label, v, sub) => h("div", { class: "pr-stat" }, h("small", null, label), h("b", { class: "num" }, v), sub ? h("span", null, sub) : null);
  return h(
    "div",
    { class: "pr-summary" },
    h(
      "div",
      { class: "pr-stats" },
      cell("Points", s.points, f.plural(s.settled, "match joué", "matchs joués")),
      cell("Réussite", s.rate !== null ? f.pct(s.rate, 0) : "–", `${s.good} bons vainqueurs`),
      cell("Écarts trouvés", s.exact, "bonus de +1"),
      cell("Série en cours", s.streak, `record : ${s.bestStreak}`),
      cell("Nuits parfaites", s.perfectNights, "3 matchs ou plus, tout juste")
    ),
    vsHome,
    months,
    s.waiting ? h("p", { class: "note" }, s.waiting > 1 ? `${s.waiting} pronostics attendent leur résultat.` : "1 pronostic attend son résultat.") : null
  );
}

export async function render(ctx) {
  const dayParam = ctx.params[0] || "";
  const top = poster(ctx, { kicker: "Le jeu de la saison", title: "Pronostics", size: "slim" });
  const nav = h("div", { class: "pr-nav" });
  const list = h("div", { class: "pr-list" }, loading("Chargement des matchs…"));
  const summary = h("section", { class: "pr-sum-sec", "aria-label": "Ton bilan de la saison" }, h("h2", { class: "section-title" }, "Ton bilan"), loading());
  ctx.outlet.append(top.el, nav, list, summary);

  const loadSummary = async () => {
    try {
      const { data: s } = await api("/pronos/bilan", { signal: ctx.signal });
      if (!ctx.active) return;
      summary.replaceChildren(h("h2", { class: "section-title" }, `Ton bilan ${s.season}`), summaryView(s));
      top.update({
        stats: s.picks ? [{ label: "Points", v: s.points }, { label: "Réussite", v: s.rate !== null ? `${Math.round(s.rate * 100)} %` : "–" }, { label: "Série", v: s.streak }] : [],
      });
    } catch (err) {
      if (err.name !== "AbortError") summary.replaceChildren(errorState(err));
    }
  };

  let res;
  try {
    res = await api(`/pronos${dayParam ? `?date=${dayParam}` : ""}`, { signal: ctx.signal });
  } catch (err) {
    if (err.name === "AbortError") return;
    list.replaceChildren(errorState(err, () => location.reload()));
    return;
  }
  if (!ctx.active) return;
  const d = res.data;
  const updateMeta = () => {
    const open = d.games.filter((g) => g.open).length;
    const picked = d.games.filter((g) => g.open && g.pick).length;
    const rule = "Choisis le vainqueur avant le coup d'envoi : 1 point, et 1 de plus si tu trouves l'écart.";
    top.update({
      kicker: d.date === d.today ? "Les matchs de la nuit" : f.dayTitle(d.date),
      meta: open ? `${picked} sur ${f.plural(open, "match ouvert", "matchs ouverts")} pronostiqué${picked > 1 ? "s" : ""}. ${rule}` : rule,
    });
  };
  updateMeta();
  nav.replaceChildren(
    d.prev ? h("a", { class: "btn", href: `#/pronos/${d.prev}` }, "‹ Veille") : h("span"),
    h("strong", null, d.date === d.today ? "Aujourd'hui (heure de New York)" : f.dayTitle(d.date)),
    d.next ? h("a", { class: "btn", href: `#/pronos/${d.next}` }, "Lendemain ›") : h("span")
  );
  list.replaceChildren(
    ...(d.games.length ? d.games.map((g) => gameCard(g, d.date, d.margins, () => (updateMeta(), loadSummary()))) : [h("p", { class: "state" }, "Pas de match ce jour-là.")])
  );
  loadSummary();
}

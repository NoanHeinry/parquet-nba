// Page « Infos » : rapport officiel des blessures et transactions (signatures, échanges, joueurs libérés).

import { api } from "../api.js";
import { h } from "../dom.js";
import { chips, favorites, section, segmented, staleBanner } from "../components.js";
import { gameInjuries, infirmaryList, movesByDay, reportSource } from "../news.js";
import { teamLogo } from "../components.js";
import { teams } from "../teams.js";
import { poster } from "../poster.js";

const MOVE_TYPES = [
  { value: "", label: "Tout" },
  { value: "Signing", label: "Signatures" },
  { value: "Trade", label: "Échanges" },
  { value: "Waive", label: "Libérés" },
  { value: "AwardOnWaivers", label: "Waivers" },
  { value: "ContractConverted", label: "Contrats modifiés" },
];

function teamSelect(value, onChange) {
  const sel = h(
    "select",
    { class: "select", "aria-label": "Filtrer par équipe" },
    h("option", { value: "" }, "Toutes les équipes"),
    teams()
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((t) => h("option", { value: t.id, selected: String(value) === String(t.id) ? true : null }, t.name))
  );
  sel.addEventListener("change", () => onChange(sel.value));
  return sel;
}

// Tous les blessés de la ligue (ESPN / RotoWire), par équipe, avec la date de retour estimée.
function allInjuries(data, mine) {
  const favs = new Set([...favorites()].map(Number));
  let list = data.teams.filter((t) => t.id);
  if (mine) list = list.filter((t) => favs.has(t.id));
  if (!data.available) return h("p", { class: "note" }, "La liste détaillée des blessés (ESPN) est indisponible pour le moment.");
  if (!list.length) return h("p", { class: "note" }, mine ? "Aucun blessé chez tes équipes favorites." : "Aucun blessé signalé.");
  return h(
    "div",
    { class: "inj-games" },
    list.map((t) => h("div", { class: "inj-team" }, h("h4", null, teamLogo(t.id, 22), h("a", { class: "link", href: `#/equipe/${t.id}` }, t.name), h("span", { class: "note" }, ` · ${t.players.length}`)), infirmaryList(t.players)))
  );
}

function injuriesView(box, ctx, top) {
  let mine = false;
  let view = "report";
  const viewChips = () =>
    chips(
      [
        { value: "report", label: "Prochains matchs" },
        { value: "all", label: "Tous les blessés (retour estimé)" },
      ],
      view,
      (v) => {
        view = v;
        draw();
      },
      "Liste affichée"
    );
  const drawAll = () =>
    section(box, () => api("/injuries/all", { signal: ctx.signal }), ({ data }) => {
      top.update({ ghost: data.count ? String(data.count) : "" });
      return [
        h(
          "div",
          { class: "toolbar" },
          viewChips(),
          chips(
            [
              { value: false, label: "Toutes les équipes" },
              { value: true, label: "Mes équipes favorites" },
            ],
            mine,
            (v) => {
              mine = v;
              draw();
            },
            "Équipes affichées"
          )
        ),
        h("p", { class: "note" }, "Tous les joueurs blessés, même sans match prochain : nature de la blessure, dernier point médical et date de retour estimée (RotoWire, via ESPN). Les dates sont indicatives."),
        allInjuries(data, mine),
      ];
    });
  const draw = () => (view === "all" ? drawAll() : drawReport());
  const drawReport = () =>
    section(box, () => api("/injuries", { signal: ctx.signal }), ({ data, meta }) => {
      const favs = new Set([...favorites()].map(Number));
      // Le nombre de joueurs annoncés absents ou incertains, en fond de l'en-tête.
      const listed = data.games.reduce((n, g) => n + g.teams.reduce((m, t) => m + (t.players?.length || 0), 0), 0);
      top.update({ ghost: listed ? String(listed) : "" });
      let games = data.games;
      if (mine) games = games.map((g) => ({ ...g, teams: g.teams.filter((t) => favs.has(t.id)) })).filter((g) => g.teams.length);
      const toolbar = h(
        "div",
        { class: "toolbar" },
        viewChips(),
        chips(
          [
            { value: false, label: "Tous les matchs" },
            { value: true, label: "Mes équipes favorites" },
          ],
          mine,
          (v) => {
            mine = v;
            draw();
          },
          "Matchs affichés"
        )
      );
      return [
        staleBanner(meta),
        toolbar,
        reportSource(data),
        games.length
          ? h("div", { class: "inj-games" }, games.map(gameInjuries))
          : h("p", { class: "note" }, mine ? "Aucun match à venir pour tes équipes favorites dans ce rapport." : "Le rapport ne contient aucun match à venir."),
      ];
    });
  draw();
}

function movesView(box, ctx, top) {
  let type = "";
  let teamId = "";
  const list = h("div");
  const draw = () =>
    section(
      list,
      () => api(`/transactions?days=120${type ? `&type=${type}` : ""}${teamId ? `&team=${teamId}` : ""}`, { signal: ctx.signal }),
      ({ data, meta }) => [
        (top.update({ ghost: data.items.length ? String(data.items.length) : "" }), null),
        staleBanner(meta),
        data.items.length ? movesByDay(data.items) : h("p", { class: "note" }, "Aucune transaction sur les quatre derniers mois pour ce filtre."),
      ]
    );
  box.replaceChildren(
    h(
      "div",
      { class: "toolbar" },
      chips(MOVE_TYPES, type, (v) => {
        type = v;
        draw();
      }, "Type de transaction"),
      teamSelect(teamId, (v) => {
        teamId = v;
        draw();
      })
    ),
    list
  );
  draw();
}

export async function render(ctx) {
  const which = ctx.params[0] === "mouvements" ? "moves" : "injuries";
  const box = h("div");
  const top = poster(ctx, {
    kicker: which === "moves" ? "Signatures, échanges, joueurs libérés" : "Rapport officiel de la NBA",
    title: which === "moves" ? "Transactions" : "Blessures",
  });
  ctx.outlet.append(
    top.el,
    h(
      "div",
      { class: "toolbar" },
      segmented(
        [
          { value: "injuries", label: "Blessures" },
          { value: "moves", label: "Transactions" },
        ],
        which,
        (v) => {
          location.hash = v === "moves" ? "#/infos/mouvements" : "#/infos";
        },
        "Rubrique"
      )
    ),
    box
  );
  document.title = `${which === "moves" ? "Transactions" : "Blessures"} · Parquet`;
  ctx.onCleanup(() => (document.title = "Parquet"));
  if (which === "moves") movesView(box, ctx, top);
  else injuriesView(box, ctx, top);
}

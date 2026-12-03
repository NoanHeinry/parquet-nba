// Les jeux (#/jeux) : la liste, avec l'état des défis du jour.

import { h } from "../dom.js";
import { poster } from "../poster.js";
import { load } from "../games-ui.js";

function today() {
  // Même date que le serveur pour les défis : celle de Paris.
  return new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Paris" });
}

export function render(ctx) {
  const day = today();
  const grid = load(`parquet-grille-${day}`);
  const path = load(`parquet-parcours-${day}`);
  const draft = load(`parquet-draft-${day}`);
  const limits = { facile: Infinity, normal: 18, expert: 9 };
  const gridDone =
    grid && (grid.gaveUp || Object.keys(grid.cells || {}).length === 9 || (grid.mode ? grid.tries >= limits[grid.mode] : grid.left <= 0));
  const pathDone = path && (path.won || (path.guesses || []).length >= 6);
  const draftDone = draft && (draft.picks || []).length >= 5;
  const games = [
    { href: "#/pronos", title: "Pronostics", text: "Le vainqueur des matchs de la nuit, l'écart en bonus. Tes points sur toute la saison.", tag: "Chaque soir" },
    { href: "#/jeux/grille", title: "La grille", text: "9 cases : un joueur passé par les deux équipes, ou qui coche le critère. Trois niveaux, des indices quand tu bloques.", tag: gridDone ? `Faite : ${Object.keys(grid.cells || {}).length}/9` : "Grille du jour" },
    { href: "#/jeux/parcours", title: "Le parcours", text: "Les équipes d'une carrière, dans l'ordre. Qui est-ce ? 6 essais, un indice à chaque erreur.", tag: pathDone ? (path.won ? `Trouvé en ${path.guesses.length}` : "Raté aujourd'hui") : "Parcours du jour" },
    { href: "#/jeux/draft", title: "Draft ton 5", text: "5 franchises tirées au sort, un joueur de leur histoire à chaque tour. Ta note à la fin.", tag: draftDone ? "Faite aujourd'hui" : "Draft du jour" },
    { href: "#/jeux/plus-ou-moins", title: "Plus ou moins", text: "Qui a la meilleure moyenne cette saison ? Tiens la série le plus longtemps possible.", tag: `Record : ${load("parquet-plusmoins-record", 0)}` },
    { href: "#/jeu", title: "Qui est-ce ?", text: "Reconnaître un joueur à sa silhouette. Défi du jour, parties, séries et contre-la-montre.", tag: "Défi du jour" },
  ];
  const top = poster(ctx, { kicker: "Parquet", title: "Les jeux", size: "slim", meta: "Un défi par jour pour la grille, le parcours et la draft : les mêmes toute la journée. Et des parties libres à volonté." });
  ctx.outlet.append(
    top.el,
    h(
      "div",
      { class: "gm-hub" },
      games.map((g, i) =>
        h("a", { class: "gm-card", href: g.href, style: { "--i": i } }, h("small", { class: "gm-tag" }, g.tag), h("b", null, g.title), h("span", null, g.text))
      )
    )
  );
}

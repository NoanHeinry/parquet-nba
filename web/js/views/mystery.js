// Le parcours mystère (#/jeux/parcours) : deviner un joueur d'après la suite des équipes de sa
// carrière. 6 essais ; chaque erreur dévoile un indice. Un parcours par jour, ou en partie libre.

import { h } from "../dom.js";
import * as f from "../format.js";
import { headshot, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { team, teamColor } from "../teams.js";
import { dayLabel, gameData, load, playerPicker, randomSeed, save, share } from "../games-ui.js";
import { normalize } from "../search.js";

const TRIES = 6;

function hintList(m) {
  const x = m.hints;
  const out = [];
  if (x.pos) out.push(["Poste", f.position(x.pos) || x.pos]);
  if (x.country) out.push(["Pays", f.country(x.country) || x.country]);
  out.push(["Draft", x.draftYear ? `${x.draftYear}${x.draftNumber ? `, choix n° ${x.draftNumber}` : ""}` : "Jamais drafté"]);
  if (x.college) out.push(["Formation", x.college]);
  const parts = m.name.split(" ");
  out.push(["Initiales", parts.map((p) => `${p[0]}.`).join(" ")]);
  return out;
}

export async function render(ctx) {
  const seedParam = ctx.params[0] || "";
  const top = poster(ctx, { kicker: "Jeu", title: "Le parcours", size: "slim" });
  const body = h("div", { class: "my-page" });
  ctx.outlet.append(top.el, body);
  const m = await gameData(`/jeux/parcours${seedParam ? `?graine=${seedParam}` : ""}`, body, ctx);
  if (!m || !ctx.active) return;
  const daily = !seedParam;
  const key = `parquet-parcours-${m.seed}`;
  const state = load(key, { guesses: [], won: false });
  top.update({
    kicker: daily ? `Parcours du ${dayLabel(m.seed)}` : "Parcours libre",
    meta: `Qui a suivi ce chemin ? ${TRIES} essais ; chaque erreur dévoile un indice.`,
  });
  const hints = hintList(m);
  const path = h(
    "ol",
    { class: "my-path" },
    m.stints.map((s, i) =>
      h(
        "li",
        { style: { "--tc": teamColor(s.teamId), "--i": i } },
        teamLogo(s.teamId, 48),
        h("b", null, s.tri || team(s.teamId)?.tri || ""),
        h("small", { class: "num" }, s.from === s.to ? `${s.from}-${String(s.from + 1).slice(-2)}` : `${s.from}–${s.to + 1}`),
        h("small", null, f.plural(s.gp, "match", "matchs"))
      )
    )
  );
  const hintBox = h("div", { class: "my-hints" });
  const guessBox = h("div", { class: "my-guesses" });
  const play = h("div", { class: "my-play" });
  body.replaceChildren(path, hintBox, guessBox, play);

  const over = () => state.won || state.guesses.length >= TRIES;
  const draw = () => {
    const shown = state.won ? hints.length : Math.min(hints.length, state.guesses.length);
    hintBox.replaceChildren(
      ...hints.map(([label, v], i) =>
        h("div", { class: `my-hint${i < shown || over() ? " is-open" : ""}` }, h("small", null, label), h("b", null, i < shown || over() ? v : "?"))
      )
    );
    guessBox.replaceChildren(
      ...state.guesses.map((g) => h("span", { class: `my-guess${g.ok ? " is-ok" : ""}` }, g.ok ? "✓ " : "✗ ", g.name))
    );
    if (!over()) {
      const picker = playerPicker({
        placeholder: `Essai ${state.guesses.length + 1} sur ${TRIES} : nom du joueur…`,
        exclude: new Set(state.guesses.map((g) => g.id)),
        autofocus: state.guesses.length > 0,
        onPick: (p) => {
          const ok = p.id === m.id || p.key === normalize(m.name); // un homonyme parfait compte aussi
          state.guesses.push({ id: p.id, name: p.full, ok });
          state.won = ok;
          save(key, state);
          draw();
        },
      });
      play.replaceChildren(picker.el);
      return;
    }
    const marks = state.guesses.map((g) => (g.ok ? "🟩" : "🟥")).join("");
    const text = `Parquet · Le parcours ${daily ? `du ${dayLabel(m.seed)}` : "libre"}\n${m.stints.map((s) => s.tri).join(" → ")}\n${marks}${state.won ? ` trouvé en ${state.guesses.length}` : " raté"}`;
    const shareBtn = h("button", { type: "button", class: "btn primary" }, "Partager");
    shareBtn.addEventListener("click", () => share(text));
    play.replaceChildren(
      h(
        "a",
        { class: `my-answer${state.won ? " is-won" : ""}`, href: `#/joueur/${m.id}` },
        headshot(m.id, { alt: "" }),
        h("span", null, h("small", null, state.won ? `Trouvé en ${f.plural(state.guesses.length, "essai", "essais")} !` : "C'était"), h("b", null, m.name), h("small", null, "Voir sa fiche ›"))
      ),
      h("div", { class: "gr-actions" }, shareBtn, h("a", { class: "btn", href: `#/jeux/parcours/${randomSeed()}` }, "Un autre parcours"))
    );
  };
  draw();
}

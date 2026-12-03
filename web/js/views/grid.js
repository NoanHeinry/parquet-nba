// La grille (#/jeux/grille) : 9 cases au croisement de deux équipes (ou d'une équipe et d'un
// critère). Il faut un joueur qui coche les deux. 9 essais, un joueur ne sert qu'une fois.
// Grille du jour (la même toute la journée) ou partie libre (#/jeux/grille/<graine>).

import { h } from "../dom.js";
import { headshot, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { teamColor } from "../teams.js";
import { playerIndex } from "../search.js";
import { dayLabel, gameData, load, playerPicker, randomSeed, save, share, sheet } from "../games-ui.js";

const GUESSES = 9;

function header(spec) {
  if (spec.kind === "team") {
    return h("div", { class: "gr-head is-team", style: { "--tc": teamColor(spec.id) }, title: spec.label }, teamLogo(spec.id, 44), h("small", null, spec.label.split(" ").slice(-1)[0]));
  }
  return h("div", { class: "gr-head is-crit" }, h("span", null, spec.label));
}

// Originalité d'une réponse : 0 pour le joueur le plus évident de la case, 100 pour le plus rare.
function originality(answers, pid) {
  const i = answers.findIndex((a) => a[0] === pid);
  if (i < 0 || answers.length < 2) return 0;
  return Math.round((i / (answers.length - 1)) * 100);
}

export async function render(ctx) {
  const seedParam = ctx.params[0] || "";
  const top = poster(ctx, { kicker: "Jeu", title: "La grille", size: "slim" });
  const body = h("div", { class: "gr-page" });
  ctx.outlet.append(top.el, body);
  const g = await gameData(`/jeux/grille${seedParam ? `?graine=${seedParam}` : ""}`, body, ctx);
  if (!g || !ctx.active) return;
  const players = await playerIndex().catch(() => []);
  const byId = new Map(players.map((p) => [p.id, p]));
  const key = `parquet-grille-${g.seed}`;
  const state = load(key, { cells: {}, left: GUESSES, misses: 0 });
  const daily = !seedParam;
  top.update({
    kicker: daily ? `Grille du ${dayLabel(g.seed)}` : "Grille libre",
    meta: "Trouve, pour chaque case, un joueur qui a porté le maillot des deux équipes (ou qui coche le critère). 9 essais, un joueur ne sert qu'une fois. Plus ta réponse est rare, plus ton score d'originalité grimpe.",
  });

  const used = () => new Set(Object.values(state.cells));
  const filled = () => Object.keys(state.cells).length;
  const over = () => state.left <= 0 || filled() === 9;

  const status = h("div", { class: "gr-status" });
  const board = h("div", { class: "gr-board" });
  const after = h("div", { class: "gr-after" });
  body.replaceChildren(status, board, after);

  const name = (pid) => byId.get(pid)?.full || `Joueur ${pid}`;

  const ask = (i, j) => {
    const answers = g.cells[i][j];
    const left = () => `${state.left} ${state.left > 1 ? "essais restants" : "essai restant"}.`;
    const note = h("p", { class: "note" }, left());
    const s = sheet(`${g.rows[i].label} × ${g.cols[j].label}`, note);
    const picker = playerPicker({
      exclude: used(),
      onPick: (p) => {
        state.left -= 1;
        // Deux joueurs peuvent porter le même nom : on accepte celui des deux qui coche la case.
        const hit = answers.find((a) => a[0] === p.id) || answers.find((a) => byId.get(a[0])?.key === p.key && !used().has(a[0]));
        note.textContent = left();
        if (hit) {
          state.cells[`${i}-${j}`] = hit[0];
          s.close();
        } else {
          state.misses += 1;
          s.panel.querySelector(".gr-miss")?.remove();
          s.panel.append(h("p", { class: "gr-miss", role: "alert" }, `Non : ${p.full} ne coche pas les deux cases.`));
          if (state.left <= 0) s.close();
        }
        save(key, state);
        draw();
      },
    });
    s.panel.insertBefore(picker.el, s.panel.children[1]);
  };

  const draw = () => {
    const score = Object.entries(state.cells).reduce((sum, [k, pid]) => {
      const [i, j] = k.split("-").map(Number);
      return sum + originality(g.cells[i][j], pid);
    }, 0);
    status.replaceChildren(
      h("span", null, h("b", { class: "num" }, `${filled()}/9`), " cases"),
      h("span", null, h("b", { class: "num" }, state.left), state.left > 1 ? " essais restants" : " essai restant"),
      h("span", null, "Originalité ", h("b", { class: "num" }, filled() ? Math.round(score / filled()) : 0))
    );
    const cells = [h("div", { class: "gr-corner" })];
    g.cols.forEach((c) => cells.push(header(c)));
    g.rows.forEach((r, i) => {
      cells.push(header(r));
      g.cols.forEach((_, j) => {
        const pid = state.cells[`${i}-${j}`];
        const answers = g.cells[i][j];
        if (pid) {
          cells.push(
            h(
              "a",
              { class: "gr-cell is-ok", href: `#/joueur/${pid}`, title: name(pid) },
              headshot(pid, { alt: "" }),
              h("span", { class: "gr-name" }, name(pid)),
              h("small", { class: "gr-rare" }, `${originality(answers, pid)} % original`)
            )
          );
        } else {
          const btn = h("button", { type: "button", class: "gr-cell", disabled: over(), "aria-label": `${g.rows[i].label} et ${g.cols[j].label}` }, over() ? h("small", null, `${answers.length} réponses`) : "+");
          btn.addEventListener("click", () => ask(i, j));
          cells.push(btn);
        }
      });
    });
    board.replaceChildren(...cells);
    after.replaceChildren();
    if (over()) {
      const marks = g.rows.map((_, i) => g.cols.map((_, j) => (state.cells[`${i}-${j}`] ? "🟩" : "⬜")).join("")).join("\n");
      const text = `Parquet · La grille ${daily ? `du ${dayLabel(g.seed)}` : "libre"}\n${marks}\n${filled()}/9 · originalité ${filled() ? Math.round(score / filled()) : 0}`;
      const shareBtn = h("button", { type: "button", class: "btn primary" }, "Partager mon résultat");
      shareBtn.addEventListener("click", () => share(text));
      const answersBtn = h("button", { type: "button", class: "btn" }, "Voir les réponses");
      answersBtn.addEventListener("click", () => {
        const list = h(
          "div",
          { class: "gr-answers" },
          g.rows.flatMap((r, i) =>
            g.cols.map((c, j) => {
              const a = g.cells[i][j];
              const pick = (arr) => arr.map((x) => name(x[0])).join(", ");
              return h(
                "div",
                null,
                h("b", null, `${r.label} × ${c.label}`),
                h("p", null, h("small", null, "Les plus évidents : "), pick(a.slice(0, 4))),
                a.length > 6 ? h("p", null, h("small", null, "Les plus rares : "), pick(a.slice(-3))) : null,
                h("p", { class: "note" }, `${a.length} réponses possibles`)
              );
            })
          )
        );
        sheet("Les réponses", list);
      });
      after.append(
        h("p", { class: "gr-end" }, filled() === 9 ? "Grille complète, bravo !" : `Terminé : ${filled()} case${filled() > 1 ? "s" : ""} sur 9.`),
        h("div", { class: "gr-actions" }, shareBtn, answersBtn, h("a", { class: "btn", href: `#/jeux/grille/${randomSeed()}` }, "Nouvelle grille"))
      );
    } else if (daily) {
      after.append(h("div", { class: "gr-actions" }, h("a", { class: "btn", href: `#/jeux/grille/${randomSeed()}` }, "Partie libre")));
    }
  };
  draw();
}
